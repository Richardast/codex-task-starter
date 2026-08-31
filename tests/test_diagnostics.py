from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_task_starter.diagnostics import collect_diagnostics, diagnostics_exit_code
from codex_task_starter.runner import RunnerProbe, RunnerStatus


class DiagnosticsTests(unittest.TestCase):
    available = RunnerProbe(
        status=RunnerStatus.SUCCEEDED,
        command=("codex", "--version"),
        prefix=("codex",),
        returncode=0,
        version="codex-cli 1.2.3",
    )

    def test_successful_repository_diagnostic_is_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary)
            git_results = [
                subprocess.CompletedProcess(
                    ("git", "--version"), 0, stdout="git version 2.50\n", stderr=""
                ),
                subprocess.CompletedProcess(
                    ("git", "rev-parse"), 0, stdout=f"{repository}\n", stderr=""
                ),
            ]
            with (
                mock.patch("codex_task_starter.diagnostics.shutil.which", return_value="git"),
                mock.patch(
                    "codex_task_starter.diagnostics.subprocess.run", side_effect=git_results
                ) as git_run,
                mock.patch(
                    "codex_task_starter.diagnostics.probe_codex", return_value=self.available
                ) as codex_probe,
            ):
                result = collect_diagnostics(repository=repository)

        self.assertTrue(result["ok"])
        self.assertFalse(result["quota_used"])
        self.assertEqual(diagnostics_exit_code(result), 0)
        self.assertEqual(git_run.call_count, 2)
        codex_probe.assert_called_once()

    def test_missing_codex_uses_runner_unavailable_exit_code(self) -> None:
        unavailable = RunnerProbe(
            status=RunnerStatus.UNAVAILABLE,
            command=("codex",),
            error="not installed",
        )
        git = subprocess.CompletedProcess(
            ("git", "--version"), 0, stdout="git version 2.50\n", stderr=""
        )
        with (
            mock.patch("codex_task_starter.diagnostics.shutil.which", return_value="git"),
            mock.patch("codex_task_starter.diagnostics.subprocess.run", return_value=git),
            mock.patch("codex_task_starter.diagnostics.probe_codex", return_value=unavailable),
        ):
            result = collect_diagnostics()

        self.assertFalse(result["ok"])
        self.assertEqual(diagnostics_exit_code(result), 2)
        self.assertEqual(result["codex"]["error"], "not installed")

    def test_missing_git_is_a_launcher_error(self) -> None:
        with (
            mock.patch("codex_task_starter.diagnostics.shutil.which", return_value=None),
            mock.patch("codex_task_starter.diagnostics.probe_codex", return_value=self.available),
        ):
            result = collect_diagnostics()

        self.assertFalse(result["git"]["ok"])
        self.assertEqual(diagnostics_exit_code(result), 1)


if __name__ == "__main__":
    unittest.main()
