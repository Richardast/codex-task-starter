"""Safe subprocess integration for Codex CLI."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class RunnerStatus(str, Enum):
    SUCCEEDED = "succeeded"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RunnerResult:
    status: RunnerStatus
    command: tuple[str, ...]
    returncode: int | None = None
    error: str | None = None


def _resolve_runner(runner: str | Sequence[str]) -> tuple[str, ...] | None:
    if isinstance(runner, str):
        resolved = shutil.which(runner)
        if resolved:
            return (resolved,)

        candidate = Path(runner).expanduser()
        if candidate.is_file():
            return (str(candidate.resolve()),)
        return None

    prefix = tuple(str(part) for part in runner)
    if not prefix:
        return None
    executable = shutil.which(prefix[0])
    if executable:
        return (executable, *prefix[1:])
    candidate = Path(prefix[0]).expanduser()
    if candidate.is_file():
        return (str(candidate.resolve()), *prefix[1:])
    return None


def run_codex(
    workspace: Path,
    prompt: str,
    *,
    runner: str | Sequence[str] = "codex",
) -> RunnerResult:
    """Preflight and run Codex without invoking a command shell."""

    prefix = _resolve_runner(runner)
    if not prefix:
        return RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=(str(runner),),
            error="Codex runner was not found on PATH.",
        )

    preflight = (*prefix, "--version")
    try:
        checked = subprocess.run(
            preflight,
            cwd=workspace,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=preflight,
            error=f"Codex runner could not start: {exc}",
        )

    if checked.returncode != 0:
        detail = checked.stderr.strip() or checked.stdout.strip()
        return RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=preflight,
            returncode=checked.returncode,
            error=detail or "Codex runner preflight failed.",
        )

    command = (*prefix, "exec", "--sandbox", "workspace-write", prompt)
    try:
        completed = subprocess.run(command, cwd=workspace, check=False)
    except OSError as exc:
        return RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=command,
            error=f"Codex runner could not start: {exc}",
        )

    if completed.returncode != 0:
        return RunnerResult(
            status=RunnerStatus.FAILED,
            command=command,
            returncode=completed.returncode,
            error=f"Codex exited with code {completed.returncode}.",
        )

    return RunnerResult(
        status=RunnerStatus.SUCCEEDED,
        command=command,
        returncode=0,
    )
