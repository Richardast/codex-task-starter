## What changed

Describe the user-visible behavior and the workflow problem it solves.

## Safety and compatibility

- [ ] Existing task data is preserved on failure.
- [ ] Subprocesses use argument arrays; user text is not interpolated into a shell command.
- [ ] Codex remains in the `workspace-write` sandbox.
- [ ] v0.1 standalone task behavior remains compatible, or the change is documented.

## Verification

- [ ] Tests cover the new or changed behavior.
- [ ] `python -m ruff check .`
- [ ] `python -m ruff format --check src tests`
- [ ] `python -m unittest discover -s tests -v`
- [ ] Both READMEs are updated when the public CLI changes.
