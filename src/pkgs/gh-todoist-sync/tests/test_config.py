# Copyright 2026 Kevin French
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Tests for configuration and token storage."""

from __future__ import annotations

import stat
from typing import Any, TYPE_CHECKING

from gh_todoist_sync.config import (
    Config,
    config_from_dict,
    ConfigError,
    default_config_dir,
    DEFAULT_QUERIES,
    load_config,
    load_token,
    QueryConfig,
    save_config,
    save_token,
)
import pytest
from tests.conftest import ASSIGNED, REVIEW

if TYPE_CHECKING:
    from pathlib import Path


def test_save_then_load_round_trips_every_field(tmp_path: Path) -> None:
    """What setup writes is exactly what sync reads."""
    config = Config(
        github_host='github.example.com',
        default_project='Work',
        use_projects=False,
        completed_lookback_days=7,
        queries=(REVIEW, ASSIGNED),
        repo_projects={'acme/robot': 'Robot'},
        github_projects={'Sprint': 'Board'},
        status_sections={'Blocked': 'Blocked'},
    )
    path = tmp_path / 'sub' / 'config.toml'

    save_config(config, path)

    assert load_config(path) == config


def test_minimal_config_uses_defaults() -> None:
    """Only the host is required. Everything else has a working default."""
    config = config_from_dict({'github_host': 'h'})

    assert config.queries == DEFAULT_QUERIES
    assert config.default_project is None
    assert config.completed_lookback_days == 0


def test_managed_labels_are_sync_label_plus_query_labels() -> None:
    """Only these labels may be removed by the sync. Every other label is the user's."""
    config = Config(github_host='h', queries=(REVIEW, ASSIGNED))

    labels = config.managed_labels

    assert labels == frozenset({'gh', 'gh_review', 'gh_assigned'})


@pytest.mark.parametrize(
    'data',
    [
        {},
        {'github_host': ''},
        {'github_host': 'h', 'default_project': 3},
        {'github_host': 'h', 'completed_lookback_days': -1},
        {'github_host': 'h', 'completed_lookback_days': True},
        {'github_host': 'h', 'completed_lookback_days': 90},
        {'github_host': 'h', 'use_projects': 'yes'},
        {'github_host': 'h', 'repo_projects': {'a/b': 1}},
        {'github_host': 'h', 'queries': ['not a table']},
        {'github_host': 'h', 'queries': [{'name': 'n', 'search': 's'}]},
        {'github_host': 'h', 'queries': [{'name': 'n', 'search': 's', 'title': 't', 'labels': 1}]},
    ],
)
def test_invalid_config_raises_config_error(data: dict[str, Any]) -> None:
    """Every malformed field is rejected with ConfigError, never a KeyError deep in sync."""
    with pytest.raises(ConfigError):
        config_from_dict(data)


def test_load_config_missing_file_tells_user_to_run_setup(tmp_path: Path) -> None:
    """The first run before setup explains what to do."""
    with pytest.raises(ConfigError, match='setup'):
        load_config(tmp_path / 'config.toml')


def test_load_config_unreadable_path_raises_config_error(tmp_path: Path) -> None:
    """A path that cannot be read (here a directory) is a config error, not a traceback."""
    path = tmp_path / 'config.toml'
    path.mkdir()

    with pytest.raises(ConfigError, match='Cannot read'):
        load_config(path)


def test_load_config_invalid_toml_raises_config_error(tmp_path: Path) -> None:
    """A hand-edit typo is reported as a config problem."""
    path = tmp_path / 'config.toml'
    path.write_text('github_host = ', encoding='utf-8')

    with pytest.raises(ConfigError, match='not valid TOML'):
        load_config(path)


def test_save_token_file_is_readable_only_by_owner(tmp_path: Path) -> None:
    """The secret is stored with mode 600."""
    path = save_token(tmp_path, ' abc123 ')

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text(encoding='utf-8') == 'abc123\n'


def test_save_token_tightens_existing_loose_file(tmp_path: Path) -> None:
    """A token file that was world readable becomes owner only when rewritten."""
    path = tmp_path / 'todoist_token'
    path.write_text('old', encoding='utf-8')
    path.chmod(0o644)

    save_token(tmp_path, 'new')

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_load_token_environment_wins_over_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TODOIST_API_TOKEN overrides the file, for one-off runs."""
    save_token(tmp_path, 'from-file')
    monkeypatch.setenv('TODOIST_API_TOKEN', 'from-env')

    token = load_token(tmp_path)

    assert token == 'from-env'


def test_load_token_reads_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the variable the token file is used."""
    monkeypatch.delenv('TODOIST_API_TOKEN', raising=False)
    save_token(tmp_path, 'from-file')

    token = load_token(tmp_path)

    assert token == 'from-file'


def test_load_token_missing_raises_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No token anywhere is a config error that points at setup."""
    monkeypatch.delenv('TODOIST_API_TOKEN', raising=False)

    with pytest.raises(ConfigError, match='setup'):
        load_token(tmp_path)


def test_load_token_blank_file_raises_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A blank token file is rejected rather than sent as an empty bearer token."""
    monkeypatch.delenv('TODOIST_API_TOKEN', raising=False)
    (tmp_path / 'todoist_token').write_text('  \n', encoding='utf-8')

    with pytest.raises(ConfigError, match='empty'):
        load_token(tmp_path)


def test_default_config_dir_honours_xdg_config_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The config lives under XDG_CONFIG_HOME when set."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))

    directory = default_config_dir()

    assert directory == tmp_path / 'gh-todoist-sync'


GATED_REVIEW = QueryConfig(
    name='review',
    search='review-requested:@me',
    title='t',
    status_sections={'In Review': 'WIP', '*': 'Blocked'},
)
MINE = QueryConfig(
    name='authored',
    search='author:@me',
    title='t',
    status_sections={'In Review': 'Blocked'},
)
GLOBAL_SECTIONS = {'Backlog': 'Backlog', 'In Progress': 'WIP', 'Blocked': 'Blocked'}


@pytest.mark.parametrize(
    ('query', 'status', 'expected'),
    [
        (GATED_REVIEW, 'In Review', 'WIP'),
        (GATED_REVIEW, 'In Progress', 'Blocked'),
        (GATED_REVIEW, 'Backlog', 'Blocked'),
        (GATED_REVIEW, None, 'Blocked'),
        (MINE, 'In Review', 'Blocked'),
        (MINE, 'In Progress', 'WIP'),
        (MINE, 'Backlog', 'Backlog'),
        (MINE, 'Done', None),
        (MINE, None, None),
    ],
)
def test_section_for_query_table_then_query_star_then_global(
    query: QueryConfig,
    status: str | None,
    expected: str | None,
) -> None:
    """Reviews are blocked until In Review; your own work in review is blocked on others."""
    config = Config(github_host='h', status_sections=GLOBAL_SECTIONS)

    section = config.section_for(query, status)

    assert section == expected


@pytest.mark.parametrize(('status', 'expected'), [('Backlog', 'Backlog'), (None, 'Inbox-ish')])
def test_section_for_global_star_catches_unmapped_status(
    status: str | None,
    expected: str,
) -> None:
    """A global '*' is the last fallback, after every exact match."""
    config = Config(github_host='h', status_sections={'Backlog': 'Backlog', '*': 'Inbox-ish'})

    section = config.section_for(MINE, status)

    assert section == expected


def test_default_queries_put_narrow_searches_before_broad_ones() -> None:
    """First match wins, so 'you are holding it up' searches must come first."""
    names = [query.name for query in DEFAULT_QUERIES]

    assert names == [
        'changes_requested',
        'ci_failing',
        'approved',
        'drafts',
        'review',
        'assigned',
        'authored',
        'no_project',
    ]


@pytest.mark.parametrize(
    ('name', 'qualifier'),
    [
        ('changes_requested', 'review:changes_requested'),
        ('ci_failing', 'status:failure'),
        ('approved', 'review:approved'),
        ('review', 'review-requested:@me'),
        ('drafts', 'draft:true'),
        ('assigned', 'assignee:@me'),
        ('authored', 'author:@me'),
        ('no_project', 'no:project'),
    ],
)
def test_default_queries_use_github_qualifiers(name: str, qualifier: str) -> None:
    """Each built-in search carries the GitHub qualifier that defines it."""
    query = next(query for query in DEFAULT_QUERIES if query.name == name)

    assert qualifier in query.search.split()


def test_default_review_query_is_blocked_unless_in_review_or_on_no_board() -> None:
    """The built-in review search encodes the review gate, with no board meaning ready."""
    review = next(query for query in DEFAULT_QUERIES if query.name == 'review')

    assert review.status_sections == {'In Review': 'WIP', '(no status)': 'WIP', '*': 'Blocked'}


def test_default_no_project_query_waits_in_backlog() -> None:
    """Items on no board get a triage task in Backlog."""
    query = next(query for query in DEFAULT_QUERIES if query.name == 'no_project')
    config = Config(github_host='h')

    section = config.section_for(query, None)

    assert section == 'Backlog'


def test_query_status_sections_round_trip(tmp_path: Path) -> None:
    """Per-search tables, '*' included, survive save and load."""
    config = Config(github_host='h', queries=(GATED_REVIEW, MINE))
    path = tmp_path / 'config.toml'

    save_config(config, path)

    assert load_config(path).queries == (GATED_REVIEW, MINE)


def test_query_status_sections_wrong_type_raises_config_error() -> None:
    """A per-search table of non-strings is rejected with the search's position."""
    data = {
        'github_host': 'h',
        'queries': [{'name': 'n', 'search': 's', 'title': 't', 'status_sections': {'x': 1}}],
    }

    with pytest.raises(ConfigError, match=r'queries\[0\]'):
        config_from_dict(data)


NO_BOARD_REVIEW = QueryConfig(
    name='review',
    search='review-requested:@me',
    title='t',
    status_sections={'In review': 'WIP', '(no status)': 'WIP', '*': 'Blocked'},
)


@pytest.mark.parametrize(
    ('status', 'expected'),
    [
        (None, 'WIP'),
        ('', 'WIP'),
        ('In review', 'WIP'),
        ('IN REVIEW', 'WIP'),
        ('In Review', 'WIP'),
        ('Backlog', 'Blocked'),
    ],
)
def test_section_for_no_status_key_and_case_insensitive_match(
    status: str | None,
    expected: str,
) -> None:
    """'(no status)' catches items on no board before '*', and status case does not matter."""
    config = Config(github_host='h')

    section = config.section_for(NO_BOARD_REVIEW, status)

    assert section == expected


def test_section_for_global_no_status_used_when_query_has_none() -> None:
    """The global table's '(no status)' applies after the query's table misses."""
    config = Config(github_host='h', status_sections={'(no status)': 'Inbox-ish'})

    section = config.section_for(MINE, None)

    assert section == 'Inbox-ish'


def test_section_for_query_star_wins_over_global_no_status() -> None:
    """The query's table is exhausted, '*' included, before the global table is read."""
    query = QueryConfig(name='q', search='s', title='t', status_sections={'*': 'WIP'})
    config = Config(github_host='h', status_sections={'(no status)': 'Backlog'})

    section = config.section_for(query, None)

    assert section == 'WIP'
