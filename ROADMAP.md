# Roadmap

## 0.4 — Resume the recorded Codex session

- Save the exact session UUID with the task's local run history.
- Resume in the task workspace and attach older tasks to a verified session.

## 0.3 — Diagnostics and contribution readiness

- Read-only `doctor` output for Git, repository, Python, and Codex CLI support reports.
- Structured issue and pull-request intake for real-world feedback.
- Built-wheel installation verification in CI.
- Path-free public diagnostics and an independent, quota-free validation path.

## 0.2 — Safe repository task lifecycle

- Isolated Git worktrees with versioned task manifests and run logs.
- Task discovery, inspection, first execution, and `resume --last` support.
- Conservative cleanup that refuses dirty, unmerged, ignored, or submodule-bearing worktrees.
- Standalone v0.1 command compatibility and cross-platform CI.

## Later, only when real usage supports it

- User-configurable defaults for task roots and base branches.
- More recovery help for interrupted Git operations.
- Additional clipboard backends requested through real issues.

General-purpose worktree management, setup/cleanup hooks, forced deletion, automatic commits,
remote GitHub operations, PR automation, task boards, and multi-agent orchestration are out of
scope until concrete user evidence justifies them.
