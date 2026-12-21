"""prepare-commit-msg hook: append pending prompts to the commit message."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import common
from .common import SKIPPED_MARKER, get_prompt_files, rebase_in_progress

# The commit-source argument git passes when the message comes from an
# existing commit: `commit --amend`, `-c` and `-C`.
REUSED_MESSAGE_SOURCE = "commit"


def append_to_commit_msg(commit_msg_file: Path, source: str | None = None) -> int:
    """Append all pending prompt files to the commit message.

    *source* is git's second prepare-commit-msg argument.  Amends and rebases
    rewrite commits whose messages already carry their prompts, so the hook
    leaves the message alone and marks the commit for post-commit, which then
    keeps the pending prompts for the next new commit.
    """
    repo_root = common._repo_root()
    skip = source == REUSED_MESSAGE_SOURCE
    git_dir = common._git_dir()
    if git_dir is not None:
        marker = git_dir / SKIPPED_MARKER
        marker.unlink(missing_ok=True)  # left over from an aborted commit
        skip = skip or rebase_in_progress(git_dir)
        if skip:
            marker.touch()
    if skip:
        return 0

    pending = get_prompt_files()
    if not pending:
        return 0

    lines: list[str] = ["\nAI Prompts:\n"]
    for filepath in pending:
        stem = filepath.stem
        model = stem.split("_", 1)[1] if "_" in stem else stem
        raw = filepath.read_text(encoding="utf-8")
        content = " ".join(raw.splitlines()).rstrip()
        content = content.replace(str(repo_root) + "/", "./")
        lines.append(f"{model}: {content}\n")

    with commit_msg_file.open("a", encoding="utf-8") as fh:
        fh.writelines(lines)
    return 0


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: append-ai-prompts <commit-msg-file>", file=sys.stderr)
        sys.exit(1)
    # Git passes the commit source as the second argument; pre-commit passes
    # only the message file and exports the source instead.
    if len(sys.argv) > 2:
        source: str | None = sys.argv[2]
    else:
        source = os.environ.get("PRE_COMMIT_COMMIT_MSG_SOURCE")
    sys.exit(append_to_commit_msg(Path(sys.argv[1]), source))
