# TestPilot: Autonomous QA Agent

An agent that reads a product specification (user stories + acceptance criteria), **plans** test cases,
**writes** pytest suites, **executes** them in a sandbox, and has a **Critic** triage every failure:
*is the test wrong, or is the product wrong?* Wrong tests are repaired; tests that found real bugs are
frozen and turned into bug reports.

Built with the **Gemini API** (gemini-3.5-flash), **pytest**, **coverage.py**, a custom **AST mutation engine**,
and a **Docker** sandbox backend.

```
user stories ──► Planner ──► Writer ──► Executor (sandbox) ──► Critic ──┬─► TEST_BUG ──► targeted repair ─┐
 (spec only,      test plan   pytest     pytest + per-test               │                                 │
  black box)      per AC      per story  outcomes                        └─► PRODUCT_BUG ─► freeze test     │
                                              ▲                                 └─► bug report (bugs.md)    │
                                              └─────────────── re-run (max 3 rounds) ◄─────────────────────┘
```

## Why this is hard

A self-repairing test agent can always reach "all green" by **changing the tests to match the code**, which
hides the bugs it was meant to find. TestPilot treats the **spec as the oracle**: the Critic must cite an
acceptance criterion, only tests judged wrong are repaired, and tests judged to have found a product bug are
frozen. A deterministic guardrail restores them if a repair edits or deletes them.

## Benchmark

**Target:** a warehouse order service (create / quote / allocate / cancel / ship / pick list / returns;
159 statements, 52 branches) with an 8-story spec. The agent tests the **shipped build**, which has
**6 seeded bugs**. It sees only the spec and the public interface (signatures and docstrings), never the code.
A hand-written suite (50 tests) confirms the benchmark is fair: it passes on the correct code and catches all 6 bugs.

**Ground truth:**
- A test is *valid* if it passes on the correct reference code.
- Bug *b* is *detected* if a valid test fails on (reference + bug *b* only).
- Mutation score is measured on 142 AST mutants of the reference.

Three strategies, 3 independent runs each, all on gemini-3.5-flash:

| | Single-shot LLM | Naive self-repair ("make it green") | **TestPilot** |
|---|---|---|---|
| Seeded bugs detected (of 6) | 5.7 (5–6) | 4.7 (4–6) | **6.0 in all 3 runs** |
| Valid tests | 98% | 96% | **100%** |
| Alarm precision on buggy build | 92% | 85% | **100%** |
| Bugs lost during repair | n/a | **1.3 (2 of 3 runs lost bugs)** | 0 |
| Bug reports (true / filed) | none | none | **18 / 18**, recall 100% |
| Critic verdicts correct | n/a | n/a | 27 / 27 |
| Line / branch coverage | 98% / 96% | 100% / 100% | 100% / 100% |
| Mutation score | 92% | 94% | 93% (hand-written suite: 93%) |
| LLM calls / cost per run | 1 / $0.08 | 20 / $1.49 | 15 / $0.30 |

Full table and per-run detail: [results/summary.md](results/summary.md). Generated suites and bug reports: `results/runs/`.

**What I learned:**
1. **Naive self-repair hides bugs.** Starting from the *identical* suite that caught 6/6 bugs, "fix the failing
   tests" lost bugs in 2 of 3 runs. It rewrote `test_ac3_3_shipping_threshold_uses_net_after_discount` to
   expect shipping 0.0 (the buggy value) and deleted the test that caught the EXPRESS allocation bug. It also
   never converged, grew the suite to about 210 tests and cost 5× more than TestPilot.
2. **The single-shot baseline is strong.** One call found 5.7/6 bugs for $0.08. TestPilot's value is
   **reliability and triage**: 6/6 every run, zero false alarms, and correct written bug reports, instead of a
   list of red tests for a human to sort out.
3. **Coverage and mutation score did not separate the strategies** (91–95% everywhere). They measure suite
   strength on the *correct* code. Whether a suite catches the bugs in the *shipped* build, and whether the
   agent triages them correctly, needs bug-level ground truth.

## Sandbox (running model-written code safely)

1. **Static policy (AST):** only test-related imports are allowed (`pytest`, `orders`, `datetime`, ...).
   `os`, `subprocess`, `socket`, `open`, `eval`, `exec` and dunder access are rejected before anything runs.
2. **Fresh temp directory per run**, holding only the target module, the tests and our reporter plugin.
3. **Scrubbed environment** (no API keys reach the tests) and a **hard timeout**.
4. **Docker backend** (`--sandbox docker`): `--network none`, `--read-only`, memory/CPU/PID limits, non-root.
   CI builds the image and runs the hand-written suite inside it.

## Run it

```bash
pip install -e .
pytest -q                                              # 23 offline tests, no API key needed
python -m testpilot.cli --oracle-check                 # sandbox + benchmark sanity check, no LLM

export GEMINI_API_KEY=...                              # PowerShell: $env:GEMINI_API_KEY = "..."
python -m testpilot.cli --out out/                     # one TestPilot run -> out/tests, out/bugs.md
python -m testpilot.evaluate --runs 3                  # full benchmark (~$5; responses are cached)
python -m testpilot.evaluate --summarize               # rebuild results/summary.md offline

docker build -t testpilot-sandbox:latest sandbox/      # optional: container sandbox
python -m testpilot.cli --oracle-check --sandbox docker
```

## Layout

```
src/testpilot/
  agents.py      Planner / Writer / Critic prompts, repair, frozen-test guardrail
  pipeline.py    single_shot, repair_to_green, testpilot strategies; bug-report builder
  sandbox.py     policy check, LocalSandbox, DockerSandbox, pytest reporter plugin
  mutation.py    AST mutation engine (8 operators, 142 mutants on the target)
  grade.py       ground-truth grading: validity, bug detection, coverage, mutation, report precision
  evaluate.py    benchmark runner + summary;  cli.py  single run / oracle check
  llm.py         Gemini client with record/replay cache;  target.py  spec, interface stub, bug variants
  targets/orders/  reference.py, stories.md, bugs.py (seeded defects), oracle_suite/
tests/test_core.py   offline tests (scripted LLM): sandbox, mutation, guardrail, pipeline
docs/PROJECT_REPORT.md, docs/INTERVIEW_GUIDE.md
```

## Limitations

- **Small scale:** one small target, 6 bugs I seeded myself, 3 runs per strategy, one model. The numbers show
  behaviour; they are not a general benchmark.
- **Little to triage:** the model wrote few wrong tests here, so the Critic judged only 2 test bugs (versus
  25 product-bug verdicts), and the frozen-test guardrail never had to act in live runs; it is covered by an
  offline test.
- **Docker path untested locally:** it is exercised in CI, not on the author's machine (Docker isn't installed there).

MIT License © 2026 Sanker Dev P
