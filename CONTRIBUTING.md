# Contributing

Thanks for helping improve Codex Task Starter.

Bug reports should include reproduction steps and output from
`codex-start doctor --repo PATH --share`. Please describe whether the task directory, worktree,
and branch were preserved. See [SUPPORT.md](SUPPORT.md) before sharing logs or local paths. If you
are validating the normal lifecycle rather than reporting a defect, use [VALIDATION.md](VALIDATION.md).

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
- Ground new features in a real, repeatable Codex maintainer workflow.

By contributing, you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
