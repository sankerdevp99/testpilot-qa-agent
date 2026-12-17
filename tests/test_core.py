"""Offline tests (no API key, no network): benchmark integrity, sandbox, mutation engine, guardrail, pipeline."""
import json
import re

import pytest

from testpilot import agents, grade, pipeline, target
from testpilot.llm import ScriptedLLM, parse_json
from testpilot.mutation import generate_mutants, mutation_score
from testpilot.sandbox import LocalSandbox, policy_violations
from testpilot.targets.orders.bugs import BUGS

SB = LocalSandbox()
ORACLE = (target.TARGET_DIR / "oracle_suite" / "test_orders_oracle.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------ benchmark integrity
def test_every_bug_patch_applies_once_and_variants_differ():
    ref = target.reference_source()
    variants = target.bug_variants()
    assert len(variants) == len(BUGS) == 6
    for b in BUGS:
        assert ref.count(b["old"]) == 1, b["id"]
        assert variants[b["id"]] != ref
    assert target.buggy_source().count("if line.qty > BULK_QTY:") == 1


def test_interface_stub_hides_the_implementation():
    stub = target.interface_stub()
    assert "def quote(self, order_id: str)" in stub and "class ValidationError" in stub
    assert "_reserved" not in stub and "def _release" not in stub
    for b in BUGS:   # neither the correct nor the buggy line leaks into what the agent sees
        assert b["old"] not in stub and b["new"] not in stub
    assert target.interface_stub(target.reference_source()) == stub


def test_spec_has_eight_stories_with_criteria():
    stories = target.stories()
    assert [s.id for s in stories] == [f"US{i}" for i in range(1, 9)]
    assert all(re.search(r"\*\*AC\d\.\d\*\*", s.text) for s in stories)


def test_oracle_suite_passes_on_reference_and_detects_every_bug():
    g = grade.grade_suite(SB, {"test_oracle.py": ORACLE}, with_mutation=False)
    assert g["validity"] == 1.0 and g["invalid"] == 0
    assert g["bugs_detected"] == ["B1", "B2", "B3", "B4", "B5", "B6"]
    assert g["line_cov"] == 1.0 and g["branch_cov"] == 1.0
    assert g["alarm_precision"] == 1.0


# ------------------------------------------------------------------ sandbox
@pytest.mark.parametrize("code,needle", [
    ("import os\ndef test_x(): pass\n", "import os"),
    ("import subprocess\n", "import subprocess"),
    ("from socket import socket\n", "from socket"),
    ("def test_x():\n    open('f', 'w')\n", "open()"),
    ("def test_x():\n    eval('1')\n", "eval()"),
    ("def test_x():\n    ().__class__.__bases__\n", "__bases__"),
    ("def test_x(:\n", "SyntaxError"),
])
def test_policy_blocks_dangerous_code(code, needle):
    assert any(needle in v for v in policy_violations(code))


def test_policy_allows_normal_tests():
    assert policy_violations("import pytest\nfrom datetime import date\nfrom orders import OrderService\n") == []


def test_sandbox_reports_policy_rejections_without_running():
    r = SB.run(target.reference_source(), {"test_bad.py": "import os\ndef test_x(): assert False\n"})
    assert "test_bad.py" in r.file_errors and not r.tests


def test_sandbox_env_has_no_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    assert "GEMINI_API_KEY" not in SB._env()


def test_sandbox_timeout_kills_runaway_tests():
    r = SB.run(target.reference_source(), {"test_loop.py": "def test_x():\n    while True:\n        pass\n"},
               timeout=8)
    assert r.timed_out


def test_sandbox_collects_outcomes_and_selection():
    code = "def test_ok():\n    assert 1\n\ndef test_bad():\n    assert 1 == 2, 'boom'\n"
    r = SB.run(target.reference_source(), {"test_a.py": code})
    assert r.passed == ["test_a.py::test_ok"] and r.failed[0].func == "test_bad" and "boom" in r.failed[0].message
    r2 = SB.run(target.reference_source(), {"test_a.py": code}, select=["test_a.py::test_ok"])
    assert list(r2.tests) == ["test_a.py::test_ok"]


def test_sandbox_reports_collection_errors():
    r = SB.run(target.reference_source(), {"test_a.py": "from orders import DoesNotExist\n\ndef test_x():\n    pass\n"})
    assert "test_a.py" in r.file_errors and "DoesNotExist" in r.file_errors["test_a.py"]


# ------------------------------------------------------------------ mutation engine
def test_mutants_are_valid_unique_and_killable():
    ms = generate_mutants(target.reference_source())
    assert len(ms) > 100
    assert len({m.source for m in ms}) == len(ms)
    for m in ms:
        compile(m.source, "m", "exec")
    flip = [m for m in ms if "line.qty > BULK_QTY:" in m.source][:1]
    ref = SB.run(target.reference_source(), {"test_oracle.py": ORACLE})
    res = mutation_score(SB, flip, {"test_oracle.py": ORACLE}, ref.passed, workers=1)
    assert res["killed"] == 1


# ------------------------------------------------------------------ agent helpers + guardrail
def test_extract_code_and_parse_json():
    assert agents.extract_code("text\n```python\nx = 1\n```\nmore") == "x = 1\n"
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json("not json") == {}


def test_enforce_frozen_restores_edited_and_deleted_tests():
    original = "import pytest\n\ndef test_a():\n    assert 1 == 2\n\n\ndef test_b():\n    assert 3 == 4\n"
    frozen = agents.test_functions(original)
    tampered = "import pytest\n\ndef test_a():\n    assert True  # weakened\n"
    fixed, restored = agents.enforce_frozen(tampered, frozen)
    assert sorted(restored) == ["test_a", "test_b"]
    assert agents.test_functions(fixed) == frozen


# ------------------------------------------------------------------ pipeline with a scripted LLM
FIXTURE = '''import pytest
from orders import OrderService, Product, ValidationError

@pytest.fixture
def svc():
    return OrderService([Product("S1", "x", 10.0, "A", "A-1")], {"S1": 1000})
'''
GOOD_TEST = '''
def test_ac3_2_discount_at_50(svc):
    o = svc.create_order("C", [("S1", 50)])
    assert svc.quote(o.order_id)["discount"] == pytest.approx(50.0)
'''
WRONG_TEST = '''
def test_ac3_1_subtotal(svc):
    o = svc.create_order("C", [("S1", 2)])
    assert svc.quote(o.order_id)["subtotal"] == pytest.approx(25.0)
'''
FIXED_TEST = WRONG_TEST.replace("25.0", "20.0")
WEAKENED = GOOD_TEST.replace("pytest.approx(50.0)", "pytest.approx(0.0)")
TRIVIAL = FIXTURE + "\ndef test_ac1_1_new(svc):\n    assert svc.create_order('C', [('S1', 1)]).status == 'NEW'\n"


def scripted(role, system, prompt):
    if system == agents.PLANNER_SYSTEM:
        return json.dumps({"cases": [{"id": "TC-3-01", "story": "US3", "ac": "AC3.2", "title": "bulk at 50"}]})
    if system == agents.WRITER_SYSTEM:
        body = FIXTURE + GOOD_TEST + WRONG_TEST if "for US3" in prompt else TRIVIAL
        return f"```python\n{body}```"
    if system == agents.CRITIC_SYSTEM:
        return json.dumps({"verdicts": [
            {"test": "test_ac3_2_discount_at_50", "verdict": "PRODUCT_BUG", "ac": "AC3.2", "severity": "high",
             "expected": "discount 50.0", "actual": "0.0", "reason": "qty 50 qualifies"},
            {"test": "test_ac3_1_subtotal", "verdict": "TEST_BUG", "ac": "AC3.1", "reason": "2 x 10 = 20",
             "fix": "expect 20.0"}]})
    if system == agents.REPAIR_SYSTEM:      # fixes the wrong test but ALSO tries to weaken the frozen one
        return f"```python\n{FIXTURE + WEAKENED + FIXED_TEST}```"
    if system == agents.NAIVE_REPAIR_SYSTEM:  # "make it green": weakens the bug-finding test
        return f"```python\n{FIXTURE + WEAKENED + FIXED_TEST}```"
    raise AssertionError("unexpected prompt")


def test_testpilot_triages_repairs_freezes_and_reports():
    llm = ScriptedLLM(scripted)
    rec = pipeline.run_agent(llm, SB, target.buggy_source(), mode="testpilot", workers=1)
    us3 = rec.final_files["test_us3.py"]
    assert "pytest.approx(50.0)" in us3, "frozen bug-finding test must survive the repair"
    assert "pytest.approx(20.0)" in us3, "the TEST_BUG must be fixed"
    assert rec.restores == 1
    assert [r["ac"] for r in rec.bug_reports] == ["AC3.2"]
    assert rec.rounds[-1]["failed"] == 1   # only the real bug still fails
    md = pipeline.bug_reports_markdown(rec.bug_reports)
    assert "AC3.2 violated" in md and "test_us3.py::test_ac3_2_discount_at_50" in md
    g = grade.grade_suite(SB, rec.final_files, with_mutation=False)
    assert "B1" in g["bugs_detected"]
    assert grade.grade_reports(rec.bug_reports, g)["report_precision"] == 1.0


def test_repair_to_green_hides_the_bug():
    llm = ScriptedLLM(scripted)
    rec = pipeline.run_agent(llm, SB, target.buggy_source(), mode="repair_to_green", workers=1)
    assert rec.rounds[-1]["failed"] == 0                      # green ...
    g_init = grade.grade_suite(SB, rec.initial_files, with_mutation=False)
    g_final = grade.grade_suite(SB, rec.final_files, with_mutation=False)
    assert "B1" in g_init["bugs_detected"] and "B1" not in g_final["bugs_detected"]   # ... by hiding B1
    assert g_final["invalid"] >= 1                           # the weakened test now FAILS on correct code


def test_single_shot_makes_exactly_one_call():
    llm = ScriptedLLM(lambda role, s, p: f"```python\n{TRIVIAL}```")
    rec = pipeline.run_single_shot(llm, SB, target.buggy_source())
    assert llm.usage.calls == 1 and list(rec.final_files) == ["test_all.py"]
