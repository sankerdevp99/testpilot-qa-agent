"""Benchmark: single_shot vs repair_to_green vs testpilot, N independent runs each, graded on ground truth.

    python -m testpilot.evaluate --runs 3            # generate (Gemini) + grade
    python -m testpilot.evaluate --summarize         # rebuild results/summary.md from saved runs

Artifacts per run: results/runs/<mode>_run<i>/ (final tests, initial tests, bugs.md, record.json, grade.json).
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from dataclasses import asdict
from pathlib import Path

from . import grade, pipeline, target
from .sandbox import make_sandbox

RESULTS = Path("results")
MODES = ["single_shot", "repair_to_green", "testpilot"]


def _save_files(folder: Path, files: dict[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, code in files.items():
        (folder / name).write_text(code, encoding="utf-8")


def run_one(mode: str, i: int, sandbox, model: str | None = None) -> dict:
    from .llm import GeminiLLM

    out_dir = RESULTS / "runs" / f"{mode}_run{i}"
    if (out_dir / "grade.json").exists():
        print(f"[skip] {out_dir} already graded")
        return json.loads((out_dir / "grade.json").read_text())
    llm = GeminiLLM(model=model, salt=f"run{i}")
    t0 = time.time()
    buggy = target.buggy_source()
    if mode == "single_shot":
        rec = pipeline.run_single_shot(llm, sandbox, buggy)
    else:
        rec = pipeline.run_agent(llm, sandbox, buggy, mode=mode)
    wall = time.time() - t0
    print(f"[{mode} run{i}] generated in {wall:.0f}s, usage {llm.usage.as_dict()}")

    g_final = grade.grade_suite(sandbox, rec.final_files)
    result = {"mode": mode, "run": i, "wall_s": round(wall, 1), "usage": llm.usage.as_dict(),
              "rounds": rec.rounds, "restores": rec.restores, "final": g_final}
    if mode != "single_shot":
        g_init = grade.grade_suite(sandbox, rec.initial_files)
        result["initial"] = g_init
        result["bugs_lost_in_repair"] = sorted(set(g_init["bugs_detected"]) - set(g_final["bugs_detected"]))
        result["bugs_gained_in_repair"] = sorted(set(g_final["bugs_detected"]) - set(g_init["bugs_detected"]))
        _save_files(out_dir / "initial_tests", rec.initial_files)
    if mode == "testpilot":
        result["reports"] = grade.grade_reports(rec.bug_reports, g_final)
        (out_dir).mkdir(parents=True, exist_ok=True)
        (out_dir / "bugs.md").write_text(pipeline.bug_reports_markdown(rec.bug_reports), encoding="utf-8")
        result["critic"] = critic_accuracy(rec, sandbox)
    _save_files(out_dir / "tests", rec.final_files)
    rec_d = asdict(rec)
    rec_d.pop("initial_files"), rec_d.pop("final_files")
    for v in rec_d["verdicts"].values():
        v.pop("_src", None), v.pop("_file_code", None)
    for v in rec_d["verdict_log"]:
        v.pop("_src", None), v.pop("_file_code", None)
    (out_dir / "record.json").write_text(json.dumps(rec_d, indent=1), encoding="utf-8")
    (out_dir / "grade.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"[{mode} run{i}] {headline(result)}")
    return result


def critic_accuracy(rec, sandbox) -> dict:
    """Was each Critic verdict right? Re-run the exact file version the Critic judged on the CORRECT code:
    PRODUCT_BUG is right iff that test passes there (the test was faithful to the spec);
    TEST_BUG is right iff it fails there (the test itself was wrong)."""
    confusion = {"PRODUCT_BUG": {"right": 0, "wrong": 0}, "TEST_BUG": {"right": 0, "wrong": 0}}
    cache: dict[tuple[str, str], object] = {}
    for v in rec.verdict_log:
        file, func = v["key"].split("::")
        snap = v.get("_file_code", "")
        if (file, snap) not in cache:
            cache[(file, snap)] = sandbox.run(target.reference_source(), {file: snap})
        res = cache[(file, snap)]
        outs = [t.outcome for t in res.tests.values() if t.func == func]
        passes = bool(outs) and all(o == "passed" for o in outs)
        right = passes if v["verdict"] == "PRODUCT_BUG" else not passes
        confusion[v["verdict"]]["right" if right else "wrong"] += 1
    total = sum(c["right"] + c["wrong"] for c in confusion.values())
    correct = sum(c["right"] for c in confusion.values())
    return {"verdicts": total, "accuracy": round(correct / total, 4) if total else None, "confusion": confusion}

def headline(r: dict) -> str:
    f = r["final"]
    s = (f"valid {f['valid']}/{f['tests']} | bugs {f['n_bugs_detected']}/6 {f['bugs_detected']} | "
         f"line {f['line_cov']:.0%} branch {f['branch_cov']:.0%} | mutation {f.get('mutation_score', 0):.0%}")
    if "reports" in r:
        s += f" | reports {r['reports']['true_reports']}/{r['reports']['reports']} true, recall {r['reports']['report_recall']:.0%}"
    if r.get("bugs_lost_in_repair"):
        s += f" | LOST in repair: {r['bugs_lost_in_repair']}"
    return s


def grade_oracle(sandbox) -> dict:
    path = RESULTS / "oracle_grade.json"
    if path.exists():
        return json.loads(path.read_text())
    code = (target.TARGET_DIR / "oracle_suite" / "test_orders_oracle.py").read_text(encoding="utf-8")
    g = grade.grade_suite(sandbox, {"test_oracle.py": code})
    RESULTS.mkdir(exist_ok=True)
    path.write_text(json.dumps(g, indent=1), encoding="utf-8")
    return g


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _fmt(xs, pct=False, digits=1):
    xs = [x for x in xs if x is not None]
    if not xs:
        return "-"
    m = statistics.mean(xs)
    lo, hi = min(xs), max(xs)
    if pct:
        return f"{m:.0%}" + (f" ({lo:.0%}-{hi:.0%})" if lo != hi else "")
    return f"{m:.{digits}f}" + (f" ({lo:.{digits}f}-{hi:.{digits}f})" if lo != hi else "")


def summarize() -> str:
    runs = [json.loads(p.read_text()) for p in sorted((RESULTS / "runs").glob("*/grade.json"))]
    oracle = json.loads((RESULTS / "oracle_grade.json").read_text()) if (RESULTS / "oracle_grade.json").exists() else None
    by_mode = {m: [r for r in runs if r["mode"] == m] for m in MODES}
    lines = ["# TestPilot benchmark results", "",
             f"Target: warehouse order service, 8 user stories, {len(target.BUGS)} seeded bugs, "
             f"{len(grade.mutants())} mutants. Model: gemini-3.5-flash. Values: mean (min-max) over runs.", "",
             "| Metric | " + " | ".join(f"{m} (n={len(by_mode[m])})" for m in MODES) + " | hand-written oracle |",
             "|---|" + "---|" * (len(MODES) + 1)]

    def row(label, fn, pct=False, digits=1, oracle_val=None):
        cells = [_fmt([fn(r) for r in by_mode[m]], pct, digits) if by_mode[m] else "-" for m in MODES]
        lines.append(f"| {label} | " + " | ".join(cells) + f" | {oracle_val if oracle_val is not None else '-'} |")

    o = oracle or {}
    row("Tests generated", lambda r: r["final"]["tests"], digits=0, oracle_val=o.get("tests"))
    row("Valid tests (pass on correct code)", lambda r: r["final"]["validity"], pct=True,
        oracle_val=f"{o['validity']:.0%}" if o else None)
    row("Seeded bugs detected (of 6)", lambda r: r["final"]["n_bugs_detected"], digits=1,
        oracle_val=o.get("n_bugs_detected"))
    row("Alarm precision on buggy build", lambda r: r["final"]["alarm_precision"], pct=True,
        oracle_val=f"{o['alarm_precision']:.0%}" if o and o.get("alarm_precision") is not None else None)
    row("Line coverage (valid tests)", lambda r: r["final"]["line_cov"], pct=True,
        oracle_val=f"{o['line_cov']:.0%}" if o else None)
    row("Branch coverage (valid tests)", lambda r: r["final"]["branch_cov"], pct=True,
        oracle_val=f"{o['branch_cov']:.0%}" if o else None)
    row("Mutation score (valid tests)", lambda r: r["final"].get("mutation_score"), pct=True,
        oracle_val=f"{o['mutation_score']:.0%}" if o else None)
    row("Bugs detected BEFORE repair", lambda r: r["initial"]["n_bugs_detected"] if "initial" in r else None)
    row("Bugs lost during repair", lambda r: len(r["bugs_lost_in_repair"]) if "initial" in r else None)
    row("Bug reports filed", lambda r: r["reports"]["reports"] if "reports" in r else None)
    row("Report precision", lambda r: r["reports"]["report_precision"] if "reports" in r else None, pct=True)
    row("Report recall (bugs reported / 6)", lambda r: r["reports"]["report_recall"] if "reports" in r else None, pct=True)
    row("Critic verdict accuracy", lambda r: r["critic"]["accuracy"] if "critic" in r else None, pct=True)
    row("Guardrail restores", lambda r: r.get("restores") if r["mode"] == "testpilot" else None)
    row("LLM calls", lambda r: r["usage"]["calls"], digits=1)
    row("Tokens in (k)", lambda r: r["usage"]["input_tokens"] / 1000, digits=0)
    row("Tokens out incl. thinking (k)", lambda r: r["usage"]["output_tokens"] / 1000, digits=0)
    row("Model time (s)", lambda r: r["usage"]["latency_s"], digits=0)
    row("Cost per run (USD)", lambda r: r["usage"]["cost_usd"], digits=3)
    lines += ["", "## Per run", "", "| Run | Bugs detected (final) | Before repair | Lost in repair | Valid | Mutation | Reports (true/filed) |",
              "|---|---|---|---|---|---|---|"]
    for r in runs:
        f = r["final"]
        lines.append(f"| {r['mode']} run{r['run']} | {', '.join(f['bugs_detected']) or '-'} | "
                     f"{', '.join(r['initial']['bugs_detected']) if 'initial' in r else '-'} | "
                     f"{', '.join(r.get('bugs_lost_in_repair', [])) or '-'} | {f['valid']}/{f['tests']} | "
                     f"{f.get('mutation_score', 0):.0%} | "
                     f"{str(r['reports']['true_reports']) + '/' + str(r['reports']['reports']) if 'reports' in r else '-'} |")
    lines += ["", "Bug key: " + "; ".join(f"{b['id']} = {b['title']} ({b['ac']})" for b in target.BUGS)]
    text = "\n".join(lines) + "\n"
    (RESULTS / "summary.md").write_text(text, encoding="utf-8")
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--sandbox", default="local", choices=["local", "docker"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args()
    sandbox = make_sandbox(a.sandbox)
    if not a.summarize:
        print("oracle:", {k: v for k, v in grade_oracle(sandbox).items()
                          if k not in ("valid_nodeids", "detecting_tests", "survivors")})
        for i in range(1, a.runs + 1):
            for mode in a.modes.split(","):
                run_one(mode, i, sandbox, a.model)
    grade_oracle(sandbox)
    print(summarize())


if __name__ == "__main__":
    main()
