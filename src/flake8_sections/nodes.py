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


def own_nodes(func: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[ast.AST]:
    pending: list[ast.AST] = list(func.body)

    while pending:
        node = pending.pop()
        yield node

        if not isinstance(node, (*FUNCTION, ast.ClassDef, ast.Lambda)):
            pending.extend(ast.iter_child_nodes(node))


def _is_list_value(node: ast.expr) -> bool:
    if isinstance(node, ast.IfExp):
        return _is_list_value(node.body) and _is_list_value(node.orelse)

    is_list_call = isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "list"

    return isinstance(node, ast.List | ast.ListComp) or is_list_call


def list_names(func: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names: set[str] = set()

    for node in own_nodes(func):
        if isinstance(node, ast.Assign):
            pairs = _target_values(node.targets, node.value)
        elif isinstance(node, ast.AnnAssign) and node.value:
            pairs = _target_values([node.target], node.value)
        else:
            continue

        names |= {name for name, value in pairs if _is_list_value(value)}

    return names


def _target_values(targets: list[ast.expr], value: ast.expr) -> Iterator[tuple[str, ast.expr]]:
    for target in targets:
        if isinstance(target, ast.Name):
            yield target.id, value
        elif isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple) and len(target.elts) == len(value.elts):
            yield from ((t.id, v) for t, v in zip(target.elts, value.elts, strict=True) if isinstance(t, ast.Name))


def _is_parallel_lists(value: ast.expr, lists: set[str]) -> bool:
    items = value.elts if isinstance(value, ast.Tuple) else []

    return len(items) >= 2 and all(_is_list_value(e) or (isinstance(e, ast.Name) and e.id in lists) for e in items)


def returns_parallel_lists(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    lists = list_names(func)
    values = [
        n.value
        for n in own_nodes(func)
        if isinstance(n, ast.Return) and n.value and not (isinstance(n.value, ast.Constant) and n.value.value is None)
    ]

    return bool(values) and all(_is_parallel_lists(v, lists) for v in values)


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
