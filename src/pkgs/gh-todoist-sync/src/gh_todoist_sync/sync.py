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
Decide which Todoist commands bring the tasks in line with GitHub.

The plan is a pure function of GitHub's items and Todoist's tasks, so any machine running it at
any time computes the same commands. Field ownership:

* GitHub and the config own: task content, the project (from the config's mappings, on every
  run, so a changed mapping moves existing tasks), the section (from the query and project
  status), completion, managed labels.
* The user owns: every other label, priority, due date, description text and comments.

Completion belongs to GitHub by default: a task completed in Todoist while its item is still open
is reopened. ``completed_lookback_days`` makes Todoist completion a dismissal for that long.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, UTC
import logging
from typing import TYPE_CHECKING
import uuid

from gh_todoist_sync import report
from gh_todoist_sync.todoist import Command, TaskInfo, Workspace

if TYPE_CHECKING:
    from collections.abc import Iterable

    from gh_todoist_sync.config import Config, QueryConfig
    from gh_todoist_sync.github import GitHubClient, GitHubItem
    from gh_todoist_sync.todoist import TodoistClient

logger = logging.getLogger(__name__)

KEY_PREFIX = 'gh-todoist-sync: '
# Fixed namespace so every machine derives the same uuid for the same GitHub item.
UUID_NAMESPACE = uuid.UUID('5d0f3c8e-3a57-4c39-9a51-1f8b2b0f6c11')
# The mass-close brake: a run may always close this many tasks. Beyond it, closing more than
# half of the managed tasks at once needs --allow-mass-close.
MASS_CLOSE_MIN = 3


class MassCloseError(Exception):
    """
    A run would close most of the managed tasks at once.

    That usually means a search that matched nothing.
    """


@dataclass(frozen=True)
class Wanted:
    """
    A GitHub item that should have an open Todoist task.

    :ivar item: The GitHub item.
    :ivar query: The first configured query that matched it.
    """

    item: GitHubItem
    query: QueryConfig


@dataclass
class Plan:
    """
    Commands to send plus a description of each changed task.

    :ivar commands: Sync API commands in order.
    :ivar changes: One text block per changed task, see :mod:`gh_todoist_sync.report`.
    :ivar warnings: Problems that did not stop the plan.
    :ivar managed: Active tasks the sync manages.
    :ivar closes: How many of them the plan completes.
    """

    commands: list[Command] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    managed: int = 0
    closes: int = 0

    def mass_close(self) -> str | None:
        """
        Describe the closes when they trip the mass-close brake.

        :return: The message for the brake, or ``None`` when the closes are ordinary.
        """
        if self.closes < MASS_CLOSE_MIN or self.closes * 2 <= self.managed:
            return None
        return (
            f'This run would complete {self.closes} of {self.managed} managed tasks. A search '
            'that matches nothing does this. Check the searches with `sync --dry-run`, then run '
            '`sync --allow-mass-close` if the closes are right.'
        )

    def add(self, commands: list[Command], change: str) -> None:
        """Append the commands for one task and their description."""
        self.commands.extend(commands)
        self.changes.append(change)


def key_line(url: str) -> str:
    """Return the description line that ties a task to a GitHub item."""
    return f'{KEY_PREFIX}{url}'


def task_key(description: str) -> str | None:
    """Return the GitHub URL recorded in a task description, if any."""
    for line in description.splitlines():
        if line.startswith(KEY_PREFIX):
            return line.removeprefix(KEY_PREFIX).strip() or None
    return None


def create_uuid(url: str) -> str:
    """Return the deterministic command uuid for creating the task of ``url``."""
    return str(uuid.uuid5(UUID_NAMESPACE, f'item_add:{url}'))


def render_title(query: QueryConfig, item: GitHubItem) -> str:
    """Fill the query's title template with the item's fields."""
    return query.title.format(
        repo=item.repo,
        repo_url=item.repo_url,
        number=item.number,
        title=item.title,
        url=item.url,
        kind=item.kind,
    )


def wanted_items(results: Iterable[tuple[QueryConfig, list[GitHubItem]]]) -> dict[str, Wanted]:
    """Merge query results by URL, keeping the first query that matched each open item."""
    wanted: dict[str, Wanted] = {}
    for query, items in results:
        for item in items:
            if item.is_open and item.url not in wanted:
                wanted[item.url] = Wanted(item=item, query=query)
    return wanted


def _status(config: Config, item: GitHubItem) -> str | None:
    """Return the item's status, preferring a project that has a Todoist mapping."""
    mapped = [p for p in item.projects if p.project in config.github_projects]
    for project in [*mapped, *item.projects]:
        if project.status:
            return project.status
    return None


def target_project(config: Config, item: GitHubItem) -> str | None:
    """Return the Todoist project name for an item's task, or ``None`` for the Inbox."""
    for project in item.projects:
        if project.project in config.github_projects:
            return config.github_projects[project.project]
    return config.repo_projects.get(item.repo, config.default_project)


def _section_id(
    config: Config,
    workspace: Workspace,
    project_id: str | None,
    wanted: Wanted,
) -> str | None:
    section = config.section_for(wanted.query, _status(config, wanted.item))
    if section is None or project_id is None:
        return None
    return workspace.sections.get((project_id, section))


def _desired_labels(config: Config, wanted: Wanted, current: Iterable[str]) -> list[str]:
    user_labels = [label for label in current if label not in config.managed_labels]
    managed = [config.sync_label, *wanted.query.labels]
    return user_labels + [label for label in dict.fromkeys(managed) if label not in user_labels]


def _plan_create(config: Config, workspace: Workspace, wanted: Wanted, plan: Plan) -> None:
    item = wanted.item
    title = render_title(wanted.query, item)
    labels = _desired_labels(config, wanted, ())
    args: dict[str, object] = {
        'content': title,
        'description': key_line(item.url),
        'labels': labels,
    }
    project_name = target_project(config, item)
    project_id = workspace.projects.get(project_name) if project_name else None
    if project_name and project_id is None:
        plan.warnings.append(f"Todoist project '{project_name}' not found, using the Inbox")
    if project_id:
        args['project_id'] = project_id
    section_id = _section_id(config, workspace, project_id, wanted)
    if section_id:
        args['section_id'] = section_id
    plan.add(
        [Command('item_add', args, uuid=create_uuid(item.url), temp_id=str(uuid.uuid4()))],
        report.describe_create(
            workspace,
            title=title,
            url=item.url,
            project_id=project_id,
            section_id=section_id,
            labels=labels,
        ),
    )


def _destination(
    config: Config,
    workspace: Workspace,
    wanted: Wanted,
    task: TaskInfo,
    warnings: list[str],
) -> str:
    """
    Return the id of the project ``task`` belongs in now.

    A mapped project missing from Todoist, or an Inbox Todoist did not name, keeps the task where
    it is: a typo in the config never dumps tasks into the Inbox.
    """
    project_name = target_project(config, wanted.item)
    if project_name is None:
        return workspace.inbox_id or task.project_id
    project_id = workspace.projects.get(project_name)
    if project_id is None:
        warning = f"Todoist project '{project_name}' not found, leaving tasks where they are"
        if warning not in warnings:
            warnings.append(warning)
        return task.project_id
    return project_id


def _plan_update(  # noqa: PLR0913 - the task, its target, and where to warn
    config: Config,
    workspace: Workspace,
    wanted: Wanted,
    task: TaskInfo,
    warnings: list[str],
    *,
    reopen: bool = False,
) -> tuple[list[Command], str] | None:
    """Return the commands and description that bring ``task`` in line, or ``None``."""
    rendered = render_title(wanted.query, wanted.item)
    title = rendered if task.content != rendered else None
    desired = _desired_labels(config, wanted, task.labels)
    labels = desired if set(desired) != set(task.labels) else None
    project_id = _destination(config, workspace, wanted, task, warnings)
    new_project = project_id if project_id != task.project_id else None
    section_id = _section_id(config, workspace, project_id, wanted)
    move_to = section_id if section_id and section_id != task.section_id else None

    commands: list[Command] = []
    if reopen:
        commands.append(Command('item_uncomplete', {'id': task.id}, uuid=str(uuid.uuid4())))
    changes: dict[str, object] = {}
    if title is not None:
        changes['content'] = title
    if labels is not None:
        changes['labels'] = labels
    if changes:
        commands.append(
            Command('item_update', {'id': task.id, **changes}, uuid=str(uuid.uuid4())),
        )
    # A section belongs to one project, so moving to the section moves to its project too.
    if move_to is not None:
        commands.append(
            Command('item_move', {'id': task.id, 'section_id': move_to}, uuid=str(uuid.uuid4())),
        )
    elif new_project is not None:
        commands.append(
            Command(
                'item_move',
                {'id': task.id, 'project_id': new_project},
                uuid=str(uuid.uuid4()),
            ),
        )
    if not commands:
        return None
    return commands, report.describe_update(
        workspace,
        task,
        url=wanted.item.url,
        title=title,
        labels=labels,
        section_id=move_to,
        project_id=new_project,
        reopened=reopen,
    )


def _active_by_key(active: Iterable[TaskInfo], plan: Plan) -> dict[str, TaskInfo]:
    """Index active tasks by GitHub URL, warning about duplicates."""
    by_key: dict[str, TaskInfo] = {}
    for task in active:
        key = task_key(task.description)
        if key is None:
            continue
        if key in by_key:
            plan.warnings.append(f'Two active tasks for {key}: {by_key[key].id} and {task.id}')
            continue
        by_key[key] = task
    return by_key


def _latest_completed(completed: Iterable[TaskInfo]) -> dict[str, TaskInfo]:
    """Return the most recently completed task per GitHub URL."""
    oldest = datetime.min.replace(tzinfo=UTC)
    latest: dict[str, TaskInfo] = {}
    for task in completed:
        key = task_key(task.description)
        if key is None:
            continue
        current = latest.get(key)
        if current is None or (task.completed_at or oldest) > (current.completed_at or oldest):
            latest[key] = task
    return latest


def _dismissed(config: Config, task: TaskInfo, now: datetime) -> bool:
    """Whether completing ``task`` in Todoist still counts as dismissing it."""
    if config.completed_lookback_days == 0 or task.completed_at is None:
        return False
    return task.completed_at >= now - timedelta(days=config.completed_lookback_days)


def build_plan(  # noqa: PLR0913 - every input is a distinct piece of state
    config: Config,
    workspace: Workspace,
    wanted: dict[str, Wanted],
    active: Iterable[TaskInfo],
    completed: Iterable[TaskInfo],
    *,
    now: datetime | None = None,
) -> Plan:
    """
    Return the commands that make Todoist match GitHub.

    :param config: Sync configuration.
    :param workspace: Todoist projects and sections.
    :param wanted: Open GitHub items by URL.
    :param active: Active Todoist tasks carrying the sync label.
    :param completed: Completed Todoist tasks carrying the sync label. One whose item is still
        wanted is reopened, unless it was completed within ``completed_lookback_days``.
    :param now: Current time, for the dismissal window. Defaults to the clock.

    :return: The plan. It is empty when Todoist already matches.
    """
    now = now or datetime.now(tz=UTC)
    plan = Plan()
    by_key = _active_by_key(active, plan)
    plan.managed = len(by_key)
    done = _latest_completed(completed)

    for url, entry in wanted.items():
        task = by_key.get(url)
        finished = done.get(url)
        change = None
        if task is not None:
            change = _plan_update(config, workspace, entry, task, plan.warnings)
        elif finished is None:
            _plan_create(config, workspace, entry, plan)
        elif not _dismissed(config, finished, now):
            # Still open on GitHub, so GitHub has the last word: bring the task back.
            change = _plan_update(config, workspace, entry, finished, plan.warnings, reopen=True)
        if change is not None:
            plan.add(*change)

    for url, task in by_key.items():
        if url not in wanted:
            plan.closes += 1
            plan.add(
                [Command('item_close', {'id': task.id}, uuid=str(uuid.uuid4()))],
                report.describe_done(workspace, task, url=url),
            )
    return plan


def fetch_wanted(config: Config, github: GitHubClient) -> dict[str, Wanted]:
    """Run every configured search. Any failure raises before Todoist is touched."""
    results = [
        (
            query,
            github.search(
                query.search,
                status_field=config.status_field,
                use_projects=config.use_projects,
            ),
        )
        for query in config.queries
    ]
    return wanted_items(results)


def run_sync(
    config: Config,
    github: GitHubClient,
    todoist: TodoistClient,
    *,
    dry_run: bool,
    allow_mass_close: bool = False,
) -> Plan:
    """
    Fetch both sides, plan, and apply the plan unless ``dry_run``.

    GitHub is read first and completely, so a GitHub outage never completes Todoist tasks.
    A plan that closes most managed tasks is refused unless ``allow_mass_close``, so a search
    that succeeds with no results never completes everything. A dry run shows it with a warning.

    :raises MassCloseError: The plan trips the mass-close brake on a real run.
    """
    wanted = fetch_wanted(config, github)
    plan = build_plan(
        config,
        todoist.workspace(),
        wanted,
        todoist.active_tasks(config.sync_label),
        todoist.completed_tasks(config.sync_label),
    )
    mass_close = None if allow_mass_close else plan.mass_close()
    if mass_close is not None and not dry_run:
        raise MassCloseError(mass_close)
    if mass_close is not None:
        plan.warnings.append(mass_close)
    for warning in plan.warnings:
        logger.warning(warning)
    if plan.commands and not dry_run:
        todoist.run_commands(plan.commands)
    return plan
