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
"""Tests for the change report: every property by name, before and after."""

from __future__ import annotations

from gh_todoist_sync.config import Config, QueryConfig
from gh_todoist_sync.report import (
    describe_create,
    describe_done,
    describe_update,
    plain,
    projects_table,
    sections_table,
    summary,
)
from gh_todoist_sync.todoist import Workspace
import pytest
from tests.conftest import make_task

URL = 'https://github.example.com/acme/robot/pull/5'
WORKSPACE = Workspace(
    projects={'Robot': 'p-robot'},
    sections={('p-robot', 'WIP'): 's-wip', ('p-robot', 'Blocked'): 's-blocked'},
)


def test_plain_reduces_markdown_links_to_text() -> None:
    """Titles read as text in the journal, the URL gets its own line."""
    title = 'Review [acme/robot](https://x/acme/robot) [PR#5 Fix](https://x/pull/5)'

    text = plain(title)

    assert text == 'Review acme/robot PR#5 Fix'


def test_describe_create_shows_project_section_and_labels_by_name() -> None:
    """A new task lists where it goes and how it is labelled."""
    text = describe_create(
        WORKSPACE,
        title='Review [acme/robot](u) PR#5',
        url=URL,
        project_id='p-robot',
        section_id='s-wip',
        labels=['gh', 'gh_review'],
    )

    assert text == (
        'CREATE  Review acme/robot PR#5\n'
        f'        {URL}\n'
        '        project: Robot | section: WIP | labels: gh, gh_review'
    )


def test_describe_create_without_project_or_section_says_inbox() -> None:
    """No project means the Inbox and no section is said in words."""
    text = describe_create(
        WORKSPACE,
        title='T',
        url=URL,
        project_id=None,
        section_id=None,
        labels=[],
    )

    assert text.endswith('project: Inbox | section: (no section) | labels: (none)')


def test_describe_update_shows_each_change_before_and_after() -> None:
    """Title, labels and section each get an old -> new line."""
    task = make_task(
        content='Mine [acme/robot](u) PR#5',
        project_id='p-robot',
        section_id='s-blocked',
        labels=('state_waiting', 'gh', 'gh_authored'),
    )

    text = describe_update(
        WORKSPACE,
        task,
        url=URL,
        title='Address review on [acme/robot](u) PR#5',
        labels=['state_waiting', 'gh', 'gh_changes_requested'],
        section_id='s-wip',
    )

    assert text == (
        'UPDATE  Address review on acme/robot PR#5\n'
        f'        {URL}\n'
        '        title: Mine acme/robot PR#5 -> Address review on acme/robot PR#5\n'
        '        labels: state_waiting, gh, gh_authored'
        ' -> state_waiting, gh, gh_changes_requested\n'
        '        section: Blocked -> WIP (project Robot)'
    )


def test_describe_update_section_only_keeps_current_title() -> None:
    """A move alone names the task by its current title and shows only the section line."""
    task = make_task(content='Review PR#5', project_id='p-robot', section_id='s-blocked')

    text = describe_update(WORKSPACE, task, url=URL, title=None, labels=None, section_id='s-wip')

    assert text == (
        f'UPDATE  Review PR#5\n        {URL}\n        section: Blocked -> WIP (project Robot)'
    )


def test_describe_update_project_move_without_section_shows_section_dropped() -> None:
    """A move to another project's top level says the task leaves its section."""
    workspace = Workspace(
        projects={'Robot': 'p-robot', 'Work': 'p-work'},
        sections={('p-robot', 'WIP'): 's-wip'},
    )
    task = make_task(content='Review PR#5', project_id='p-robot', section_id='s-wip')

    text = describe_update(
        workspace,
        task,
        url=URL,
        title=None,
        labels=None,
        section_id=None,
        project_id='p-work',
    )

    assert text == (
        f'UPDATE  Review PR#5\n        {URL}\n'
        '        project: Robot -> Work\n'
        '        section: WIP -> (no section) (project Work)'
    )


def test_describe_update_reopened_shows_where_and_why() -> None:
    """A reopened task says where it is and that GitHub still has it open."""
    task = make_task(content='Review PR#5', project_id='p-robot', section_id='s-wip')

    text = describe_update(
        WORKSPACE,
        task,
        url=URL,
        title=None,
        labels=None,
        section_id=None,
        reopened=True,
    )

    assert text == (
        'REOPEN  Review PR#5\n'
        f'        {URL}\n'
        '        project: Robot | section: WIP\n'
        '        reason: completed in Todoist but still open on GitHub. Finish it on GitHub.'
    )


def test_describe_done_shows_where_the_task_was_and_why() -> None:
    """Completing says which task, where it lived and the reason."""
    task = make_task(content='Review PR#5', project_id='p-robot', section_id='s-wip')

    text = describe_done(WORKSPACE, task, url=URL)

    assert text == (
        'DONE    Review PR#5\n'
        f'        {URL}\n'
        '        project: Robot | section: WIP\n'
        '        reason: no longer matches any search (closed, merged, reviewed or unassigned)'
    )


@pytest.mark.parametrize(
    ('project_id', 'section_id', 'expected'),
    [
        ('p-gone', None, 'project: (unknown project p-gone) | section: (no section)'),
        ('p-robot', 's-gone', 'project: Robot | section: (unknown section s-gone)'),
    ],
)
def test_describe_done_unknown_ids_are_named_as_unknown(
    project_id: str,
    section_id: str | None,
    expected: str,
) -> None:
    """A task in a project or section the sync did not load still reads clearly."""
    task = make_task(project_id=project_id, section_id=section_id)

    text = describe_done(WORKSPACE, task, url=URL)

    assert expected in text


@pytest.mark.parametrize(
    ('count', 'dry_run', 'expected'),
    [
        (0, True, 'No changes. Todoist already matches GitHub.'),
        (0, False, 'No changes. Todoist already matches GitHub.'),
        (3, True, 'Dry run: 3 change(s) planned. Nothing was sent to Todoist.'),
        (3, False, '3 change(s) applied to Todoist.'),
    ],
)
def test_summary_says_whether_anything_was_sent(
    count: int,
    expected: str,
    *,
    dry_run: bool,
) -> None:
    """The last line tells a dry run from a real one."""
    line = summary(count, dry_run=dry_run)

    assert line == expected


def test_sections_table_shows_priority_query_and_section_per_status() -> None:
    """One row per search in priority order, one column per status named in any table."""
    config = Config(
        github_host='h',
        status_sections={'In progress': 'WIP'},
        queries=(
            QueryConfig(
                name='review',
                search='review-requested:@me',
                title='t',
                status_sections={'In Review': 'WIP', '(no status)': 'WIP', '*': 'Blocked'},
            ),
            QueryConfig(name='mine', search='author:@me', title='t'),
        ),
    )

    table = sections_table(config)

    assert table == (
        '#  search  query                 In progress  In Review  (no status)  other\n'
        '-  ------  --------------------  -----------  ---------  -----------  -------\n'
        '1  review  review-requested:@me  Blocked      WIP        WIP          Blocked\n'
        '2  mine    author:@me            WIP          -          -            -'
    )


def test_sections_table_lists_statuses_once_ignoring_case() -> None:
    """'In review' and 'In Review' in different tables are one column, first spelling kept."""
    config = Config(
        github_host='h',
        status_sections={'In review': 'WIP'},
        queries=(
            QueryConfig(name='q', search='s', title='t', status_sections={'In Review': 'Blocked'}),
        ),
    )

    header = sections_table(config).splitlines()[0]

    assert header.split() == ['#', 'search', 'query', 'In', 'review', '(no', 'status)', 'other']


def test_projects_table_lists_rules_in_the_order_they_are_tried() -> None:
    """GitHub projects first, then repositories, then the default, each sorted by name."""
    config = Config(
        github_host='h',
        default_project='Work',
        github_projects={'xWalker': 'xwalker', 'FFR': 'FFR'},
        repo_projects={'acme/robot': 'Robot', 'acme/arm': 'Arm'},
    )

    table = projects_table(config)

    assert table == (
        '#  match           github           todoist project\n'
        '-  --------------  ---------------  ---------------\n'
        '1  github project  FFR              FFR\n'
        '1  github project  xWalker          xwalker\n'
        '2  repository      acme/arm         Arm\n'
        '2  repository      acme/robot       Robot\n'
        '3  default         (anything else)  Work'
    )


def test_projects_table_without_default_says_inbox() -> None:
    """No default project means new unmapped tasks go to the Inbox."""
    table = projects_table(Config(github_host='h'))

    assert table.splitlines()[-1].split() == ['3', 'default', '(anything', 'else)', 'Inbox']
