from __future__ import annotations

import json
import os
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
    raise SystemExit(0)

output = pathlib.Path(os.environ["FAKE_CODEX_OUTPUT"])
output.write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
raise SystemExit(int(os.environ.get("FAKE_CODEX_EXIT", "0")))
"""


class RunnerTests(unittest.TestCase):
    def _fake_runner(self, directory: Path) -> tuple[str, str]:
        script = directory / "fake_codex.py"
        script.write_text(textwrap.dedent(FAKE_CODEX), encoding="utf-8")
        return sys.executable, str(script)

    def test_runner_passes_prompt_as_one_argument(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "args.json"
            prompt = 'hello"; touch PWNED; #\nsecond line'
            with mock.patch.dict(os.environ, {"FAKE_CODEX_OUTPUT": str(output)}, clear=False):
                result = run_codex(workspace, prompt, runner=self._fake_runner(workspace))

            self.assertEqual(result.status, RunnerStatus.SUCCEEDED)
            arguments = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(arguments[:3], ["exec", "--sandbox", "workspace-write"])
            self.assertEqual(arguments[3], prompt)
            self.assertFalse((workspace / "PWNED").exists())

    def test_runner_returns_failed_for_nonzero_codex_exit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            output = workspace / "args.json"
            environment = {"FAKE_CODEX_OUTPUT": str(output), "FAKE_CODEX_EXIT": "9"}
            with mock.patch.dict(os.environ, environment, clear=False):
                result = run_codex(workspace, "task", runner=self._fake_runner(workspace))

            self.assertEqual(result.status, RunnerStatus.FAILED)
            self.assertEqual(result.returncode, 9)

    def test_missing_runner_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            result = run_codex(
                Path(temporary), "task", runner="definitely-not-a-real-codex-command"
            )
        self.assertEqual(result.status, RunnerStatus.UNAVAILABLE)

    def test_permission_error_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch(
                "codex_task_starter.runner.subprocess.run", side_effect=PermissionError("denied")
            ):
                result = run_codex(Path(temporary), "task", runner=sys.executable)

        self.assertEqual(result.status, RunnerStatus.UNAVAILABLE)
        self.assertIn("denied", result.error or "")


if __name__ == "__main__":
    unittest.main()
