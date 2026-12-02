import ast
import textwrap

import pytest

from flake8_sections.checker import Checker


def findings(source: str, max_section_lines: int = 9) -> list[tuple[int, str]]:
    code = textwrap.dedent(source).lstrip("\n")
    configured = type("ConfiguredChecker", (Checker,), {"max_section_lines": max_section_lines})
    checker = configured(ast.parse(code), code.splitlines(keepends=True))

    return sorted((line, message.split()[0]) for line, _, message, _ in checker.run())


def test_sectioned_function_is_clean() -> None:
    source = """
        def classify(order):
            errors, warnings, notes = [], [], []

            if order["status"] != "PAID":
                errors.append(f"status {order['status']}")

            if order["cancelled"]:
                errors.append("order was cancelled")

            address = order["address"]
            if not address:
                errors.append("no address")
            elif len(address["lines"]) <= 1:
                warnings.append(f"address has {len(address['lines'])} line")

            if errors:
                return "reject", errors + warnings + notes

            if warnings:
                return "review", warnings + notes

            return "accept", []
    """

    assert findings(source) == []


def test_consecutive_ifs_and_return_after_block_are_flagged() -> None:
    source = """
        def classify(order):
            errors, warnings = [], []

            if errors:
                return "reject", errors
            if warnings:
                return "review", warnings
            return "accept", []
    """

    assert findings(source) == [(6, "SCT102"), (8, "SCT102")]


def test_assignment_feeding_the_header_stays_attached() -> None:
    source = """
        def total(path, rows):
            first = rows[0]
            if not first:
                raise ValueError(first)

            handle = path.open()
            with handle:
                pass

            items = list(rows)
            for item in items:
                print(item)
    """

    assert findings(source) == []


def test_assignment_used_only_in_the_body_stays_attached() -> None:
    source = """
        def total(items):
            acc = 0
            for item in items:
                acc += item

            return acc
    """

    assert findings(source) == []


def test_assignment_the_block_never_uses_is_split() -> None:
    source = """
        def total(items):
            label = "total"
            for item in items:
                print(item)

            return label
    """

    assert findings(source) == [(3, "SCT101")]


def test_attribute_assignment_does_not_feed_the_header() -> None:
    source = """
        def mark(self, value):
            self.value = value
            if self.value:
                print(value)
    """

    assert findings(source) == [(3, "SCT101")]


def test_return_after_a_simple_statement_is_flagged() -> None:
    source = """
        def double(x):
            y = x * 2
            return y
    """

    assert findings(source) == [(3, "SCT103")]


def test_return_first_in_its_block_is_fine() -> None:
    source = """
        def first(items):
            for item in items:
                if item:
                    return item

            return None
    """

    assert findings(source) == []


def test_comment_line_is_not_a_blank_line() -> None:
    source = """
        def check(x):
            y = x + 1
            # only odd values matter
            if x % 2:
                print(x)

            return y
    """

    assert findings(source) == [(4, "SCT101")]


def test_blank_line_above_a_comment_separates() -> None:
    source = """
        def check(x):
            y = x + 1

            # only odd values matter
            if x % 2:
                print(y)
    """

    assert findings(source) == []


def test_continue_guard_in_a_loop_needs_a_blank_after() -> None:
    source = """
        def loop(items):
            acc = 0

            for item in items:
                if item < 0:
                    continue
                acc += item

            return acc
    """

    assert findings(source) == [(7, "SCT102")]


@pytest.mark.parametrize(
    "header",
    ["except ValueError:", "finally:"],
)
def test_inner_blocks_are_checked(header: str) -> None:
    source = f"""
        def run(job):
            try:
                job.start()
            {header}
                if job:
                    print(job)
                print("done")
    """

    assert findings(source) == [(7, "SCT102")]


def test_decorated_nested_def_counts_from_its_decorator() -> None:
    source = """
        def outer(cache):
            print(cache)
            @cache
            def inner():
                return 1

            return inner
    """

    assert findings(source) == [(3, "SCT101")]


def test_consecutive_asserts_are_one_section() -> None:
    source = """
        def test_thing(result):
            value = result.compute()

            assert value[0] == "ok"
            assert value[1]
            assert len(value) == 2
    """

    assert findings(source) == []


def test_a_run_of_ten_simple_lines_is_a_wall() -> None:
    body = "\n".join(f"    v{n} = {n}" for n in range(10))

    assert findings(f"def wall():\n{body}\n") == [(2, "SCT201")]


def test_a_run_of_nine_simple_lines_is_fine() -> None:
    body = "\n".join(f"    v{n} = {n}" for n in range(9))

    assert findings(f"def short():\n{body}\n") == []


def test_max_section_lines_is_configurable() -> None:
    body = "\n".join(f"    v{n} = {n}" for n in range(5))

    assert findings(f"def short():\n{body}\n", max_section_lines=4) == [(2, "SCT201")]


def test_one_long_statement_is_never_a_wall() -> None:
    source = """
        def config():
            return {
                "a": 1,
                "b": 2,
                "c": 3,
                "d": 4,
                "e": 5,
                "f": 6,
                "g": 7,
                "h": 8,
                "i": 9,
                "j": 10,
            }
    """

    assert findings(source) == []


def test_attribute_init_list_is_exempt() -> None:
    body = "\n".join(f"        self.a{n} = a{n}" for n in range(12))
    source = f"class Thing:\n    def __init__(self):\n{body}\n"

    assert findings(source) == []


def test_wall_ignores_the_docstring() -> None:
    lines = "\n".join(f"    v{n} = {n}" for n in range(9))

    assert findings(f'def f():\n    """Doc."""\n{lines}\n') == []


def test_blank_line_after_def_is_flagged() -> None:
    source = """
        def spaced(
            x,
        ):

            return x
    """

    assert findings(source) == [(5, "SCT301")]


def test_module_and_class_level_code_is_ignored() -> None:
    source = """
        import os
        if os.name:
            print(os.name)
        x = 1

        class Thing:
            a = 1
            def method(self):
                return self.a
    """

    assert findings(source) == []


def test_else_body_is_checked() -> None:
    source = """
        def run(job):
            if job:
                print(job)
            else:
                if job is None:
                    print("none")
                print("done")
    """

    assert findings(source) == [(7, "SCT102")]


def test_blank_line_after_def_above_a_decorator_is_flagged() -> None:
    source = """
        def factory(cache):

            @cache
            def inner():
                return 1

            return inner
    """

    assert findings(source) == [(3, "SCT301")]


def test_wall_message_names_the_count_and_limit() -> None:
    body = "\n".join(f"    v{n} = {n}" for n in range(10))
    code = f"def wall():\n{body}\n"
    checker = Checker(ast.parse(code), code.splitlines(keepends=True))

    messages = [message for _, _, message, _ in checker.run()]

    assert messages == ["SCT201 10 lines without a blank line; split into sections (max 9)"]


def test_two_statement_block_ending_in_return_is_fine() -> None:
    source = """
        def run(job):
            try:
                job.start()
            except ValueError as exc:
                print(f"sample: {exc}")
                return 7

            return 0
    """

    assert findings(source) == []


def test_return_of_the_value_just_assigned_is_flagged_in_a_pair() -> None:
    source = """
        def run(job):
            if job:
                result = job.start()
                return result

            return None
    """

    assert findings(source) == [(4, "SCT103")]


def test_return_after_two_simple_statements_is_flagged() -> None:
    source = """
        def run(job):
            print(job)
            print("done")
            return 7
    """

    assert findings(source) == [(4, "SCT103")]


def test_a_multi_line_string_counts_as_one_line() -> None:
    source = '''
        def write(tmp_path):
            path = tmp_path / "config.yaml"
            path.write_text("""
        server:
          host: example.org
          port: 8080
          user: admin
          timeout: 30
          retries: 3
          log_level: info
          cache: true
          workers: 4
          debug: false
        """)
    '''

    assert findings(source) == []


def test_code_lines_around_a_multi_line_string_still_count() -> None:
    lines = "\n".join(f"    v{n} = {n}" for n in range(8))
    source = f'def f():\n{lines}\n    text = """\n    a\n    b\n    """\n    print(text)\n'

    assert findings(source) == [(2, "SCT201")]


def test_a_wrapped_call_after_a_short_assignment_counts_as_one_line() -> None:
    source = """
        def summarise(client, client_invoices, today, summaries):
            oldest_due = min(invoice.due for invoice in client_invoices)
            summaries.append(
                {
                    "client": client,
                    "count": len(client_invoices),
                    "total_cents": sum(i.amount_cents for i in client_invoices),
                    "oldest_due": oldest_due,
                    "days_overdue": (today - oldest_due).days,
                }
            )
    """

    assert findings(source) == []


def test_ten_one_line_statements_after_wrapped_ones_still_flag() -> None:
    wrapped = "    a = f(\n        1,\n        2,\n    )\n    b = g(\n        3,\n    )\n"
    ones = "\n".join(f"    v{n} = {n}" for n in range(8))

    assert findings(f"def f():\n{wrapped}{ones}\n") == [(2, "SCT201")]


def test_wrapped_statements_count_one_line_each() -> None:
    wrapped = "    a = f(\n        1,\n        2,\n    )\n    b = g(\n        3,\n    )\n"
    ones = "\n".join(f"    v{n} = {n}" for n in range(7))

    assert findings(f"def f():\n{wrapped}{ones}\n") == []


def test_backslash_continuation_counts_as_one_line() -> None:
    ones = "\n".join(f"    v{n} = {n}" for n in range(8))

    assert findings(f"def f():\n{ones}\n    total = 1 + \\\n        2 + \\\n        3\n") == []


def test_comment_lines_between_statements_still_count() -> None:
    lines = "\n".join(f"    # note {n}\n    v{n} = {n}" for n in range(6))

    assert findings(f"def f():\n{lines}\n") == [(3, "SCT201")]


def sec401(source: str) -> list[int]:
    return [line for line, code in findings(source) if code == "SCT401"]


def test_helper_returning_parallel_finding_lists_is_flagged() -> None:
    source = """
        def zip_findings(v):
            fail, check = [], []

            if not v["zip"]:
                return ["no data zip"], [], []

            if v["delta"] is None:
                check.append("baseline is 0 B")

            hollow = ["tiny zip"] if v["zip"] < 1024 else []

            return fail, hollow, check
    """

    assert sec401(source) == [1]


def test_conditional_needs_a_list_on_both_sides() -> None:
    source = """
        def f(v):
            hollow = ["tiny zip"] if v else None

            return [], hollow
    """

    assert sec401(source) == []


@pytest.mark.parametrize(
    "returns",
    [
        'return "reject", errors',
        'return "orders", errors, warnings',
        "return errors, {}",
        "return errors,",
        "return a, b",
        "return [errors, warnings]",
    ],
)
def test_tuples_not_made_only_of_lists_are_not_flagged(returns: str) -> None:
    source = f"""
        def f(a, b):
            errors = []
            warnings = []

            {returns}
    """

    assert sec401(source) == []


def test_function_is_not_flagged_when_one_return_is_not_parallel_lists() -> None:
    source = """
        def f(rows):
            if not rows:
                return summary(rows)

            return [r for r in rows if r], [r for r in rows if not r]
    """

    assert sec401(source) == []


def test_none_returns_are_ignored() -> None:
    source = """
        def f(rows):
            if rows is None:
                return None

            if not rows:
                return

            kept: list[str] = []

            return kept, list(rows)
    """

    assert sec401(source) == [1]


def test_nested_function_is_judged_on_its_own_returns() -> None:
    source = """
        def outer(rows):
            def split(row):
                return [row], []

            print([split(r) for r in rows])
    """

    assert sec401(source) == [2]
