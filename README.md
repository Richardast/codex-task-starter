# Codex Task Starter

[![CI](https://github.com/Richardast/codex-task-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/Richardast/codex-task-starter/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![MIT License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[简体中文](README.zh-CN.md)

Turn a one-line idea into a safe, structured Codex workspace, then optionally launch it with
`codex exec`.

Codex Task Starter is deliberately small. It does not guess a framework or generate a generic
application scaffold. It creates a clean task contract, durable agent instructions, and a local Git
repository so Codex can inspect the environment and choose the right implementation.

## Features

- Creates `~/Documents/Codex/YYYY-MM-DD/<task-name>` by default.
- Keeps Chinese and other Unicode names while removing cross-platform unsafe characters.
- Never overwrites an existing task; collisions become `-2`, `-3`, and so on.
- Generates `TASK.md`, `AGENTS.md`, `.gitignore`, `inputs/`, `work/`, and `outputs/`.
- Initializes Git when available.
- Runs Codex with the explicit `workspace-write` sandbox.
- Falls back to the system clipboard when Codex is missing or cannot start.
- Uses only the Python standard library at runtime.

## Requirements

- Python 3.10 or newer.
- Git is optional but recommended.
- Codex CLI is optional. Automatic execution follows OpenAI's documented
  [`codex exec`](https://learn.chatgpt.com/docs/non-interactive-mode) interface.

This project is independent and is not affiliated with or endorsed by OpenAI.

## Install

Install from GitHub with [pipx](https://pipx.pypa.io/):

```bash
pipx install git+https://github.com/Richardast/codex-task-starter.git
```

Or install a local checkout:

```bash
git clone https://github.com/Richardast/codex-task-starter.git
cd codex-task-starter
pipx install .
```

For development:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Quick start

```bash
codex-start "Build a small expense tracker CLI with CSV export"
```

The same command works in PowerShell, Command Prompt, zsh, and bash. A successful preparation on a
machine without a usable Codex CLI looks like this:

```text
Created task workspace: C:\Users\you\Documents\Codex\2026-08-20\build-a-small-expense-tracker-cli-with-csv
Codex is unavailable: Codex runner could not start: [permission error]
Copied the Codex prompt with powershell.exe.
Open Codex in this workspace and ask it to read TASK.md: C:\Users\you\Documents\Codex\2026-08-20\build-a-small-expense-tracker-cli-with-csv
```

The workspace remains usable even when automatic execution is unavailable.

## Commands

```text
codex-start REQUEST [--name NAME] [--root PATH] [--guided]
                    [--prepare-only] [--dry-run] [--runner EXECUTABLE]
```

Examples:

```bash
# Preview without creating files
codex-start "Audit this data export" --dry-run

# Create files but do not launch Codex
codex-start "Draft a changelog generator" --prepare-only

# Collect goal, existing materials, and acceptance criteria interactively
codex-start "Build a release helper" --guided

# Use a specific Codex executable
codex-start "Review this task" --runner /opt/homebrew/bin/codex
```

Exit codes:

| Code | Meaning |
| ---: | --- |
| `0` | Workspace prepared, dry run completed, or Codex completed successfully |
| `1` | Invalid input or workspace creation error |
| `2` | Workspace prepared, but Codex was unavailable |
| `3` | Codex started but exited unsuccessfully |

## Safety model

- User text is passed as one subprocess argument; it is never interpolated into a shell command.
- Codex is launched with `--sandbox workspace-write`, not `danger-full-access`.
- Workspace creation uses a temporary directory and an atomic rename.
- Existing directories are never replaced.
- Cleanup is limited to temporary directories created by this tool.
- Clipboard commands receive the prompt over standard input.

## Development

```bash
python -m ruff check .
python -m ruff format --check src tests
python -m unittest discover -s tests -v
python -m build
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and
[ROADMAP.md](ROADMAP.md).

## Open-source program note

Publishing a repository does not by itself qualify anyone for OpenAI's Codex for Open Source
program. This project should be represented using real maintenance activity, usage, and ecosystem
value only. Do not fabricate adoption signals.

## License

[MIT](LICENSE)
