from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from codex_task_starter import cli
from codex_task_starter.clipboard import ClipboardResult
from codex_task_starter.git_worktree import FinishResult
from codex_task_starter.manifest import load_manifest, save_manifest
from codex_task_starter.runner import RunnerResult, RunnerStatus


class InteractiveInput(io.StringIO):
    def isatty(self) -> bool:
        return True


class CliTests(unittest.TestCase):
    now = datetime(2026, 8, 20, 12, 34, 56)
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"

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
            self.assertIn("Created task 2026-08-20/build-a-cli:", stdout.getvalue())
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

    def test_explicit_start_list_and_show_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            code = cli.run(
                ["start", "Build", "--root", temporary, "--prepare-only"],
                stdout=io.StringIO(),
                now=self.now,
            )
            listed = io.StringIO()
            self.assertEqual(
                cli.run(["list", "--root", temporary, "--json"], stdout=listed),
                cli.EXIT_OK,
            )
            tasks = json.loads(listed.getvalue())
            task_id = tasks[0]["id"]
            shown = io.StringIO()
            self.assertEqual(
                cli.run(["show", task_id, "--root", temporary, "--json"], stdout=shown),
                cli.EXIT_OK,
            )

        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(task_id, "2026-08-20/build")
        self.assertTrue(json.loads(shown.getvalue())["live"]["workspace_exists"])

    def test_resume_starts_prepared_task_then_resumes_recorded_session(self) -> None:
        succeeded = RunnerResult(
            status=RunnerStatus.SUCCEEDED,
            command=("codex",),
            returncode=0,
            started=True,
            session_id=self.session,
        )
        with tempfile.TemporaryDirectory() as temporary:
            cli.run(
                ["start", "Build", "--root", temporary, "--prepare-only"],
                stdout=io.StringIO(),
                now=self.now,
            )
            task_id = "2026-08-20/build"
            with mock.patch("codex_task_starter.cli.run_codex", return_value=succeeded) as runner:
                first = cli.run(
                    ["resume", task_id, "read the exports first", "--root", temporary],
                    stdout=io.StringIO(),
                    now=self.now,
                )
                second = cli.run(
                    ["resume", task_id, "continue safely", "--root", temporary],
                    stdout=io.StringIO(),
                    now=self.now,
                )

            manifest = load_manifest(Path(temporary) / task_id)

        self.assertEqual((first, second), (cli.EXIT_OK, cli.EXIT_OK))
        self.assertIsNone(runner.call_args_list[0].kwargs["session_id"])
        self.assertIn("Build", runner.call_args_list[0].args[1])
        self.assertIn("read the exports first", runner.call_args_list[0].args[1])
        self.assertEqual(runner.call_args_list[1].kwargs["session_id"], self.session)
        self.assertEqual(runner.call_args_list[1].args[1], "continue safely")
        self.assertEqual(len(manifest["runs"]), 2)
        self.assertEqual(manifest["runs"][0]["session_id"], self.session)

    def test_legacy_task_requires_verified_id_and_persists_it(self) -> None:
        succeeded = RunnerResult(
            status=RunnerStatus.SUCCEEDED, command=("codex",), returncode=0, started=True
        )
        with tempfile.TemporaryDirectory() as temporary:
            stdout, stderr = io.StringIO(), io.StringIO()
            options = ["--root", temporary]
            cli.run(["start", "Build", "--prepare-only", *options], stdout=stdout, now=self.now)
            task_id = "2026-08-20/build"
            task_dir = Path(temporary) / task_id
            manifest = load_manifest(task_dir)
            manifest["runs"] = [{"started": True, "runner_status": "succeeded"}]
            save_manifest(task_dir, manifest)

            with mock.patch("codex_task_starter.cli.run_codex", return_value=succeeded) as runner:
                command = ["resume", task_id, *options]
                self.assertEqual(cli.run(command, stderr=stderr, now=self.now), cli.EXIT_ERROR)
                self.assertIn("--session-id", stderr.getvalue())
                runner.assert_not_called()
                self.assertEqual(
                    cli.run([*command, "--session-id", self.session], stdout=stdout, now=self.now),
                    cli.EXIT_OK,
                )
                self.assertEqual(runner.call_args.kwargs["session_id"], self.session)
                self.assertEqual(runner.call_args.args[1], "Continue working on the existing task.")
                other_session = "11111111-1111-4111-8111-111111111111"
                self.assertEqual(
                    cli.run([*command, "--session-id", other_session], stderr=stderr, now=self.now),
                    cli.EXIT_ERROR,
                )
                self.assertIn("different Codex session", stderr.getvalue())
                runner.assert_called_once()
            self.assertEqual(load_manifest(task_dir)["runs"][-1]["session_id"], self.session)

    def test_resume_retries_first_launch_when_no_session_was_created(self) -> None:
        failed = RunnerResult(
            status=RunnerStatus.FAILED, command=("codex",), returncode=1, started=True
        )
        succeeding = RunnerResult(
            status=RunnerStatus.SUCCEEDED, command=("codex",), session_id=self.session
        )
        with (
            tempfile.TemporaryDirectory() as temporary,
            mock.patch("codex_task_starter.cli.run_codex", side_effect=[failed, succeeding]) as run,
            mock.patch("codex_task_starter.cli._print_fallback"),
        ):
            stdout, stderr = io.StringIO(), io.StringIO()
            options = ["--root", temporary]
            self.assertEqual(
                cli.run(["start", "Build", *options], stdout=stdout, stderr=stderr, now=self.now),
                cli.EXIT_RUNNER_FAILED,
            )
            self.assertEqual(
                cli.run(["resume", "build", *options], stdout=stdout, stderr=stderr, now=self.now),
                cli.EXIT_OK,
            )
            self.assertIsNone(run.call_args.kwargs["session_id"])
            self.assertEqual(
                load_manifest(Path(temporary) / "2026-08-20/build")["runs"][-1]["session_id"],
                self.session,
            )

    def test_separator_only_query_cannot_finish_or_run_the_only_task(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            options = ["--root", temporary]
            cli.run(
                ["start", "Review", "--prepare-only", *options], stdout=io.StringIO(), now=self.now
            )
            task = Path(temporary) / "2026-08-20/review"
            before = load_manifest(task)
            with mock.patch("codex_task_starter.cli.run_codex") as runner:
                for command in ("show", "resume", "finish"):
                    for query in ("/", "\\", " //\\ ", " / / "):
                        with self.subTest(command=command, query=query):
                            errors = io.StringIO()
                            code = cli.run([command, query, *options], stderr=errors, now=self.now)
                            self.assertEqual(code, cli.EXIT_ERROR)
                            self.assertIn("task id is required", errors.getvalue())
                runner.assert_not_called()
            self.assertEqual(load_manifest(task), before)

    def test_finish_refusal_returns_four_without_deleting(self) -> None:
        manifest = {"id": "2026-08-20/repo-task", "kind": "worktree"}
        refusal = FinishResult("refused", "Unmerged work was preserved.", "main")
        stderr = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as temporary,
            mock.patch(
                "codex_task_starter.cli.resolve_task",
                return_value=(Path(temporary), manifest),
            ),
            mock.patch("codex_task_starter.cli.finish_worktree", return_value=refusal),
        ):
            code = cli.run(
                ["finish", manifest["id"], "--root", temporary],
                stderr=stderr,
                now=self.now,
            )

        self.assertEqual(code, cli.EXIT_CLEANUP_REFUSED)
        self.assertIn("preserved", stderr.getvalue())

    def test_doctor_json_reports_no_quota_and_runner_exit_code(self) -> None:
        diagnostic = {
            "ok": False,
            "quota_used": False,
            "platform": {"system": "Test", "release": "1", "machine": "x64"},
            "python": {"ok": True, "version": "3.14", "executable": "python"},
            "git": {"ok": True, "version": "git version 2.50"},
            "codex": {
                "ok": False,
                "command": ["codex"],
                "version": None,
                "returncode": None,
                "error": "not installed",
            },
        }
        stdout = io.StringIO()
        with mock.patch("codex_task_starter.cli.collect_diagnostics", return_value=diagnostic):
            code = cli.run(["doctor", "--json"], stdout=stdout)

        self.assertEqual(code, cli.EXIT_RUNNER_UNAVAILABLE)
        self.assertFalse(json.loads(stdout.getvalue())["quota_used"])

    def test_doctor_share_uses_path_free_report(self) -> None:
        private = r"C:\Users\secret\private-repository"
        report = {
            "codex_task_starter_version": "0.3.1",
            "ok": True,
            "quota_used": False,
            "platform": {"system": "Windows", "release": "11", "machine": "AMD64"},
            "python": {"ok": True, "version": "3.14", "executable": private},
            "git": {"ok": True, "version": "git version 2.50", "executable": private},
            "codex": {
                "ok": True,
                "command": [private, "--version"],
                "version": "codex-cli 1.2.3",
                "returncode": 0,
                "error": None,
            },
            "repository": {"ok": True, "root": private, "returncode": 0},
        }
        stdout = io.StringIO()
        with mock.patch("codex_task_starter.cli.collect_diagnostics", return_value=report):
            code = cli.run(["doctor", "--repo", private, "--share"], stdout=stdout)

        payload = json.loads(stdout.getvalue())
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue(payload["redacted"])
        self.assertNotIn(private, stdout.getvalue())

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
            started=True,
        )
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch("codex_task_starter.cli.run_codex", return_value=succeeded):
                code = cli.run(["Build", "--root", temporary], now=self.now)
        self.assertEqual(code, cli.EXIT_OK)


if __name__ == "__main__":
    unittest.main()
