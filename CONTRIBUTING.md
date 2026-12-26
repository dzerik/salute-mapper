# Contributing to salute-mapper

Use Python 3.13 or later and [uv](https://docs.astral.sh/uv/). Run these checks
from the repository root.

```bash
uv sync --locked --all-extras
uv run --locked --all-extras ruff check .
uv run --locked --all-extras ruff format --check .
uv run --locked --all-extras mypy
uv run --locked --all-extras coverage run -m pytest -q
uv run --locked --all-extras coverage report
package="$(mktemp -d)"
git archive HEAD src/salute_mapper pyproject.toml README.md LICENSE LICENSE.bridge LICENSE.sboom LEGAL.md | tar -x -C "$package"
uv build "$package" --out-dir "$PWD/dist"
uvx twine check --strict dist/*
```

The build commands package the committed files. Include `uv.lock` with
dependency changes. Use synthetic data for tests.

## Submit a change

Explain the change in your pull request, include regression tests and update
the README and changelog for user-facing changes. For breaking changes, describe
how existing users can migrate. Submit only code you can share under the
[project license](LEGAL.md).

Remove account data, credentials, device addresses and signed URLs from
examples and logs. Report vulnerabilities [privately](SECURITY.md).
