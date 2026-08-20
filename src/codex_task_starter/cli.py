"""Command-line interface for Codex Task Starter."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import TextIO

from . import __version__
from .clipboard import copy_to_clipboard
from .runner import RunnerStatus, run_codex
from .workspace import (
    TASK_PROMPT,
    GuidedAnswers,
    create_workspace,
    default_root,
    next_available_path,
    sanitize_slug,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_RUNNER_UNAVAILABLE = 2
EXIT_RUNNER_FAILED = 3


class CliUsageError(ValueError):
    pass


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CliUsageError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = ArgumentParser(
        prog="codex-start",
        description="Turn one-line ideas into structured Codex task workspaces.",
    )
    parser.add_argument("request", nargs="?", help="one-line task request")
    parser.add_argument("--name", help="override the generated workspace name")
    parser.add_argument("--root", type=Path, help="override ~/Documents/Codex")
    parser.add_argument("--guided", action="store_true", help="collect three optional details")
    parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="create the task workspace without launching Codex",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="preview the destination and command without writing anything",
    )
    parser.add_argument("--runner", default="codex", help="Codex executable name or path")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _expanded_path(path: Path) -> Path:
    return Path(os.path.expandvars(str(path))).expanduser().resolve()


def _format_command(parts: Sequence[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(list(parts))
    return shlex.join(parts)


def _collect_guided(
    *,
    stdin: TextIO,
    input_func: Callable[[str], str],
) -> GuidedAnswers:
    if not stdin.isatty():
        raise CliUsageError("--guided requires an interactive terminal.")
    return GuidedAnswers(
        goal=input_func("Goal (optional): ").strip(),
        materials=input_func("Existing materials (optional): ").strip(),
        acceptance=input_func("Acceptance criteria (optional): ").strip(),
    )


def _print_fallback(workspace: Path, prompt: str, *, stdout: TextIO, stderr: TextIO) -> None:
    clipboard = copy_to_clipboard(prompt)
    if clipboard.copied:
        print(f"Copied the Codex prompt with {clipboard.backend}.", file=stdout)
    else:
        print(f"Could not copy the prompt: {clipboard.error}", file=stderr)
    print(f"Open Codex in this workspace and ask it to read TASK.md: {workspace}", file=stdout)


def run(
    argv: Sequence[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    input_func: Callable[[str], str] | None = None,
    now: datetime | None = None,
) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    input_func = input_func or input
    parser = build_parser()

    try:
        args = parser.parse_args(argv)
        request = (args.request or "").strip()
        if not request:
            raise CliUsageError("a non-empty task request is required.")
        guided = _collect_guided(stdin=stdin, input_func=input_func) if args.guided else None
    except CliUsageError as exc:
        print(f"codex-start: error: {exc}", file=stderr)
        print(parser.format_usage().strip(), file=stderr)
        return EXIT_ERROR
    except (EOFError, KeyboardInterrupt):
        print("codex-start: input cancelled.", file=stderr)
        return EXIT_ERROR

    current_time = now or datetime.now().astimezone()
    root = _expanded_path(args.root) if args.root else default_root()
    slug = sanitize_slug(args.name or request, now=current_time)
    destination = next_available_path(root / current_time.strftime("%Y-%m-%d"), slug)
    command = (args.runner, "exec", "--sandbox", "workspace-write", TASK_PROMPT)

    if args.dry_run:
        print(f"Would create: {destination}", file=stdout)
        print("Would write: TASK.md, AGENTS.md, .gitignore, inputs/, work/, outputs/", file=stdout)
        if args.prepare_only:
            print("Would not launch Codex (--prepare-only).", file=stdout)
        else:
            print(f"Would run: {_format_command(command)}", file=stdout)
        return EXIT_OK

    try:
        workspace = create_workspace(
            request,
            root=root,
            name=args.name,
            guided=guided,
            now=current_time,
        )
    except (OSError, ValueError) as exc:
        print(f"codex-start: could not create the workspace: {exc}", file=stderr)
        return EXIT_ERROR

    print(f"Created task workspace: {workspace.path}", file=stdout)
    for warning in workspace.warnings:
        print(f"Warning: {warning}", file=stderr)

    if args.prepare_only:
        return EXIT_OK

    result = run_codex(workspace.path, TASK_PROMPT, runner=args.runner)
    if result.status is RunnerStatus.SUCCEEDED:
        return EXIT_OK
    if result.status is RunnerStatus.UNAVAILABLE:
        print(f"Codex is unavailable: {result.error}", file=stderr)
        _print_fallback(workspace.path, TASK_PROMPT, stdout=stdout, stderr=stderr)
        return EXIT_RUNNER_UNAVAILABLE

    print(f"Codex did not complete: {result.error}", file=stderr)
    _print_fallback(workspace.path, TASK_PROMPT, stdout=stdout, stderr=stderr)
    return EXIT_RUNNER_FAILED


def main() -> int:
    return run()
