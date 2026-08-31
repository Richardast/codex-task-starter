# Support

Codex Task Starter is maintained in public. Please use the issue tracker for reproducible bugs and
focused feature requests; do not post secrets, credentials, private repository content, or sensitive
task logs.

## Diagnose first

Run the read-only diagnostic command from the affected environment:

```bash
codex-start doctor --repo /path/to/repository
codex-start doctor --repo /path/to/repository --share
```

`doctor` checks Python, Git, the optional repository path, and `codex --version`. It does not create
a task, invoke `codex exec`, or use Codex quota.

`--share` removes repository paths, executable paths, command contents, and raw error messages.
It still includes platform and tool versions, so review it before posting. Detailed `--json`
output can include:

- user names and home-directory paths;
- private repository names and locations;
- executable paths that reveal organization or account details.

## Where to ask

- Reproducible defect: use the bug report template.
- Successful or unsuccessful quota-free lifecycle check: use the real-world validation template.
- Proposed behavior based on a concrete workflow: use the feature request template.
- Suspected vulnerability: follow [SECURITY.md](SECURITY.md) and use a private advisory.
- Questions about installing or using the Codex CLI itself: use the official
  [Codex CLI documentation](https://learn.chatgpt.com/docs/codex/cli).

Maintainers may ask for a minimal temporary repository reproducer. Never upload a private project
when a small synthetic repository can demonstrate the same problem.
