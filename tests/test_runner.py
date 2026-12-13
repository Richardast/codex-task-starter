from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from codex_task_starter.runner import RunnerStatus, run_codex

FAKE_CODEX = """
import json
import os
import pathlib
import sys

if sys.argv[1:] == ["--version"]:
    print("fake-codex 1.0")
    raise SystemExit(int(os.environ.get("FAKE_PREFLIGHT_EXIT", "0")))

output = pathlib.Path(os.environ["FAKE_CODEX_OUTPUT"])
payload = {"args": sys.argv[1:], "stdin": sys.stdin.read()}
output.write_text(json.dumps(payload), encoding="utf-8")
print(json.dumps({"type": "thread.started", "thread_id": "0199a213-81c0-7800-8aa1-bbab2a035a53"}))
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message",
                                                    "text": "fake streamed output"}}))
raise SystemExit(int(os.environ.get("FAKE_CODEX_EXIT", "0")))
"""


class RunnerTests(unittest.TestCase):
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"

    def _fake_runner(self, directory: Path) -> tuple[str, str]:
        script = directory / "fake_codex.py"
        script.write_text(textwrap.dedent(FAKE_CODEX), encoding="utf-8")
        return sys.executable, str(script)

    def test_runner_passes_prompt_over_stdin(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "payload.json"
            log = workspace / "run.log"
            terminal = io.StringIO()
            prompt = 'hello"; touch PWNED; #\nsecond line'
            with mock.patch.dict(os.environ, {"FAKE_CODEX_OUTPUT": str(output)}, clear=False):
                result = run_codex(
                    workspace,
                    prompt,
                    runner=self._fake_runner(workspace),
                    log_path=log,
                    output=terminal,
                )

            self.assertEqual(result.status, RunnerStatus.SUCCEEDED)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result.session_id, self.session)
            self.assertEqual(
                payload["args"], ["exec", "--sandbox", "workspace-write", "--json", "-"]
            )
            self.assertEqual(payload["stdin"], prompt)
            self.assertEqual(terminal.getvalue(), "fake streamed output\n")
            self.assertIn(self.session, log.read_text(encoding="utf-8"))
            self.assertFalse((workspace / "PWNED").exists())

    def test_resume_uses_exact_session_and_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "payload.json"
            with mock.patch.dict(os.environ, {"FAKE_CODEX_OUTPUT": str(output)}, clear=False):
                result = run_codex(
                    workspace,
                    "continue safely",
                    runner=self._fake_runner(workspace),
                    session_id=self.session,
                )
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result.status, RunnerStatus.SUCCEEDED)
            self.assertEqual(
                payload["args"],
                [
                    "exec",
                    "--sandbox",
                    "workspace-write",
                    "--json",
                    "-C",
                    str(workspace),
                    "resume",
                    self.session,
                    "-",
                ],
            )
            self.assertEqual(payload["stdin"], "continue safely")

    def test_runner_returns_failed_for_nonzero_codex_exit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "payload.json"
            environment = {"FAKE_CODEX_OUTPUT": str(output), "FAKE_CODEX_EXIT": "9"}
            with mock.patch.dict(os.environ, environment, clear=False):
                result = run_codex(workspace, "task", runner=self._fake_runner(workspace))

            self.assertEqual(result.status, RunnerStatus.FAILED)
            self.assertEqual(result.returncode, 9)
            self.assertTrue(result.started)
        self.assertEqual(result.session_id, self.session)

    def test_missing_runner_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            result = run_codex(
                Path(temporary), "task", runner="definitely-not-a-real-codex-command"
            )
        self.assertEqual(result.status, RunnerStatus.UNAVAILABLE)
        self.assertIn("Official instructions", result.error or "")

    def test_permission_error_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch(
                "codex_task_starter.runner.subprocess.run", side_effect=PermissionError("denied")
            ):
                result = run_codex(Path(temporary), "task", runner=sys.executable)

        self.assertEqual(result.status, RunnerStatus.UNAVAILABLE)
        self.assertIn("denied", result.error or "")

    def test_windows_desktop_alias_has_actionable_diagnostic(self) -> None:
        desktop_binary = (
            r"C:\Program Files\WindowsApps\OpenAI.Codex_1.0_x64__id\resources\codex.exe"
        )
        with tempfile.TemporaryDirectory() as temporary:
            with (
                mock.patch(
                    "codex_task_starter.runner._resolve_runner",
                    return_value=(desktop_binary,),
                ),
                mock.patch(
                    "codex_task_starter.runner.subprocess.run",
                    side_effect=PermissionError("access denied"),
                ),
            ):
                result = run_codex(Path(temporary), "task")

        self.assertEqual(result.status, RunnerStatus.UNAVAILABLE)
        self.assertIn("desktop application package", result.error or "")
        self.assertIn("--runner", result.error or "")

    def test_nonzero_preflight_is_unavailable(self) -> None:
        completed = subprocess.CompletedProcess(
            ("codex", "--version"), 7, stdout="", stderr="bad install"
        )
        with tempfile.TemporaryDirectory() as temporary:
            with (
                mock.patch("codex_task_starter.runner._resolve_runner", return_value=("codex",)),
                mock.patch("codex_task_starter.runner.subprocess.run", return_value=completed),
            ):
                result = run_codex(Path(temporary), "task")
        self.assertEqual(result.status, RunnerStatus.UNAVAILABLE)
        self.assertIn("bad install", result.error or "")


if __name__ == "__main__":
    unittest.main()
