"""Ground-truth grading of a generated test suite (no LLM involved).

valid tests       tests that PASS on the correct reference implementation (a failing one is a wrong test)
bugs detected     seeded bug b is detected if some valid test fails on (reference + bug b only)
alarm precision   of the tests failing on the shipped buggy build, the share that are valid (real bug signals)
coverage          line + branch coverage of the reference by the valid tests
mutation score    share of reference mutants killed by the valid tests
"""
from __future__ import annotations

from . import target
from .mutation import generate_mutants, mutation_score

_MUTANTS = None


def mutants():
    global _MUTANTS
    if _MUTANTS is None:
        _MUTANTS = generate_mutants(target.reference_source())
    return _MUTANTS


def grade_suite(sandbox, files: dict[str, str], with_mutation: bool = True) -> dict:
    ref = sandbox.run(target.reference_source(), files)
    valid = sorted(ref.passed)
    buggy = sandbox.run(target.buggy_source(), files)
    failing_buggy = sorted(t.nodeid for t in buggy.failed)
    true_alarms = [n for n in failing_buggy if n in set(valid)]

    detected, detecting_tests = [], {}
    for bid, src in target.bug_variants().items():
        r = sandbox.run(src, files, select=valid)
        hits = sorted(t.nodeid for t in r.failed)
        detecting_tests[bid] = hits
        if hits:
            detected.append(bid)

    cov = sandbox.run(target.reference_source(), files, select=valid, coverage=True).coverage if valid else None
    out = {
        "tests": len(ref.tests), "valid": len(valid), "invalid": len(ref.tests) - len(valid),
        "broken_files": len([f for f in ref.file_errors if f != "<session>"]) + (1 if "<session>" in ref.file_errors else 0),
        "validity": round(len(valid) / len(ref.tests), 4) if ref.tests else 0.0,
        "failing_on_buggy": len(failing_buggy), "true_alarms": len(true_alarms),
        "alarm_precision": round(len(true_alarms) / len(failing_buggy), 4) if failing_buggy else None,
        "bugs_detected": detected, "n_bugs_detected": len(detected),
        "detecting_tests": detecting_tests,
        "line_cov": round(cov["covered_lines"] / cov["num_statements"], 4) if cov else 0.0,
        "branch_cov": round(cov["covered_branches"] / cov["num_branches"], 4) if cov and cov["num_branches"] else 0.0,
        "valid_nodeids": valid,
    }
    if with_mutation:
        m = mutation_score(sandbox, mutants(), files, valid)
        out.update({"mutants": m["mutants"], "killed": m["killed"], "mutation_score": m["score"],
                    "survivors": m["survivors"]})
    return out


def grade_reports(reports: list[dict], g: dict) -> dict:
    """Score TestPilot's bug reports against ground truth (uses grade_suite output of the FINAL suite)."""
    valid = set(g["valid_nodeids"])
    tp_reports, bugs_found = 0, set()
    for r in reports:
        report_tests = set(r["tests"])
        nodeids = [n for n in valid if n.split("[")[0] in report_tests]
        hit_bugs = {b for b, hits in g["detecting_tests"].items() if any(n in hits for n in nodeids)}
        r["true_bugs"] = sorted(hit_bugs)
        if hit_bugs:
            tp_reports += 1
            bugs_found |= hit_bugs
    n_bugs = len(g["detecting_tests"])
    return {"reports": len(reports), "true_reports": tp_reports,
            "report_precision": round(tp_reports / len(reports), 4) if reports else None,
            "bugs_reported": sorted(bugs_found), "report_recall": round(len(bugs_found) / n_bugs, 4)}
