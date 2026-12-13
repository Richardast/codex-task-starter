"""Safe subprocess integration for Codex CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TextIO
from uuid import UUID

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
    session_id: str | None = None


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
    normalized = executable.replace("/", "\\").lower()
    if "\\windowsapps\\openai.codex_" in normalized:
        return (
            "PATH resolved 'codex' to the ChatGPT desktop application package, but that binary "
            "cannot be executed as the Codex CLI. Install the Codex CLI separately or pass "
            f"--runner PATH. Official instructions: {CODEX_INSTALL_URL} ({exc})"
        )
    return f"Codex runner could not start: {exc}"


def session_uuid(value: object) -> str | None:
    """Accept only canonical UUIDs as Codex session identifiers."""
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        normalized = str(UUID(value))
    except ValueError:
        return None
    return normalized if normalized == value.lower() else None


def _command(
    prefix: tuple[str, ...], workspace: Path, *, session_id: str | None, has_prompt: bool
) -> tuple[str, ...]:
    parts = [*prefix, "exec", "--sandbox", "workspace-write", "--json"]
    if session_id is not None:
        parts.extend(("-C", str(workspace), "resume", session_id))
    if has_prompt:
        parts.append("-")
    return tuple(parts)


def _stream_line(line: str, output: TextIO) -> str | None:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        event = None
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        output.write(line)
        output.flush()
        return None

    kind = event["type"]
    if kind == "thread.started":
        return session_uuid(event.get("thread_id"))

    message = None
    item = event.get("item")
    if isinstance(item, dict):
        if kind == "item.completed" and item.get("type") in ("agent_message", "error"):
            message = item.get("text") or item.get("message")
        elif kind == "item.started" and item.get("type") == "command_execution":
            message = item.get("command")
    if kind == "error":
        message = event.get("message")
    elif kind == "turn.failed" and isinstance(event.get("error"), dict):
        message = event["error"].get("message")
    if isinstance(message, str) and message:
        output.write(f"{message}\n")
        output.flush()
    return None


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
    session_id: str | None = None,
    log_path: Path | None = None,
    output: TextIO | None = None,
) -> RunnerResult:
    """Preflight and run Codex without invoking a command shell.

    Prompts go through stdin. The terminal shows messages and commands, and the task log
    preserves the JSON event stream and stderr.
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

    if session_id is not None:
        session_id = session_uuid(session_id)
        if session_id is None:
            raise ValueError("Codex session ID must be a UUID.")
    command = _command(prefix, workspace, session_id=session_id, has_prompt=prompt is not None)
    selected_output = output or sys.stdout
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)

    log_stream: TextIO | None = None
    observed_session = None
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
                if log_stream:
                    log_stream.write(line)
                    log_stream.flush()
                observed = _stream_line(line, selected_output)
                if observed_session is None and observed and session_id in (None, observed):
                    observed_session = observed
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
            session_id=observed_session,
        )
    return RunnerResult(
        status=RunnerStatus.SUCCEEDED,
        command=command,
        returncode=0,
        started=True,
        log_path=log_path,
        session_id=observed_session,
    )
