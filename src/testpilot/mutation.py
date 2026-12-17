"""A small AST mutation-testing engine (no external tool; works the same on Windows and Linux).

A mutant is the reference module with ONE small change (e.g. `>=` -> `>`, `+` -> `-`, `and` -> `or`,
a constant nudged, a statement removed). A test suite "kills" a mutant if at least one test fails on it.
Mutation score = killed / total. It measures whether the tests check behaviour, not just execute lines.
"""
from __future__ import annotations

import ast
import copy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

CMP_SWAP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
            ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
            ast.Is: ast.IsNot, ast.IsNot: ast.Is}
BIN_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}
BOOL_SWAP = {ast.And: ast.Or, ast.Or: ast.And}


@dataclass
class Mutant:
    id: int
    line: int
    kind: str
    source: str


def _sites(tree: ast.AST):
    """Yield (node, kind) for every mutable spot, skipping docstrings, annotations and f-strings."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Module)) and ast.get_docstring(node):
            skip.add(id(node.body[0]))
        if isinstance(node, (ast.AnnAssign, ast.arg)) and node.annotation is not None:
            skip.update(id(n) for n in ast.walk(node.annotation))
        if isinstance(node, ast.FunctionDef) and node.returns is not None:
            skip.update(id(n) for n in ast.walk(node.returns))
        if isinstance(node, ast.JoinedStr):
            skip.update(id(n) for n in ast.walk(node))
        if isinstance(node, ast.Raise):   # error-message text is not behaviour under test
            skip.update(id(n) for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in CMP_SWAP:
                    yield node, ("cmp", i)
        elif isinstance(node, ast.BinOp) and type(node.op) in BIN_SWAP:
            yield node, ("bin",)
        elif isinstance(node, ast.BoolOp) and type(node.op) in BOOL_SWAP:
            yield node, ("bool",)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield node, ("not",)
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float) and not isinstance(node.value, bool):
            yield node, ("const",)
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            yield node, ("boolconst",)
        elif isinstance(node, ast.AugAssign) and type(node.op) in BIN_SWAP:
            yield node, ("aug",)
        if isinstance(node, (ast.FunctionDef, ast.If, ast.For, ast.While, ast.With, ast.Try)):
            for i, stmt in enumerate(node.body):
                if isinstance(stmt, (ast.Assign, ast.AugAssign, ast.Expr, ast.Raise)) and id(stmt) not in skip:
                    yield node, ("del", i)


def _apply(node: ast.AST, kind: tuple) -> str:
    k = kind[0]
    if k == "cmp":
        node.ops[kind[1]] = CMP_SWAP[type(node.ops[kind[1]])]()
        return "comparison operator"
    if k == "bin":
        node.op = BIN_SWAP[type(node.op)]()
        return "arithmetic operator"
    if k == "bool":
        node.op = BOOL_SWAP[type(node.op)]()
        return "boolean operator"
    if k == "not":
        node.operand = ast.UnaryOp(ast.Not(), node.operand)   # `not x` -> `not not x` == bool(x)
        return "remove not"
    if k == "const":
        node.value = node.value + 1 if isinstance(node.value, int) else round(node.value * 1.1 + 0.01, 4)
        return "constant"
    if k == "boolconst":
        node.value = not node.value
        return "boolean constant"
    if k == "aug":
        node.op = BIN_SWAP[type(node.op)]()
        return "augmented assignment"
    if k == "del":
        node.body[kind[1]] = ast.Pass()
        return "statement deletion"
    raise ValueError(kind)



def generate_mutants(src: str) -> list[Mutant]:
    base = ast.parse(src)
    sites = list(_sites(base))
    mutants, seen = [], {ast.unparse(base)}
    for idx, (_, kind) in enumerate(sites):
        tree = copy.deepcopy(base)
        node, k2 = list(_sites(tree))[idx]   # same traversal order on the copy
        line = getattr(node, "lineno", 0)
        if k2[0] == "del":
            line = getattr(node.body[k2[1]], "lineno", line)
        desc = _apply(node, k2)
        try:
            out = ast.unparse(ast.fix_missing_locations(tree))
            compile(out, "<mutant>", "exec")
        except Exception:   # noqa: BLE001 - an invalid mutant is simply skipped
            continue
        if out in seen:
            continue
        seen.add(out)
        mutants.append(Mutant(len(mutants), line, desc, out))
    return mutants


def mutation_score(sandbox, mutants: list[Mutant], files: dict[str, str], select: list[str],
                   workers: int = 8, timeout: float = 60) -> dict:
    """Run the selected tests against every mutant; killed = any test fails / errors / times out."""
    if not select:
        return {"mutants": len(mutants), "killed": 0, "score": 0.0, "survivors": [m.id for m in mutants]}

    def one(m: Mutant) -> bool:
        r = sandbox.run(m.source, files, select=select, timeout=timeout, stop_first=True)
        return r.timed_out or bool(r.failed) or bool(r.file_errors) or r.exit_code not in (0,)

    with ThreadPoolExecutor(workers) as ex:
        killed = list(ex.map(one, mutants))
    survivors = [m.id for m, k in zip(mutants, killed) if not k]
    n = sum(killed)
    return {"mutants": len(mutants), "killed": n, "score": round(n / len(mutants), 4) if mutants else 0.0,
            "survivors": survivors}
