"""The system under test: reference source, seeded-bug variants, the spec, and the public interface.

The agent is a BLACK-BOX tester: it gets the spec (stories.md) and the public interface (signatures +
docstrings, bodies stripped) - never the implementation. The grader uses the reference and bug variants.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from .targets.orders.bugs import BUGS

TARGET_DIR = Path(__file__).parent / "targets" / "orders"
MODULE_NAME = "orders"


def reference_source() -> str:
    return (TARGET_DIR / "reference.py").read_text(encoding="utf-8")


def apply_bugs(src: str, bug_ids: list[str]) -> str:
    for bug in BUGS:
        if bug["id"] in bug_ids:
            if src.count(bug["old"]) != 1:
                raise ValueError(f"patch for {bug['id']} does not match exactly once")
            src = src.replace(bug["old"], bug["new"])
    return src


def buggy_source() -> str:
    """What the agent actually tests: the reference with every seeded bug applied."""
    return apply_bugs(reference_source(), [b["id"] for b in BUGS])


def bug_variants() -> dict[str, str]:
    """One source per bug (reference + that single bug) - used to attribute detections to bugs."""
    return {b["id"]: apply_bugs(reference_source(), [b["id"]]) for b in BUGS}


def spec_text() -> str:
    return (TARGET_DIR / "stories.md").read_text(encoding="utf-8")


@dataclass
class Story:
    id: str        # "US3"
    title: str
    text: str      # the story section, markdown


def stories() -> list[Story]:
    out = []
    for m in re.finditer(r"^## (US\d+) - (.+?)\n(.*?)(?=^## |\Z)", spec_text(), re.S | re.M):
        out.append(Story(m.group(1), m.group(2).strip(), f"## {m.group(1)} - {m.group(2)}\n{m.group(3)}".strip()))
    return out


def spec_preamble() -> str:
    """Spec text before the first story (module-wide definitions)."""
    return spec_text().split("\n## US", 1)[0].strip()


class _StripBodies(ast.NodeTransformer):
    def visit_FunctionDef(self, node: ast.FunctionDef):
        doc = ast.get_docstring(node)
        node.body = ([ast.Expr(ast.Constant(doc))] if doc else []) + [ast.Expr(ast.Constant(...))]
        return node

    def visit_ClassDef(self, node: ast.ClassDef):
        self.generic_visit(node)
        # drop private helpers - not part of the public interface
        node.body = [n for n in node.body
                     if not (isinstance(n, ast.FunctionDef) and n.name.startswith("_") and n.name != "__init__")]
        return node


def interface_stub(src: str | None = None) -> str:
    """Public interface of the module: constants, exceptions, dataclasses, method signatures + docstrings."""
    tree = _StripBodies().visit(ast.parse(src or buggy_source()))
    return ast.unparse(ast.fix_missing_locations(tree))
