"""Tests for the hooks during history rewrites (amend, reword, rebase).

These run real ``git`` commands in a scratch repository with the
prepare-commit-msg and post-commit hooks installed, because which hooks git
runs, and with which arguments, differs between ``commit``, ``commit --amend``
and the rebase machinery.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import ai_prompt_auto_commit
from ai_prompt_auto_commit.common import COMMITTED_DIRECTORY, PROMPTS_DIRECTORY

PACKAGE_PARENT = Path(ai_prompt_auto_commit.__file__).resolve().parent.parent

HOOKS = {
    "prepare-commit-msg": "ai_prompt_auto_commit.append",
    "post-commit": "ai_prompt_auto_commit.archive",
}


def _git(repo: Path, *args: str, editor: str = "true", sequence_editor: str = "true") -> str:
    env = {
        **os.environ,
        "GIT_EDITOR": editor,
        "GIT_SEQUENCE_EDITOR": sequence_editor,
        "PYTHONPATH": str(PACKAGE_PARENT),
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    for name in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_REFLOG_ACTION",
        "PRE_COMMIT_COMMIT_MSG_SOURCE",
    ):
        env.pop(name, None)
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout


@pytest.fixture()
def git_repo(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    """A real git repository with the prompt hooks installed.

    Indirect parameter "pre-commit" installs the hooks the way pre-commit runs
    them: the commit source in PRE_COMMIT_COMMIT_MSG_SOURCE, not as an argument.
    """
    style = getattr(request, "param", "git")
    repo = tmp_path / "git-repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "commit.gpgsign", "false")
    hooks_dir = repo / ".git" / "hooks"
    for hook, module in HOOKS.items():
        script = hooks_dir / hook
        if style == "pre-commit" and hook == "prepare-commit-msg":
            run = 'PRE_COMMIT_COMMIT_MSG_SOURCE="$2" exec'
            args = '"$1"'
        else:
            run = "exec"
            args = '"$@"'
        script.write_text(
            "#!/bin/sh\n"
            f'{run} "{sys.executable}" -c '
            f"'import sys; sys.argv[0] = \"{hook}\"; "
            f"from {module} import main; main()' {args}\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
    (repo / ".gitignore").write_text(f"/{PROMPTS_DIRECTORY}/\n", encoding="utf-8")
    (repo / PROMPTS_DIRECTORY).mkdir()
    return repo


def _prompt(repo: Path, stamp: str, text: str) -> Path:
    path = repo / PROMPTS_DIRECTORY / f"2026-12-22T{stamp}_claude-opus-5-5.txt"
    path.write_text(text + "\n", encoding="utf-8")
    return path


def _commit_file(repo: Path, name: str, subject: str) -> None:
    (repo / name).write_text(subject + "\n", encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", subject)


def _message(repo: Path, rev: str = "HEAD") -> str:
    return _git(repo, "log", "-1", "--format=%B", rev)


def _pending(repo: Path) -> list[str]:
    return sorted(p.name for p in (repo / PROMPTS_DIRECTORY).glob("*.txt"))


def _three_commits(repo: Path) -> None:
    _prompt(repo, "10-00-00", "write the parser")
    _commit_file(repo, "a", "add parser")
    _prompt(repo, "10-10-00", "document the parser")
    _commit_file(repo, "b", "add docs")
    _prompt(repo, "10-20-00", "add a test")
    _commit_file(repo, "c", "add test")


def test_normal_commit_still_records_prompts(git_repo: Path) -> None:
    """Skipping rewrites must not cost ordinary commits their audit trail: a new
    commit still gets the pending prompt and archives it.
    """
    _prompt(git_repo, "10-00-00", "write the parser")
    _commit_file(git_repo, "a", "add parser")
    assert "claude-opus-5-5: write the parser" in _message(git_repo)
    assert _pending(git_repo) == []
    assert len(list((git_repo / COMMITTED_DIRECTORY).iterdir())) == 1


@pytest.mark.parametrize("git_repo", ["git", "pre-commit"], indirect=True)
def test_amend_does_not_append_or_archive(git_repo: Path) -> None:
    """An amend reuses a message that already carries its prompts; a prompt that
    arrived since (e.g. "reword that") must neither be added to the already
    reviewed message nor be archived under a commit that does not mention it.
    """
    _prompt(git_repo, "10-00-00", "write the parser")
    _commit_file(git_repo, "a", "add parser")
    before = _message(git_repo)
    _prompt(git_repo, "10-30-00", "fix the typo in the last commit message")
    _git(git_repo, "commit", "-q", "--amend", "--no-edit")
    assert _message(git_repo) == before
    assert _pending(git_repo) == ["2026-12-22T10-30-00_claude-opus-5-5.txt"]


@pytest.mark.xfail(
    strict=True,
    reason="git passes the source 'message' for `commit --amend -m/-F`, the same "
    "as for a new commit, so the hook cannot tell the two apart",
)
def test_amend_with_new_message_does_not_append(git_repo: Path) -> None:
    """Rewording through ``commit --amend -m`` replaces the message by hand; the hook
    should not glue the pending prompts to it behind the author's back.  Kept as a
    known gap: it starts passing if git ever exposes the amend to the hook.
    """
    _prompt(git_repo, "10-00-00", "write the parser")
    _commit_file(git_repo, "a", "add parser")
    _prompt(git_repo, "10-30-00", "reword the commit")
    _git(git_repo, "commit", "-q", "--amend", "-m", "feat: add parser")
    assert _message(git_repo) == "feat: add parser\n\n"
    assert _pending(git_repo) == ["2026-12-22T10-30-00_claude-opus-5-5.txt"]


def test_interactive_reword_keeps_messages(git_repo: Path) -> None:
    """Rewording one commit in an interactive rebase must leave every commit message
    as it was, rather than adding the pending prompts to each replayed commit.
    """
    _three_commits(git_repo)
    before = [_message(git_repo, f"HEAD~{n}") for n in range(3)]
    _prompt(git_repo, "10-40-00", "reword the middle commit")
    _git(git_repo, "rebase", "-q", "-i", "HEAD~2", sequence_editor="sed -i 1s/^pick/reword/")
    assert [_message(git_repo, f"HEAD~{n}") for n in range(3)] == before
    assert _pending(git_repo) == ["2026-12-22T10-40-00_claude-opus-5-5.txt"]


def test_rebase_keeps_messages(git_repo: Path) -> None:
    """A plain rebase replays existing commits; pending prompts must stay pending
    instead of being appended to (and archived under) a replayed commit.
    """
    _three_commits(git_repo)
    before = [_message(git_repo, f"HEAD~{n}") for n in range(3)]
    _prompt(git_repo, "10-40-00", "rebase onto main")
    _git(git_repo, "rebase", "-q", "--force-rebase", "HEAD~2")
    assert [_message(git_repo, f"HEAD~{n}") for n in range(3)] == before
    assert _pending(git_repo) == ["2026-12-22T10-40-00_claude-opus-5-5.txt"]


def test_commit_after_skipped_amend_records_prompt(git_repo: Path) -> None:
    """A prompt held back during an amend must still reach the next ordinary commit,
    so skipping a rewrite delays the record instead of losing it.
    """
    _prompt(git_repo, "10-00-00", "write the parser")
    _commit_file(git_repo, "a", "add parser")
    _prompt(git_repo, "10-30-00", "now add the docs")
    _git(git_repo, "commit", "-q", "--amend", "--no-edit")
    _commit_file(git_repo, "b", "add docs")
    assert "claude-opus-5-5: now add the docs" in _message(git_repo)
    assert _pending(git_repo) == []


def test_commit_after_aborted_amend_is_archived(git_repo: Path) -> None:
    """An amend that is skipped and then aborted must not make the next ordinary
    commit skip archiving, or its prompts would be recorded twice.
    """
    _prompt(git_repo, "10-00-00", "write the parser")
    _commit_file(git_repo, "a", "add parser")
    _prompt(git_repo, "10-30-00", "now add the docs")
    with pytest.raises(subprocess.CalledProcessError):
        _git(git_repo, "commit", "-q", "--amend", editor="sh -c ': > \"$1\"' -")
    _commit_file(git_repo, "b", "add docs")
    assert "claude-opus-5-5: now add the docs" in _message(git_repo)
    assert _pending(git_repo) == []
