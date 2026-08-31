"""Safe subprocess integration for Codex CLI."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TextIO

CODEX_INSTALL_URL = "https://learn.chatgpt.com/docs/codex/cli"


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
    started: bool = False
    log_path: Path | None = None


@dataclass(frozen=True, slots=True)
class RunnerProbe:
    status: RunnerStatus
    command: tuple[str, ...]
    prefix: tuple[str, ...] | None = None
    returncode: int | None = None
    version: str | None = None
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


def _permission_error(executable: str, exc: OSError) -> str:
    normalized = executable.replace("/", "\\\\").lower()
    if "\\\\windowsapps\\\\openai.codex_" in normalized:
        return (
            "PATH resolved 'codex' to the ChatGPT desktop application package, but that binary "
            "cannot be executed as the Codex CLI. Install the Codex CLI separately or pass "
            f"--runner PATH. Official instructions: {CODEX_INSTALL_URL} ({exc})"
        )
    return f"Codex runner could not start: {exc}"


def _command(prefix: tuple[str, ...], *, resume: bool, has_prompt: bool) -> tuple[str, ...]:
    parts = [*prefix, "exec", "--sandbox", "workspace-write"]
    if resume:
        parts.extend(("resume", "--last"))
    if has_prompt:
        parts.append("-")
    return tuple(parts)


def probe_codex(
    workspace: Path,
    *,
    runner: str | Sequence[str] = "codex",
) -> RunnerProbe:
    """Check that a Codex CLI runner is executable without starting a task."""

    prefix = _resolve_runner(runner)
    if not prefix:
        return RunnerProbe(
            status=RunnerStatus.UNAVAILABLE,
            command=(str(runner),),
            error=(
                "Codex CLI was not found on PATH. Install it or pass --runner PATH. "
                f"Official instructions: {CODEX_INSTALL_URL}"
            ),
        )

    command = (*prefix, "--version")
    try:
        checked = subprocess.run(
            command,
            cwd=workspace,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return RunnerProbe(
            status=RunnerStatus.UNAVAILABLE,
            command=command,
            prefix=prefix,
            error=_permission_error(prefix[0], exc),
        )

    if checked.returncode != 0:
        detail = checked.stderr.strip() or checked.stdout.strip()
        return RunnerProbe(
            status=RunnerStatus.UNAVAILABLE,
            command=command,
            prefix=prefix,
            returncode=checked.returncode,
            error=detail or "Codex runner version check failed.",
        )

    return RunnerProbe(
        status=RunnerStatus.SUCCEEDED,
        command=command,
        prefix=prefix,
        returncode=0,
        version=(checked.stdout.strip() or checked.stderr.strip() or "unknown"),
    )


def run_codex(
    workspace: Path,
    prompt: str | None,
    *,
    runner: str | Sequence[str] = "codex",
    resume: bool = False,
    log_path: Path | None = None,
    output: TextIO | None = None,
) -> RunnerResult:
    """Preflight and run Codex without invoking a command shell.

    Prompts are always delivered through stdin. Stdout and stderr are merged, streamed to the
    selected output, and optionally persisted to a task-owned log file.
    """

    probe = probe_codex(workspace, runner=runner)
    if probe.status is RunnerStatus.UNAVAILABLE:
        return RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=probe.command,
            returncode=probe.returncode,
            error=probe.error,
            log_path=log_path,
        )
    assert probe.prefix is not None
    prefix = probe.prefix

    command = _command(prefix, resume=resume, has_prompt=prompt is not None)
    selected_output = output or sys.stdout
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)

    log_stream: TextIO | None = None
    try:
        if log_path:
            log_stream = log_path.open("w", encoding="utf-8", newline="\n")
        process = subprocess.Popen(
            command,
            cwd=workspace,
            stdin=subprocess.PIPE if prompt is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        if log_stream:
            log_stream.close()
        return RunnerResult(
            status=RunnerStatus.UNAVAILABLE,
            command=command,
            error=_permission_error(prefix[0], exc),
            log_path=log_path,
        )

    try:
        if prompt is not None and process.stdin is not None:
            try:
                process.stdin.write(prompt)
                process.stdin.flush()
            except BrokenPipeError:
                pass
            finally:
                process.stdin.close()

        if process.stdout is not None:
            for line in process.stdout:
                selected_output.write(line)
                selected_output.flush()
                if log_stream:
                    log_stream.write(line)
                    log_stream.flush()
        returncode = process.wait()
    finally:
        if process.stdout:
            process.stdout.close()
        if log_stream:
            log_stream.close()

    if returncode != 0:
        return RunnerResult(
            status=RunnerStatus.FAILED,
            command=command,
            returncode=returncode,
            error=f"Codex exited with code {returncode}.",
            started=True,
            log_path=log_path,
        )
    return RunnerResult(
        status=RunnerStatus.SUCCEEDED,
        command=command,
        returncode=0,
        started=True,
        log_path=log_path,
    )
