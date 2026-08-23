"""Versioned task metadata and discovery."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
MANIFEST_NAME = "task.json"


class ManifestError(ValueError):
    """Raised when task metadata is missing, invalid, or ambiguous."""


@dataclass(frozen=True, slots=True)
class DiscoveredTasks:
    tasks: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]


def iso_timestamp(now: datetime | None = None) -> str:
    current = now or datetime.now().astimezone()
    if current.tzinfo is None:
        current = current.astimezone()
    return current.isoformat(timespec="seconds")


def task_id(root: Path, task_dir: Path) -> str:
    try:
        relative = task_dir.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ManifestError(f"Task directory is outside the configured root: {task_dir}") from exc
    return relative.as_posix()


def new_manifest(
    *,
    root: Path,
    task_dir: Path,
    title: str,
    request: str,
    kind: str,
    workspace: str,
    now: datetime | None = None,
    source_repo: Path | None = None,
    base_ref: str | None = None,
    base_commit: str | None = None,
    branch: str | None = None,
) -> dict[str, Any]:
    timestamp = iso_timestamp(now)
    return {
        "schema_version": SCHEMA_VERSION,
        "id": task_id(root, task_dir),
        "title": title,
        "request": request,
        "kind": kind,
        "status": "prepared",
        "created_at": timestamp,
        "updated_at": timestamp,
        "workspace": workspace,
        "source_repo": str(source_repo.resolve()) if source_repo else None,
        "base_ref": base_ref,
        "base_commit": base_commit,
        "branch": branch,
        "runs": [],
    }


def _validate_manifest(data: object, *, path: Path) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ManifestError(f"Manifest must contain a JSON object: {path}")
    required = {
        "schema_version": int,
        "id": str,
        "title": str,
        "request": str,
        "kind": str,
        "status": str,
        "created_at": str,
        "updated_at": str,
        "workspace": str,
        "runs": list,
    }
    for key, expected_type in required.items():
        if key not in data or not isinstance(data[key], expected_type):
            raise ManifestError(f"Manifest field {key!r} is missing or invalid: {path}")
    if data["schema_version"] != SCHEMA_VERSION:
        raise ManifestError(f"Unsupported task manifest schema {data['schema_version']!r}: {path}")
    if data["kind"] not in {"standalone", "worktree"}:
        raise ManifestError(f"Unsupported task kind {data['kind']!r}: {path}")
    return data


def load_manifest(task_dir: Path) -> dict[str, Any]:
    path = task_dir / MANIFEST_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ManifestError(f"Task manifest was not found: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"Could not read task manifest {path}: {exc}") from exc
    return _validate_manifest(data, path=path)


def save_manifest(task_dir: Path, manifest: dict[str, Any]) -> None:
    path = task_dir / MANIFEST_NAME
    task_dir.mkdir(parents=True, exist_ok=True)
    validated = _validate_manifest(manifest, path=path)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{MANIFEST_NAME}.", suffix=".tmp", dir=task_dir
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(validated, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        finally:
            raise


def update_manifest(
    task_dir: Path,
    manifest: dict[str, Any],
    *,
    now: datetime | None = None,
    **changes: Any,
) -> dict[str, Any]:
    updated = dict(manifest)
    updated.update(changes)
    updated["updated_at"] = iso_timestamp(now)
    save_manifest(task_dir, updated)
    return updated


def workspace_path(task_dir: Path, manifest: dict[str, Any]) -> Path:
    relative = Path(manifest["workspace"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ManifestError(f"Manifest workspace path must stay inside its task: {relative}")
    task_root = task_dir.resolve()
    resolved = (task_root / relative).resolve()
    try:
        resolved.relative_to(task_root)
    except ValueError as exc:
        raise ManifestError(
            f"Manifest workspace resolves outside its task directory: {relative}"
        ) from exc
    return resolved


def discover_tasks(root: Path) -> DiscoveredTasks:
    resolved_root = root.expanduser().resolve()
    if not resolved_root.exists():
        return DiscoveredTasks(tasks=(), warnings=())

    tasks: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in sorted(resolved_root.glob(f"*/*/{MANIFEST_NAME}")):
        try:
            manifest = load_manifest(path.parent)
        except ManifestError as exc:
            warnings.append(str(exc))
            continue
        item = dict(manifest)
        item["task_dir"] = str(path.parent.resolve())
        tasks.append(item)

    tasks.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    return DiscoveredTasks(tasks=tuple(tasks), warnings=tuple(warnings))


def _matches_task(task: dict[str, Any], query: str) -> bool:
    normalized = query.replace("\\", "/").strip("/")
    identifier = task["id"]
    name = identifier.rsplit("/", maxsplit=1)[-1]
    return identifier == normalized or identifier.startswith(normalized) or name == normalized


def resolve_task(root: Path, query: str) -> tuple[Path, dict[str, Any]]:
    if not query.strip():
        raise ManifestError("A task id is required.")
    discovered = discover_tasks(root)
    matches = [task for task in discovered.tasks if _matches_task(task, query)]
    if not matches:
        raise ManifestError(f"No v0.2 task matches {query!r} under {root.resolve()}.")
    if len(matches) > 1:
        identifiers = ", ".join(task["id"] for task in matches[:5])
        raise ManifestError(f"Task id {query!r} is ambiguous: {identifiers}")
    task = matches[0]
    return Path(task.pop("task_dir")), task


def append_run(
    manifest: dict[str, Any],
    run: dict[str, Any],
) -> dict[str, Any]:
    updated = dict(manifest)
    updated["runs"] = [*manifest.get("runs", []), run]
    return updated


def has_started_session(runs: Iterable[object]) -> bool:
    return any(isinstance(run, dict) and run.get("started") is True for run in runs)
