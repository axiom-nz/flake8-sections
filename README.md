# flake8-sections

A flake8 plugin that checks the blank lines between the logical sections of a function body.
It only looks inside functions; module and class level spacing is left to ruff's E30x rules.

| Code | Finds |
|---|---|
| SCT101 | No blank line before a compound statement (`if`, `for`, `while`, `with`, `try`, `match`, nested `def`/`class`). Exempt when the previous statement assigns a name the statement uses anywhere (`first = ...` over `if not first:`, `acc = 0` over `for`). |
| SCT102 | No blank line after a compound block. Covers consecutive `if`s and a `return` after a block. |
| SCT103 | No blank line before `return`, unless it opens its block or the block is two statements (`print(...)` then `return 7`). `x = ...` then `return x` is still flagged. |
| SCT201 | A run of more than `--max-section-lines` (default 9) non-blank lines of two or more simple statements. A statement that spans several lines counts as one line (its first line), whatever makes it span; comment lines between statements still count. A single long statement, the docstring and a `self.x = ...` init list are exempt. |
| SCT301 | A blank line between `def` and the first statement. |
| SCT401 | A function whose every `return` is a tuple made only of lists, such as `return fail, [], check`. These are parallel lists the caller has to merge back together; keep the lists in the caller, or return a dataclass. A list is a `[...]` literal, a list comprehension, `list(...)`, either side of a conditional that are both lists, or a name the function assigned one of these to. `return None` and bare `return` are ignored. |

Consecutive `assert`s and other simple statements are only limited by SCT201.

The codes were `SEC` before 0.2.0. A `--select=SEC` left over from 0.1.0 now selects nothing and passes silently, so change it to `SCT`.

## Install

```bash
pip install flake8-sections
```

## Use alongside ruff

Select only `SCT`, so flake8's own pycodestyle and pyflakes checks don't duplicate ruff:

```bash
uvx --with flake8-sections flake8 --require-plugins flake8-sections --select=SCT src tests
```

pre-commit:

```yaml
- repo: local
  hooks:
    - id: flake8-sections
      name: flake8-sections
      entry: flake8 --require-plugins flake8-sections --select=SCT
      language: python
      types: [python]
      additional_dependencies: [flake8-sections]
```

Add `external = ["SCT"]` under `[tool.ruff.lint]` so RUF102 (preview) accepts `# noqa: SCT102` comments. Without `--require-plugins`, flake8 exits 0 when the plugin is missing.

## Develop

```bash
uv run pytest && uv run ruff check && uv run mypy && uv run flake8 --select=SCT src tests
```

## Release

Bump the version in a PR with `uv version --bump patch` (or `minor`/`major`). Merging it to `main` tests, publishes to PyPI, and tags the GitHub release.
