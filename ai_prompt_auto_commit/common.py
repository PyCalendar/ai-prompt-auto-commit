"""Shared constants and helpers used across all hooks."""

from __future__ import annotations

import subprocess
from pathlib import Path

PROMPTS_DIRECTORY = ".prompts"
COMMITTED_DIRECTORY = f"{PROMPTS_DIRECTORY}/committed"

# Left in the git directory by prepare-commit-msg when it skipped a commit, so
# that post-commit leaves the pending prompts for the next commit.
SKIPPED_MARKER = "ai-prompts-skipped"

# Present in the git directory while a rebase replays commits.
REBASE_DIRECTORIES = ("rebase-merge", "rebase-apply")


def _repo_root() -> Path:
    return Path(
        subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"], text=True
        ).strip()
    )


def _git_dir() -> Path | None:
    """Return the git directory of the current worktree, or None outside git."""
    try:
        out = subprocess.run(
            ["git", "-C", str(_repo_root()), "rev-parse", "--absolute-git-dir"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return Path(out) if out else None


def rebase_in_progress(git_dir: Path) -> bool:
    """Return True while a rebase replays existing commits."""
    return any((git_dir / name).is_dir() for name in REBASE_DIRECTORIES)


FILE_ENDINGS = [".md", ".txt"]

def get_prompt_files() -> list[Path]:
    """Return a list of pending prompt files."""
    repo_root = _repo_root()
    prompts_dir = repo_root / PROMPTS_DIRECTORY
    result = []
    for ending in FILE_ENDINGS:
        result.extend(prompts_dir.glob(f"*{ending}"))
    # By write time, not by name: a sequence-numbered "<ts>-001_<model>" sorts
    # before the plain "<ts>_<model>" it followed, because '-' < '_'.
    return sorted(result, key=lambda p: (p.stat().st_mtime_ns, p.name))
