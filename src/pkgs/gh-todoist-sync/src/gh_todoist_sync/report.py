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
"""
Describe planned changes in words: names instead of ids, before and after values.

Each function returns one block of text per task. The first line names the action and the task,
the following lines are indented details, so the journal reads like a change log.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from gh_todoist_sync.config import ANY_STATUS, NO_STATUS
from gh_todoist_sync.todoist import INBOX_NAME

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gh_todoist_sync.config import Config
    from gh_todoist_sync.todoist import TaskInfo, Workspace

INDENT = ' ' * 8
NONE_TEXT = '(none)'
DONE_REASON = 'no longer matches any search (closed, merged, reviewed or unassigned)'
REOPEN_REASON = 'completed in Todoist but still open on GitHub. Finish it on GitHub.'
_MARKDOWN_LINK = re.compile(r'\[([^\]]*)\]\([^)]*\)')


def plain(title: str) -> str:
    """Return a task title with Markdown links reduced to their text."""
    return _MARKDOWN_LINK.sub(r'\1', title)


def _labels(labels: Sequence[str]) -> str:
    return ', '.join(labels) if labels else NONE_TEXT


def _block(action: str, title: str, url: str | None, details: list[str]) -> str:
    lines = [f'{action:<8}{plain(title)}']
    if url:
        lines.append(f'{INDENT}{url}')
    lines += [f'{INDENT}{detail}' for detail in details]
    return '\n'.join(lines)


def describe_create(  # noqa: PLR0913 - one argument per property shown
    workspace: Workspace,
    *,
    title: str,
    url: str,
    project_id: str | None,
    section_id: str | None,
    labels: Sequence[str],
) -> str:
    """Describe a new task with every property it gets."""
    where = (
        f'project: {workspace.project_name(project_id)} | '
        f'section: {workspace.section_name(section_id)} | labels: {_labels(labels)}'
    )
    return _block('CREATE', title, url, [where])


def describe_update(  # noqa: PLR0913 - before and after of each changed property
    workspace: Workspace,
    task: TaskInfo,
    *,
    url: str,
    title: str | None,
    labels: Sequence[str] | None,
    section_id: str | None,
    project_id: str | None = None,
    reopened: bool = False,
) -> str:
    """
    Describe the changes to an existing task. ``None`` means that property is unchanged.

    A task moved to another project without a section leaves its section, which is shown too. A
    reopened task also shows where it is and why it came back.
    """
    details: list[str] = []
    if reopened:
        details.append(
            f'project: {workspace.project_name(task.project_id)} | '
            f'section: {workspace.section_name(task.section_id)}',
        )
    if title is not None:
        details.append(f'title: {plain(task.content)} -> {plain(title)}')
    if labels is not None:
        details.append(f'labels: {_labels(task.labels)} -> {_labels(labels)}')
    if project_id is not None:
        details.append(
            f'project: {workspace.project_name(task.project_id)} -> '
            f'{workspace.project_name(project_id)}',
        )
    if section_id is not None or (project_id is not None and task.section_id is not None):
        details.append(
            f'section: {workspace.section_name(task.section_id)} -> '
            f'{workspace.section_name(section_id)} '
            f'(project {workspace.project_name(project_id or task.project_id)})',
        )
    if reopened:
        details.append(f'reason: {REOPEN_REASON}')
    return _block('REOPEN' if reopened else 'UPDATE', title or task.content, url, details)


def describe_done(workspace: Workspace, task: TaskInfo, *, url: str) -> str:
    """Describe completing a task whose GitHub item no longer needs you."""
    where = (
        f'project: {workspace.project_name(task.project_id)} | '
        f'section: {workspace.section_name(task.section_id)}'
    )
    return _block('DONE', task.content, url, [where, f'reason: {DONE_REASON}'])


def summary(count: int, *, dry_run: bool) -> str:
    """Return the closing line of a run."""
    if count == 0:
        return 'No changes. Todoist already matches GitHub.'
    if dry_run:
        return f'Dry run: {count} change(s) planned. Nothing was sent to Todoist.'
    return f'{count} change(s) applied to Todoist.'


# A status no table names, to show what "*" (or nothing) gives.
_UNLISTED_STATUS = '\x00unlisted'
OTHER_COLUMN = 'other'
LEFT_ALONE = '-'


def _table_statuses(config: Config) -> list[str]:
    """Return every status named in any table, once ignoring case, in first-seen order."""
    seen: dict[str, str] = {}
    tables = [config.status_sections, *(query.status_sections for query in config.queries)]
    for table in tables:
        for status in table:
            if status not in {NO_STATUS, ANY_STATUS}:
                seen.setdefault(status.casefold(), status)
    return list(seen.values())


def sections_table(config: Config) -> str:
    """
    Return a table of each search's priority, name, query and section per status.

    Every cell comes from :meth:`Config.section_for`, so the table is exactly what a sync does.
    ``-`` means the section is left alone.
    """
    statuses = _table_statuses(config)
    header = ['#', 'search', 'query', *statuses, NO_STATUS, OTHER_COLUMN]
    rows = [header]
    for priority, query in enumerate(config.queries, start=1):
        cells = [
            config.section_for(query, status) for status in [*statuses, None, _UNLISTED_STATUS]
        ]
        rows.append(
            [str(priority), query.name, query.search, *(cell or LEFT_ALONE for cell in cells)],
        )
    return _render(rows)


def _render(rows: list[list[str]]) -> str:
    """Return rows as aligned columns, the first row a header underlined with dashes."""
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    lines = [
        '  '.join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]
    lines.insert(1, '  '.join('-' * width for width in widths))
    return '\n'.join(lines)


def projects_table(config: Config) -> str:
    """
    Return which Todoist project a task belongs in, in the order the rules are tried.

    A GitHub project mapping wins over a repository mapping, which wins over the default. Every
    run moves tasks to these projects, so a changed mapping moves existing tasks.
    """
    rows = [['#', 'match', 'github', 'todoist project']]
    rows += [
        ['1', 'github project', name, project]
        for name, project in sorted(
            config.github_projects.items(), key=lambda pair: pair[0].casefold()
        )
    ]
    rows += [
        ['2', 'repository', repo, project]
        for repo, project in sorted(config.repo_projects.items())
    ]
    rows.append(['3', 'default', '(anything else)', config.default_project or INBOX_NAME])
    return _render(rows)
