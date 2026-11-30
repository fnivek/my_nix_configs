# Copyright 2026 Kevin French
"""Tests for the command line: the sync command and the interactive setup."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Any
from unittest import mock

import pytest
from click.testing import CliRunner

from gh_todoist_sync.cli import main
from gh_todoist_sync.config import Config, load_config, save_config, save_token
from gh_todoist_sync.github import GitHubClient, GitHubError, ProjectStatus
from gh_todoist_sync.todoist import TodoistClient
from tests.conftest import HOST, REVIEW, FakeTodoist, make_item

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import Result

ITEM = make_item(projects=(ProjectStatus("Sprint", "In Progress"),))


def _github(*, authenticated: bool = True, search: Any = None) -> mock.Mock:  # noqa: ANN401
    github = mock.create_autospec(GitHubClient, instance=True)
    github.host = HOST
    github.is_authenticated.return_value = authenticated
    github.search.side_effect = search if search is not None else lambda *_, **__: [ITEM]
    return github


def _invoke(
    config_dir: Path,
    args: list[str],
    *,
    github: mock.Mock,
    fake: FakeTodoist | None = None,
    user_input: str = "",
) -> Result:
    todoist = fake or FakeTodoist()
    obj = {
        "github_factory": lambda _host: github,
        "todoist_factory": lambda token: TodoistClient(token, client=todoist.client()),
    }
    return CliRunner().invoke(
        main,
        ["--config-dir", str(config_dir), *args],
        obj=obj,
        input=user_input,
    )


def _answers(*lines: str) -> str:
    """Return prompt answers, one per line."""
    return "\n".join(lines) + "\n"


@pytest.fixture(autouse=True)
def _no_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TODOIST_API_TOKEN", raising=False)


def test_setup_first_run_writes_mappings_and_token(tmp_path: Path) -> None:
    """A first setup saves the token and every mapping chosen."""
    answers = _answers(HOST, "tok", "1", "1", "1", "WIP")

    result = _invoke(tmp_path, ["setup"], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    config = load_config(tmp_path / "config.toml")
    assert config.github_host == HOST
    assert config.default_project == "Work"
    assert config.repo_projects == {"acme/robot": "Work"}
    assert config.github_projects == {"Sprint": "Work"}
    assert config.status_sections == {"In Progress": "WIP"}
    assert (tmp_path / "todoist_token").read_text(encoding="utf-8") == "tok\n"


def test_setup_rerun_with_enter_keeps_existing_answers(tmp_path: Path) -> None:
    """Pressing Enter at every prompt of a rerun leaves the config as it was."""
    existing = Config(
        github_host=HOST,
        default_project="Work",
        queries=(REVIEW,),
        repo_projects={"acme/robot": "Work"},
        github_projects={"Sprint": "Work"},
        status_sections={"In Progress": "Doing"},
    )
    save_config(existing, tmp_path / "config.toml")
    save_token(tmp_path, "tok")

    result = _invoke(tmp_path, ["setup"], github=_github(), user_input="\n" * 7)

    assert result.exit_code == 0, result.output
    assert load_config(tmp_path / "config.toml") == existing


def test_setup_skipping_a_repo_removes_its_mapping(tmp_path: Path) -> None:
    """Answer 0 drops a mapping, so tasks fall back to the default project."""
    answers = _answers(HOST, "tok", "1", "0", "0", "-")

    result = _invoke(tmp_path, ["setup"], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    config = load_config(tmp_path / "config.toml")
    assert config.repo_projects == {}
    assert config.status_sections == {}


def test_setup_without_gh_login_and_declined_exits_with_login_command(tmp_path: Path) -> None:
    """Setup never stores GitHub credentials itself: it points at gh auth login."""
    result = _invoke(
        tmp_path,
        ["setup"],
        github=_github(authenticated=False),
        user_input=f"{HOST}\nn\n",
    )

    assert result.exit_code == 1
    assert f"gh auth login --hostname {HOST} --scopes read:project" in result.output


def test_setup_runs_gh_login_when_accepted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Accepting the prompt runs gh's own interactive login with the needed scope."""
    run = mock.Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr("gh_todoist_sync.cli.subprocess.run", run)
    github = _github()
    github.is_authenticated.side_effect = [False, True]
    answers = _answers(HOST, "y", "tok", "1", "1", "1", "WIP")

    result = _invoke(tmp_path, ["setup"], github=github, user_input=answers)

    assert result.exit_code == 0, result.output
    run.assert_called_once_with(
        ["gh", "auth", "login", "--hostname", HOST, "--scopes", "read:project"],
        check=False,
    )


def test_setup_failed_gh_login_exits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A login that still fails stops setup instead of writing a broken config."""
    monkeypatch.setattr(
        "gh_todoist_sync.cli.subprocess.run",
        mock.Mock(return_value=subprocess.CompletedProcess([], 1)),
    )

    result = _invoke(
        tmp_path,
        ["setup"],
        github=_github(authenticated=False),
        user_input=f"{HOST}\ny\n",
    )

    assert result.exit_code == 1
    assert "did not succeed" in result.output
    assert not (tmp_path / "config.toml").exists()


def test_setup_server_without_projects_turns_projects_off(tmp_path: Path) -> None:
    """An old server rejecting projectItems can still be used, without sections."""
    search = [GitHubError("Field 'projectItems' doesn't exist"), [ITEM], [ITEM], [ITEM]]
    answers = _answers(HOST, "tok", "y", "1", "1", "1", "-")

    result = _invoke(tmp_path, ["setup"], github=_github(search=search), user_input=answers)

    assert result.exit_code == 0, result.output
    assert load_config(tmp_path / "config.toml").use_projects is False


def test_setup_projects_failure_declined_exits(tmp_path: Path) -> None:
    """Declining the fallback stops setup with the GitHub error."""
    search = [GitHubError("Field 'projectItems' doesn't exist")]
    answers = _answers(HOST, "tok", "n")

    result = _invoke(tmp_path, ["setup"], github=_github(search=search), user_input=answers)

    assert result.exit_code == 1
    assert "projectItems" in result.output


def test_setup_invalid_existing_config_exits(tmp_path: Path) -> None:
    """A broken config is reported, not silently overwritten."""
    (tmp_path / "config.toml").write_text("github_host = 3\n", encoding="utf-8")

    result = _invoke(tmp_path, ["setup"], github=_github())

    assert result.exit_code == 1
    assert "github_host" in result.output


def test_sync_before_setup_exits_with_hint(tmp_path: Path) -> None:
    """The timer firing before setup fails with a clear message and exit code 1."""
    result = _invoke(tmp_path, ["sync"], github=_github())

    assert result.exit_code == 1
    assert "setup" in result.output


def test_sync_dry_run_prints_plan_and_sends_nothing(tmp_path: Path) -> None:
    """--dry-run lists the changes and makes no write request."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / "config.toml")
    save_token(tmp_path, "tok")
    fake = FakeTodoist()

    result = _invoke(tmp_path, ["sync", "--dry-run"], github=_github(), fake=fake)

    assert result.exit_code == 0, result.output
    assert "[dry run] create: Review acme/robot #5 Fix motor" in result.output
    assert fake.sync_commands() == []


def test_sync_applies_plan(tmp_path: Path) -> None:
    """A normal run sends the create to Todoist."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / "config.toml")
    save_token(tmp_path, "tok")
    fake = FakeTodoist()

    result = _invoke(tmp_path, ["sync"], github=_github(), fake=fake)

    assert result.exit_code == 0, result.output
    assert [c["type"] for c in fake.sync_commands()] == ["item_add"]
    assert "1 change(s)" in result.output


def test_sync_github_failure_exits_non_zero(tmp_path: Path) -> None:
    """A GitHub failure gives exit code 1 so systemd marks the run failed."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / "config.toml")
    save_token(tmp_path, "tok")

    result = _invoke(tmp_path, ["sync"], github=_github(search=[GitHubError("HTTP 502")]))

    assert result.exit_code == 1
    assert "HTTP 502" in result.output
