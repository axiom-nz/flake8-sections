"""flake8 checker for blank lines between the sections of a function body."""

import argparse
import ast
import itertools
from collections.abc import Iterator
from dataclasses import dataclass
from typing import ClassVar

from flake8.options.manager import OptionManager

from flake8_sections.nodes import (
    COMPOUND,
    FUNCTION,
    KINDS,
    blocks,
    end,
    feeds,
    is_attribute_init,
    is_docstring,
    returns_parallel_lists,
    start,
)

DEFAULT_MAX_SECTION_LINES = 9

SCT101 = "SCT101 missing blank line before {kind} statement"
SCT102 = "SCT102 missing blank line after {kind} block on line {line}"
SCT103 = "SCT103 missing blank line before return"
SCT201 = "SCT201 {count} lines without a blank line; split into sections (max {limit})"
SCT301 = "SCT301 blank line after def"
SCT401 = "SCT401 returns a tuple of parallel lists; keep the lists in the caller or return a dataclass"


@dataclass(frozen=True, slots=True)
class Finding:
    line: int
    col: int
    message: str


class Checker:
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
        if returns_parallel_lists(func):
            yield Finding(func.lineno, func.col_offset, SCT401)

        first = func.body[0]
        above = start(first) - 1
        while above > func.lineno and (self._blank(above) or self.lines[above - 1].lstrip().startswith("#")):
            if self._blank(above):
                yield Finding(start(first), first.col_offset, SCT301)
                break

            above -= 1

        body = func.body[1:] if is_docstring(first) else func.body
        yield from self._check_block(body)

    def _check_block(self, block: list[ast.stmt]) -> Iterator[Finding]:
        for prev, nxt in itertools.pairwise(block):
            if not self._blank_between(end(prev) + 1, start(nxt) - 1):
                finding = self._check_gap(prev, nxt, pair_only=len(block) == 2)
                if finding:
                    yield finding

        yield from self._check_runs(block)

        for stmt in block:
            if not isinstance(stmt, (*FUNCTION, ast.ClassDef)):
                for inner in blocks(stmt):
                    yield from self._check_block(inner)

    def _check_gap(self, prev: ast.stmt, nxt: ast.stmt, *, pair_only: bool) -> Finding | None:
        if isinstance(prev, COMPOUND):
            return Finding(start(nxt), nxt.col_offset, SCT102.format(kind=KINDS[type(prev)], line=prev.lineno))

        if isinstance(nxt, COMPOUND) and not feeds(prev, nxt):
            return Finding(start(nxt), nxt.col_offset, SCT101.format(kind=KINDS[type(nxt)]))

        if isinstance(nxt, ast.Return) and (feeds(prev, nxt) or not pair_only):
            return Finding(nxt.lineno, nxt.col_offset, SCT103)

        return None

    def _check_runs(self, block: list[ast.stmt]) -> Iterator[Finding]:
        run: list[ast.stmt] = []

        for stmt in block:
            simple = not isinstance(stmt, COMPOUND)
            if simple and run and not self._blank_between(end(run[-1]) + 1, stmt.lineno - 1):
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
        if len(run) < 2 or is_attribute_init(run):
            return None

        inside_strings = {
            n
            for stmt in run
            for node in ast.walk(stmt)
            if isinstance(node, ast.Constant | ast.JoinedStr) and node.end_lineno and node.end_lineno > node.lineno
            for n in range(node.lineno + 1, node.end_lineno + 1)
        }
        lines = range(run[0].lineno, end(run[-1]) + 1)
        count = sum(not self._blank(n) and n not in inside_strings for n in lines)

        if count <= self.max_section_lines:
            return None

        return Finding(run[0].lineno, run[0].col_offset, SCT201.format(count=count, limit=self.max_section_lines))
