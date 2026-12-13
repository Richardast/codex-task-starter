# Independent validation

This five-minute check helps maintainers verify Codex Task Starter on real Git installations. It
does not run `codex exec` or use Codex quota. Please use a repository where creating and removing a
temporary worktree is acceptable.

## 1. Install from the repository

```bash
pipx install "git+https://github.com/Richardast/codex-task-starter.git"
```

Use `pipx upgrade codex-task-starter` if you already installed from the same source.

## 2. Produce a path-free environment report

From the clean repository you chose:

```bash
codex-start doctor --repo . --share
```

`--share` omits repository paths, executable paths, command contents, and raw error messages. It
still includes operating-system and tool versions, so review the output before posting it.
Exit code 2 means the Codex CLI is unavailable. You can still run the Git-only steps below.

## 3. Exercise the worktree lifecycle without Codex

```bash
codex-start start "Validate safe worktree setup" --repo . --prepare-only
codex-start list
codex-start show TASK-ID
git worktree list
```

Replace `TASK-ID` with the ID printed by `start`. Check that the worktree and branch are
listed and that the source checkout stays clean.

To check refusal, create an untracked file with a unique name inside the disposable worktree.
Run `codex-start finish TASK-ID` and expect exit code 4. Check that the test file, worktree,
and branch remain. Once you remove just the test file, retry `finish`. It should remove the
clean worktree and branch while retaining `TASK.md` and `task.json`.

## 4. Report the result

Open the [real-world validation form](https://github.com/Richardast/codex-task-starter/issues/new?template=real_world_validation.yml).
Paste the `--share` output and describe what was preserved or removed. A report counts as
independent project evidence only when it comes from an unaffiliated user who actually ran these
steps. Stars, maintainer-authored tests, and generated reports are not treated as adoption.
