"""Read-only environment diagnostics for support and onboarding."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import __version__
from .runner import RunnerStatus, probe_codex

_VERSION_TOKEN = re.compile(r"\b\d+(?:\.[0-9A-Za-z-]+)+\b")


def _public_version(value: Any) -> str | None:
    """Extract only a conventional version token from subprocess output."""

    if not isinstance(value, str):
        return None
    match = _VERSION_TOKEN.search(value)
    return match.group(0) if match else None


def _git_diagnostic(repository: Path | None) -> tuple[dict[str, Any], dict[str, Any] | None]:
    executable = shutil.which("git")
    if not executable:
        return {"ok": False, "error": "Git was not found on PATH."}, None

    try:
        version = subprocess.run(
            [executable, "--version"],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return {"ok": False, "executable": executable, "error": str(exc)}, None

    git = {
        "ok": version.returncode == 0,
        "executable": executable,
        "version": (version.stdout.strip() or version.stderr.strip() or None),
        "returncode": version.returncode,
    }
    if version.returncode != 0:
        git["error"] = "Git version check failed."
        return git, (
            {"ok": False, "error": "Repository check skipped because Git is unavailable."}
            if repository is not None
            else None
        )
    if repository is None:
        return git, None

    candidate = repository.expanduser().resolve()
    if not candidate.is_dir():
        return git, {
            "ok": False,
            "requested": str(candidate),
            "error": "Repository path is not a directory.",
        }
    try:
        checked = subprocess.run(
            [executable, "-C", str(candidate), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return git, {"ok": False, "requested": str(candidate), "error": str(exc)}
    detail = checked.stderr.strip() or checked.stdout.strip()
    return git, {
        "ok": checked.returncode == 0,
        "requested": str(candidate),
        "root": checked.stdout.strip() if checked.returncode == 0 else None,
        "returncode": checked.returncode,
        "error": None if checked.returncode == 0 else detail or "Not a Git working tree.",
    }


def collect_diagnostics(
    *,
    runner: str | Sequence[str] = "codex",
    repository: Path | None = None,
) -> dict[str, Any]:
    """Collect diagnostics without launching Codex or modifying the filesystem."""

    git, repo = _git_diagnostic(repository)
    probe = probe_codex(Path.cwd(), runner=runner)
    python_ok = sys.version_info >= (3, 10)
    codex_ok = probe.status is RunnerStatus.SUCCEEDED
    required_ok = python_ok and bool(git["ok"]) and (repo is None or bool(repo["ok"]))
    result: dict[str, Any] = {
        "codex_task_starter_version": __version__,
        "ok": required_ok and codex_ok,
        "quota_used": False,
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "python": {
            "ok": python_ok,
            "version": platform.python_version(),
            "executable": sys.executable,
        },
        "git": git,
        "codex": {
            "ok": codex_ok,
            "command": list(probe.command),
            "version": probe.version,
            "returncode": probe.returncode,
            "error": probe.error,
        },
    }
    if repo is not None:
        result["repository"] = repo
    return result


def shareable_diagnostics(result: dict[str, Any]) -> dict[str, Any]:
    """Return a path-free diagnostics report suitable for a public issue."""

    platform_data = result["platform"]
    python = result["python"]
    git = result["git"]
    codex = result["codex"]
    shared: dict[str, Any] = {
        "schema_version": 1,
        "redacted": True,
        "codex_task_starter_version": result["codex_task_starter_version"],
        "ok": result["ok"],
        "quota_used": False,
        "platform": {
            "system": platform_data["system"],
            "release": platform_data["release"],
            "machine": platform_data["machine"],
        },
        "python": {"ok": python["ok"], "version": _public_version(python["version"])},
        "git": {
            "ok": git["ok"],
            "version": _public_version(git.get("version")),
            "returncode": git.get("returncode"),
        },
        "codex": {
            "ok": codex["ok"],
            "version": _public_version(codex.get("version")),
            "returncode": codex.get("returncode"),
        },
    }
    if "repository" in result:
        repository = result["repository"]
        shared["repository"] = {
            "checked": True,
            "ok": repository["ok"],
            "returncode": repository.get("returncode"),
        }
    return shared


def diagnostics_exit_code(result: dict[str, Any]) -> int:
    """Map diagnostics to the public CLI exit-code contract."""

    repository = result.get("repository")
    if not result["python"]["ok"] or not result["git"]["ok"]:
        return 1
    if isinstance(repository, dict) and not repository.get("ok"):
        return 1
    if not result["codex"]["ok"]:
        return 2
    return 0
