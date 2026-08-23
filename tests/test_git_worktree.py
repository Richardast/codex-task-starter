from __future__ import annotations

import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from codex_task_starter import git_worktree
from codex_task_starter.git_worktree import (
    GitError,
    create_repository_workspace,
    finish_worktree,
    inspect_repository,
)


def run_git(cwd: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *arguments],
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


class GitWorktreeTests(unittest.TestCase):
    now = datetime(2026, 8, 24, 10, 30, tzinfo=timezone.utc)

    def _repository(self, parent: Path) -> Path:
        source = parent / "source"
        source.mkdir()
        run_git(source, "init", "--quiet")
        run_git(source, "config", "user.name", "Test User")
        run_git(source, "config", "user.email", "test@example.com")
        (source / "README.md").write_text("# Demo\n", encoding="utf-8")
        (source / ".gitignore").write_text("secret.tmp\n", encoding="utf-8")
        run_git(source, "add", "README.md", ".gitignore")
        run_git(source, "commit", "--quiet", "-m", "initial")
        run_git(source, "branch", "-M", "main")
        return source

    def _create(self, parent: Path, request: str = "Fix login"):
        source = self._repository(parent)
        created = create_repository_workspace(
            request,
            repository=source,
            root=parent / "tasks",
            now=self.now,
        )
        return source, created

    def test_create_from_subdirectory_writes_external_contract_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source = self._repository(parent)
            subdirectory = source / "src"
            subdirectory.mkdir()
            created = create_repository_workspace(
                'Fix login"; touch PWNED; #',
                repository=subdirectory,
                root=parent / "tasks",
                now=self.now,
            )
            self.assertTrue((created.path / "TASK.md").is_file())
            self.assertTrue((created.path / "task.json").is_file())
            self.assertTrue((created.path / "logs").is_dir())
            self.assertTrue((created.workspace / ".git").is_file())
            self.assertFalse((created.workspace / "TASK.md").exists())
            self.assertFalse((created.workspace / "AGENTS.md").exists())
            self.assertFalse((created.workspace / "PWNED").exists())
            self.assertEqual(created.manifest["source_repo"], str(source.resolve()))
            self.assertEqual(created.manifest["base_ref"], "main")
            self.assertTrue(str(created.manifest["branch"]).startswith("codex/"))

    def test_dirty_source_is_refused_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source = self._repository(parent)
            (source / "draft.txt").write_text("draft", encoding="utf-8")
            with self.assertRaisesRegex(GitError, "allow-dirty-source"):
                create_repository_workspace(
                    "Task", repository=source, root=parent / "tasks", now=self.now
                )
            self.assertFalse((parent / "tasks").exists())

    def test_dirty_source_can_be_explicitly_allowed_but_is_not_copied(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source = self._repository(parent)
            (source / "draft.txt").write_text("draft", encoding="utf-8")
            created = create_repository_workspace(
                "Task",
                repository=source,
                root=parent / "tasks",
                allow_dirty=True,
                now=self.now,
            )
            self.assertFalse((created.workspace / "draft.txt").exists())
            self.assertTrue(created.warnings)

    def test_detached_head_requires_explicit_base(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source = self._repository(parent)
            run_git(source, "checkout", "--detach", "--quiet")
            with self.assertRaisesRegex(GitError, "Detached HEAD"):
                inspect_repository(source)
            info = inspect_repository(source, base="main")
            self.assertEqual(info.base_ref, "main")

    def test_unborn_repository_and_invalid_base_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            unborn = parent / "unborn"
            unborn.mkdir()
            run_git(unborn, "init", "--quiet")
            with self.assertRaisesRegex(GitError, "does not resolve"):
                inspect_repository(unborn)

            source = self._repository(parent)
            with self.assertRaisesRegex(GitError, "does not resolve"):
                inspect_repository(source, base="missing-branch")

    def test_directory_and_branch_collisions_get_unique_suffixes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source = self._repository(parent)
            first = create_repository_workspace(
                "Same task", repository=source, root=parent / "tasks", now=self.now
            )
            second = create_repository_workspace(
                "Same task", repository=source, root=parent / "tasks", now=self.now
            )
            self.assertNotEqual(first.path, second.path)
            self.assertNotEqual(first.manifest["branch"], second.manifest["branch"])
            self.assertTrue(str(second.manifest["branch"]).endswith("-2"))

    def test_creation_failure_rolls_back_owned_branch_and_task_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source = self._repository(parent)
            real_run_git = git_worktree._run_git

            def fail_worktree(cwd: Path, arguments: list[str], *, check: bool = True):
                if arguments[:2] == ["worktree", "add"]:
                    raise GitError("simulated worktree failure")
                return real_run_git(cwd, arguments, check=check)

            with mock.patch("codex_task_starter.git_worktree._run_git", side_effect=fail_worktree):
                with self.assertRaisesRegex(GitError, "simulated worktree failure"):
                    create_repository_workspace(
                        "Rollback me", repository=source, root=parent / "tasks", now=self.now
                    )

            branch = run_git(
                source,
                "show-ref",
                "--verify",
                "--quiet",
                "refs/heads/codex/rollback-me",
                check=False,
            )
            self.assertNotEqual(branch.returncode, 0)
            date_parent = parent / "tasks" / "2026-08-24"
            self.assertFalse(date_parent.exists() and any(date_parent.iterdir()))

    def test_finish_removes_clean_branch_that_is_merged(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source, created = self._create(parent)
            (created.workspace / "feature.txt").write_text("done\n", encoding="utf-8")
            run_git(created.workspace, "add", "feature.txt")
            run_git(created.workspace, "commit", "--quiet", "-m", "feature")
            run_git(source, "merge", "--ff-only", "--quiet", str(created.manifest["branch"]))

            result = finish_worktree(created.path, created.manifest)
            self.assertEqual(result.outcome, "finished")
            self.assertFalse(created.workspace.exists())
            branch = run_git(
                source,
                "show-ref",
                "--verify",
                "--quiet",
                f"refs/heads/{created.manifest['branch']}",
                check=False,
            )
            self.assertNotEqual(branch.returncode, 0)
            self.assertTrue((created.path / "task.json").exists())

    def test_finish_refuses_unmerged_branch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            _source, created = self._create(parent)
            (created.workspace / "feature.txt").write_text("done\n", encoding="utf-8")
            run_git(created.workspace, "add", "feature.txt")
            run_git(created.workspace, "commit", "--quiet", "-m", "feature")
            result = finish_worktree(created.path, created.manifest)
            self.assertEqual(result.outcome, "refused")
            self.assertIn("not merged", result.message)
            self.assertTrue(created.workspace.exists())

    def test_finish_refuses_tracked_untracked_and_ignored_content(self) -> None:
        scenarios = {
            "tracked": ("README.md", "changed"),
            "untracked": ("notes.txt", "notes"),
            "ignored": ("secret.tmp", "secret"),
        }
        for label, (filename, content) in scenarios.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                parent = Path(temporary)
                _source, created = self._create(parent)
                (created.workspace / filename).write_text(content, encoding="utf-8")
                result = finish_worktree(created.path, created.manifest)
                self.assertEqual(result.outcome, "refused")
                self.assertTrue(created.workspace.exists())
                if label == "ignored":
                    self.assertIn("ignored files", result.message)
                else:
                    self.assertIn("changes", result.message)

    def test_finish_refuses_submodules_without_removing_anything(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            _source, created = self._create(parent)
            with mock.patch("codex_task_starter.git_worktree._has_submodules", return_value=True):
                result = finish_worktree(created.path, created.manifest)
            self.assertEqual(result.outcome, "refused")
            self.assertIn("submodules", result.message)
            self.assertTrue(created.workspace.exists())

    def test_branch_delete_failure_is_reported_as_partial(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            _source, created = self._create(parent)
            real_run_git = git_worktree._run_git

            def fail_branch_delete(cwd: Path, arguments: list[str], *, check: bool = True):
                if arguments[:2] == ["branch", "-d"]:
                    return subprocess.CompletedProcess(arguments, 1, stdout="", stderr="locked")
                return real_run_git(cwd, arguments, check=check)

            with mock.patch(
                "codex_task_starter.git_worktree._run_git", side_effect=fail_branch_delete
            ):
                result = finish_worktree(created.path, created.manifest)
            self.assertEqual(result.outcome, "partial")
            self.assertFalse(created.workspace.exists())
            self.assertIn("branch", result.message)
            self.assertIn("git -C", result.message)


if __name__ == "__main__":
    unittest.main()
