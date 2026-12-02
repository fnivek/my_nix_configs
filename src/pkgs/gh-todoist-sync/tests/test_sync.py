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
"""Tests for the planner: what GitHub owns, what the user owns, and multi-machine safety."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, UTC
from unittest import mock
import uuid

from gh_todoist_sync.config import Config, QueryConfig
from gh_todoist_sync.github import GitHubError, ProjectStatus
from gh_todoist_sync.sync import (
    build_plan,
    create_uuid,
    fetch_wanted,
    MassCloseError,
    run_sync,
    target_project,
    task_key,
    wanted_items,
)
from gh_todoist_sync.todoist import TaskInfo, Workspace
import pytest
from tests.conftest import ASSIGNED, make_item, make_task, REVIEW

ITEM_URL = 'https://github.example.com/acme/robot/pull/5'
TITLE = 'Review acme/robot #5 Fix motor'


def test_create_uuid_same_item_gives_same_uuid_on_every_call() -> None:
    """Two machines planning the same create must send the same idempotency key."""
    url = ITEM_URL

    first = create_uuid(url)
    second = create_uuid(url)

    assert first == second


def test_create_uuid_matches_independently_derived_uuid5() -> None:
    """The key is uuid5 over a fixed namespace, so it survives restarts and upgrades."""
    expected = str(
        uuid.uuid5(uuid.UUID('5d0f3c8e-3a57-4c39-9a51-1f8b2b0f6c11'), f'item_add:{ITEM_URL}'),
    )

    actual = create_uuid(ITEM_URL)

    assert actual == expected


def test_create_uuid_different_items_give_different_uuids() -> None:
    """Distinct items must never share a key, or Todoist would skip a real create."""
    first = create_uuid(ITEM_URL)

    second = create_uuid('https://github.example.com/acme/robot/pull/6')

    assert first != second


@pytest.mark.parametrize(
    ('description', 'expected'),
    [
        (f'gh-todoist-sync: {ITEM_URL}', ITEM_URL),
        (f'My notes\nmore\ngh-todoist-sync: {ITEM_URL}', ITEM_URL),
        ('Just notes', None),
        ('gh-todoist-sync: ', None),
        ('', None),
    ],
)
def test_task_key_reads_url_from_any_description_line(
    description: str,
    expected: str | None,
) -> None:
    """The key line may sit below the user's own notes."""
    key = task_key(description)

    assert key == expected


def test_wanted_items_item_in_two_queries_uses_first_query() -> None:
    """Query order is priority: a review request beats an assignment for the same PR."""
    item = make_item()

    wanted = wanted_items([(REVIEW, [item]), (ASSIGNED, [item])])

    assert wanted[ITEM_URL].query == REVIEW


def test_wanted_items_closed_item_is_not_wanted() -> None:
    """A search without is:open must still not create tasks for closed items."""
    closed = make_item(state='MERGED')

    wanted = wanted_items([(REVIEW, [closed])])

    assert wanted == {}


@pytest.mark.parametrize(
    ('repo', 'projects', 'expected'),
    [
        ('acme/robot', (ProjectStatus('Sprint', 'WIP'),), 'Sprint board'),
        ('acme/robot', (ProjectStatus('Other', 'WIP'),), 'Robot'),
        ('acme/robot', (), 'Robot'),
        ('acme/unmapped', (), 'Work'),
    ],
)
def test_target_project_prefers_github_project_then_repo_then_default(
    config: Config,
    repo: str,
    projects: tuple[ProjectStatus, ...],
    expected: str,
) -> None:
    """Project mapping order: GitHub project, repository, default."""
    item = make_item(repo=repo, projects=projects)

    project = target_project(config, item)

    assert project == expected


def test_build_plan_new_item_creates_task_in_mapped_project_and_section(
    config: Config,
    workspace: Workspace,
) -> None:
    """A new item lands in its mapped project and in the section for its status."""
    item = make_item(projects=(ProjectStatus('Board', 'In Progress'),))
    wanted = wanted_items([(REVIEW, [item])])

    plan = build_plan(config, workspace, wanted, [], [])

    assert [c.type for c in plan.commands] == ['item_add']
    assert plan.commands[0].args == {
        'content': TITLE,
        'description': f'gh-todoist-sync: {ITEM_URL}',
        'labels': ['gh', 'gh_review'],
        'project_id': 'p-robot',
        'section_id': 's-robot-wip',
    }
    assert plan.commands[0].uuid == create_uuid(ITEM_URL)


def test_build_plan_missing_project_creates_in_inbox_with_warning(workspace: Workspace) -> None:
    """A mapping to a deleted project must not fail the run, only warn."""
    config = Config(github_host='h', default_project='Gone', queries=(REVIEW,))
    wanted = wanted_items([(REVIEW, [make_item(repo='acme/other')])])

    plan = build_plan(config, workspace, wanted, [], [])

    assert 'project_id' not in plan.commands[0].args
    assert plan.warnings == ["Todoist project 'Gone' not found, using the Inbox"]


def test_build_plan_unmapped_status_creates_without_section(
    config: Config,
    workspace: Workspace,
) -> None:
    """A status with no section mapping leaves the section empty."""
    item = make_item(projects=(ProjectStatus('Board', 'Backlog'),))
    wanted = wanted_items([(REVIEW, [item])])

    plan = build_plan(config, workspace, wanted, [], [])

    assert 'section_id' not in plan.commands[0].args


def test_build_plan_matching_task_produces_no_commands(
    config: Config,
    workspace: Workspace,
) -> None:
    """A task already in line with GitHub is left alone, so reruns are quiet."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    task = make_task(content=TITLE, labels=('gh', 'gh_review'))

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands == []


def test_build_plan_renamed_item_updates_content(config: Config, workspace: Workspace) -> None:
    """GitHub owns the title."""
    wanted = wanted_items([(REVIEW, [make_item(title='Fix motor driver')])])
    task = make_task(content=TITLE)

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands[0].type == 'item_update'
    assert plan.commands[0].args == {
        'id': 't1',
        'content': 'Review acme/robot #5 Fix motor driver',
    }


def test_build_plan_user_labels_are_kept_and_stale_managed_labels_removed(
    config: Config,
    workspace: Workspace,
) -> None:
    """User labels survive; a managed label from another query is swapped out."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    task = make_task(content=TITLE, labels=('state_waiting', 'gh', 'gh_assigned'))

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands[0].args == {'id': 't1', 'labels': ['state_waiting', 'gh', 'gh_review']}


def test_build_plan_task_in_another_project_moves_to_mapped_project(
    config: Config,
    workspace: Workspace,
) -> None:
    """The config owns the project: a task anywhere else moves to the mapped one."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    task = make_task(content=TITLE, project_id='p-personal')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert [(c.type, c.args) for c in plan.commands] == [
        ('item_move', {'id': 't1', 'project_id': 'p-robot'}),
    ]


def test_build_plan_changed_mapping_moves_task_into_mapped_section(
    config: Config,
    workspace: Workspace,
) -> None:
    """After a mapping change the task lands in the new project's section in one move."""
    item = make_item(projects=(ProjectStatus('Board', 'In Progress'),))
    wanted = wanted_items([(REVIEW, [item])])
    task = make_task(content=TITLE, project_id='p-work')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert [(c.type, c.args) for c in plan.commands] == [
        ('item_move', {'id': 't1', 'section_id': 's-robot-wip'}),
    ]


def test_build_plan_task_in_mapped_project_and_section_is_left_alone(
    config: Config,
    workspace: Workspace,
) -> None:
    """A task already where the config puts it gets no command, so runs do not churn."""
    item = make_item(projects=(ProjectStatus('Board', 'In Progress'),))
    wanted = wanted_items([(REVIEW, [item])])
    task = make_task(content=TITLE, project_id='p-robot', section_id='s-robot-wip')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands == []


@pytest.mark.parametrize(
    ('inbox_id', 'expected'),
    [
        pytest.param(
            'p-inbox', [('item_move', {'id': 't1', 'project_id': 'p-inbox'})], id='inbox'
        ),
        pytest.param(None, [], id='inbox unknown'),
    ],
)
def test_build_plan_unmapped_item_without_default_moves_to_inbox(
    workspace: Workspace,
    inbox_id: str | None,
    expected: list[tuple[str, dict[str, str]]],
) -> None:
    """With no mapping and no default project the Inbox is the target, when Todoist names it."""
    config = Config(github_host='h', queries=(REVIEW,))
    workspace = dataclasses.replace(workspace, inbox_id=inbox_id)
    wanted = wanted_items([(REVIEW, [make_item()])])
    task = make_task(content=TITLE, project_id='p-work')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert [(c.type, c.args) for c in plan.commands] == expected


def test_build_plan_missing_mapped_project_leaves_task_with_warning(
    workspace: Workspace,
) -> None:
    """A mapping to a deleted or misspelled project never dumps tasks into the Inbox."""
    config = Config(github_host='h', repo_projects={'acme/robot': 'Gone'}, queries=(REVIEW,))
    wanted = wanted_items([(REVIEW, [make_item()])])
    task = make_task(content=TITLE, project_id='p-work')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands == []
    assert plan.warnings == ["Todoist project 'Gone' not found, leaving tasks where they are"]


def test_build_plan_missing_mapped_project_warns_once_for_many_tasks(
    workspace: Workspace,
) -> None:
    """One missing project is one warning, however many tasks map to it."""
    config = Config(github_host='h', repo_projects={'acme/robot': 'Gone'}, queries=(REVIEW,))
    items = [make_item(5), make_item(6)]
    wanted = wanted_items([(REVIEW, items)])
    tasks = [
        make_task(
            f't{item.number}', url=item.url, content=f'Review acme/robot #{item.number} Fix motor'
        )
        for item in items
    ]

    plan = build_plan(config, workspace, wanted, tasks, [])

    assert len(plan.warnings) == 1


def test_build_plan_project_move_report_names_old_and_new_project(
    config: Config,
    workspace: Workspace,
) -> None:
    """The report says which project the task leaves and which section it lands in."""
    item = make_item(projects=(ProjectStatus('Board', 'In Progress'),))
    wanted = wanted_items([(REVIEW, [item])])
    task = make_task(content=TITLE, project_id='p-work')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.changes == [
        (
            f'UPDATE  {TITLE}\n        {ITEM_URL}\n'
            '        project: Work -> Robot\n'
            '        section: (no section) -> WIP (project Robot)'
        ),
    ]


def test_build_plan_status_change_moves_section_within_current_project(
    config: Config,
    workspace: Workspace,
) -> None:
    """GitHub owns the section: a status change moves the task inside its current project."""
    item = make_item(projects=(ProjectStatus('Board', 'Blocked'),))
    wanted = wanted_items([(REVIEW, [item])])
    task = make_task(content=TITLE, project_id='p-robot', section_id='s-robot-wip')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands[0].type == 'item_move'
    assert plan.commands[0].args == {'id': 't1', 'section_id': 's-robot-blocked'}


def test_build_plan_section_missing_in_mapped_project_leaves_section(
    config: Config,
    workspace: Workspace,
) -> None:
    """A project without the mapped section is not given one: the task stays put."""
    item = make_item(repo='acme/arm', projects=(ProjectStatus('Board', 'Blocked'),))
    wanted = wanted_items([(REVIEW, [item])])
    task = make_task(url=item.url, content='Review acme/arm #5 Fix motor', project_id='p-work')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert plan.commands == []


def test_build_plan_mapped_github_project_status_wins(
    config: Config,
    workspace: Workspace,
) -> None:
    """With two GitHub projects, the status of the mapped one decides the section."""
    projects = (ProjectStatus('Other', 'Blocked'), ProjectStatus('Sprint', 'In Progress'))
    wanted = wanted_items([(REVIEW, [make_item(projects=projects)])])

    plan = build_plan(config, workspace, wanted, [], [])

    assert plan.commands[0].args['section_id'] == 's-sprint-wip'


def test_build_plan_item_gone_from_github_closes_task(
    config: Config,
    workspace: Workspace,
) -> None:
    """A merged, closed or no longer requested item completes its task."""
    task = make_task()

    plan = build_plan(config, workspace, {}, [task], [])

    assert [(c.type, c.args) for c in plan.commands] == [('item_close', {'id': 't1'})]


NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)


def _done(days_ago: int, task_id: str = 't1', *, section_id: str | None = None) -> TaskInfo:
    """Return the default item's task, completed ``days_ago`` days before NOW."""
    return dataclasses.replace(
        make_task(task_id, content=TITLE, project_id='p-robot', section_id=section_id),
        completed_at=NOW - timedelta(days=days_ago),
    )


def test_build_plan_lookback_zero_reopens_task_completed_in_todoist(
    config: Config,
    workspace: Workspace,
) -> None:
    """By default GitHub decides done: a task checked off in Todoist comes back."""
    wanted = wanted_items([(REVIEW, [make_item()])])

    plan = build_plan(config, workspace, wanted, [], [_done(1)], now=NOW)

    assert [(c.type, c.args) for c in plan.commands] == [('item_uncomplete', {'id': 't1'})]
    assert plan.changes[0].startswith(f'REOPEN  {TITLE}\n')


def test_build_plan_reopen_also_applies_github_changes(
    config: Config,
    workspace: Workspace,
) -> None:
    """A reopened task is brought up to date in the same change."""
    item = make_item(projects=(ProjectStatus('Board', 'Blocked'),))
    wanted = wanted_items([(REVIEW, [item])])

    plan = build_plan(config, workspace, wanted, [], [_done(1, section_id='s-robot-wip')], now=NOW)

    assert [c.type for c in plan.commands] == ['item_uncomplete', 'item_move']
    assert len(plan.changes) == 1


def test_build_plan_reopen_moves_task_to_mapped_project(
    config: Config,
    workspace: Workspace,
) -> None:
    """A task that comes back is filed where the config puts it now."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    finished = dataclasses.replace(_done(1), project_id='p-work')

    plan = build_plan(config, workspace, wanted, [], [finished], now=NOW)

    assert [(c.type, c.args) for c in plan.commands] == [
        ('item_uncomplete', {'id': 't1'}),
        ('item_move', {'id': 't1', 'project_id': 'p-robot'}),
    ]


@pytest.mark.parametrize(('days_ago', 'reopened'), [(1, False), (6, False), (8, True)])
def test_build_plan_lookback_window_dismisses_only_recent_completions(
    config: Config,
    workspace: Workspace,
    days_ago: int,
    *,
    reopened: bool,
) -> None:
    """With a 7 day lookback, a completion inside the window dismisses, an older one reopens."""
    config = dataclasses.replace(config, completed_lookback_days=7)
    wanted = wanted_items([(REVIEW, [make_item()])])

    plan = build_plan(config, workspace, wanted, [], [_done(days_ago)], now=NOW)

    assert bool(plan.commands) is reopened


def test_build_plan_reopens_the_most_recently_completed_task(
    config: Config,
    workspace: Workspace,
) -> None:
    """When an item was completed twice, the newest task is the one reopened."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    older, newer = _done(20, 'old'), _done(2, 'new')

    plan = build_plan(config, workspace, wanted, [], [older, newer], now=NOW)

    assert plan.commands[0].args == {'id': 'new'}


def test_build_plan_active_task_wins_over_completed_copy(
    config: Config,
    workspace: Workspace,
) -> None:
    """An item with both an active and a completed task only updates the active one."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    active = make_task('live', content=TITLE)

    plan = build_plan(config, workspace, wanted, [active], [_done(1, 'dead')], now=NOW)

    assert plan.commands == []


def test_build_plan_completed_task_for_closed_item_stays_done(
    config: Config,
    workspace: Workspace,
) -> None:
    """Nothing reopens when GitHub agrees the item is done."""
    plan = build_plan(config, workspace, {}, [], [_done(1)], now=NOW)

    assert plan.commands == []


def test_build_plan_task_without_key_is_ignored(config: Config, workspace: Workspace) -> None:
    """A user's own task that happens to carry the gh label is never touched."""
    unrelated = TaskInfo(
        id='mine',
        content='My gh chore',
        description='no key',
        project_id='p-work',
        section_id=None,
        labels=('gh',),
    )

    plan = build_plan(config, workspace, {}, [unrelated], [])

    assert plan.commands == []


def test_build_plan_duplicate_tasks_warn_and_update_only_the_first(
    config: Config,
    workspace: Workspace,
) -> None:
    """Duplicates are reported, never deleted: deleting user data is not the sync's call."""
    wanted = wanted_items([(REVIEW, [make_item()])])
    first = make_task('t1', content=TITLE)
    second = make_task('t2', content=TITLE)

    plan = build_plan(config, workspace, wanted, [first, second], [])

    assert plan.commands == []
    assert plan.warnings == [f'Two active tasks for {ITEM_URL}: t1 and t2']


def test_fetch_wanted_github_failure_raises_before_any_result() -> None:
    """A failed search must abort, or every task would look stale and be closed."""
    github = mock.Mock()
    github.search.side_effect = [[make_item()], GitHubError('boom')]
    config = Config(github_host='h', queries=(REVIEW, ASSIGNED))

    with pytest.raises(GitHubError):
        fetch_wanted(config, github)


def test_run_sync_github_failure_sends_no_todoist_commands() -> None:
    """End to end: a GitHub outage leaves Todoist untouched."""
    github = mock.Mock()
    github.search.side_effect = GitHubError('boom')
    todoist = mock.Mock()

    with pytest.raises(GitHubError):
        run_sync(Config(github_host='h'), github, todoist, dry_run=False)

    todoist.run_commands.assert_not_called()


def test_run_sync_dry_run_plans_without_sending(config: Config, workspace: Workspace) -> None:
    """--dry-run shows the plan and changes nothing."""
    github = mock.Mock()
    github.search.return_value = [make_item()]
    todoist = mock.Mock()
    todoist.workspace.return_value = workspace
    todoist.active_tasks.return_value = []
    todoist.completed_tasks.return_value = []

    plan = run_sync(config, github, todoist, dry_run=True)

    assert plan.changes == [
        (
            f'CREATE  {TITLE}\n        {ITEM_URL}\n'
            '        project: Robot | section: (no section) | labels: gh, gh_review'
        ),
    ]
    todoist.run_commands.assert_not_called()


def test_run_sync_sends_plan_and_reads_with_configured_label(
    config: Config,
    workspace: Workspace,
) -> None:
    """A real run sends the planned commands and queries Todoist by the sync label."""
    github = mock.Mock()
    github.search.return_value = [make_item()]
    todoist = mock.Mock()
    todoist.workspace.return_value = workspace
    todoist.active_tasks.return_value = []
    todoist.completed_tasks.return_value = []

    plan = run_sync(config, github, todoist, dry_run=False)

    todoist.run_commands.assert_called_once_with(plan.commands)
    todoist.active_tasks.assert_called_once_with('gh')
    todoist.completed_tasks.assert_called_once_with('gh')


GATED_REVIEW = QueryConfig(
    name='review',
    search='review-requested:@me',
    title='Review {repo} #{number} {title}',
    labels=('gh_review',),
    status_sections={'In Review': 'WIP', '*': 'Blocked'},
)
AUTHORED = QueryConfig(
    name='authored',
    search='author:@me',
    title='Mine {repo} #{number} {title}',
    labels=('gh_authored',),
    status_sections={'In Review': 'Blocked'},
)
CHANGES = QueryConfig(
    name='changes_requested',
    search='author:@me review:changes_requested',
    title='Fix {repo} #{number} {title}',
    labels=('gh_changes_requested',),
    status_sections={'*': 'WIP'},
)


@pytest.mark.parametrize(
    ('query', 'status', 'section_id'),
    [
        (GATED_REVIEW, 'In Review', 's-robot-wip'),
        (GATED_REVIEW, 'In Progress', 's-robot-blocked'),
        (AUTHORED, 'In Review', 's-robot-blocked'),
        (AUTHORED, 'In Progress', 's-robot-wip'),
        (CHANGES, 'In Review', 's-robot-wip'),
    ],
)
def test_build_plan_new_task_section_follows_its_query(
    config: Config,
    workspace: Workspace,
    query: QueryConfig,
    status: str,
    section_id: str,
) -> None:
    """The same board status lands in different sections depending on your role."""
    item = make_item(projects=(ProjectStatus('Board', status),))
    wanted = wanted_items([(query, [item])])

    plan = build_plan(config, workspace, wanted, [], [])

    assert plan.commands[0].args['section_id'] == section_id


def test_build_plan_review_not_on_board_is_blocked(config: Config, workspace: Workspace) -> None:
    """A review request for a PR on no project board falls to the '*' entry."""
    wanted = wanted_items([(GATED_REVIEW, [make_item()])])

    plan = build_plan(config, workspace, wanted, [], [])

    assert plan.commands[0].args['section_id'] == 's-robot-blocked'


def test_build_plan_item_moving_between_queries_swaps_labels_and_section(
    config: Config,
    workspace: Workspace,
) -> None:
    """When changes are requested on your PR in review, it leaves Blocked and gets work labels."""
    config = dataclasses.replace(config, queries=(CHANGES, AUTHORED))
    item = make_item(projects=(ProjectStatus('Board', 'In Review'),))
    wanted = wanted_items([(CHANGES, [item]), (AUTHORED, [item])])
    task = make_task(
        content='Fix acme/robot #5 Fix motor',
        project_id='p-robot',
        section_id='s-robot-blocked',
        labels=('state_waiting', 'gh', 'gh_authored'),
    )

    plan = build_plan(config, workspace, wanted, [task], [])

    assert [(c.type, c.args) for c in plan.commands] == [
        ('item_update', {'id': 't1', 'labels': ['state_waiting', 'gh', 'gh_changes_requested']}),
        ('item_move', {'id': 't1', 'section_id': 's-robot-wip'}),
    ]


def test_build_plan_update_and_move_of_one_task_are_one_change(
    config: Config,
    workspace: Workspace,
) -> None:
    """Two commands for the same task are reported as a single change block."""
    item = make_item(title='Fix motor driver', projects=(ProjectStatus('Board', 'Blocked'),))
    wanted = wanted_items([(REVIEW, [item])])
    task = make_task(content=TITLE, project_id='p-robot', section_id='s-robot-wip')

    plan = build_plan(config, workspace, wanted, [task], [])

    assert [c.type for c in plan.commands] == ['item_update', 'item_move']
    assert len(plan.changes) == 1
    assert 'section: WIP -> Blocked (project Robot)' in plan.changes[0]


def test_build_plan_done_change_names_the_url(config: Config, workspace: Workspace) -> None:
    """A completed task's report carries the GitHub URL it was tied to."""
    task = make_task(project_id='p-robot')

    plan = build_plan(config, workspace, {}, [task], [])

    assert plan.changes[0].startswith(f'DONE    {TITLE}\n        {ITEM_URL}\n')


def _closing_todoist(workspace: Workspace, open_tasks: int) -> mock.Mock:
    """Return a Todoist fake holding ``open_tasks`` tasks for items GitHub no longer has."""
    todoist = mock.Mock()
    todoist.workspace.return_value = workspace
    todoist.active_tasks.return_value = [
        make_task(f't{n}', url=f'https://github.example.com/acme/robot/pull/{100 + n}')
        for n in range(open_tasks)
    ]
    todoist.completed_tasks.return_value = []
    return todoist


def _github_returning_nothing() -> mock.Mock:
    """Return a GitHub fake whose searches succeed with no results."""
    github = mock.Mock()
    github.search.return_value = []
    return github


def test_run_sync_empty_search_refuses_to_close_every_task(
    config: Config,
    workspace: Workspace,
) -> None:
    """A search that succeeds with nothing must not complete every managed task."""
    todoist = _closing_todoist(workspace, 4)

    with pytest.raises(MassCloseError, match='4 of 4'):
        run_sync(config, _github_returning_nothing(), todoist, dry_run=False)

    todoist.run_commands.assert_not_called()


def test_run_sync_allow_mass_close_sends_the_closes(config: Config, workspace: Workspace) -> None:
    """--allow-mass-close lets a real mass close through."""
    todoist = _closing_todoist(workspace, 4)

    plan = run_sync(
        config,
        _github_returning_nothing(),
        todoist,
        dry_run=False,
        allow_mass_close=True,
    )

    assert [c.type for c in plan.commands] == ['item_close'] * 4
    todoist.run_commands.assert_called_once_with(plan.commands)


def test_run_sync_dry_run_mass_close_shows_plan_with_warning(
    config: Config,
    workspace: Workspace,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A dry run still shows the closes, and warns that a real run would refuse them."""
    todoist = _closing_todoist(workspace, 4)

    plan = run_sync(config, _github_returning_nothing(), todoist, dry_run=True)

    assert len(plan.changes) == 4
    assert '--allow-mass-close' in caplog.text
    todoist.run_commands.assert_not_called()


@pytest.mark.parametrize(
    ('open_tasks', 'still_wanted'),
    [
        pytest.param(2, 0, id='two closes are below the minimum'),
        pytest.param(6, 3, id='exactly half closes'),
    ],
)
def test_run_sync_ordinary_closes_pass_the_brake(
    config: Config,
    workspace: Workspace,
    open_tasks: int,
    still_wanted: int,
) -> None:
    """Closing a few tasks, or up to half of them, is a normal run."""
    todoist = _closing_todoist(workspace, open_tasks)
    github = mock.Mock()
    github.search.return_value = [make_item(number=100 + n) for n in range(still_wanted)]

    plan = run_sync(config, github, todoist, dry_run=False)

    closes = [c for c in plan.commands if c.type == 'item_close']
    assert len(closes) == open_tasks - still_wanted
    todoist.run_commands.assert_called_once()
