"""Orchestration of the three strategies compared in the benchmark.

single_shot      one LLM call writes the whole suite; no execution, no feedback (the usual "ask the LLM" baseline)
repair_to_green  Planner -> Writer -> Executor -> naive self-repair ("make the failing tests pass"), no Critic
testpilot        Planner -> Writer -> Executor -> Critic -> targeted repair of TEST_BUGs only; tests the Critic
                 judged PRODUCT_BUG are frozen (guardrail) and become bug reports

Both agent modes share the Planner + Writer outputs for the same run index (same prompts, same cache salt),
so they start from the identical suite and differ only in what they do with failures.
"""
from __future__ import annotations

import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import agents, target
from .sandbox import RunResult


@dataclass
class RunRecord:
    mode: str
    initial_files: dict[str, str]
    final_files: dict[str, str] = field(default_factory=dict)
    plan: list[dict] = field(default_factory=list)
    rounds: list[dict] = field(default_factory=list)       # per execution round: summary + actions
    verdicts: dict[str, dict] = field(default_factory=dict)  # "file::func" -> latest Critic verdict
    verdict_log: list[dict] = field(default_factory=list)    # every verdict ever given (graded for accuracy)
    frozen: dict[str, dict[str, str]] = field(default_factory=dict)  # file -> {func: source}
    restores: int = 0                                       # guardrail interventions
    bug_reports: list[dict] = field(default_factory=list)
    final_result: dict = field(default_factory=dict)


def _failures_by_file(res: RunResult) -> dict[str, list[dict]]:
    grouped: dict[str, dict[str, dict]] = defaultdict(dict)
    for t in res.failed:
        f = grouped[t.file].setdefault(t.func, {"test": t.func, "nodeids": [], "message": ""})
        f["nodeids"].append(t.nodeid)
        if len(f["message"]) < 3000:
            f["message"] += f"\n[{t.nodeid}]\n{t.message[-1500:]}"
    return {file: list(funcs.values()) for file, funcs in grouped.items()}


def generate_initial(llm, workers: int = 4) -> tuple[list[dict], dict[str, str]]:
    cases = agents.plan(llm)
    stories = target.stories()
    by_story = defaultdict(list)
    for c in cases:
        by_story[str(c.get("story", "")).upper()].append(c)
    with ThreadPoolExecutor(workers) as ex:
        codes = list(ex.map(lambda s: agents.write_story(llm, s, by_story.get(s.id, [])), stories))
    return cases, {f"test_{s.id.lower()}.py": code for s, code in zip(stories, codes)}


def run_single_shot(llm, sandbox, target_src: str) -> RunRecord:
    files = {"test_all.py": agents.write_single_shot(llm)}
    rec = RunRecord("single_shot", dict(files), dict(files))
    res = sandbox.run(target_src, files)
    rec.final_result = res.summary()
    return rec


def run_agent(llm, sandbox, target_src: str, mode: str = "testpilot", max_rounds: int = 3,
              workers: int = 4, initial: tuple[list[dict], dict[str, str]] | None = None) -> RunRecord:
    cases, files = initial or generate_initial(llm, workers)
    rec = RunRecord(mode, dict(files), plan=cases)
    files = dict(files)
    for rnd in range(max_rounds + 1):
        res = sandbox.run(target_src, files)
        info = {"round": rnd, **res.summary(), "repaired": [], "critic_calls": 0}
        rec.rounds.append(info)
        if rnd == max_rounds:
            break
        failures = _failures_by_file(res)
        jobs = {}   # file -> repair callable
        for file, err in res.file_errors.items():
            if file in files:
                jobs[file] = ("collect", f"The file could not be collected/run:\n{err[-2500:]}")
        for file, fails in failures.items():
            if file in jobs or file not in files:
                continue
            if mode == "repair_to_green":
                text = "\n\n".join(f"## {f['test']}\n{f['message'][-1500:]}" for f in fails)
                jobs[file] = ("naive", text)
                continue
            # testpilot: ask the Critic only about failures whose test code is new or changed
            funcs = agents.test_functions(files[file])
            todo = []
            for f in fails:
                key = f"{file}::{f['test']}"
                prev = rec.verdicts.get(key)
                if prev and prev.get("_src") == funcs.get(f["test"]):
                    continue
                todo.append(f)
            if todo:
                info["critic_calls"] += 1
                for v in agents.critique(llm, files[file], todo):
                    v["_src"] = funcs.get(v["test"])
                    v["_file_code"] = files[file]          # snapshot the Critic judged (for grading)
                    rec.verdicts[f"{file}::{v['test']}"] = v
                    rec.verdict_log.append({**v, "key": f"{file}::{v['test']}", "round": rnd})
            test_bugs = []
            for f in fails:
                v = rec.verdicts.get(f"{file}::{f['test']}", {})
                if v.get("verdict") == "PRODUCT_BUG" and f["test"] in funcs:
                    rec.frozen.setdefault(file, {})[f["test"]] = funcs[f["test"]]
                elif v.get("verdict") == "TEST_BUG":
                    test_bugs.append(v)
            if test_bugs:
                notes = "\n".join(f"- {v['test']}: TEST_BUG. {v.get('reason', '')} FIX: {v.get('fix', '')}"
                                  for v in test_bugs)
                frozen_names = sorted(rec.frozen.get(file, {}))
                if frozen_names:
                    notes += ("\nDo NOT modify these tests - they found product bugs: " + ", ".join(frozen_names))
                jobs[file] = ("targeted", notes)
        if not jobs:
            break

        def do_repair(item):
            file, (kind, text) = item
            if kind == "naive":
                return file, agents.repair_naive(llm, files[file], text)
            return file, agents.repair(llm, files[file], text)

        with ThreadPoolExecutor(workers) as ex:
            repaired = list(ex.map(do_repair, jobs.items()))
        for file, new_code in repaired:
            if mode == "testpilot":
                new_code, restored = agents.enforce_frozen(new_code, rec.frozen.get(file, {}))
                rec.restores += len(restored)
            files[file] = new_code
            info["repaired"].append(file)
    rec.final_files = files
    rec.final_result = rec.rounds[-1]
    if mode == "testpilot":
        rec.bug_reports = build_bug_reports(rec, res)
    return rec


def build_bug_reports(rec: RunRecord, res: RunResult) -> list[dict]:
    """One report per violated acceptance criterion, from frozen tests that still fail at the end."""
    failing = {(t.file, t.func): t for t in res.failed}
    by_ac: dict[str, dict] = {}
    for file, funcs in rec.frozen.items():
        for func in funcs:
            t = failing.get((file, func))
            v = rec.verdicts.get(f"{file}::{func}", {})
            if t is None or v.get("verdict") != "PRODUCT_BUG":
                continue
            ac = v.get("ac") or "AC?"
            r = by_ac.setdefault(ac, {"ac": ac, "severity": v.get("severity", "medium"), "tests": [],
                                      "expected": v.get("expected", ""), "actual": v.get("actual", ""),
                                      "reason": v.get("reason", ""), "evidence": t.message[-600:]})
            r["tests"].append(f"{file}::{func}")
    return sorted(by_ac.values(), key=lambda r: r["ac"])


def bug_reports_markdown(reports: list[dict]) -> str:
    if not reports:
        return "# Bug reports\n\nNo product bugs reported.\n"
    out = ["# Bug reports", ""]
    for i, r in enumerate(reports, 1):
        out += [f"## BUG-{i:02d} - {r['ac']} violated ({r['severity']})", "",
                f"**Expected (spec):** {r['expected']}", "", f"**Actual:** {r['actual']}", "",
                f"**Analysis:** {r['reason']}", "", "**Failing tests:** " + ", ".join(f"`{t}`" for t in r["tests"]),
                "", "```text", r["evidence"].strip(), "```", ""]
    return "\n".join(out)
