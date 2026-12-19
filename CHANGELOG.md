# Changelog

All notable changes to Codex Task Starter are documented here.

## 0.4.1 — 2026-12-19

- Give exact task IDs priority over longer IDs that share their prefix.
- Reject empty and separator-only task selectors before reading or changing a task.

## 0.4.0 — 2026-12-13

- Record the Codex session UUID and use it to resume the task in its own workspace, even
  when another session was opened in the same checkout.
- Forward follow-up instructions when running a prepared task for the first time.
- Recover older tasks with a verified `resume --session-id UUID` and keep the run history.
- Recognize the Windows Desktop CLI path when an execution error reports single backslashes.

## 0.3.1 — 2026-09-01

### Added

- `codex-start doctor --share` for a path-free public diagnostics report.
- A quota-free independent validation checklist and structured GitHub report form.

### Changed

- Support and bug-report guidance now defaults to share-safe output while retaining detailed
  `--json` diagnostics for local troubleshooting.

## 0.3.0 — 2026-09-01

### Added

- `codex-start doctor` for read-only Python, Git, repository, and Codex CLI diagnostics.
- Machine-readable diagnostic output with an explicit `quota_used: false` signal.
- Structured bug, feature, and pull-request templates for real user feedback.
- A support guide explaining what to report and which paths or logs to redact.

### Changed

- CI now installs the built wheel and verifies its console entry point before publishing artifacts.
- Task discovery wording no longer ties manifests to a particular minor release.

## 0.2.0 — 2026-08-24

### Added

- Existing-repository tasks backed by unique `codex/<name>` Git branches and worktrees.
- Versioned, atomically updated `task.json` manifests and per-run logs.
- `start`, `list`, `show`, `resume`, and `finish` commands with JSON output where applicable.
- Safe cleanup refusal for dirty, ignored, unmerged, switched-branch, and submodule cases.
- Actionable Codex runner diagnostics, including the Windows Desktop app-alias case.

### Changed

- Task contracts and follow-up instructions are passed to Codex through stdin.
- The original direct-request command remains supported and now records v0.2 metadata.

### Safety

- Codex continues to use `--sandbox workspace-write`.
- Cleanup never uses force, and no remote Git operation is performed.

## 0.1.0 — 2026-08-20

- Initial cross-platform standalone task workspace generator.
- Optional safe `codex exec` launch and clipboard fallback.
