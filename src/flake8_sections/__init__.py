"""flake8 plugin that checks blank lines between the logical sections of a function body."""

import argparse
import ast
import itertools
from collections.abc import Iterator
from dataclasses import dataclass
from typing import ClassVar

from flake8.options.manager import OptionManager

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
DEFAULT_MAX_SECTION_LINES = 9

SEC101 = "SEC101 missing blank line before {kind} statement"
SEC102 = "SEC102 missing blank line after {kind} block on line {line}"
SEC103 = "SEC103 missing blank line before return"
SEC201 = "SEC201 {count} lines without a blank line; split into sections (max {limit})"
SEC301 = "SEC301 blank line after def"


@dataclass(frozen=True, slots=True)
class Finding:
    line: int
    col: int
    message: str


def _start(stmt: ast.stmt) -> int:
    if isinstance(stmt, (*FUNCTION, ast.ClassDef)) and stmt.decorator_list:
        return stmt.decorator_list[0].lineno

    return stmt.lineno


def _end(stmt: ast.stmt) -> int:
    return stmt.end_lineno or stmt.lineno


def _blocks(stmt: ast.stmt) -> Iterator[list[ast.stmt]]:
    for field in ("body", "orelse", "finalbody"):
        block = getattr(stmt, field, None)
        if block:
            yield block

    for handler in getattr(stmt, "handlers", []):
        yield handler.body

    for case in getattr(stmt, "cases", []):
        yield case.body


def _assigned_names(stmt: ast.stmt) -> set[str]:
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


def _feeds(prev: ast.stmt, nxt: ast.stmt) -> bool:
    used = {n.id for n in ast.walk(nxt) if isinstance(n, ast.Name)}

    return bool(_assigned_names(prev) & used)


def _is_docstring(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)


def _is_attribute_init(run: list[ast.stmt]) -> bool:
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


class Checker:
    name = "flake8-sections"
    version = "0.1.0"
    max_section_lines: ClassVar[int] = DEFAULT_MAX_SECTION_LINES

    def __init__(self, tree: ast.AST, lines: list[str]) -> None:
        self.tree = tree
        self.lines = lines

    @classmethod
    def add_options(cls, parser: OptionManager) -> None:
        parser.add_option(
            "--max-section-lines",
            type=int,
            default=DEFAULT_MAX_SECTION_LINES,
            parse_from_config=True,
            help="longest run of non-blank lines allowed in a function body (default %(default)s)",
        )

    @classmethod
    def parse_options(cls, options: argparse.Namespace) -> None:
        cls.max_section_lines = options.max_section_lines

    def run(self) -> Iterator[tuple[int, int, str, type["Checker"]]]:
        for node in ast.walk(self.tree):
            if isinstance(node, FUNCTION):
                for finding in self._check_function(node):
                    yield finding.line, finding.col, finding.message, type(self)

    def _blank(self, lineno: int) -> bool:
        return not self.lines[lineno - 1].strip()

    def _blank_between(self, first: int, last: int) -> bool:
        return any(self._blank(n) for n in range(first, last + 1))

    def _check_function(self, func: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[Finding]:
        first = func.body[0]
        above = _start(first) - 1
        while above > func.lineno and (self._blank(above) or self.lines[above - 1].lstrip().startswith("#")):
            if self._blank(above):
                yield Finding(_start(first), first.col_offset, SEC301)
                break

            above -= 1

        body = func.body[1:] if _is_docstring(first) else func.body
        yield from self._check_block(body)

    def _check_block(self, block: list[ast.stmt]) -> Iterator[Finding]:
        for prev, nxt in itertools.pairwise(block):
            if not self._blank_between(_end(prev) + 1, _start(nxt) - 1):
                finding = self._check_gap(prev, nxt, pair_only=len(block) == 2)
                if finding:
                    yield finding

        yield from self._check_runs(block)

        for stmt in block:
            if not isinstance(stmt, (*FUNCTION, ast.ClassDef)):
                for inner in _blocks(stmt):
                    yield from self._check_block(inner)

    def _check_gap(self, prev: ast.stmt, nxt: ast.stmt, *, pair_only: bool) -> Finding | None:
        if isinstance(prev, COMPOUND):
            return Finding(_start(nxt), nxt.col_offset, SEC102.format(kind=KINDS[type(prev)], line=prev.lineno))

        if isinstance(nxt, COMPOUND) and not _feeds(prev, nxt):
            return Finding(_start(nxt), nxt.col_offset, SEC101.format(kind=KINDS[type(nxt)]))

        if isinstance(nxt, ast.Return) and (_feeds(prev, nxt) or not pair_only):
            return Finding(nxt.lineno, nxt.col_offset, SEC103)

        return None

    def _check_runs(self, block: list[ast.stmt]) -> Iterator[Finding]:
        run: list[ast.stmt] = []

        for stmt in block:
            simple = not isinstance(stmt, COMPOUND)
            if simple and run and not self._blank_between(_end(run[-1]) + 1, stmt.lineno - 1):
                run.append(stmt)
                continue

            finding = self._check_run(run)
            if finding:
                yield finding

            run = [stmt] if simple else []

        finding = self._check_run(run)
        if finding:
            yield finding

    def _check_run(self, run: list[ast.stmt]) -> Finding | None:
        if len(run) < 2 or _is_attribute_init(run):
            return None

        inside_strings = {
            n
            for stmt in run
            for node in ast.walk(stmt)
            if isinstance(node, ast.Constant | ast.JoinedStr) and node.end_lineno and node.end_lineno > node.lineno
            for n in range(node.lineno + 1, node.end_lineno + 1)
        }
        lines = range(run[0].lineno, _end(run[-1]) + 1)
        count = sum(not self._blank(n) and n not in inside_strings for n in lines)

        if count <= self.max_section_lines:
            return None

        return Finding(run[0].lineno, run[0].col_offset, SEC201.format(count=count, limit=self.max_section_lines))
