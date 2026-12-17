"""Run TestPilot once and keep the artifacts.

    python -m testpilot.cli --out out/                       # agent vs the shipped (buggy) build
    python -m testpilot.cli --out out/ --target reference    # agent vs the correct build (should report nothing)
    python -m testpilot.cli --oracle-check --sandbox docker  # no LLM: run the hand-written suite in the sandbox
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import pipeline, target
from .sandbox import make_sandbox


def oracle_check(sandbox) -> int:
    code = (target.TARGET_DIR / "oracle_suite" / "test_orders_oracle.py").read_text(encoding="utf-8")
    ref = sandbox.run(target.reference_source(), {"test_oracle.py": code}, coverage=True)
    bug = sandbox.run(target.buggy_source(), {"test_oracle.py": code})
    print(f"[{sandbox.name}] reference: {ref.summary()} coverage {ref.coverage and ref.coverage['percent_covered']:.0f}%")
    print(f"[{sandbox.name}] buggy:     {bug.summary()}")
    ok = not ref.failed and not ref.file_errors and len(bug.failed) > 0
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="out")
    ap.add_argument("--target", default="buggy", choices=["buggy", "reference"])
    ap.add_argument("--mode", default="testpilot", choices=["testpilot", "repair_to_green", "single_shot"])
    ap.add_argument("--sandbox", default="local", choices=["local", "docker"])
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--oracle-check", action="store_true")
    a = ap.parse_args()
    sandbox = make_sandbox(a.sandbox)
    if a.oracle_check:
        sys.exit(oracle_check(sandbox))

    from .llm import GeminiLLM

    llm = GeminiLLM(salt="cli")
    src = target.buggy_source() if a.target == "buggy" else target.reference_source()
    if a.mode == "single_shot":
        rec = pipeline.run_single_shot(llm, sandbox, src)
    else:
        rec = pipeline.run_agent(llm, sandbox, src, mode=a.mode, max_rounds=a.rounds)
    out = Path(a.out)
    (out / "tests").mkdir(parents=True, exist_ok=True)
    for name, code in rec.final_files.items():
        (out / "tests" / name).write_text(code, encoding="utf-8")
    (out / "bugs.md").write_text(pipeline.bug_reports_markdown(rec.bug_reports), encoding="utf-8")
    (out / "rounds.json").write_text(json.dumps(rec.rounds, indent=1), encoding="utf-8")
    for r in rec.rounds:
        print(f"round {r['round']}: {r['passed']}/{r['tests']} passed, {r['file_errors']} broken files, "
              f"critic calls {r['critic_calls']}, repaired {r['repaired'] or '-'}")
    print(f"bug reports: {len(rec.bug_reports)} -> {out / 'bugs.md'}; usage {llm.usage.as_dict()}")


if __name__ == "__main__":
    main()
