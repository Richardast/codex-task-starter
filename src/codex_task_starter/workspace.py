"""Workspace naming, rendering, and creation."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .manifest import new_manifest, save_manifest

MAX_SLUG_LENGTH = 48
WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}

TASK_PROMPT = (
    "Complete the task contract below end-to-end. Inspect the environment before changing it, "
    "follow any repository AGENTS.md instructions, make reasonable assumptions for non-critical "
    "details, preserve unrelated work, run relevant checks, and summarize the result. Do not "
    "commit, merge, or push unless the user explicitly asks."
)


@dataclass(frozen=True, slots=True)
class GuidedAnswers:
    goal: str = ""
    materials: str = ""
    acceptance: str = ""


@dataclass(frozen=True, slots=True)
class WorkspaceResult:
    path: Path
    slug: str
    task_id: str
    manifest: dict[str, Any]
    warnings: tuple[str, ...]


def default_root(home: Path | None = None) -> Path:
    """Return the default directory used for generated tasks."""

    return (home or Path.home()) / "Documents" / "Codex"


def sanitize_slug(value: str, *, now: datetime | None = None) -> str:
    """Turn user-provided text into a short cross-platform directory name."""

    current_time = now or datetime.now().astimezone()
    normalized = unicodedata.normalize("NFKC", value).strip().lower()
    normalized = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", normalized)
    normalized = re.sub(r"\s+", "-", normalized)
    normalized = re.sub(r"-+", "-", normalized).strip(" .-_")
    if len(normalized) > MAX_SLUG_LENGTH:
        shortened = normalized[:MAX_SLUG_LENGTH].rstrip(" .-_")
        word_boundary = shortened.rpartition("-")[0]
        normalized = word_boundary if len(word_boundary) >= 16 else shortened

    if not normalized:
        normalized = f"task-{current_time:%H%M%S}"

    windows_stem = normalized.split(".", maxsplit=1)[0].upper()
    if windows_stem in WINDOWS_RESERVED_NAMES:
        normalized = f"task-{normalized}"

    return normalized[:MAX_SLUG_LENGTH].rstrip(" .-_")


def next_available_path(parent: Path, slug: str) -> Path:
    """Return a non-existing destination without mutating the filesystem."""

    candidate = parent / slug
    suffix = 2
    while candidate.exists():
        candidate = parent / f"{slug}-{suffix}"
        suffix += 1
    return candidate


def _quote_markdown(value: str) -> str:
    lines = value.strip().splitlines() or [""]
    return "\n".join(f"> {line}" if line else ">" for line in lines)


def render_task(request: str, guided: GuidedAnswers | None = None) -> str:
    """Render the task contract that Codex will read."""

    sections = ["# Task", "", "## Request", "", _quote_markdown(request)]
    if guided:
        if guided.goal.strip():
            sections.extend(["", "## Goal", "", _quote_markdown(guided.goal)])
        if guided.materials.strip():
            sections.extend(["", "## Existing materials", "", _quote_markdown(guided.materials)])
        if guided.acceptance.strip():
            sections.extend(["", "## Acceptance criteria", "", _quote_markdown(guided.acceptance)])

    sections.extend(
        [
            "",
            "## Definition of done",
            "",
            "- Inspect the current workspace and identify relevant constraints.",
            "- Implement the request completely, using reasonable assumptions for minor gaps.",
            "- Run checks or tests appropriate to the change.",
            "- Summarize the outcome, verification, and any remaining limitations.",
            "",
        ]
    )
    return "\n".join(sections)


def render_codex_prompt(task_contract: str) -> str:
    """Render the stdin prompt used for a Codex CLI run."""

    return f"{TASK_PROMPT}\n\n--- TASK CONTRACT ---\n\n{task_contract.rstrip()}\n"


def render_agents() -> str:
    """Render durable instructions for the generated workspace."""

    return """# Working agreement

- Read `TASK.md` before making changes.
- Communicate in the same language as the original request unless asked otherwise.
- Inspect the environment before editing and preserve unrelated user changes.
- Prefer safe, reversible operations and the least permissions needed.
- Complete the task end-to-end when possible instead of stopping at a scaffold.
- Run relevant tests or checks and report concrete results.
- Put temporary analysis in `work/` and user-facing deliverables in `outputs/`.
"""


def render_gitignore() -> str:
    return """# Task scratch data
work/*
!work/.gitkeep

# Codex run logs
logs/*
!logs/.gitkeep

# Python
__pycache__/
*.py[cod]
.venv/

# Platform files
.DS_Store
Thumbs.db
Desktop.ini
"""


def _initialize_git(path: Path) -> str | None:
    git = shutil.which("git")
    if not git:
        return "Git was not found; the task workspace was created without git init."

    try:
        completed = subprocess.run(
            [git, "init", "--quiet"],
            cwd=path,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as exc:
        return f"git init could not start: {exc}"

    if completed.returncode != 0:
        detail = completed.stderr.strip() or f"exit code {completed.returncode}"
        return f"git init failed: {detail}"
    return None


def create_workspace(
    request: str,
    *,
    root: Path,
    name: str | None = None,
    guided: GuidedAnswers | None = None,
    now: datetime | None = None,
    initialize_git: bool = True,
) -> WorkspaceResult:
    """Create a task workspace without overwriting an existing directory."""

    if not request.strip():
        raise ValueError("The task request cannot be empty.")

    current_time = now or datetime.now().astimezone()
    slug = sanitize_slug(name or request, now=current_time)
    date_parent = (root / current_time.strftime("%Y-%m-%d")).expanduser().resolve()
    date_parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".codex-start-", dir=date_parent))
    warnings: list[str] = []

    try:
        (temporary / "TASK.md").write_text(render_task(request, guided), encoding="utf-8")
        (temporary / "AGENTS.md").write_text(render_agents(), encoding="utf-8")
        (temporary / ".gitignore").write_text(render_gitignore(), encoding="utf-8")

        for directory in ("inputs", "work", "outputs", "logs"):
            target = temporary / directory
            target.mkdir()
            (target / ".gitkeep").write_text("", encoding="utf-8")

        if initialize_git:
            warning = _initialize_git(temporary)
            if warning:
                warnings.append(warning)

        while True:
            destination = next_available_path(date_parent, slug)
            manifest = new_manifest(
                root=root.expanduser().resolve(),
                task_dir=destination,
                title=(name or request.strip().splitlines()[0]).strip(),
                request=request.strip(),
                kind="standalone",
                workspace=".",
                now=current_time,
            )
            save_manifest(temporary, manifest)
            try:
                temporary.rename(destination)
                break
            except FileExistsError:
                continue
            except OSError:
                if destination.exists():
                    continue
                raise
    except Exception:
        if temporary.exists() and temporary.parent == date_parent:
            shutil.rmtree(temporary)
        raise

    return WorkspaceResult(
        path=destination,
        slug=destination.name,
        task_id=manifest["id"],
        manifest=manifest,
        warnings=tuple(warnings),
    )
