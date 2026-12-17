"""Executor: run LLM-written pytest files against a target module in an isolated sandbox.

Defence in depth for running model-generated code:
  1. a static policy check (AST) rejects files that import os/subprocess/socket/... or call open/eval/exec;
  2. each run gets a fresh temp directory holding only the target module, the tests and our reporter plugin;
  3. the child process gets a minimal environment (no API keys) and a hard timeout;
  4. the `docker` backend additionally runs with no network, capped memory/CPU/PIDs and a read-only image.
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_IMPORTS = {"pytest", "orders", "datetime", "math", "decimal", "itertools", "functools", "copy",
                   "re", "dataclasses", "collections", "typing", "string", "operator", "fractions"}
BANNED_CALLS = {"open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "globals", "vars"}

# Our pytest plugin: records every test's outcome and failure text to _tp_results.json, and (optionally)
# deselects every test not listed in _tp_select.json. Model-written code never goes into this file.
REPORTER = r'''
import json, os
_results = []
_SELECT = None
if os.path.exists("_tp_select.json"):
    with open("_tp_select.json") as f:
        _SELECT = set(json.load(f))

def pytest_collection_modifyitems(config, items):
    if _SELECT is None:
        return
    keep = [i for i in items if i.nodeid in _SELECT]
    drop = [i for i in items if i.nodeid not in _SELECT]
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep

def pytest_collectreport(report):
    if report.failed:
        _results.append({"nodeid": report.nodeid, "when": "collect", "outcome": "error",
                         "message": str(report.longrepr)[-4000:]})

def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        _results.append({"nodeid": report.nodeid, "when": report.when, "outcome": report.outcome,
                         "message": str(report.longrepr)[-4000:] if report.failed else ""})

def pytest_sessionfinish(session, exitstatus):
    with open("_tp_results.json", "w") as f:
        json.dump(_results, f)
'''


def policy_violations(code: str) -> list[str]:
    """Static safety check of a model-written test file. Returns human-readable violations."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"SyntaxError: {e.msg} (line {e.lineno})"]
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bad += [f"import {a.name}" for a in node.names if a.name.split(".")[0] not in ALLOWED_IMPORTS]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                bad.append(f"from {node.module} import ...")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            bad.append(f"call to {node.func.id}()")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr not in ("__name__", "__class__"):
            bad.append(f"dunder access .{node.attr}")
    return bad


@dataclass
class TestResult:
    nodeid: str
    outcome: str          # passed | failed | error
    message: str = ""

    @property
    def file(self) -> str:
        return self.nodeid.split("::")[0]

    @property
    def func(self) -> str:
        """Test function name without parametrisation, e.g. test_ac3_2_bulk_at_50."""
        return self.nodeid.split("::")[-1].split("[")[0]


@dataclass
class RunResult:
    tests: dict[str, TestResult] = field(default_factory=dict)    # nodeid -> result
    file_errors: dict[str, str] = field(default_factory=dict)     # file -> collection/policy error
    timed_out: bool = False
    exit_code: int = 0
    coverage: dict | None = None

    @property
    def passed(self) -> list[str]:
        return [n for n, t in self.tests.items() if t.outcome == "passed"]

    @property
    def failed(self) -> list[TestResult]:
        return [t for t in self.tests.values() if t.outcome != "passed"]

    def summary(self) -> dict:
        return {"tests": len(self.tests), "passed": len(self.passed), "failed": len(self.failed),
                "file_errors": len(self.file_errors), "timed_out": self.timed_out}


class LocalSandbox:
    """Subprocess sandbox: fresh temp dir, scrubbed environment, timeout."""

    name = "local"

    def _command(self, workdir: Path, args: list[str]) -> list[str]:
        return [sys.executable, *args]

    def _env(self) -> dict:
        keep = {k: v for k, v in os.environ.items()
                if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "COMSPEC", "PATHEXT", "LANG"}}
        keep.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"})
        return keep

    def run(self, target_src: str, files: dict[str, str], select: list[str] | None = None,
            timeout: float = 120, coverage: bool = False, stop_first: bool = False) -> RunResult:
        result = RunResult()
        runnable = {}
        for name, code in files.items():
            bad = policy_violations(code)
            if bad:
                result.file_errors[name] = "Sandbox policy rejected this file: " + "; ".join(bad)
            else:
                runnable[name] = code
        if not runnable:
            return result
        tmp = Path(tempfile.mkdtemp(prefix="tp_"))
        try:
            (tmp / "orders.py").write_text(target_src, encoding="utf-8")
            (tmp / "conftest.py").write_text(REPORTER, encoding="utf-8")
            (tmp / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n", encoding="utf-8")
            for name, code in runnable.items():
                (tmp / name).write_text(code, encoding="utf-8")
            if select is not None:
                (tmp / "_tp_select.json").write_text(json.dumps(select), encoding="utf-8")
            pytest_args = ["-q", "--tb=short", "-p", "no:randomly"] + (["-x"] if stop_first else [])
            if coverage:
                args = ["-m", "coverage", "run", "--branch", "--include=orders.py", "-m", "pytest", *pytest_args]
            else:
                args = ["-m", "pytest", *pytest_args]
            try:
                proc = subprocess.run(self._command(tmp, args), cwd=tmp, env=self._env(), capture_output=True,
                                      text=True, timeout=timeout)
                result.exit_code = proc.returncode
                tail = (proc.stdout + proc.stderr)[-3000:]
            except subprocess.TimeoutExpired:
                result.timed_out, result.exit_code, tail = True, -1, "timeout"
            rpath = tmp / "_tp_results.json"
            records = json.loads(rpath.read_text()) if rpath.exists() else []
            for r in records:
                if r["when"] == "collect":
                    result.file_errors[r["nodeid"] or "<session>"] = r["message"]
                    continue
                prev = result.tests.get(r["nodeid"])
                if prev is None or prev.outcome == "passed":   # a failing phase (setup/call/teardown) wins
                    result.tests[r["nodeid"]] = TestResult(r["nodeid"], "error" if r["when"] != "call" and r["outcome"] == "failed" else r["outcome"], r["message"])
            if not records and result.exit_code not in (0, 5) and not result.timed_out:
                result.file_errors["<session>"] = tail
            if coverage and not result.timed_out:
                subprocess.run(self._command(tmp, ["-m", "coverage", "json", "-q", "-o", "cov.json"]),
                               cwd=tmp, env=self._env(), capture_output=True, timeout=60)
                cpath = tmp / "cov.json"
                if cpath.exists():
                    result.coverage = json.loads(cpath.read_text())["totals"]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return result


class DockerSandbox(LocalSandbox):
    """Same protocol, but inside a locked-down container (build it from sandbox/Dockerfile).

    --network none: generated tests cannot exfiltrate anything or download code.
    --memory/--cpus/--pids-limit: a runaway test cannot take the host down.
    --read-only + tmpfs: only the mounted work dir is writable.
    """

    name = "docker"

    def __init__(self, image: str = "testpilot-sandbox:latest"):
        self.image = image

    def _command(self, workdir: Path, args: list[str]) -> list[str]:
        user = ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
        return ["docker", "run", "--rm", "--network", "none", "--memory", "512m", "--cpus", "1",
                "--pids-limit", "128", "--read-only", "--tmpfs", "/tmp", *user,
                "-e", "PYTHONDONTWRITEBYTECODE=1", "-v", f"{workdir.resolve()}:/work", "-w", "/work",
                self.image, "python", *args]

    def _env(self) -> dict:
        return dict(os.environ)   # env of the docker CLI itself; the container gets only what -e passes


def make_sandbox(kind: str = "local"):
    return DockerSandbox() if kind == "docker" else LocalSandbox()
