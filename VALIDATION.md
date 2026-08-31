# Independent validation

This five-minute check helps maintainers verify Codex Task Starter on real Git installations. It
does not run `codex exec` or use Codex quota. Please use a repository where creating and removing a
temporary worktree is acceptable.

## 1. Install the tagged version

```bash
pipx install "git+https://github.com/Richardast/codex-task-starter.git@v0.3.1"
```

Use `pipx install --force "git+https://github.com/Richardast/codex-task-starter.git@v0.3.1"`
if another version is already installed.

## 2. Produce a path-free environment report

From the clean repository you chose:

```bash
codex-start doctor --repo . --share
```

`--share` omits repository paths, executable paths, command contents, and raw error messages. It
still includes operating-system and tool versions, so review the output before posting it.

## 3. Exercise the worktree lifecycle without Codex

```bash
codex-start start "Validate safe worktree setup" --repo . --prepare-only
codex-start list
codex-start show TASK-ID
git worktree list
codex-start finish TASK-ID
```

Replace `TASK-ID` with the ID printed by `start`. The prepared branch contains no changes, so
`finish` should remove its clean worktree and branch.
If any safety check fails, stop and report the result; never delete the worktree manually just to
make this validation pass.

## 4. Report the result

Open the [real-world validation form](https://github.com/Richardast/codex-task-starter/issues/new?template=real_world_validation.yml).
Paste the `--share` output and describe what was preserved or removed. A report counts as
independent project evidence only when it comes from an unaffiliated user who actually ran these
steps. Stars, maintainer-authored tests, and generated reports are not treated as adoption.
