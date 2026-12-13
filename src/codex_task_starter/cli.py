"""Command-line interface for Codex Task Starter."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .clipboard import copy_to_clipboard
from .diagnostics import collect_diagnostics, diagnostics_exit_code, shareable_diagnostics
from .git_worktree import (
    GitError,
    create_repository_workspace,
    finish_worktree,
    live_worktree_status,
    plan_repository_workspace,
)
from .manifest import (
    ManifestError,
    append_run,
    discover_tasks,
    iso_timestamp,
    resolve_task,
    update_manifest,
    workspace_path,
)
from .runner import RunnerResult, RunnerStatus, run_codex, session_uuid
from .workspace import (
    GuidedAnswers,
    create_workspace,
    default_root,
    next_available_path,
    render_codex_prompt,
    sanitize_slug,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_RUNNER_UNAVAILABLE = 2
EXIT_RUNNER_FAILED = 3
EXIT_CLEANUP_REFUSED = 4

COMMANDS = {"start", "list", "show", "resume", "finish", "doctor"}


class CliUsageError(ValueError):
    pass


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CliUsageError(message)


def _add_root(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", type=Path, help="override ~/Documents/Codex")


def build_parser() -> argparse.ArgumentParser:
    parser = ArgumentParser(
        prog="codex-start",
        description="Turn one-line tasks into safe, resumable Codex workspaces.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    start = subparsers.add_parser("start", help="create and optionally run a task")
    start.add_argument("request", nargs="?", help="one-line task request")
    start.add_argument("--name", help="override the generated task name")
    _add_root(start)
    start.add_argument("--repo", type=Path, help="create an isolated worktree for this repository")
    start.add_argument("--base", help="branch or commit used to create the worktree")
    start.add_argument(
        "--allow-dirty-source",
        action="store_true",
        help="allow a dirty source repository; uncommitted changes are excluded",
    )
    start.add_argument("--guided", action="store_true", help="collect three optional details")
    start.add_argument(
        "--prepare-only",
        action="store_true",
        help="create the task without launching Codex",
    )
    start.add_argument(
        "--dry-run",
        action="store_true",
        help="preview the destination and command without writing anything",
    )
    start.add_argument("--runner", default="codex", help="Codex CLI executable name or path")

    list_parser = subparsers.add_parser("list", help="list versioned tasks")
    _add_root(list_parser)
    list_parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    show = subparsers.add_parser("show", help="show task metadata and live state")
    show.add_argument("task_id")
    _add_root(show)
    show.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    resume = subparsers.add_parser("resume", help="start or resume a prepared task")
    resume.add_argument("task_id")
    resume.add_argument("follow_up", nargs="?", help="optional instruction for the resumed session")
    resume.add_argument("--session-id", help="attach a known Codex session UUID to a legacy task")
    _add_root(resume)
    resume.add_argument("--runner", default="codex", help="Codex CLI executable name or path")

    finish = subparsers.add_parser("finish", help="safely finish and clean up a task")
    finish.add_argument("task_id")
    _add_root(finish)
    finish.add_argument("--merged-into", help="override the recorded merge target")
    finish.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    doctor = subparsers.add_parser("doctor", help="diagnose Git and Codex CLI setup")
    doctor.add_argument("--repo", type=Path, help="also validate a repository path")
    doctor.add_argument("--runner", default="codex", help="Codex CLI executable name or path")
    doctor_output = doctor.add_mutually_exclusive_group()
    doctor_output.add_argument("--json", action="store_true", help="emit detailed JSON")
    doctor_output.add_argument(
        "--share",
        action="store_true",
        help="emit path-free JSON suitable for a public issue",
    )
    return parser


def _normalize_argv(argv: Sequence[str]) -> list[str]:
    normalized = list(argv)
    if not normalized:
        return ["start"]
    if normalized[0] not in COMMANDS and normalized[0] not in {"-h", "--help", "--version"}:
        normalized.insert(0, "start")
    return normalized


def _expanded_path(path: Path) -> Path:
    return Path(os.path.expandvars(str(path))).expanduser().resolve()


def _task_root(value: Path | None) -> Path:
    return _expanded_path(value) if value else default_root().resolve()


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
    print(f"Open the Codex CLI in this workspace: {workspace}", file=stdout)


def _log_path(task_dir: Path, manifest: dict[str, Any], mode: str, now: datetime) -> Path:
    number = len(manifest.get("runs", [])) + 1
    filename = f"{now:%Y%m%d-%H%M%S}-{number:03d}-{mode}.log"
    return task_dir / "logs" / filename


def _recorded_session(runs: Sequence[object]) -> str | None:
    for run in reversed(runs):
        if isinstance(run, dict) and (session := session_uuid(run.get("session_id"))):
            return session
    return None


def _finish_run(
    task_dir: Path,
    manifest: dict[str, Any],
    result: RunnerResult,
    *,
    now: datetime,
    requested_session: str | None,
) -> dict[str, Any]:
    runs = [dict(run) for run in manifest["runs"]]
    latest = runs[-1]
    latest.update(
        {
            "ended_at": iso_timestamp(now),
            "returncode": result.returncode,
            "runner_status": result.status.value,
            "started": result.started,
            "error": result.error,
            "session_id": result.session_id
            or (requested_session if result.status is RunnerStatus.SUCCEEDED else None),
        }
    )
    runs[-1] = latest
    status = {
        RunnerStatus.SUCCEEDED: "succeeded",
        RunnerStatus.UNAVAILABLE: "runner_unavailable",
        RunnerStatus.FAILED: "failed",
    }[result.status]
    return update_manifest(task_dir, manifest, now=now, runs=runs, status=status)


def _execute_task(
    task_dir: Path,
    manifest: dict[str, Any],
    *,
    runner: str,
    follow_up: str | None,
    stdout: TextIO,
    stderr: TextIO,
    now: datetime,
    session_id: str | None = None,
) -> int:
    workspace = workspace_path(task_dir, manifest)
    if not workspace.is_dir():
        print(f"codex-start: task workspace is missing: {workspace}", file=stderr)
        return EXIT_ERROR

    runs = [run for run in manifest["runs"] if isinstance(run, dict)]
    saved_session = _recorded_session(runs)
    if session_id is not None and saved_session not in (None, session_id):
        raise CliUsageError("This task already has a different Codex session ID.")
    session_id = saved_session or session_id
    if session_id is None and any(
        run.get("runner_status") == "running"
        or (
            run.get("started") is True
            and ("session_id" not in run or run.get("runner_status") == "succeeded")
        )
        for run in runs
    ):
        raise CliUsageError(
            "This task has no recorded Codex session ID. "
            "Use resume TASK-ID --session-id UUID after verifying the intended session."
        )

    mode = "resume" if session_id else "start"
    follow_up = (follow_up or "").strip()
    if session_id:
        prompt = follow_up or "Continue working on the existing task."
    else:
        contract = (task_dir / "TASK.md").read_text(encoding="utf-8")
        prompt = render_codex_prompt(contract)
        if follow_up:
            prompt += f"\n\nAdditional instruction:\n{follow_up}"

    log_path = _log_path(task_dir, manifest, mode, now)
    run_record = {
        "mode": mode,
        "started_at": iso_timestamp(now),
        "ended_at": None,
        "runner_status": "running",
        "returncode": None,
        "started": False,
        "error": None,
        "session_id": saved_session,
        "log": log_path.relative_to(task_dir).as_posix(),
    }
    running = append_run(manifest, run_record)
    manifest = update_manifest(task_dir, running, now=now, status="running")
    result = run_codex(
        workspace,
        prompt,
        runner=runner,
        session_id=session_id,
        log_path=log_path,
        output=stdout,
    )
    _finish_run(task_dir, manifest, result, now=now, requested_session=session_id)

    fallback_prompt = prompt or render_codex_prompt(
        (task_dir / "TASK.md").read_text(encoding="utf-8")
    )
    if result.status is RunnerStatus.SUCCEEDED:
        if result.session_id is None and session_id is None:
            print("Warning: Codex did not report a session ID for this run.", file=stderr)
        print(f"Codex run completed. Log: {log_path}", file=stdout)
        return EXIT_OK
    if result.status is RunnerStatus.UNAVAILABLE:
        print(f"Codex CLI is unavailable: {result.error}", file=stderr)
        _print_fallback(workspace, fallback_prompt, stdout=stdout, stderr=stderr)
        return EXIT_RUNNER_UNAVAILABLE

    print(f"Codex did not complete: {result.error}", file=stderr)
    _print_fallback(workspace, fallback_prompt, stdout=stdout, stderr=stderr)
    return EXIT_RUNNER_FAILED


def _run_start(
    args: argparse.Namespace,
    *,
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
    input_func: Callable[[str], str],
    now: datetime,
) -> int:
    request = (args.request or "").strip()
    if not request:
        raise CliUsageError("a non-empty task request is required.")
    guided = _collect_guided(stdin=stdin, input_func=input_func) if args.guided else None
    root = _task_root(args.root)
    command = (args.runner, "exec", "--sandbox", "workspace-write", "--json", "-")

    if args.repo:
        plan = plan_repository_workspace(
            request,
            repository=_expanded_path(args.repo),
            root=root,
            name=args.name,
            base=args.base,
            allow_dirty=args.allow_dirty_source,
            now=now,
        )
        if args.dry_run:
            print(f"Would create task: {plan.task_dir}", file=stdout)
            print(f"Would create branch: {plan.branch} from {plan.info.base_ref}", file=stdout)
            print(f"Would create worktree: {plan.task_dir / 'workspace'}", file=stdout)
            if args.prepare_only:
                print("Would not launch Codex (--prepare-only).", file=stdout)
            else:
                print(f"Would run: {_format_command(command)}", file=stdout)
            return EXIT_OK
        created = create_repository_workspace(
            request,
            repository=_expanded_path(args.repo),
            root=root,
            name=args.name,
            base=args.base,
            allow_dirty=args.allow_dirty_source,
            guided=guided,
            now=now,
        )
        task_dir = created.path
        workspace = created.workspace
        manifest = created.manifest
        print(f"Created task {created.task_id}: {task_dir}", file=stdout)
        print(f"Worktree: {workspace}", file=stdout)
        print(f"Branch: {manifest['branch']}", file=stdout)
        for warning in created.warnings:
            print(f"Warning: {warning}", file=stderr)
    else:
        slug = sanitize_slug(args.name or request, now=now)
        destination = next_available_path(root / now.strftime("%Y-%m-%d"), slug)
        if args.dry_run:
            print(f"Would create task: {destination}", file=stdout)
            print(
                "Would write: TASK.md, task.json, AGENTS.md, .gitignore, "
                "inputs/, work/, outputs/, logs/",
                file=stdout,
            )
            if args.prepare_only:
                print("Would not launch Codex (--prepare-only).", file=stdout)
            else:
                print(f"Would run: {_format_command(command)}", file=stdout)
            return EXIT_OK
        created = create_workspace(
            request,
            root=root,
            name=args.name,
            guided=guided,
            now=now,
        )
        task_dir = created.path
        workspace = created.path
        manifest = created.manifest
        print(f"Created task {created.task_id}: {task_dir}", file=stdout)
        for warning in created.warnings:
            print(f"Warning: {warning}", file=stderr)

    if args.prepare_only:
        return EXIT_OK
    return _execute_task(
        task_dir,
        manifest,
        runner=args.runner,
        follow_up=None,
        stdout=stdout,
        stderr=stderr,
        now=now,
    )


def _run_list(args: argparse.Namespace, *, stdout: TextIO, stderr: TextIO) -> int:
    root = _task_root(args.root)
    discovered = discover_tasks(root)
    for warning in discovered.warnings:
        print(f"Warning: {warning}", file=stderr)
    if args.json:
        json.dump(discovered.tasks, stdout, ensure_ascii=False, indent=2)
        stdout.write("\n")
        return EXIT_OK
    if not discovered.tasks:
        print(f"No recorded tasks found under {root}.", file=stdout)
        return EXIT_OK
    print("STATUS              KIND        TASK ID", file=stdout)
    for task in discovered.tasks:
        print(f"{task['status']:<19} {task['kind']:<11} {task['id']}", file=stdout)
    return EXIT_OK


def _run_show(args: argparse.Namespace, *, stdout: TextIO) -> int:
    root = _task_root(args.root)
    task_dir, manifest = resolve_task(root, args.task_id)
    if manifest["kind"] == "worktree":
        live = live_worktree_status(task_dir, manifest)
    else:
        live = {"workspace_exists": workspace_path(task_dir, manifest).is_dir()}
    result = {**manifest, "task_dir": str(task_dir), "live": live}
    if args.json:
        json.dump(result, stdout, ensure_ascii=False, indent=2)
        stdout.write("\n")
        return EXIT_OK
    for key in ("id", "title", "kind", "status", "created_at", "updated_at"):
        print(f"{key.replace('_', ' ').title()}: {manifest[key]}", file=stdout)
    print(f"Task directory: {task_dir}", file=stdout)
    print(f"Workspace: {workspace_path(task_dir, manifest)}", file=stdout)
    if manifest.get("source_repo"):
        print(f"Source repository: {manifest['source_repo']}", file=stdout)
        print(f"Branch: {manifest['branch']}", file=stdout)
        print(f"Base: {manifest['base_ref']} ({manifest['base_commit']})", file=stdout)
    print(f"Runs: {len(manifest['runs'])}", file=stdout)
    if session := _recorded_session(manifest["runs"]):
        print(f"Codex session: {session}", file=stdout)
    if "clean_for_removal" in live:
        print(f"Clean for removal: {live['clean_for_removal']}", file=stdout)
    if live.get("error"):
        print(f"Live status error: {live['error']}", file=stdout)
    return EXIT_OK


def _run_resume(
    args: argparse.Namespace,
    *,
    stdout: TextIO,
    stderr: TextIO,
    now: datetime,
) -> int:
    root = _task_root(args.root)
    task_dir, manifest = resolve_task(root, args.task_id)
    if manifest["status"] == "finished":
        raise CliUsageError("finished tasks cannot be resumed.")
    session_id = session_uuid(args.session_id)
    if args.session_id is not None and session_id is None:
        raise CliUsageError("--session-id must be a Codex session UUID.")
    return _execute_task(
        task_dir,
        manifest,
        runner=args.runner,
        follow_up=args.follow_up,
        stdout=stdout,
        stderr=stderr,
        now=now,
        session_id=session_id,
    )


def _finish_output(
    payload: dict[str, Any], *, as_json: bool, stdout: TextIO, stderr: TextIO
) -> None:
    if as_json:
        json.dump(payload, stdout, ensure_ascii=False, indent=2)
        stdout.write("\n")
    elif payload["outcome"] == "refused":
        print(payload["message"], file=stderr)
    else:
        print(payload["message"], file=stdout)


def _run_finish(
    args: argparse.Namespace,
    *,
    stdout: TextIO,
    stderr: TextIO,
    now: datetime,
) -> int:
    root = _task_root(args.root)
    task_dir, manifest = resolve_task(root, args.task_id)
    if manifest["kind"] == "standalone":
        update_manifest(task_dir, manifest, now=now, status="finished")
        payload = {
            "task_id": manifest["id"],
            "outcome": "finished",
            "message": "Marked the standalone task finished; no files were deleted.",
        }
        _finish_output(payload, as_json=args.json, stdout=stdout, stderr=stderr)
        return EXIT_OK

    result = finish_worktree(task_dir, manifest, merged_into=args.merged_into)
    payload = {
        "task_id": manifest["id"],
        "outcome": result.outcome,
        "message": result.message,
        "target": result.target,
    }
    if result.outcome == "finished":
        update_manifest(task_dir, manifest, now=now, status="finished")
        code = EXIT_OK
    elif result.outcome == "partial":
        update_manifest(task_dir, manifest, now=now, status="cleanup_partial")
        code = EXIT_ERROR
    else:
        code = EXIT_CLEANUP_REFUSED
    _finish_output(payload, as_json=args.json, stdout=stdout, stderr=stderr)
    return code


def _run_doctor(args: argparse.Namespace, *, stdout: TextIO) -> int:
    repository = _expanded_path(args.repo) if args.repo else None
    result = collect_diagnostics(runner=args.runner, repository=repository)
    if args.json or args.share:
        payload = shareable_diagnostics(result) if args.share else result
        json.dump(payload, stdout, ensure_ascii=False, indent=2)
        stdout.write("\n")
    else:
        for name in ("python", "git", "codex"):
            item = result[name]
            marker = "OK" if item["ok"] else "FAIL"
            detail = item.get("version") or item.get("error") or "unknown"
            print(f"[{marker}] {name.title()}: {detail}", file=stdout)
        if "repository" in result:
            item = result["repository"]
            marker = "OK" if item["ok"] else "FAIL"
            detail = item.get("root") or item.get("error") or "unknown"
            print(f"[{marker}] Repository: {detail}", file=stdout)
        print("No task was created and Codex was not run; no Codex quota was used.", file=stdout)
    return diagnostics_exit_code(result)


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
    arguments = list(argv) if argv is not None else sys.argv[1:]

    try:
        args = parser.parse_args(_normalize_argv(arguments))
        current_time = now or datetime.now().astimezone()
        if args.command == "start":
            return _run_start(
                args,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
                input_func=input_func,
                now=current_time,
            )
        if args.command == "list":
            return _run_list(args, stdout=stdout, stderr=stderr)
        if args.command == "show":
            return _run_show(args, stdout=stdout)
        if args.command == "resume":
            return _run_resume(args, stdout=stdout, stderr=stderr, now=current_time)
        if args.command == "finish":
            return _run_finish(args, stdout=stdout, stderr=stderr, now=current_time)
        if args.command == "doctor":
            return _run_doctor(args, stdout=stdout)
        raise CliUsageError("a command or non-empty task request is required.")
    except (CliUsageError, ManifestError, GitError, OSError, ValueError) as exc:
        print(f"codex-start: error: {exc}", file=stderr)
        return EXIT_ERROR
    except (EOFError, KeyboardInterrupt):
        print("codex-start: input cancelled.", file=stderr)
        return EXIT_ERROR


def main() -> int:
    return run()
