"""post-commit hook: archive pending prompts into .prompts/committed/."""

from __future__ import annotations

import subprocess
import sys

from . import common
from .common import (
    COMMITTED_DIRECTORY,
    SKIPPED_MARKER,
    get_prompt_files,
    rebase_in_progress,
)


def archive() -> int:
    """Move pending prompts to .prompts/committed/<name>_<hash>.md.

    Does nothing after a commit that prepare-commit-msg skipped (an amend or
    a rebase), since that commit's message does not list the pending prompts.
    """
    repo_root = common._repo_root()
    git_dir = common._git_dir()
    if git_dir is not None:
        marker = git_dir / SKIPPED_MARKER
        if marker.exists():
            marker.unlink()
            return 0
        if rebase_in_progress(git_dir):
            return 0
    committed_dir = repo_root / COMMITTED_DIRECTORY

    pending = get_prompt_files()
    if not pending:
        return 0

    commit_hash = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True
    ).strip()
    committed_dir.mkdir(parents=True, exist_ok=True)

    for filepath in pending:
        dest = committed_dir / f"{filepath.stem}_{commit_hash}{filepath.suffix}"
        filepath.rename(dest)
    return 0


def main() -> None:
    sys.exit(archive())
