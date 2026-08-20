# Contributing

Thanks for helping improve Codex Task Starter.

## Development setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Before opening a pull request, run:

```bash
python -m ruff check .
python -m ruff format --check src tests
python -m unittest discover -s tests -v
python -m build
```

## Pull requests

- Keep changes focused and explain the user-visible behavior.
- Add or update tests for behavioral changes.
- Preserve the dependency-free runtime unless there is a compelling reason to change it.
- Do not weaken subprocess isolation or silently broaden Codex permissions.
- Update both READMEs when changing documented CLI behavior.

By contributing, you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
