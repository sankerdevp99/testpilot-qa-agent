"""The four roles: Planner, Writer (also Repairer), Critic - the Executor is sandbox.py (no LLM).

All prompts give the model the SPEC and the PUBLIC INTERFACE only. The spec is the oracle: a test's
expected values must come from the acceptance criteria, never from observed behaviour.
"""
from __future__ import annotations

import ast
import json
import re

from . import target

WRITER_RULES = """Rules for the test code:
- pytest only. Import what you need with `from orders import ...` (the module under test is named `orders`).
  Allowed imports: pytest, orders, datetime, math, decimal, itertools, functools, copy, re, collections, typing.
  No file, network, os or subprocess access; no eval/exec/open.
- Build a fresh OrderService in every test (use a fixture). Construct Product objects yourself.
- Compute every expected value BY HAND from the acceptance criteria and write it as a literal. Never derive the
  expected value by calling the code under test.
- Use pytest.approx for money values. Use pytest.raises(<SpecificError>) for error cases.
- Name every test `test_ac<story>_<criterion>_<short_description>`, e.g. `test_ac3_2_discount_at_exactly_50_units`,
  so each test traces to one acceptance criterion.
- Cover boundaries (exactly-at-limit and one-past-limit) and negative cases, not only the happy path.
- Do not use skip, xfail or try/except to hide failures. One behaviour per test, clear assertion messages.
- Return ONLY the complete Python file in one ```python code block."""

PLANNER_SYSTEM = """You are a senior QA engineer writing a test plan for a black-box API from its specification.
For EVERY acceptance criterion list the test cases needed to verify it: the main positive case, boundary cases
(exactly at a limit and one past it), negative/error cases, and interactions with other stories (stock levels,
status transitions). Each case must state concrete inputs and the expected result computed from the spec.
Return JSON: {"cases": [{"id": "TC-3-01", "story": "US3", "ac": "AC3.2", "type": "positive|boundary|negative|state",
"title": "...", "steps": "...", "expected": "..."}]}"""

WRITER_SYSTEM = "You are a senior SDET who writes precise, readable pytest suites from specifications.\n" + WRITER_RULES

CRITIC_SYSTEM = """You are a senior QA lead triaging failing tests. The SPECIFICATION is the source of truth; the
implementation may be buggy. For each failing test decide:
- TEST_BUG: the test is wrong - it misuses the API (names, signatures, types, fixtures), has wrong setup, or its
  expected value contradicts the spec (recompute it by hand from the acceptance criteria).
- PRODUCT_BUG: the test follows the spec correctly and the observed behaviour violates an acceptance criterion.
Never call a test wrong merely because the implementation behaves differently; only the spec decides.
Return JSON: {"verdicts": [{"test": "<test function name>", "verdict": "TEST_BUG|PRODUCT_BUG", "ac": "AC3.2",
"expected": "what the spec requires", "actual": "what happened", "severity": "high|medium|low",
"reason": "one or two sentences citing the criterion", "fix": "for TEST_BUG only: exactly how to correct the test"}]}"""

REPAIR_SYSTEM = WRITER_SYSTEM + """
You are repairing a test file. Change ONLY what the reviewer's notes ask for and keep every other test exactly
as it is (same name, same body). Do not delete tests. Return the complete corrected file."""

NAIVE_REPAIR_SYSTEM = WRITER_SYSTEM + """
You are repairing a test file. Some tests fail. Fix the failing tests so that the whole file passes.
Return the complete corrected file."""

SINGLE_SHOT_SYSTEM = WRITER_SYSTEM


def context_block() -> str:
    return (f"# Specification\n{target.spec_text()}\n\n"
            f"# Public interface of module `orders` (implementation hidden)\n```python\n{target.interface_stub()}\n```")


def extract_code(text: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    return max(blocks, key=len).strip() + "\n" if blocks else text.strip() + "\n"


# ------------------------------------------------------------------ Planner
def plan(llm) -> list[dict]:
    out = llm.json(PLANNER_SYSTEM, context_block() + "\n\nWrite the test plan for all stories (US1-US8).")
    cases = out.get("cases", []) if isinstance(out, dict) else out if isinstance(out, list) else []
    return [c for c in cases if isinstance(c, dict)]


# ------------------------------------------------------------------ Writer
def write_story(llm, story: target.Story, cases: list[dict]) -> str:
    prompt = (context_block() + f"\n\n# Your task\nWrite the pytest file for {story.id} ({story.title}).\n"
              f"Implement these planned test cases (you may merge trivial ones or add missing boundaries):\n"
              f"```json\n{json.dumps(cases, indent=1)}\n```")
    return extract_code(llm.text(WRITER_SYSTEM, prompt))


def write_single_shot(llm) -> str:
    prompt = (context_block() + "\n\n# Your task\nWrite ONE pytest file that thoroughly tests every acceptance "
              "criterion of every story (US1-US8).")
    return extract_code(llm.text(SINGLE_SHOT_SYSTEM, prompt))


def repair(llm, code: str, notes: str) -> str:
    prompt = (context_block() + f"\n\n# Current test file\n```python\n{code}\n```\n\n# Reviewer notes\n{notes}")
    return extract_code(llm.text(REPAIR_SYSTEM, prompt))


def repair_naive(llm, code: str, failures: str) -> str:
    prompt = (context_block() + f"\n\n# Current test file\n```python\n{code}\n```\n\n# Failing tests\n{failures}")
    return extract_code(llm.text(NAIVE_REPAIR_SYSTEM, prompt))


# ------------------------------------------------------------------ Critic
def critique(llm, code: str, failures: list[dict]) -> list[dict]:
    """failures: [{"test": func name, "nodeids": [...], "message": "..."}] -> verdict per test function."""
    listing = "\n\n".join(f"## {f['test']}\n{f['message'][-1800:]}" for f in failures)
    prompt = (context_block() + f"\n\n# Test file\n```python\n{code}\n```\n\n# Failures (pytest output)\n{listing}\n\n"
              f"Give one verdict per failing test function: {', '.join(f['test'] for f in failures)}.")
    out = llm.json(CRITIC_SYSTEM, prompt)
    verdicts = out.get("verdicts", []) if isinstance(out, dict) else out if isinstance(out, list) else []
    by_name = {v.get("test", "").split("[")[0]: v for v in verdicts if isinstance(v, dict)}
    result = []
    for f in failures:
        v = by_name.get(f["test"], {})
        verdict = v.get("verdict") if v.get("verdict") in ("TEST_BUG", "PRODUCT_BUG") else "TEST_BUG"
        result.append({**v, "test": f["test"], "verdict": verdict})
    return result


# ------------------------------------------------------------------ guardrail helpers
def test_functions(code: str) -> dict[str, str]:
    """Map test function name -> exact source (decorators included)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    lines = code.splitlines(keepends=True)
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
            start = min([d.lineno for d in node.decorator_list] + [node.lineno]) - 1
            out[node.name] = "".join(lines[start:node.end_lineno])
    return out


def enforce_frozen(new_code: str, frozen: dict[str, str]) -> tuple[str, list[str]]:
    """Tests the Critic judged PRODUCT_BUG are frozen evidence: put back any the repairer changed or deleted."""
    restored = []
    current = test_functions(new_code)
    if not current and frozen:   # unparsable repair - leave it, the executor will report the syntax error
        return new_code, restored
    for name, src in frozen.items():
        if name not in current:
            new_code = new_code.rstrip("\n") + "\n\n\n" + src.rstrip("\n") + "\n"
            restored.append(name)
        elif current[name] != src:
            new_code = new_code.replace(current[name], src, 1)
            restored.append(name)
    return new_code, restored
