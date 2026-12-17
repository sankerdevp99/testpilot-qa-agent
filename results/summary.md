# TestPilot benchmark results

Target: warehouse order service, 8 user stories, 6 seeded bugs, 142 mutants. Model: gemini-3.5-flash. Values: mean (min-max) over runs.

| Metric | single_shot (n=3) | repair_to_green (n=3) | testpilot (n=3) | hand-written oracle |
|---|---|---|---|---|
| Tests generated | 45 (38-52) | 210 (175-257) | 86 (77-94) | 50 |
| Valid tests (pass on correct code) | 98% (97%-100%) | 96% (96%-97%) | 100% | 100% |
| Seeded bugs detected (of 6) | 5.7 (5.0-6.0) | 4.7 (4.0-6.0) | 6.0 | 6 |
| Alarm precision on buggy build | 92% (88%-100%) | 85% (75%-100%) | 100% | 100% |
| Line coverage (valid tests) | 98% (97%-100%) | 100% | 100% | 100% |
| Branch coverage (valid tests) | 96% (94%-100%) | 100% | 100% | 100% |
| Mutation score (valid tests) | 92% (90%-94%) | 94% (93%-95%) | 93% (91%-94%) | 93% |
| Bugs detected BEFORE repair | - | 6.0 | 6.0 | - |
| Bugs lost during repair | - | 1.3 (0.0-2.0) | 0.0 | - |
| Bug reports filed | - | - | 6.0 (5.0-7.0) | - |
| Report precision | - | - | 100% | - |
| Report recall (bugs reported / 6) | - | - | 100% | - |
| Critic verdict accuracy | - | - | 100% | - |
| Guardrail restores | - | - | 0.0 | - |
| LLM calls | 1.0 | 20.3 (19.0-21.0) | 15.0 (14.0-16.0) | - |
| Tokens in (k) | 3 | 136 (128-151) | 69 (64-75) | - |
| Tokens out incl. thinking (k) | 21 (19-23) | 369 (335-415) | 67 (64-69) | - |
| Model time (s) | 78 (59-107) | 1557 (1535-1598) | 291 (265-328) | - |
| Cost per run (USD) | 0.082 (0.074-0.089) | 1.485 (1.354-1.669) | 0.302 (0.290-0.310) | - |

## Per run

| Run | Bugs detected (final) | Before repair | Lost in repair | Valid | Mutation | Reports (true/filed) |
|---|---|---|---|---|---|---|
| repair_to_green run1 | B1, B2, B5, B6 | B1, B2, B3, B4, B5, B6 | B3, B4 | 249/257 | 95% | - |
| repair_to_green run2 | B1, B2, B3, B4, B5, B6 | B1, B2, B3, B4, B5, B6 | - | 168/175 | 95% | - |
| repair_to_green run3 | B1, B4, B5, B6 | B1, B2, B3, B4, B5, B6 | B2, B3 | 190/197 | 93% | - |
| single_shot run1 | B1, B2, B3, B4, B5, B6 | - | - | 37/38 | 90% | - |
| single_shot run2 | B1, B2, B3, B4, B5, B6 | - | - | 51/52 | 92% | - |
| single_shot run3 | B1, B2, B4, B5, B6 | - | - | 45/45 | 94% | - |
| testpilot run1 | B1, B2, B3, B4, B5, B6 | B1, B2, B3, B4, B5, B6 | - | 94/94 | 94% | 5/5 |
| testpilot run2 | B1, B2, B3, B4, B5, B6 | B1, B2, B3, B4, B5, B6 | - | 77/77 | 94% | 6/6 |
| testpilot run3 | B1, B2, B3, B4, B5, B6 | B1, B2, B3, B4, B5, B6 | - | 88/88 | 91% | 7/7 |

Bug key: B1 = Bulk discount starts at 51 units instead of 50 (AC3.2); B2 = Free-shipping threshold uses the subtotal before the bulk discount (AC3.3); B3 = EXPRESS orders are partially allocated even when allow_partial=False (AC4.3); B4 = Cancelling an ALLOCATED order does not release its reserved stock (AC5.2); B5 = Returns on day 30 after shipping are rejected (AC8.2); B6 = Order lines with quantity 0 are accepted (AC1.3)
