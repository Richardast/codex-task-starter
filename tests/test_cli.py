from __future__ import annotations

import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from codex_task_starter import cli
from codex_task_starter.clipboard import ClipboardResult
from codex_task_starter.runner import RunnerResult, RunnerStatus


class InteractiveInput(io.StringIO):
    def isatty(self) -> bool:
        return True


class CliTests(unittest.TestCase):
    now = datetime(2026, 8, 20, 12, 34, 56)

    def test_empty_request_returns_one(self) -> None:
        stderr = io.StringIO()
        code = cli.run([], stderr=stderr)
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("non-empty", stderr.getvalue())

    def test_prepare_only_creates_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            stdout = io.StringIO()
            code = cli.run(
                ["Build a CLI", "--root", temporary, "--prepare-only"],
                stdout=stdout,
                now=self.now,
            )
            expected = Path(temporary) / "2026-08-20" / "build-a-cli"
            self.assertEqual(code, cli.EXIT_OK)
            self.assertTrue((expected / "TASK.md").is_file())
            self.assertIn("Created task workspace:", stdout.getvalue())
            self.assertIn("build-a-cli", stdout.getvalue())

    def test_dry_run_does_not_create_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "not-created"
            stdout = io.StringIO()
            code = cli.run(
                ["Build a CLI", "--root", str(root), "--dry-run"],
                stdout=stdout,
                now=self.now,
            )
            self.assertEqual(code, cli.EXIT_OK)
            self.assertFalse(root.exists())
            self.assertIn("Would run:", stdout.getvalue())

    def test_guided_mode_adds_answers(self) -> None:
        answers = iter(["Useful tool", "A CSV file", "Tests pass"])
        with tempfile.TemporaryDirectory() as temporary:
            code = cli.run(
                ["Build a CLI", "--root", temporary, "--guided", "--prepare-only"],
                stdin=InteractiveInput(),
                input_func=lambda _prompt: next(answers),
                now=self.now,
            )
            task = (Path(temporary) / "2026-08-20" / "build-a-cli" / "TASK.md").read_text(
                encoding="utf-8"
            )

        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("> Useful tool", task)
        self.assertIn("> A CSV file", task)
        self.assertIn("> Tests pass", task)

    def test_guided_mode_requires_tty(self) -> None:
        stderr = io.StringIO()
        code = cli.run(["Build", "--guided"], stdin=io.StringIO(), stderr=stderr)
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("interactive terminal", stderr.getvalue())

    def test_unavailable_runner_uses_fallback_and_returns_two(self) -> None:
        unavailable = RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=("codex",),
            error="denied",
        )
        clipboard = ClipboardResult(copied=True, backend="test-clipboard")
        with tempfile.TemporaryDirectory() as temporary:
            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                mock.patch("codex_task_starter.cli.run_codex", return_value=unavailable),
                mock.patch("codex_task_starter.cli.copy_to_clipboard", return_value=clipboard),
            ):
                code = cli.run(
                    ["Build", "--root", temporary],
                    stdout=stdout,
                    stderr=stderr,
                    now=self.now,
                )

        self.assertEqual(code, cli.EXIT_RUNNER_UNAVAILABLE)
        self.assertIn("test-clipboard", stdout.getvalue())
        self.assertIn("denied", stderr.getvalue())

    def test_failed_runner_returns_three(self) -> None:
        failed = RunnerResult(
            status=RunnerStatus.FAILED,
            command=("codex",),
            returncode=9,
            error="failed",
        )
        clipboard = ClipboardResult(copied=False, error="no clipboard")
        with tempfile.TemporaryDirectory() as temporary:
            with (
                mock.patch("codex_task_starter.cli.run_codex", return_value=failed),
                mock.patch("codex_task_starter.cli.copy_to_clipboard", return_value=clipboard),
            ):
                code = cli.run(["Build", "--root", temporary], now=self.now)
        self.assertEqual(code, cli.EXIT_RUNNER_FAILED)

    def test_successful_runner_returns_zero(self) -> None:
        succeeded = RunnerResult(
            status=RunnerStatus.SUCCEEDED,
            command=("codex",),
            returncode=0,
        )
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch("codex_task_starter.cli.run_codex", return_value=succeeded):
                code = cli.run(["Build", "--root", temporary], now=self.now)
        self.assertEqual(code, cli.EXIT_OK)


if __name__ == "__main__":
    unittest.main()
