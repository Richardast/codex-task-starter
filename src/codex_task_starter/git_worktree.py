"""Conservative Git worktree lifecycle helpers."""

from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .manifest import new_manifest, save_manifest, workspace_path
from .workspace import GuidedAnswers, next_available_path, render_task, sanitize_slug


class GitError(RuntimeError):
    """Raised when a safe Git operation cannot be completed."""


@dataclass(frozen=True, slots=True)
class RepositoryInfo:
    root: Path
    base_ref: str
    base_commit: str
    current_branch: str | None
    dirty: bool
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RepositoryPlan:
    info: RepositoryInfo
    task_dir: Path
    branch: str


@dataclass(frozen=True, slots=True)
class RepositoryWorkspace:
    path: Path
    workspace: Path
    task_id: str
    manifest: dict[str, Any]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FinishResult:
    outcome: str
    message: str
    target: str | None = None


def _git() -> str:
    executable = shutil.which("git")
    if not executable:
        raise GitError("Git was not found on PATH.")
    return executable


def _run_git(
    cwd: Path,
    arguments: list[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    command = [_git(), "-C", str(cwd), *arguments]
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        raise GitError(f"Git could not start: {exc}") from exc
    if check and completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise GitError(detail or f"Git exited with code {completed.returncode}.")
    return completed


def _resolve_commit(repo: Path, reference: str) -> str:
    completed = _run_git(
        repo,
        ["rev-parse", "--verify", "--end-of-options", f"{reference}^{{commit}}"],
        check=False,
    )
    if completed.returncode != 0:
        raise GitError(f"Git base {reference!r} does not resolve to a commit.")
    return completed.stdout.strip()


def _current_branch(repo: Path) -> str | None:
    completed = _run_git(repo, ["symbolic-ref", "--quiet", "--short", "HEAD"], check=False)
    return completed.stdout.strip() if completed.returncode == 0 else None


def _working_tree_changes(repo: Path) -> tuple[str, ...]:
    completed = _run_git(
        repo,
        ["status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"],
    )
    return tuple(line for line in completed.stdout.splitlines() if line)


def inspect_repository(
    repository: Path,
    *,
    base: str | None = None,
    allow_dirty: bool = False,
) -> RepositoryInfo:
    candidate = repository.expanduser().resolve()
    if not candidate.is_dir():
        raise GitError(f"Repository path is not a directory: {candidate}")

    top_level = _run_git(candidate, ["rev-parse", "--show-toplevel"], check=False)
    if top_level.returncode != 0:
        raise GitError(f"Path is not inside a Git working tree: {candidate}")
    root = Path(top_level.stdout.strip()).resolve()
    current_branch = _current_branch(root)
    if base is None and current_branch is None:
        raise GitError("Detached HEAD requires an explicit --base reference.")

    base_ref = base or current_branch
    assert base_ref is not None
    base_commit = _resolve_commit(root, base_ref)
    changes = _working_tree_changes(root)
    if changes and not allow_dirty:
        raise GitError(
            "Source repository has tracked or untracked changes. Commit/stash them or pass "
            "--allow-dirty-source to start from the committed base without those changes."
        )

    warnings: list[str] = []
    if changes:
        warnings.append(
            "The source repository is dirty; its uncommitted changes are not included in the "
            "new worktree."
        )
    return RepositoryInfo(
        root=root,
        base_ref=base_ref,
        base_commit=base_commit,
        current_branch=current_branch,
        dirty=bool(changes),
        warnings=tuple(warnings),
    )


def sanitize_branch_component(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().lower()
    normalized = re.sub(r"[\x00-\x20\x7f~^:?*\[\\/]+", "-", normalized)
    normalized = normalized.replace("..", "-").replace("@{", "-")
    normalized = re.sub(r"-+", "-", normalized).strip("./-")
    if normalized.endswith(".lock"):
        normalized = f"{normalized[:-5]}-lock"
    return normalized[:64].rstrip("./-") or "task"


def _branch_exists(repo: Path, branch: str) -> bool:
    completed = _run_git(
        repo,
        ["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        check=False,
    )
    return completed.returncode == 0


def next_available_branch(repo: Path, slug: str) -> str:
    stem = f"codex/{sanitize_branch_component(slug)}"
    branch = stem
    suffix = 2
    while _branch_exists(repo, branch):
        branch = f"{stem}-{suffix}"
        suffix += 1
    checked = _run_git(repo, ["check-ref-format", "--branch", branch], check=False)
    if checked.returncode != 0:
        raise GitError(f"Could not create a valid task branch from {slug!r}.")
    return branch


def plan_repository_workspace(
    request: str,
    *,
    repository: Path,
    root: Path,
    name: str | None = None,
    base: str | None = None,
    allow_dirty: bool = False,
    now: datetime | None = None,
) -> RepositoryPlan:
    if not request.strip():
        raise ValueError("The task request cannot be empty.")
    current_time = now or datetime.now().astimezone()
    info = inspect_repository(repository, base=base, allow_dirty=allow_dirty)
    task_slug = sanitize_slug(name or request, now=current_time)
    directory_slug = sanitize_slug(f"{info.root.name}-{task_slug}", now=current_time)
    date_parent = root.expanduser().resolve() / current_time.strftime("%Y-%m-%d")
    destination = next_available_path(date_parent, directory_slug)
    branch = next_available_branch(info.root, task_slug)
    return RepositoryPlan(info=info, task_dir=destination, branch=branch)


def _safe_remove_owned_task(task_dir: Path, date_parent: Path) -> None:
    if task_dir.exists() and task_dir.parent.resolve() == date_parent.resolve():
        shutil.rmtree(task_dir)


def create_repository_workspace(
    request: str,
    *,
    repository: Path,
    root: Path,
    name: str | None = None,
    base: str | None = None,
    allow_dirty: bool = False,
    guided: GuidedAnswers | None = None,
    now: datetime | None = None,
) -> RepositoryWorkspace:
    current_time = now or datetime.now().astimezone()
    plan = plan_repository_workspace(
        request,
        repository=repository,
        root=root,
        name=name,
        base=base,
        allow_dirty=allow_dirty,
        now=current_time,
    )
    resolved_root = root.expanduser().resolve()
    date_parent = plan.task_dir.parent
    date_parent.mkdir(parents=True, exist_ok=True)

    directory_slug = plan.task_dir.name
    task_dir = plan.task_dir
    while True:
        try:
            task_dir.mkdir()
            break
        except FileExistsError:
            task_dir = next_available_path(date_parent, directory_slug)

    workspace = task_dir / "workspace"
    branch = plan.branch
    task_contract = render_task(request, guided)
    manifest = new_manifest(
        root=resolved_root,
        task_dir=task_dir,
        title=(name or request.strip().splitlines()[0]).strip(),
        request=request.strip(),
        kind="worktree",
        workspace="workspace",
        now=current_time,
        source_repo=plan.info.root,
        base_ref=plan.info.base_ref,
        base_commit=plan.info.base_commit,
        branch=branch,
    )

    branch_created = False
    worktree_created = False
    try:
        (task_dir / "logs").mkdir()
        (task_dir / "TASK.md").write_text(task_contract, encoding="utf-8")
        save_manifest(task_dir, manifest)
        _run_git(
            plan.info.root,
            ["branch", "--no-track", branch, plan.info.base_commit],
        )
        branch_created = True
        _run_git(
            plan.info.root,
            [
                "worktree",
                "add",
                str(workspace),
                branch,
            ],
        )
        worktree_created = True
    except Exception as exc:
        cleanup_errors: list[str] = []
        if workspace.exists():
            removed = _run_git(
                plan.info.root,
                ["worktree", "remove", "--", str(workspace)],
                check=False,
            )
            if removed.returncode != 0:
                cleanup_errors.append(removed.stderr.strip() or "worktree removal failed")
        if branch_created and _branch_exists(plan.info.root, branch):
            branch_commit = _resolve_commit(plan.info.root, branch)
            if branch_commit == plan.info.base_commit and not workspace.exists():
                deleted = _run_git(
                    plan.info.root,
                    ["branch", "-d", "--", branch],
                    check=False,
                )
                if deleted.returncode != 0:
                    cleanup_errors.append(deleted.stderr.strip() or "branch deletion failed")
        branch_retained = branch_created and _branch_exists(plan.info.root, branch)
        if not workspace.exists() and not branch_retained:
            _safe_remove_owned_task(task_dir, date_parent)
        detail = f" Work was retained at {task_dir}." if task_dir.exists() else ""
        if cleanup_errors:
            detail += f" Cleanup warnings: {'; '.join(cleanup_errors)}"
        if isinstance(exc, GitError):
            raise GitError(f"Could not create repository worktree: {exc}.{detail}") from exc
        raise GitError(f"Could not prepare repository task: {exc}.{detail}") from exc

    if not worktree_created:
        raise GitError("Git did not create the requested worktree.")
    return RepositoryWorkspace(
        path=task_dir,
        workspace=workspace,
        task_id=manifest["id"],
        manifest=manifest,
        warnings=plan.info.warnings,
    )


def _ignored_files(workspace: Path) -> tuple[str, ...]:
    completed = _run_git(
        workspace,
        ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"],
    )
    return tuple(item for item in completed.stdout.split("\0") if item)


def _has_submodules(workspace: Path) -> bool:
    if not (workspace / ".gitmodules").is_file():
        return False
    completed = _run_git(workspace, ["submodule", "status", "--recursive"], check=False)
    return bool(completed.stdout.strip()) or completed.returncode != 0


def live_worktree_status(task_dir: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    workspace = workspace_path(task_dir, manifest)
    live: dict[str, Any] = {"workspace_exists": workspace.is_dir()}
    if manifest.get("kind") != "worktree" or not workspace.is_dir():
        return live
    try:
        changes = _working_tree_changes(workspace)
        ignored = _ignored_files(workspace)
        has_submodules = _has_submodules(workspace)
        live.update(
            {
                "branch": _current_branch(workspace),
                "changes": list(changes),
                "ignored_files": list(ignored),
                "has_submodules": has_submodules,
                "clean_for_removal": not changes and not ignored and not has_submodules,
            }
        )
    except GitError as exc:
        live["error"] = str(exc)
    return live


def finish_worktree(
    task_dir: Path,
    manifest: dict[str, Any],
    *,
    merged_into: str | None = None,
) -> FinishResult:
    source_value = manifest.get("source_repo")
    branch = manifest.get("branch")
    if not source_value or not branch:
        raise GitError("Task manifest does not contain repository lifecycle metadata.")
    source = Path(source_value).resolve()
    workspace = workspace_path(task_dir, manifest)

    if not workspace.exists() and not _branch_exists(source, branch):
        return FinishResult(outcome="finished", message="Task worktree is already cleaned up.")
    if not workspace.is_dir():
        raise GitError(f"Task worktree is missing but branch {branch!r} still exists: {workspace}")

    current = _current_branch(workspace)
    if current != branch:
        return FinishResult(
            outcome="refused",
            message=f"Worktree is on branch {current!r}, expected {branch!r}; nothing was removed.",
        )
    changes = _working_tree_changes(workspace)
    if changes:
        preview = ", ".join(changes[:5])
        return FinishResult(
            outcome="refused",
            message=f"Worktree has tracked or untracked changes ({preview}); nothing was removed.",
        )
    ignored = _ignored_files(workspace)
    if ignored:
        preview = ", ".join(ignored[:5])
        return FinishResult(
            outcome="refused",
            message=f"Worktree has ignored files ({preview}); nothing was removed.",
        )
    if _has_submodules(workspace):
        return FinishResult(
            outcome="refused",
            message=(
                "Worktree contains submodules; automatic cleanup is disabled to avoid data loss."
            ),
        )

    target = merged_into or manifest.get("base_ref")
    if not target:
        return FinishResult(
            outcome="refused",
            message="No merge target is recorded; pass --merged-into. Nothing was removed.",
        )
    _resolve_commit(source, target)
    merged = _run_git(
        source,
        ["merge-base", "--is-ancestor", branch, target],
        check=False,
    )
    if merged.returncode == 1:
        return FinishResult(
            outcome="refused",
            message=f"Branch {branch!r} is not merged into {target!r}; nothing was removed.",
            target=target,
        )
    if merged.returncode != 0:
        detail = merged.stderr.strip() or "merge ancestry check failed"
        raise GitError(detail)

    removed = _run_git(
        source,
        ["worktree", "remove", "--", str(workspace)],
        check=False,
    )
    if removed.returncode != 0:
        detail = removed.stderr.strip() or removed.stdout.strip()
        return FinishResult(
            outcome="refused",
            message=f"Git refused to remove the worktree: {detail}. Nothing was forced.",
            target=target,
        )

    deleted = _run_git(source, ["branch", "-d", "--", branch], check=False)
    if deleted.returncode != 0:
        detail = deleted.stderr.strip() or deleted.stdout.strip()
        return FinishResult(
            outcome="partial",
            message=(
                f"Worktree was removed, but branch {branch!r} remains: {detail}. "
                f"After reviewing it, run: git -C {source} branch -d -- {branch}"
            ),
            target=target,
        )
    return FinishResult(
        outcome="finished",
        message=f"Removed the clean worktree and merged branch {branch!r}.",
        target=target,
    )
