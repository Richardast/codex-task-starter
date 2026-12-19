from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from codex_task_starter.manifest import (
    ManifestError,
    discover_tasks,
    load_manifest,
    new_manifest,
    resolve_task,
    save_manifest,
    workspace_path,
)


class ManifestTests(unittest.TestCase):
    now = datetime(2026, 8, 24, 10, 30, tzinfo=timezone.utc)

    def _create(self, root: Path, date: str, name: str) -> tuple[Path, dict[str, object]]:
        task_dir = root / date / name
        task_dir.mkdir(parents=True)
        manifest = new_manifest(
            root=root,
            task_dir=task_dir,
            title="中文任务",
            request="修复问题",
            kind="standalone",
            workspace=".",
            now=self.now,
        )
        save_manifest(task_dir, manifest)
        return task_dir, manifest

    def test_round_trip_preserves_unicode_and_schema(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            task_dir, expected = self._create(root, "2026-08-24", "demo")
            actual = load_manifest(task_dir)
        self.assertEqual(actual, expected)
        self.assertEqual(actual["schema_version"], 1)
        self.assertEqual(actual["id"], "2026-08-24/demo")
        self.assertEqual(actual["title"], "中文任务")

    def test_atomic_replace_failure_keeps_existing_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            task_dir, manifest = self._create(root, "2026-08-24", "demo")
            original = (task_dir / "task.json").read_text(encoding="utf-8")
            changed = {**manifest, "status": "running"}
            with mock.patch("codex_task_starter.manifest.os.replace", side_effect=OSError("busy")):
                with self.assertRaises(OSError):
                    save_manifest(task_dir, changed)
            self.assertEqual((task_dir / "task.json").read_text(encoding="utf-8"), original)
            self.assertFalse(any(task_dir.glob(".task.json.*.tmp")))

    def test_discovery_ignores_legacy_and_warns_about_corrupt_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._create(root, "2026-08-24", "valid")
            legacy = root / "2026-08-24" / "legacy"
            legacy.mkdir()
            (legacy / "TASK.md").write_text("legacy", encoding="utf-8")
            corrupt = root / "2026-08-24" / "corrupt"
            corrupt.mkdir()
            (corrupt / "task.json").write_text("not-json", encoding="utf-8")
            discovered = discover_tasks(root)
        self.assertEqual([task["id"] for task in discovered.tasks], ["2026-08-24/valid"])
        self.assertEqual(len(discovered.warnings), 1)

    def test_resolve_exact_name_prefix_and_ambiguous_query(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, _ = self._create(root, "2026-08-24", "alpha")
            self._create(root, "2026-08-25", "beta")
            task_dir, manifest = resolve_task(root, "alpha")
            self.assertTrue(task_dir.samefile(first))
            self.assertEqual(manifest["id"], "2026-08-24/alpha")
            with self.assertRaises(ManifestError):
                resolve_task(root, "2026")

    def test_full_id_wins_over_longer_ids_and_names_must_be_unique(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, _ = self._create(root, "2026-08-24", "review")
            self._create(root, "2026-08-24", "review-2")
            self._create(root, "2026-08-25", "review")
            for query in ("2026-08-24/review", " 2026-08-24\\review\\ "):
                with self.subTest(query=query):
                    self.assertTrue(resolve_task(root, query)[0].samefile(first))
            for query in ("review", "2026-08-24/rev"):
                with self.subTest(query=query), self.assertRaisesRegex(ManifestError, "ambiguous"):
                    resolve_task(root, query)
            self.assertEqual(
                resolve_task(root, "2026-08-24/review-")[1]["id"], "2026-08-24/review-2"
            )

    def test_workspace_cannot_escape_task_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            task_dir = Path(temporary) / "task"
            task_dir.mkdir()
            manifest = {"workspace": "../outside"}
            with self.assertRaises(ManifestError):
                workspace_path(task_dir, manifest)

    def test_invalid_schema_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            task_dir = Path(temporary)
            (task_dir / "task.json").write_text(
                json.dumps({"schema_version": 999}), encoding="utf-8"
            )
            with self.assertRaises(ManifestError):
                load_manifest(task_dir)


if __name__ == "__main__":
    unittest.main()
