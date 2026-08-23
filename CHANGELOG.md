# Changelog

All notable changes to Codex Task Starter are documented here.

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
