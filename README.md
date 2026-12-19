# Codex Task Starter

[![CI](https://github.com/Richardast/codex-task-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/Richardast/codex-task-starter/actions/workflows/ci.yml)
[![GitHub Release](https://img.shields.io/github/v/release/Richardast/codex-task-starter)](https://github.com/Richardast/codex-task-starter/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![MIT License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[简体中文](README.zh-CN.md)

Turn a one-line task into an isolated Git worktree, a durable task record, and an optional
`codex exec` run. Resume the same Codex session later, then remove the worktree only after
conservative safety checks pass.

Codex Task Starter is a small, local-first task layer for Codex. It does not try to replace a full
Git worktree manager, project board, pull-request bot, or multi-agent orchestrator. Runtime code
uses only the Python standard library.

## Why this exists

Running several coding tasks in one checkout creates avoidable branch switching and accidental
cross-task edits. A worktree solves isolation, but it does not preserve the original request, run
history, recovery command, or a safe definition of “finished.” This tool joins those pieces into a
single lifecycle:

```text
one-line request -> isolated worktree -> task.json + logs -> codex exec -> resume -> guarded finish
```

## When to use it

For a single isolated Codex run, use Codex's built-in `codex exec --worktree`. For ongoing tasks
you need to review and hand off, Codex Task Starter keeps the task brief outside the worktree,
records the exact session ID and run logs, and checks Git state before cleanup. You can prepare,
inspect, and finish a task locally with Git and Python alone.
[Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference#codex-exec)

## Requirements and installation

- Python 3.10 or newer.
- Git for repository worktree tasks.
- The [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) only for automatic execution.

Install the current source with [pipx](https://pipx.pypa.io/):

```bash
pipx install git+https://github.com/Richardast/codex-task-starter.git
```

Or install a checkout:

```bash
git clone https://github.com/Richardast/codex-task-starter.git
cd codex-task-starter
pipx install .
```

Development setup:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Before creating a task, check the local setup without running Codex or using quota:

```bash
codex-start doctor --repo .
```

```text
[OK] Python: 3.14.4
[OK] Git: git version 2.54.0
[OK] Codex: codex-cli 1.2.3
[OK] Repository: /path/to/repository
No task was created and Codex was not run; no Codex quota was used.
```

Use `codex-start doctor --repo . --share` for a path-free public support report. Detailed
`--json` output can contain repository and executable paths and should remain private unless you
review and redact it.

## Independent validation

The quota-free [validation checklist](VALIDATION.md) exercises setup, inspection, and guarded
cleanup on a real Git installation without running `codex exec`. Independent users can submit the
result through the structured
[real-world validation form](https://github.com/Richardast/codex-task-starter/issues/new?template=real_world_validation.yml).
Maintainer tests, stars, and generated reports are deliberately not presented as adoption.

## Repository workflow

Run from any subdirectory of a repository, or pass its path explicitly:

```bash
codex-start start "Add CSV export and tests" --repo . --prepare-only
```

Example output:

```text
Created task 2026-08-24/my-app-add-csv-export-and-tests: C:\Users\you\Documents\Codex\2026-08-24\my-app-add-csv-export-and-tests
Worktree: C:\Users\you\Documents\Codex\2026-08-24\my-app-add-csv-export-and-tests\workspace
Branch: codex/add-csv-export-and-tests
```

The task lives outside the repository:

```text
my-app-add-csv-export-and-tests/
├── TASK.md
├── task.json
├── logs/
└── workspace/        # Git worktree on codex/add-csv-export-and-tests
```

Omit `--prepare-only` to launch Codex. The full task contract is sent through stdin, never inserted
into a shell command:

```text
codex exec --sandbox workspace-write --json -
```

List and inspect recorded tasks:

```bash
codex-start list
codex-start list --json
codex-start show 2026-08-24/my-app-add-csv-export-and-tests
```

Start a prepared task, then resume the session recorded for that task:

```bash
codex-start resume 2026-08-24/my-app-add-csv-export-and-tests
codex-start resume 2026-08-24/my-app-add-csv-export-and-tests "Now add regression tests"
```

`show` displays the saved session ID. For a task that ran before 0.4 or whose first run was
interrupted before the session ID was saved, verify the original ID in Codex or the task log,
then run `codex-start resume TASK-ID --session-id UUID`. The launcher keeps the task workspace
and `workspace-write` settings on resume.

After you review, commit, and merge the task branch, finish it safely:

```bash
codex-start finish 2026-08-24/my-app-add-csv-export-and-tests
```

`finish` refuses cleanup when it finds tracked changes, untracked files, ignored files, submodules,
the wrong checked-out branch, or a task branch that is not an ancestor of the merge target. It never
uses `--force`. A refusal returns exit code `4` and preserves the worktree, branch, and task record.

By default, a dirty source checkout is rejected. `--allow-dirty-source` permits creation from the
committed base, but the uncommitted source changes are explicitly not copied into the new worktree.
Use `--base REF` for another base or when the source repository has a detached HEAD.

## Standalone workflow and v0.1 compatibility

The original command remains valid:

```bash
codex-start "Build a small expense tracker CLI" --prepare-only
```

It creates `TASK.md`, `task.json`, `AGENTS.md`, `.gitignore`, `inputs/`, `work/`, `outputs/`, and
`logs/` under `~/Documents/Codex/YYYY-MM-DD/<task-name>`. Existing v0.1 folders remain untouched;
because they have no versioned `task.json`, v0.2 does not guess or import them.

Useful options:

```bash
codex-start start "Audit exports" --repo /path/to/repo --base main
codex-start start "Draft a tool" --name short-name --root /data/codex --prepare-only
codex-start start "Plan a migration" --guided
codex-start start "Review this" --runner /opt/homebrew/bin/codex
codex-start start "Preview only" --repo . --dry-run
```

All task-discovery commands accept the same `--root` override.

`show`, `resume`, and `finish` look for the full task ID first. For example,
`2026-12-19/review` still selects the original task after you create `2026-12-19/review-2`.
You can also use a unique task name or a unique ID prefix. Use the full ID from
`codex-start list` when the same name occurs on several dates.

## Safety and failure behavior

- Git and Codex are invoked with argument arrays and no shell.
- Requests and follow-up instructions go to Codex through stdin.
- Codex keeps the explicit `workspace-write` sandbox; this tool never selects full access.
- Task manifests use a versioned schema and atomic replacement.
- Creation failures roll back only directories and branches this process owns; uncertain data stays.
- Repository mode never creates or overwrites `AGENTS.md` inside the project worktree.
- Agent messages and commands stream to the terminal. Raw events and stderr are saved under
  `logs/`. They may contain task content.
- The tool does not fetch, push, commit, merge, open a PR, or publish anything remotely.

The current Codex sandbox may restrict some Git metadata operations in a linked worktree. The
intended flow is for Codex to edit and test, while you review, commit, and merge. See the official
[worktree guidance](https://learn.chatgpt.com/docs/environments/git-worktrees).

If Codex is missing, fails its version check, or cannot execute, the prepared task is retained and
the prompt is copied with a platform clipboard command when available. Otherwise, the workspace
path and a clear installation error remain visible. On Windows, a `codex.exe` resolved from the
ChatGPT Desktop package can be a non-executable app alias; install the separate Codex CLI or pass
`--runner PATH`.

## Exit codes

| Code | Meaning |
| ---: | --- |
| `0` | Prepared-only, dry run, finish, or Codex run succeeded |
| `1` | Launcher, input, Git, manifest, or partial-cleanup error |
| `2` | Task was prepared, but Codex is unavailable |
| `3` | Codex started and returned a non-zero status |
| `4` | Safe cleanup was refused; task data was preserved |

## Development

```bash
python -m ruff check .
python -m ruff format --check src tests
python -m unittest discover -s tests -v
python -m build
```

CI runs the complete suite on Windows, macOS, and Linux with Python 3.10 and 3.14. See
[CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md), and
[ROADMAP.md](ROADMAP.md). For installation and environment problems, see [SUPPORT.md](SUPPORT.md);
for a quota-free real-repository check, see [VALIDATION.md](VALIDATION.md).

## Open-source program note

Publishing this repository does not by itself qualify it for OpenAI's Codex for Open Source
program. Any future application should use only real maintenance, usage, and ecosystem evidence;
adoption signals must never be fabricated.

This independent project is not affiliated with or endorsed by OpenAI.

## License

[MIT](LICENSE)
