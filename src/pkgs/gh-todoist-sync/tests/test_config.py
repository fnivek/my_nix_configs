# Copyright 2026 Kevin French
"""Tests for configuration and token storage."""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING, Any

import pytest

from gh_todoist_sync.config import (
    DEFAULT_QUERIES,
    Config,
    ConfigError,
    config_from_dict,
    default_config_dir,
    load_config,
    load_token,
    save_config,
    save_token,
)
from tests.conftest import ASSIGNED, REVIEW

if TYPE_CHECKING:
    from pathlib import Path


def test_save_then_load_round_trips_every_field(tmp_path: Path) -> None:
    """What setup writes is exactly what sync reads."""
    config = Config(
        github_host="github.example.com",
        default_project="Work",
        use_projects=False,
        completed_lookback_days=7,
        queries=(REVIEW, ASSIGNED),
        repo_projects={"acme/robot": "Robot"},
        github_projects={"Sprint": "Board"},
        status_sections={"Blocked": "Blocked"},
    )
    path = tmp_path / "sub" / "config.toml"

    save_config(config, path)

    assert load_config(path) == config


def test_minimal_config_uses_defaults() -> None:
    """Only the host is required. Everything else has a working default."""
    config = config_from_dict({"github_host": "h"})

    assert config.queries == DEFAULT_QUERIES
    assert config.default_project is None
    assert config.completed_lookback_days == 30


def test_managed_labels_are_sync_label_plus_query_labels() -> None:
    """Only these labels may be removed by the sync. Every other label is the user's."""
    config = Config(github_host="h", queries=(REVIEW, ASSIGNED))

    labels = config.managed_labels

    assert labels == frozenset({"gh", "gh_review", "gh_assigned"})


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"github_host": ""},
        {"github_host": "h", "default_project": 3},
        {"github_host": "h", "completed_lookback_days": -1},
        {"github_host": "h", "completed_lookback_days": True},
        {"github_host": "h", "use_projects": "yes"},
        {"github_host": "h", "repo_projects": {"a/b": 1}},
        {"github_host": "h", "queries": ["not a table"]},
        {"github_host": "h", "queries": [{"name": "n", "search": "s"}]},
        {"github_host": "h", "queries": [{"name": "n", "search": "s", "title": "t", "labels": 1}]},
    ],
)
def test_invalid_config_raises_config_error(data: dict[str, Any]) -> None:
    """Every malformed field is rejected with ConfigError, never a KeyError deep in sync."""
    with pytest.raises(ConfigError):
        config_from_dict(data)


def test_load_config_missing_file_tells_user_to_run_setup(tmp_path: Path) -> None:
    """The first run before setup explains what to do."""
    with pytest.raises(ConfigError, match="setup"):
        load_config(tmp_path / "config.toml")


def test_load_config_invalid_toml_raises_config_error(tmp_path: Path) -> None:
    """A hand-edit typo is reported as a config problem."""
    path = tmp_path / "config.toml"
    path.write_text("github_host = ", encoding="utf-8")

    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(path)


def test_save_token_file_is_readable_only_by_owner(tmp_path: Path) -> None:
    """The secret is stored with mode 600."""
    path = save_token(tmp_path, " abc123 ")

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text(encoding="utf-8") == "abc123\n"


def test_save_token_tightens_existing_loose_file(tmp_path: Path) -> None:
    """A token file that was world readable becomes owner only when rewritten."""
    path = tmp_path / "todoist_token"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o644)

    save_token(tmp_path, "new")

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_load_token_environment_wins_over_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TODOIST_API_TOKEN overrides the file, for one-off runs."""
    save_token(tmp_path, "from-file")
    monkeypatch.setenv("TODOIST_API_TOKEN", "from-env")

    token = load_token(tmp_path)

    assert token == "from-env"


def test_load_token_reads_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the variable the token file is used."""
    monkeypatch.delenv("TODOIST_API_TOKEN", raising=False)
    save_token(tmp_path, "from-file")

    token = load_token(tmp_path)

    assert token == "from-file"


def test_load_token_missing_raises_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No token anywhere is a config error that points at setup."""
    monkeypatch.delenv("TODOIST_API_TOKEN", raising=False)

    with pytest.raises(ConfigError, match="setup"):
        load_token(tmp_path)


def test_load_token_blank_file_raises_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A blank token file is rejected rather than sent as an empty bearer token."""
    monkeypatch.delenv("TODOIST_API_TOKEN", raising=False)
    (tmp_path / "todoist_token").write_text("  \n", encoding="utf-8")

    with pytest.raises(ConfigError, match="empty"):
        load_token(tmp_path)


def test_default_config_dir_honours_xdg_config_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The config lives under XDG_CONFIG_HOME when set."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    directory = default_config_dir()

    assert directory == tmp_path / "gh-todoist-sync"
