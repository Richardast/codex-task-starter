# Security Policy

## Supported versions

Security fixes are applied to the latest code on the default branch until stable releases are
introduced.

## Reporting a vulnerability

Please do not open a public issue for a suspected vulnerability. Use the repository's
[private security advisory form](https://github.com/Richardast/codex-task-starter/security/advisories/new)
and include reproduction steps, affected platforms, and the potential impact.

## Security boundaries

Codex Task Starter creates local files and launches an optional external Codex CLI process. It does
not collect telemetry, send requests to the OpenAI API, or store credentials. Generated tasks can
still cause Codex to run commands, so users should review each request and keep the
`workspace-write` sandbox enabled.

Repository mode creates local Git branches and linked worktrees. It never fetches, pushes, merges,
commits, or force-removes data. The `finish` command deliberately refuses cleanup when it cannot
prove the recorded worktree is clean and its branch is merged into the selected target.
