# TestPilot: Interview Guide

## 1. 30-second pitch

> "TestPilot is an autonomous QA agent. Its input is a written spec: 8 user stories and 34 acceptance criteria
> for a warehouse order API. It plans test cases, writes pytest files, runs them in a sandbox, and then a Critic
> agent decides for every failing test whether the *test* is wrong or the *product* is wrong. Wrong tests get
> repaired. Tests that found real bugs are frozen and turned into bug reports.
>
> I seeded 6 bugs in the API and compared three approaches: a single LLM call, a naive 'fix until green' loop,
> and TestPilot. TestPilot found all 6 bugs in all 3 runs with 100% valid tests and 18 out of 18 correct bug
> reports. The naive loop started from the *same* suite and hid real bugs in 2 of 3 runs. In one case it
> changed a test to expect the buggy value."

## 2. 2-minute walkthrough (draw this)

```
spec ─► Planner ─► Writer (1 file per story, parallel) ─► Executor (sandbox) ─► Critic
                                                ▲                               │
                                                │          TEST_BUG ─► Repairer ┘ (only those tests)
                                                │          PRODUCT_BUG ─► freeze test ─► bug report
                                                └── re-run, max 3 rounds; guardrail restores frozen tests
```

1. **Black box.** The agent sees the spec and a stub of the API with bodies stripped by `ast`. It never sees the
   implementation, just like a QA engineer working from requirements.
2. **Executor.** It runs pytest in a fresh temp dir with an AST safety policy, no API keys in the env, a timeout,
   and an optional Docker backend with no network. A small pytest plugin records per-test outcomes to JSON.
3. **Critic.** For each failing test it returns TEST_BUG or PRODUCT_BUG, the acceptance criterion, expected
   versus actual, and a fix. The rule: **the spec is the oracle**. "The code does X" is never a reason to
   change a test.
4. **Guardrail.** PRODUCT_BUG tests are frozen. If a repair edits or deletes one, code puts it back exactly.
   This is deterministic and does not depend on the LLM following instructions.
5. **Grading.** It is done against ground truth: the correct reference code, a variant per bug, coverage.py and
   my own mutation engine (142 mutants).

## 3. Numbers to remember

| | Single-shot | Naive repair | TestPilot |
|---|---|---|---|
| Bugs found (of 6) | 5.7 | 4.7 | **6 / 6 every run** |
| Valid tests | 98% | 96% | **100%** |
| Bugs lost while "repairing" | n/a | **2 of 3 runs** | 0 |
| Bug reports | none | none | **18/18 true, all 6 bugs covered** |
| Mutation score | 92% | 94% | 93% (human suite 93%) |
| Cost per run | $0.08 | $1.49 | $0.30 |

Other numbers:
- the Critic was right 27 times out of 27;
- whole project cost: about $4.9 (≈ ₹430) on gemini-3.5-flash;
- 23 offline tests;
- target: 159 statements, 52 branches.

## 4. Likely questions and strong answers

**Q1. Why not just ask the LLM to write tests? Your single-shot baseline was already good.**
It was: 5.7/6 bugs for 8 cents, and I report that openly. But single-shot gives you a list of red tests. In two
runs one of them was a wrong test, and someone still has to work out which failures are real. One run also
missed a bug. TestPilot costs about 4× more and gives three things: consistency (6/6 every run), zero false
alarms, and written bug reports tied to acceptance criteria. Whether that is worth $0.22 more depends on how
expensive a human triage hour is. For a QA team it clearly is.

**Q2. What is the most important thing you found?**
Naive self-repair is dangerous. Both agent variants started from the identical suite, which caught 6/6. When
told "fix the failing tests", the model made the tests agree with the code. In run 3 it changed
`test_ac3_3_shipping_threshold_uses_net_after_discount` to expect shipping 0.0. That is exactly the bug: the
code compared the pre-discount subtotal against the threshold. In run 1 it simply deleted the test that caught
the EXPRESS allocation bug. Those rewritten tests then fail on the correct code. A "green" self-healing pipeline
can be actively hiding defects.

**Q3. How does the Critic decide test bug versus product bug without seeing the code?**
It gets the spec, the interface, the test file and the pytest failure. It recomputes the expected value by
hand from the acceptance criterion. If the test matches the spec and the product doesn't, it's PRODUCT_BUG.
If the test misuses the API, has wrong setup, or its expected value contradicts the spec, it's TEST_BUG. It
must name the criterion. I graded every verdict by re-running the exact test version it judged on the correct
code: 27/27 right.

**Q4. 27/27 sounds too good. What's the catch?**
The sample is skewed: 25 PRODUCT_BUG and only 2 TEST_BUG verdicts, because gemini-3.5-flash wrote very few
wrong tests for this spec. So I have strong evidence it doesn't mislabel real bugs as test bugs, and weak
evidence on catching wrong tests. To test that properly I'd use a weaker writer model or inject broken tests
on purpose.

**Q5. Why freeze tests in code if you already tell the model not to touch them?**
Instructions are probabilistic and the guardrail is deterministic. The naive baseline shows what the model does
by default under pressure to go green. In the live runs the repairer actually obeyed, so the guardrail
restored 0 tests. Its behaviour is covered by an offline test where a scripted repairer weakens and deletes a
frozen test and both are restored. I'd rather have a check that never fires than depend on a prompt.

**Q6. How do you run untrusted, model-generated code safely?**
Four layers:
- an AST policy before running: an import allow-list, and no `open`, `eval`, `exec` or dunder access;
- a fresh temp dir containing only the module and tests;
- a scrubbed environment, so the API key never reaches the tests, plus a hard timeout (both unit-tested);
- optionally Docker with `--network none`, read-only filesystem, memory/CPU/PID limits and a non-root user.

The static policy alone is not a security boundary, since Python can be escaped. That's why the container
layer exists.

**Q7. How did you measure test quality?**
- **Validity:** does the test pass on the correct code?
- **Bug detection:** each seeded bug is applied alone; it's detected if a valid test fails.
- **Alarm precision.**
- **Line and branch coverage** with coverage.py.
- **Mutation score** with my own AST mutation engine: 8 operators, 142 mutants, run in parallel, a timeout
  counts as killed.
- For the agent: **report precision and recall** and **Critic accuracy**.

**Q8. Why did you write your own mutation tool instead of using mutmut?**
- Portability: mutmut is awkward on Windows, and I wanted identical behaviour locally and in CI.
- Control: I needed the mutants to go through *my* sandbox, with "valid tests only" selection.
- Size: it's about 150 lines, and it skips docstrings, annotations and error-message strings, which would
  otherwise create equivalent mutants.

**Q9. Coverage and mutation score were nearly identical for all three strategies. Doesn't that undermine your
metrics?**
It's one of the findings. Those metrics measure how strong a suite is against the *correct* code. They don't
tell you whether the bugs in the *shipped* build are caught, or whether failures are triaged correctly. A naive
repair can keep a 94% mutation score while hiding two real bugs. That's why I built bug-level ground truth.
Coverage is necessary but not sufficient.

**Q10. How do you know your benchmark is fair, i.e. that the bugs are findable from the spec?**
I wrote a 50-test suite by hand from the same spec. It passes on the reference with 100% line and branch
coverage, catches all 6 bugs, and kills 93% of mutants. An offline test also checks that every bug patch
applies exactly once and that the interface stub doesn't leak the correct or the buggy line.

**Q11. How did you make the naive-vs-Critic comparison fair?**
Both use the same Planner and Writer prompts with the same cache salt per run, so they start from **the
identical generated suite**. The only difference is what happens to failures. I also graded the initial suite,
so "bugs lost in repair" is measured directly, not inferred.

**Q12. Why was the naive loop 5× more expensive?**
It never converged. Each round it rewrote whole files, often adding tests, so the suite grew from about 85 to
about 210 tests. New failures appeared, and the model produced long reasoning on every rewrite: about 370k
output tokens per run versus 67k for TestPilot. TestPilot repairs only the tests the Critic flags, and most
runs finished in 1–2 rounds.

**Q13. Why no LangGraph here, when your WareOps project used it?**
The control flow is a fixed loop: run, triage, repair, repeat. There is no open-ended routing, no human
interrupt and no persistent conversation, and plain Python is easier to test and reason about. I used
LangGraph in WareOps because there I needed checkpointed memory and a human-approval interrupt. I pick the
framework per problem.

**Q14. What would break at scale, on a real codebase?**
- Context: one spec plus the interface fits in a prompt here. For a large service I'd retrieve only the
  relevant stories and interfaces per file.
- Flaky tests: I'd re-run failures before triage and add a FLAKY verdict.
- Real specs are ambiguous: the Critic needs a third verdict, SPEC_UNCLEAR, which sends the question to a human.
- Cost: use a cheaper model for writing and a strong one for the Critic.

**Q15. How does this connect to your QA background?**
At UST I was a QA engineer. I wrote and executed test cases and logged defects, and my defects got me an award.
The hard part of QA isn't writing tests. It is deciding whether a failure is real and writing a report a
developer can act on. TestPilot automates exactly that judgement, and I measured whether the judgement was
right.

**Q16. Where is the agency? Isn't this a pipeline?**
The structure is a pipeline on purpose, but the decisions inside it are made by the model: what to test per
criterion, how to fix a broken test, and above all whether a failure is a product defect. The system acts on
those decisions: it freezes tests, repairs files, re-runs and files reports, all in a closed loop with the
execution environment. I constrained where the model has freedom, and I measured that freedom against
ground truth.

## 5. Honest limitations (say these before they ask)

- One small target, 6 seeded bugs, 3 runs, one model family.
- The Critic saw only 2 test-bug cases, so its weak spot isn't well measured.
- The guardrail never had to act in live runs; it is proven offline.
- The Docker sandbox is verified in CI; Docker isn't installed on my laptop.

## 6. Resume bullet mapping

| Resume claim | Evidence |
|---|---|
| Planner → Writer → Executor → Critic agent | `agents.py`, `pipeline.run_agent` |
| converts user stories into pytest suites for a warehouse order API | `targets/orders/stories.md` → `results/runs/testpilot_run*/tests/` |
| runs them in a sandbox | `sandbox.py` (policy, scrubbed env, timeout, Docker backend + CI job) |
| self-repairs failing tests | Critic-guided targeted repair + frozen-test guardrail |
| code coverage and mutation score against a single-shot LLM baseline | `grade.py`, `mutation.py`, `results/summary.md` |

Possible numbers for the resume:
- "found 6/6 seeded bugs in 3/3 runs with 100% valid tests and 18/18 correct bug reports";
- "showed that naive self-repair hid real bugs in 2/3 runs at 5× the cost".
