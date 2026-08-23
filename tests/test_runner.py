from __future__ import annotations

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
print("fake streamed output")
raise SystemExit(int(os.environ.get("FAKE_CODEX_EXIT", "0")))
"""


class RunnerTests(unittest.TestCase):
    def _fake_runner(self, directory: Path) -> tuple[str, str]:
        script = directory / "fake_codex.py"
        script.write_text(textwrap.dedent(FAKE_CODEX), encoding="utf-8")
        return sys.executable, str(script)

    def test_runner_passes_prompt_over_stdin(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "payload.json"
            log = workspace / "run.log"
            prompt = 'hello"; touch PWNED; #\nsecond line'
            with mock.patch.dict(os.environ, {"FAKE_CODEX_OUTPUT": str(output)}, clear=False):
                result = run_codex(
                    workspace,
                    prompt,
                    runner=self._fake_runner(workspace),
                    log_path=log,
                )

            self.assertEqual(result.status, RunnerStatus.SUCCEEDED)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["args"], ["exec", "--sandbox", "workspace-write", "-"])
            self.assertEqual(payload["stdin"], prompt)
            self.assertIn("fake streamed output", log.read_text(encoding="utf-8"))
            self.assertFalse((workspace / "PWNED").exists())

    def test_resume_uses_last_and_optional_stdin(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "payload.json"
            with mock.patch.dict(os.environ, {"FAKE_CODEX_OUTPUT": str(output)}, clear=False):
                result = run_codex(
                    workspace,
                    "continue safely",
                    runner=self._fake_runner(workspace),
                    resume=True,
                )
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result.status, RunnerStatus.SUCCEEDED)
            self.assertEqual(
                payload["args"],
                ["exec", "--sandbox", "workspace-write", "resume", "--last", "-"],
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
            r"C:\\Program Files\\WindowsApps\\OpenAI.Codex_1.0_x64__id\\resources\\codex.exe"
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
