"""AST helpers for locating statements and the names they assign."""

import ast
from collections.abc import Iterator

KINDS: dict[type[ast.stmt], str] = {
    ast.If: "if",
    ast.For: "for",
    ast.AsyncFor: "for",
    ast.While: "while",
    ast.With: "with",
    ast.AsyncWith: "with",
    ast.Try: "try",
    ast.TryStar: "try",
    ast.Match: "match",
    ast.FunctionDef: "def",
    ast.AsyncFunctionDef: "def",
    ast.ClassDef: "class",
}
COMPOUND = tuple(KINDS)
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def start(stmt: ast.stmt) -> int:
    if isinstance(stmt, (*FUNCTION, ast.ClassDef)) and stmt.decorator_list:
        return stmt.decorator_list[0].lineno

    return stmt.lineno


def end(stmt: ast.stmt) -> int:
    return stmt.end_lineno or stmt.lineno


def blocks(stmt: ast.stmt) -> Iterator[list[ast.stmt]]:
    for field in ("body", "orelse", "finalbody"):
        block = getattr(stmt, field, None)
        if block:
            yield block

    for handler in getattr(stmt, "handlers", []):
        yield handler.body

    for case in getattr(stmt, "cases", []):
        yield case.body


def assigned_names(stmt: ast.stmt) -> set[str]:
    match stmt:
        case ast.Assign(targets=targets):
            nodes: list[ast.expr] = targets
        case ast.AnnAssign(target=target) | ast.AugAssign(target=target):
            nodes = [target]
        case _:
            return set()

    if any(isinstance(n, ast.Attribute | ast.Subscript) for t in nodes for n in ast.walk(t)):
        return set()

    return {n.id for t in nodes for n in ast.walk(t) if isinstance(n, ast.Name)}


def feeds(prev: ast.stmt, nxt: ast.stmt) -> bool:
    used = {n.id for n in ast.walk(nxt) if isinstance(n, ast.Name)}

    return bool(assigned_names(prev) & used)


def is_docstring(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)


def is_attribute_init(run: list[ast.stmt]) -> bool:
    bases: set[str] = set()

    for stmt in run:
        match stmt:
            case ast.Assign(targets=[ast.Attribute(value=ast.Name(id=base))]):
                bases.add(base)
            case ast.AnnAssign(target=ast.Attribute(value=ast.Name(id=base))):
                bases.add(base)
            case _:
                return False

    return len(bases) == 1
