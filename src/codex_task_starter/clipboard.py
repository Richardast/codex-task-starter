"""Best-effort, dependency-free clipboard support."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ClipboardResult:
    copied: bool
    backend: str | None = None
    error: str | None = None


def clipboard_candidates(
    *,
    platform_name: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> tuple[tuple[str, ...], ...]:
    """Return fixed commands suitable for the current platform."""

    platform_name = platform_name or sys.platform
    if environ is None:
        environ = os.environ

    if platform_name.startswith("win"):
        command = (
            "[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "Set-Clipboard -Value ([Console]::In.ReadToEnd())"
        )
        return (
            ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command),
            ("pwsh", "-NoProfile", "-NonInteractive", "-Command", command),
        )
    if platform_name == "darwin":
        return (("pbcopy",),)

    wayland = (("wl-copy",),)
    x11 = (("xclip", "-selection", "clipboard"), ("xsel", "--clipboard", "--input"))
    return wayland + x11 if environ.get("WAYLAND_DISPLAY") else x11 + wayland


def copy_to_clipboard(
    text: str,
    *,
    platform_name: str | None = None,
    environ: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> ClipboardResult:
    """Copy text without interpolating it into a shell command."""

    errors: list[str] = []
    for command in clipboard_candidates(platform_name=platform_name, environ=environ):
        executable = which(command[0])
        if not executable:
            continue

        resolved = (executable, *command[1:])
        try:
            completed = run(
                resolved,
                input=text,
                text=True,
                encoding="utf-8",
                check=False,
                capture_output=True,
            )
        except OSError as exc:
            errors.append(f"{command[0]}: {exc}")
            continue

        if completed.returncode == 0:
            return ClipboardResult(copied=True, backend=command[0])
        detail = completed.stderr.strip() if completed.stderr else "failed"
        errors.append(f"{command[0]}: {detail}")

    error = "; ".join(errors) if errors else "No supported clipboard command was found."
    return ClipboardResult(copied=False, error=error)
