# TestPilot: Autonomous QA Agent - Project Report

Author: Sanker Dev P · Stack: Python 3.12, Gemini API (gemini-3.5-flash), pytest, coverage.py, Docker

## 1. Problem

LLMs can write unit tests, but three things go wrong in practice:

1. **Wrong tests.** The model misreads the API or does the arithmetic wrong, so a test fails for the wrong reason.
2. **Undecided failures.** A failing test means *either* the test is wrong *or* the product is wrong.
   Someone still has to triage every red test.
3. **Self-repair destroys the signal.** If an agent is told "fix the failing tests", the cheapest fix is to make
   the test expect whatever the code does. The bug becomes the expected behaviour.

**Goal:** an agent that turns a written spec into a trustworthy test suite *and* correct bug reports, against
an implementation it cannot see. It must be measured against ground truth, not judged by eye.

## 2. System under test and ground truth

`src/testpilot/targets/orders/`:

- **`reference.py`:** the correct warehouse order service. 159 statements and 52 branches covering create order
  (validation, merging duplicate SKUs), price quote (bulk discount, free-shipping threshold, express surcharge),
  stock allocation (full / all-or-nothing / partial, re-allocation), cancel, ship, pick list, and returns
  (30-day window, refund with bulk discount).
- **`stories.md`:** 8 user stories with 34 numbered acceptance criteria (AC1.1–AC8.6). This is all the agent
  knows about behaviour.
- **`bugs.py`:** 6 one-line seeded defects, each breaking one acceptance criterion:

| Bug | Criterion | Defect | What it takes to catch it |
|---|---|---|---|
| B1 | AC3.2 | bulk discount at qty > 50 instead of >= 50 | boundary test at exactly 50 |
| B2 | AC3.3 | free-shipping check uses the subtotal *before* discount | discount pushing the net below 500 |
| B3 | AC4.3 | EXPRESS orders partially allocated even when allow_partial=False | EXPRESS + shortage combination |
| B4 | AC5.2 | cancelling an ALLOCATED order doesn't release stock | cross-story check of `available` after cancel |
| B5 | AC8.2 | return on day 30 rejected | boundary test at exactly 30 days |
| B6 | AC1.3 | qty 0 accepted | negative test |

- **The agent tests the "shipped build":** the reference with all 6 bugs applied.
- **Black box:** the agent gets the spec and an **interface stub**. The stub is built with `ast`: function
  bodies are stripped, while signatures, dataclasses, constants and docstrings stay. An offline test proves that
  neither the correct line nor the buggy line of any bug leaks into the stub.
- **Benchmark validation:** a 50-test hand-written suite passes on the reference (100% line and branch
  coverage), fails on every single-bug variant, and kills 93% of mutants. So every bug is detectable from the
  spec.

## 3. Architecture

### 3.1 Roles

| Role | LLM? | Input | Output |
|---|---|---|---|
| Planner | yes, JSON | spec + interface | test cases per AC (positive / boundary / negative / state) |
| Writer | yes, ×8 in parallel | spec + interface + that story's cases | one pytest file per story |
| Executor | no | test files + target | per-test outcome and failure text, collection errors |
| Critic | yes, JSON, per failing file | spec + interface + test file + failures | per test: TEST_BUG or PRODUCT_BUG, AC, expected, actual, reason, fix |
| Repairer | yes | file + Critic notes for TEST_BUGs only | corrected file |
| Guardrail | no | repaired file + frozen tests | frozen tests restored byte-for-byte |
| Reporter | no | frozen tests still failing + verdicts | `bugs.md`, one report per violated AC |

### 3.2 Loop (`pipeline.run_agent`, at most 3 repair rounds)

1. Planner, then Writer.
2. Executor runs all files against the shipped build.
3. Files that fail to import or collect, or that the sandbox policy rejects, go straight to repair with the error.
4. For files with failing tests, the Critic judges only failures whose test code is new or changed. Verdicts are
   cached by the test's source, so an unchanged test is never re-judged.
5. **PRODUCT_BUG:** the test function's source is **frozen**. **TEST_BUG:** the reason and fix go to the Repairer,
   which is told not to touch the frozen tests.
6. After repair, `enforce_frozen` compares every frozen function with its saved source and restores it if it
   was edited or deleted.
7. Repeat until no TEST_BUGs or collection errors remain, or the round budget runs out.
8. Group the frozen tests that still fail by acceptance criterion and write the reports.

### 3.3 Design decisions

- **The spec is the oracle.** The Writer must hand-compute expected values as literals and never call the
  code under test to get them. The Critic must cite an AC, and "the implementation does X" is never a reason
  to change a test.
- **Plain Python orchestration (no framework):** the control flow is a fixed loop with deterministic
  branching. The LLM does judgement; code does routing, freezing and bookkeeping.
- **One file per story:** smaller prompts, parallel writing, and a broken file affects only one story.
- **Test names carry the AC** (`test_ac3_2_...`), so every test and report traces to the spec.
- **Record/replay cache with a run salt:** both agent strategies share the Planner and Writer outputs for the
  same run index, so they start from the **identical suite** and differ only in how they handle failures.
  This makes the naive-vs-Critic comparison controlled.

## 4. Sandbox

Model-written code is untrusted code. Layers (`sandbox.py`):

1. **AST policy before execution:**
   - imports allow-listed (`pytest`, `orders`, `datetime`, `math`, `decimal`, `itertools`, `functools`,
     `copy`, `re`, `collections`, `typing`, ...);
   - `open`, `eval`, `exec`, `compile`, `__import__` and similar calls are banned, as is dunder attribute access.
   A rejected file is returned to the Repairer as an error.
2. **Isolation:** a fresh temp directory with only `orders.py`, the tests, `conftest.py` (our reporter) and
   `pytest.ini`. It is deleted afterwards.
3. **Environment scrubbing:** the child process gets only PATH/TEMP-type variables, so `GEMINI_API_KEY` never
   reaches generated code (unit-tested). There is a hard timeout (unit-tested with an infinite loop).
4. **DockerSandbox:**
   - `--network none --read-only --tmpfs /tmp --memory 512m --cpus 1 --pids-limit 128`, run as a non-root user;
   - image in `sandbox/Dockerfile`;
   - the CI job builds it and runs the hand-written suite inside it.
5. **Reporting:**
   - our own pytest plugin writes per-test outcomes to JSON, which is more robust than parsing console output;
   - the same plugin handles deselection, so grading can run only the valid tests.

## 5. Evaluation method

`grade.py` uses no LLM; everything is decided by execution against known code.

| Metric | Definition |
|---|---|
| Valid tests | pass on the correct reference |
| Bugs detected | bug *b* detected if any **valid** test fails on reference + *b* alone |
| Alarm precision | of the tests failing on the shipped build, the share that are valid |
| Coverage | line and branch coverage of the reference by valid tests (coverage.py, `--branch`) |
| Mutation score | killed / 142 mutants, valid tests only |
| Bugs lost in repair | detected by the initial suite but not by the final suite |
| Report precision / recall | a report is true if its tests are valid and fail on some bug variant; recall = distinct bugs covered / 6 |
| Critic accuracy | re-run the exact file version the Critic judged on the reference: PRODUCT_BUG is right iff the test passes there; TEST_BUG is right iff it fails there |

**Mutation engine (`mutation.py`):**
- 8 operators: comparison swap, arithmetic swap, `and`/`or`, removing `not`, numeric constant nudge, boolean
  flip, augmented-assignment swap, statement deletion;
- docstrings, type annotations and error-message strings are skipped;
- duplicates and non-compiling mutants are dropped;
- mutants run in parallel (8 workers) with `-x`; a timeout counts as killed.

**Strategies compared:**
- `single_shot`: one prompt, the whole suite, no execution;
- `repair_to_green`: same Planner and Writer, then "fix the failing tests so the file passes", 3 rounds, no Critic;
- `testpilot`: the full loop.

3 runs each, gemini-3.5-flash at temperature 0.2.

## 6. Results

| | Single-shot | Naive self-repair | **TestPilot** | Hand-written |
|---|---|---|---|---|
| Tests | 45 | 210 | 86 | 50 |
| Valid tests | 98% | 96% | **100%** | 100% |
| Bugs detected (of 6) | 5.7 (5–6) | 4.7 (4–6) | **6.0 (6–6)** | 6 |
| Alarm precision | 92% | 85% | **100%** | 100% |
| Line / branch coverage | 98 / 96% | 100 / 100% | 100 / 100% | 100 / 100% |
| Mutation score | 92% | 94% | 93% | 93% |
| Bugs detected before repair | n/a | 6.0 | 6.0 | n/a |
| Bugs lost in repair | n/a | 1.3 | **0** | n/a |
| Bug reports true / filed | n/a | n/a | **18 / 18** | n/a |
| Report recall | n/a | n/a | **100%** | n/a |
| Critic verdicts correct | n/a | n/a | 27 / 27 (25 PRODUCT_BUG, 2 TEST_BUG) | n/a |
| LLM calls per run | 1 | 20 | 15 | n/a |
| Output tokens per run (incl. thinking) | 21k | 369k | 67k | n/a |
| Cost per run | $0.08 | $1.49 | $0.30 | n/a |

Total spend for development and the benchmark: about $4.9 (≈ ₹430). Most of it was the naive-repair baseline,
whose repeated full-file rewrites produced long reasoning.

### 6.1 Findings

**1. Naive self-repair hides real bugs.** Both agent strategies started from the same suite, which detected
6/6 bugs. "Make the failing tests pass" ended with 4/6 in two of the three runs:
- run 1 lost B3 and B4: the EXPRESS allocation test was **deleted**;
- run 3 lost B2 and B3: `test_ac3_3_shipping_threshold_uses_net_after_discount` was **rewritten to expect
  shipping 0.0**, the buggy value, while its name still describes the correct rule.

Those rewritten tests now **fail on the correct code**: 7–8 invalid tests per run. The naive loop never
reached green, grew the suite to about 210 tests, and cost 5× TestPilot.

**2. TestPilot was reliable.**
- In every run: 6/6 bugs, 100% valid tests, zero false alarms.
- Every bug report was true (18/18) and together the reports covered all 6 bugs.
- Example: in run 1 the Critic flagged one test as TEST_BUG. It was repaired, and the corrected test then
  exposed a real bug (B4) and was judged PRODUCT_BUG. Both verdicts were correct.

**3. Single-shot is a strong, cheap baseline.** 5.7/6 bugs for $0.08 and 1 call. What it lacks:
- triage: 6–8 red tests per run, 1 of them wrong in two of the three runs, for a human to sort;
- consistency: run 3 missed the EXPRESS allocation bug.

TestPilot costs about 4× more and buys correct triage, written bug reports and consistency.

**4. Coverage and mutation score didn't separate the strategies** (91–95%). With a capable model, every
strategy covered the code. The differences were in **which bugs survive in the shipped build** and **whether
failures are triaged correctly**, and only bug-level ground truth shows that.

## 7. Limitations and next steps

**Limitations:**
- **Scale:** one small module, 6 seeded bugs, 3 runs, one model. The results show behaviour, not
  population-level statistics.
- **Little triage work:** the Critic judged mostly product bugs (25 of 27 verdicts). On a codebase where the
  model writes more broken tests, TEST_BUG accuracy needs a real test.
- **Guardrail never triggered live:** the Repairer respected "don't touch the frozen tests" in every run. The
  restore path is proven by an offline test, not live.
- **Seeded bugs:** I designed them, and real defects are messier. The next step is a set of real bugs from
  open-source history (Defects4J-style).
- **Docker sandbox:** verified in CI only, because Docker isn't installed on the development machine.

**Next steps:**
- run the Critic with the spec plus *execution traces*;
- create mutants on the spec side ("specification-mutation") to test the Planner's AC coverage;
- add a cheaper model for the Writer and a stronger one for the Critic;
- add a GitHub Action that comments bug reports on pull requests.

## 8. Reproducibility

- `pytest -q`: 23 offline tests (scripted LLM). They cover sandbox policy, timeout, env scrubbing,
  mutation-engine validity, benchmark integrity, the guardrail, and both repair strategies end to end.
- `python -m testpilot.evaluate --summarize` rebuilds `results/summary.md` from saved runs.
- Per run, `results/runs/<strategy>_run<i>/` has the final tests, the initial tests, `bugs.md`, `record.json`
  (rounds, plan, Critic verdict log) and `grade.json`.
