from __future__ import annotations

from pathlib import Path

import pytest

import ai_prompt_auto_commit.common as common
from ai_prompt_auto_commit.common import PROMPTS_DIRECTORY
from ai_prompt_auto_commit.prepare_repository import prepare_repository


@pytest.fixture(autouse=True)
def _isolate_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a surrounding git hook's environment out of the tests.

    Run from a hook, GIT_DIR would point the hooks' git lookups at the real
    repository, and an inherited commit source would change their decisions.
    """
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "PRE_COMMIT_COMMIT_MSG_SOURCE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Temporary directory acting as the git repo root."""
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    monkeypatch.setattr(common, "_repo_root", lambda: repo)
    prepare_repository()
    return repo


@pytest.fixture()
def prompts_dir(repo: Path) -> Path:
    return repo / PROMPTS_DIRECTORY


@pytest.fixture()
def committed_dir(prompts_dir: Path) -> Path:
    d = prompts_dir / "committed"
    d.mkdir(exist_ok=True)
    return d
