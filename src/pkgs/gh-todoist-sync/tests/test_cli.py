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
"""Tests for the command line: the sync command and the interactive setup."""

from __future__ import annotations

import subprocess
from typing import Any, TYPE_CHECKING
from unittest import mock

from click.testing import CliRunner
from gh_todoist_sync.cli import main
from gh_todoist_sync.config import (
    Config,
    DEFAULT_QUERIES,
    load_config,
    QueryConfig,
    save_config,
    save_token,
)
from gh_todoist_sync.github import GitHubClient, GitHubError, ProjectStatus
from gh_todoist_sync.todoist import TodoistClient
import pytest
from tests.conftest import api_task, FakeTodoist, HOST, make_item, REVIEW

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import Result

ITEM = make_item(projects=(ProjectStatus('Sprint', 'In Progress'),))
REVIEW_GATED = QueryConfig(
    name='review',
    search='is:open review-requested:@me',
    title='Review {repo} #{number} {title}',
    labels=('gh_review',),
    status_sections={'In Review': 'WIP', '*': 'Blocked'},
)


def _github(*, authenticated: bool = True, search: Any = None) -> mock.Mock:  # noqa: ANN401
    github: mock.Mock = mock.create_autospec(GitHubClient, instance=True)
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
    user_input: str = '',
) -> Result:
    todoist = fake or FakeTodoist()
    obj = {
        'github_factory': lambda _host: github,
        'todoist_factory': lambda token: TodoistClient(token, client=todoist.client()),
    }
    return CliRunner().invoke(
        main,
        ['--config-dir', str(config_dir), *args],
        obj=obj,
        input=user_input,
    )


def _answers(*lines: str) -> str:
    """Return prompt answers, one per line."""
    return '\n'.join(lines) + '\n'


@pytest.fixture(autouse=True)
def _no_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('TODOIST_API_TOKEN', raising=False)


# Enter at every per-search prompt for the built-in searches: one "own sections?" confirm per
# search, then one prompt per status seen ("In Progress") or already in the search's table
# (ignoring case), plus "(no status)" and "*". Five searches have 3 prompts, three have 4.
KEEP_BUILT_IN_SECTIONS = '\n' * (8 + 5 * 3 + 3 * 4)
# Enter at the global "(no status)" and "*" prompts.
GLOBAL_SPECIALS = '\n\n'


def test_setup_first_run_writes_mappings_token_and_built_in_searches(tmp_path: Path) -> None:
    """A first setup saves the token, every mapping chosen and the built-in searches."""
    # Projects are offered sorted: 1 is Inbox, 2 is Work.
    answers = (
        _answers(HOST, 'tok', '2', '2', '2', 'WIP') + GLOBAL_SPECIALS + KEEP_BUILT_IN_SECTIONS
    )

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    config = load_config(tmp_path / 'config.toml')
    assert config.github_host == HOST
    assert config.default_project == 'Work'
    assert config.repo_projects == {'acme/robot': 'Work'}
    assert config.github_projects == {'Sprint': 'Work'}
    assert config.status_sections == {'In Progress': 'WIP'}
    assert config.queries == DEFAULT_QUERIES
    assert (tmp_path / 'todoist_token').read_text(encoding='utf-8') == 'tok\n'


def test_setup_first_run_does_not_offer_to_replace_searches(tmp_path: Path) -> None:
    """With no saved config there is nothing to replace, so the question is not asked."""
    answers = (
        _answers(HOST, 'tok', '1', '1', '1', 'WIP') + GLOBAL_SPECIALS + KEEP_BUILT_IN_SECTIONS
    )

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert 'Replace your searches' not in result.output


def test_setup_rerun_with_enter_keeps_existing_answers(tmp_path: Path) -> None:
    """Pressing Enter at every prompt of a rerun leaves the config as it was."""
    existing = Config(
        github_host=HOST,
        default_project='Work',
        queries=(REVIEW_GATED,),
        repo_projects={'acme/robot': 'Work'},
        github_projects={'Sprint': 'Work'},
        status_sections={'In Progress': 'Doing'},
    )
    save_config(existing, tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input='\n' * 14)

    assert result.exit_code == 0, result.output
    assert load_config(tmp_path / 'config.toml') == existing


def test_setup_declining_everything_clears_mappings_and_search_sections(tmp_path: Path) -> None:
    """Answer 0, '-' and no drop mappings, so tasks use the defaults and global sections."""
    answers = _answers(HOST, 'tok', '1', '0', '0', '-', '', '', *['n'] * len(DEFAULT_QUERIES))

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    config = load_config(tmp_path / 'config.toml')
    assert config.repo_projects == {}
    assert config.status_sections == {}
    assert [query.status_sections for query in config.queries] == [{}] * len(DEFAULT_QUERIES)


def test_setup_custom_search_sections_are_saved(tmp_path: Path) -> None:
    """A search's own status table is written from the answers, '*' included."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    answers = _answers('', 'n', 'n', '', '', '', '', '', '', 'y', 'Blocked', '', 'WIP')

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    query = load_config(tmp_path / 'config.toml').queries[0]
    assert query.status_sections == {'In Progress': 'Blocked', '*': 'WIP'}


def test_setup_accepting_built_in_searches_replaces_saved_ones(tmp_path: Path) -> None:
    """An older config can move to the new built-in searches in one answer."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    answers = _answers('', 'n', 'y', '', '', '', '', '', '') + KEEP_BUILT_IN_SECTIONS

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    assert load_config(tmp_path / 'config.toml').queries == DEFAULT_QUERIES


def test_setup_declining_built_in_searches_keeps_saved_ones(tmp_path: Path) -> None:
    """Hand-edited searches are never replaced without a yes."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    answers = _answers('', 'n', 'n', '', '', '', '', '', '', 'n')

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    assert load_config(tmp_path / 'config.toml').queries == (REVIEW,)


def test_setup_without_gh_login_and_declined_exits_with_login_command(tmp_path: Path) -> None:
    """Setup never stores GitHub credentials itself: it points at gh auth login."""
    result = _invoke(
        tmp_path,
        ['setup'],
        github=_github(authenticated=False),
        user_input=f'{HOST}\nn\n',
    )

    assert result.exit_code == 1
    assert f'gh auth login --hostname {HOST} --scopes read:project' in result.output


def test_setup_runs_gh_login_when_accepted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Accepting the prompt runs gh's own interactive login with the needed scope."""
    run = mock.Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr('gh_todoist_sync.cli.subprocess.run', run)
    github = _github()
    github.is_authenticated.side_effect = [False, True]
    answers = (
        _answers(HOST, 'y', 'tok', '1', '1', '1', 'WIP') + GLOBAL_SPECIALS + KEEP_BUILT_IN_SECTIONS
    )

    result = _invoke(tmp_path, ['setup'], github=github, user_input=answers)

    assert result.exit_code == 0, result.output
    run.assert_called_once_with(
        ['gh', 'auth', 'login', '--hostname', HOST, '--scopes', 'read:project'],
        check=False,
    )


def test_setup_failed_gh_login_exits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A login that still fails stops setup instead of writing a broken config."""
    monkeypatch.setattr(
        'gh_todoist_sync.cli.subprocess.run',
        mock.Mock(return_value=subprocess.CompletedProcess([], 1)),
    )

    result = _invoke(
        tmp_path,
        ['setup'],
        github=_github(authenticated=False),
        user_input=f'{HOST}\ny\n',
    )

    assert result.exit_code == 1
    assert 'did not succeed' in result.output
    assert not (tmp_path / 'config.toml').exists()


def test_setup_server_without_projects_turns_projects_off(tmp_path: Path) -> None:
    """A server rejecting projectItems can still be used, without status sections."""
    search = [GitHubError("Field 'projectItems' doesn't exist"), *[[ITEM]] * len(DEFAULT_QUERIES)]
    answers = (
        _answers(HOST, 'tok', 'y', '1', '1', '1', '-') + GLOBAL_SPECIALS + KEEP_BUILT_IN_SECTIONS
    )

    result = _invoke(tmp_path, ['setup'], github=_github(search=search), user_input=answers)

    assert result.exit_code == 0, result.output
    assert load_config(tmp_path / 'config.toml').use_projects is False


def test_setup_search_failing_again_without_projects_exits(tmp_path: Path) -> None:
    """If the retry without Projects also fails, setup stops with that error."""
    search = [GitHubError('projectItems'), GitHubError('HTTP 502')]
    answers = _answers(HOST, 'tok', 'y')

    result = _invoke(tmp_path, ['setup'], github=_github(search=search), user_input=answers)

    assert result.exit_code == 1
    assert 'HTTP 502' in result.output


def test_setup_search_failing_with_projects_off_exits(tmp_path: Path) -> None:
    """With Projects already off there is no fallback: the error is reported."""
    save_config(
        Config(github_host=HOST, use_projects=False, queries=DEFAULT_QUERIES),
        tmp_path / 'config.toml',
    )
    save_token(tmp_path, 'tok')

    result = _invoke(
        tmp_path,
        ['setup'],
        github=_github(search=[GitHubError('HTTP 502')]),
        user_input='\n\n',
    )

    assert result.exit_code == 1
    assert 'HTTP 502' in result.output


def test_setup_projects_failure_declined_exits(tmp_path: Path) -> None:
    """Declining the fallback stops setup with the GitHub error."""
    search = [GitHubError("Field 'projectItems' doesn't exist")]
    answers = _answers(HOST, 'tok', 'n')

    result = _invoke(tmp_path, ['setup'], github=_github(search=search), user_input=answers)

    assert result.exit_code == 1
    assert 'projectItems' in result.output


def test_setup_invalid_existing_config_exits(tmp_path: Path) -> None:
    """A broken config is reported, not silently overwritten."""
    (tmp_path / 'config.toml').write_text('github_host = 3\n', encoding='utf-8')

    result = _invoke(tmp_path, ['setup'], github=_github())

    assert result.exit_code == 1
    assert 'github_host' in result.output


def test_sync_before_setup_exits_with_hint(tmp_path: Path) -> None:
    """The timer firing before setup fails with a clear message and exit code 1."""
    result = _invoke(tmp_path, ['sync'], github=_github())

    assert result.exit_code == 1
    assert 'setup' in result.output


def test_sync_dry_run_prints_full_change_and_sends_nothing(tmp_path: Path) -> None:
    """--dry-run shows every property of the task to be made and makes no write request."""
    save_config(
        Config(github_host=HOST, default_project='Work', queries=(REVIEW,)),
        tmp_path / 'config.toml',
    )
    save_token(tmp_path, 'tok')
    fake = FakeTodoist()

    result = _invoke(tmp_path, ['sync', '--dry-run'], github=_github(), fake=fake)

    assert result.exit_code == 0, result.output
    assert result.output == (
        'CREATE  Review acme/robot #5 Fix motor\n'
        f'        {ITEM.url}\n'
        '        project: Work | section: (no section) | labels: gh, gh_review\n'
        'Dry run: 1 change(s) planned. Nothing was sent to Todoist.\n'
    )
    assert fake.sync_commands() == []


def test_sync_applies_plan_and_reports_it(tmp_path: Path) -> None:
    """A normal run sends the create and prints the same report as a dry run."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    fake = FakeTodoist()

    result = _invoke(tmp_path, ['sync'], github=_github(), fake=fake)

    assert result.exit_code == 0, result.output
    assert [c['type'] for c in fake.sync_commands()] == ['item_add']
    assert result.output.startswith('CREATE  Review acme/robot #5 Fix motor\n')
    assert result.output.endswith('1 change(s) applied to Todoist.\n')


def test_sync_real_run_reports_section_move_and_done(tmp_path: Path) -> None:
    """After tasks exist, a run says which task moved where and which was completed."""
    config = Config(
        github_host=HOST,
        default_project='Work',
        queries=(REVIEW,),
        status_sections={'In Progress': 'WIP'},
    )
    save_config(config, tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    fake = FakeTodoist(
        tasks=[
            api_task('t1', f'gh-todoist-sync: {ITEM.url}', labels=['gh', 'gh_review'])
            | {'content': 'Review acme/robot #5 Fix motor'},
            api_task('t2', 'gh-todoist-sync: https://github.example.com/acme/robot/pull/9'),
        ],
    )

    result = _invoke(tmp_path, ['sync'], github=_github(), fake=fake)

    assert result.exit_code == 0, result.output
    assert 'section: (no section) -> WIP (project Work)' in result.output
    assert 'DONE    Task t2\n' in result.output
    assert result.output.endswith('2 change(s) applied to Todoist.\n')


def test_sync_nothing_to_do_says_so(tmp_path: Path) -> None:
    """A quiet run still leaves one line in the journal."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')

    result = _invoke(tmp_path, ['sync'], github=_github(search=[[]]))

    assert result.output == 'No changes. Todoist already matches GitHub.\n'


def test_sync_github_failure_exits_non_zero(tmp_path: Path) -> None:
    """A GitHub failure gives exit code 1 so systemd marks the run failed."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')

    result = _invoke(tmp_path, ['sync'], github=_github(search=[GitHubError('HTTP 502')]))

    assert result.exit_code == 1
    assert 'HTTP 502' in result.output


def _mass_close_fake() -> FakeTodoist:
    """Return a Todoist fake with three managed tasks whose items GitHub no longer has."""
    return FakeTodoist(
        tasks=[
            api_task(f't{n}', f'gh-todoist-sync: https://github.example.com/acme/robot/pull/{n}')
            for n in range(3)
        ],
    )


def test_sync_mass_close_exits_non_zero_and_sends_nothing(tmp_path: Path) -> None:
    """The brake fails the run, so systemd marks it failed and the failure notice fires."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    fake = _mass_close_fake()

    result = _invoke(tmp_path, ['sync'], github=_github(search=[[]]), fake=fake)

    assert result.exit_code == 1
    assert '--allow-mass-close' in result.output
    assert fake.sync_commands() == []


def test_sync_allow_mass_close_applies_the_closes(tmp_path: Path) -> None:
    """--allow-mass-close is passed through to the sync."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    fake = _mass_close_fake()

    result = _invoke(
        tmp_path,
        ['sync', '--allow-mass-close'],
        github=_github(search=[[]]),
        fake=fake,
    )

    assert result.exit_code == 0, result.output
    assert [c['type'] for c in fake.sync_commands()] == ['item_close'] * 3


def test_setup_asks_each_status_once_ignoring_case(tmp_path: Path) -> None:
    """A board's 'In progress' and a saved 'In Progress' are one prompt, keeping the saved one."""
    existing = Config(
        github_host=HOST,
        queries=(REVIEW,),
        status_sections={'In progress': 'WIP'},
    )
    save_config(existing, tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input='\n' * 12)

    assert result.exit_code == 0, result.output
    assert result.output.count("Section for status 'In progress'") == 1
    assert "Section for status 'In Progress'" not in result.output
    assert load_config(tmp_path / 'config.toml').status_sections == {'In progress': 'WIP'}


def test_setup_no_status_answer_is_saved(tmp_path: Path) -> None:
    """The '(no status)' prompt writes its own key, separate from '*'."""
    save_config(Config(github_host=HOST, queries=(REVIEW,)), tmp_path / 'config.toml')
    save_token(tmp_path, 'tok')
    answers = _answers('', 'n', 'n', '', '', '', '', '', '', 'y', '', 'WIP', 'Blocked')

    result = _invoke(tmp_path, ['setup'], github=_github(), user_input=answers)

    assert result.exit_code == 0, result.output
    query = load_config(tmp_path / 'config.toml').queries[0]
    assert query.status_sections == {'(no status)': 'WIP', '*': 'Blocked'}


def test_sections_prints_table_without_token_or_github(tmp_path: Path) -> None:
    """The table needs only config.toml: no token, no GitHub or Todoist call."""
    save_config(Config(github_host=HOST, queries=(REVIEW_GATED,)), tmp_path / 'config.toml')
    github = _github()

    result = _invoke(tmp_path, ['sections'], github=github)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[2].split() == [
        '1',
        'review',
        'is:open',
        'review-requested:@me',
        'WIP',
        'Blocked',
        'Blocked',
    ]
    github.search.assert_not_called()


def test_sections_before_setup_exits_with_hint(tmp_path: Path) -> None:
    """Without a config the command says to run setup."""
    result = _invoke(tmp_path, ['sections'], github=_github())

    assert result.exit_code == 1
    assert 'setup' in result.output


def test_projects_prints_mappings_without_token_or_github(tmp_path: Path) -> None:
    """The project table needs only config.toml."""
    save_config(
        Config(github_host=HOST, repo_projects={'acme/robot': 'Robot'}),
        tmp_path / 'config.toml',
    )
    github = _github()

    result = _invoke(tmp_path, ['projects'], github=github)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[2].split() == ['2', 'repository', 'acme/robot', 'Robot']
    github.search.assert_not_called()


def test_projects_before_setup_exits_with_hint(tmp_path: Path) -> None:
    """Without a config the command says to run setup."""
    result = _invoke(tmp_path, ['projects'], github=_github())

    assert result.exit_code == 1
    assert 'setup' in result.output
