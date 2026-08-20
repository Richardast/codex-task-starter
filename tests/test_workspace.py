from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from codex_task_starter.workspace import (
    GuidedAnswers,
    create_workspace,
    next_available_path,
    render_task,
    sanitize_slug,
)


class SlugTests(unittest.TestCase):
    now = datetime(2026, 8, 20, 12, 34, 56)

    def test_english_slug(self) -> None:
        self.assertEqual(sanitize_slug(" Build a CLI! ", now=self.now), "build-a-cli!")

    def test_chinese_slug(self) -> None:
        self.assertEqual(sanitize_slug("做一个 记账/工具", now=self.now), "做一个-记账-工具")

    def test_forbidden_characters_and_reserved_name(self) -> None:
        self.assertEqual(sanitize_slug("CON.txt", now=self.now), "task-con.txt")
        self.assertEqual(sanitize_slug('a<b>:c"d/e\\f|g?h*i', now=self.now), "a-b-c-d-e-f-g-h-i")

    def test_empty_slug_uses_timestamp(self) -> None:
        self.assertEqual(sanitize_slug("<>:*?", now=self.now), "task-123456")

    def test_slug_is_limited(self) -> None:
        self.assertLessEqual(len(sanitize_slug("x" * 100, now=self.now)), 48)

    def test_long_slug_stops_at_a_word_boundary(self) -> None:
        request = "Build a small expense tracker CLI with CSV export"
        self.assertEqual(
            sanitize_slug(request, now=self.now),
            "build-a-small-expense-tracker-cli-with-csv",
        )


class WorkspaceTests(unittest.TestCase):
    now = datetime(2026, 8, 20, 12, 34, 56)

    def test_next_available_path_adds_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            (parent / "task").mkdir()
            (parent / "task-2").mkdir()
            self.assertEqual(next_available_path(parent, "task").name, "task-3")

    def test_create_workspace_writes_contract_and_directories(self) -> None:
        guided = GuidedAnswers(
            goal="Ship a useful tool",
            materials="An existing CSV",
            acceptance="All tests pass",
        )
        with tempfile.TemporaryDirectory() as temporary:
            result = create_workspace(
                "Build a CLI",
                root=Path(temporary),
                guided=guided,
                now=self.now,
                initialize_git=False,
            )

            self.assertEqual(result.path.name, "build-a-cli")
            self.assertEqual(result.path.parent.name, "2026-08-20")
            self.assertTrue((result.path / "TASK.md").is_file())
            self.assertTrue((result.path / "AGENTS.md").is_file())
            self.assertTrue((result.path / ".gitignore").is_file())
            for directory in ("inputs", "work", "outputs"):
                self.assertTrue((result.path / directory / ".gitkeep").is_file())

            task = (result.path / "TASK.md").read_text(encoding="utf-8")
            self.assertIn("> Build a CLI", task)
            self.assertIn("> Ship a useful tool", task)
            self.assertIn("> All tests pass", task)

    def test_workspace_collision_never_overwrites(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = create_workspace("Same task", root=root, now=self.now, initialize_git=False)
            second = create_workspace("Same task", root=root, now=self.now, initialize_git=False)
            self.assertEqual(first.path.name, "same-task")
            self.assertEqual(second.path.name, "same-task-2")
            self.assertTrue(first.path.exists())
            self.assertTrue(second.path.exists())

    def test_failure_cleans_only_owned_temporary_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sentinel = root / "keep-me"
            sentinel.mkdir()
            with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    create_workspace(
                        "Build a CLI",
                        root=root,
                        now=self.now,
                        initialize_git=False,
                    )

            self.assertTrue(sentinel.exists())
            date_parent = root / "2026-08-20"
            self.assertFalse(any(date_parent.iterdir()))

    def test_relative_root_is_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            original = Path.cwd()
            try:
                os.chdir(base)
                result = create_workspace(
                    "Relative root",
                    root=Path("tasks"),
                    now=self.now,
                    initialize_git=False,
                )
            finally:
                os.chdir(original)
            self.assertTrue(result.path.is_absolute())
            self.assertTrue(result.path.exists())

    def test_multiline_request_is_quoted_in_markdown(self) -> None:
        task = render_task("first line\n# not a heading")
        self.assertIn("> first line\n> # not a heading", task)

    def test_empty_request_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                create_workspace(
                    "  ",
                    root=Path(temporary),
                    now=self.now,
                    initialize_git=False,
                )


if __name__ == "__main__":
    unittest.main()
