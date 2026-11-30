# Copyright 2026 Kevin French
"""Decide which Todoist commands bring the tasks in line with GitHub.

The plan is a pure function of GitHub's items and Todoist's tasks, so any machine running it at
any time computes the same commands. Field ownership:

* GitHub owns: task content, the section (from the project status), completion, managed labels.
* The user owns: every other label, the project once the task exists, priority, due date,
  description text and comments.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gh_todoist_sync.todoist import Command, TaskInfo, Workspace

if TYPE_CHECKING:
    from collections.abc import Iterable

    from gh_todoist_sync.config import Config, QueryConfig
    from gh_todoist_sync.github import GitHubClient, GitHubItem
    from gh_todoist_sync.todoist import TodoistClient

logger = logging.getLogger(__name__)

KEY_PREFIX = "gh-todoist-sync: "
# Fixed namespace so every machine derives the same uuid for the same GitHub item.
UUID_NAMESPACE = uuid.UUID("5d0f3c8e-3a57-4c39-9a51-1f8b2b0f6c11")


@dataclass(frozen=True)
class Wanted:
    """A GitHub item that should have an open Todoist task.

    Attributes:
        item: The GitHub item.
        query: The first configured query that matched it.
    """

    item: GitHubItem
    query: QueryConfig


@dataclass
class Plan:
    """Commands to send plus a readable line for each.

    Attributes:
        commands: Sync API commands in order.
        lines: One human readable line per change.
        warnings: Problems that did not stop the plan.
    """

    commands: list[Command] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def add(self, command: Command, line: str) -> None:
        """Append a command and its description."""
        self.commands.append(command)
        self.lines.append(line)


def key_line(url: str) -> str:
    """Return the description line that ties a task to a GitHub item."""
    return f"{KEY_PREFIX}{url}"


def task_key(description: str) -> str | None:
    """Return the GitHub URL recorded in a task description, if any."""
    for line in description.splitlines():
        if line.startswith(KEY_PREFIX):
            return line.removeprefix(KEY_PREFIX).strip() or None
    return None


def create_uuid(url: str) -> str:
    """Return the deterministic command uuid for creating the task of ``url``."""
    return str(uuid.uuid5(UUID_NAMESPACE, f"item_add:{url}"))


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
    """Return the Todoist project name for a new task, or ``None`` for the Inbox."""
    for project in item.projects:
        if project.project in config.github_projects:
            return config.github_projects[project.project]
    return config.repo_projects.get(item.repo, config.default_project)


def _section_id(
    config: Config,
    workspace: Workspace,
    project_id: str | None,
    item: GitHubItem,
) -> str | None:
    status = _status(config, item)
    section = config.status_sections.get(status) if status else None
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
    args: dict[str, object] = {
        "content": title,
        "description": key_line(item.url),
        "labels": _desired_labels(config, wanted, ()),
    }
    project_name = target_project(config, item)
    project_id = workspace.projects.get(project_name) if project_name else None
    if project_name and project_id is None:
        plan.warnings.append(f"Todoist project '{project_name}' not found, using the Inbox")
    if project_id:
        args["project_id"] = project_id
    section_id = _section_id(config, workspace, project_id, item)
    if section_id:
        args["section_id"] = section_id
    plan.add(
        Command("item_add", args, uuid=create_uuid(item.url), temp_id=str(uuid.uuid4())),
        f"create: {title}",
    )


def _plan_update(
    config: Config,
    workspace: Workspace,
    wanted: Wanted,
    task: TaskInfo,
    plan: Plan,
) -> None:
    item = wanted.item
    changes: dict[str, object] = {}
    title = render_title(wanted.query, item)
    if task.content != title:
        changes["content"] = title
    labels = _desired_labels(config, wanted, task.labels)
    if set(labels) != set(task.labels):
        changes["labels"] = labels
    if changes:
        plan.add(
            Command("item_update", {"id": task.id, **changes}, uuid=str(uuid.uuid4())),
            f"update {sorted(changes)}: {title}",
        )
    section_id = _section_id(config, workspace, task.project_id, item)
    if section_id and section_id != task.section_id:
        plan.add(
            Command("item_move", {"id": task.id, "section_id": section_id}, uuid=str(uuid.uuid4())),
            f"move to section: {title}",
        )


def build_plan(
    config: Config,
    workspace: Workspace,
    wanted: dict[str, Wanted],
    active: Iterable[TaskInfo],
    completed: Iterable[TaskInfo],
) -> Plan:
    """Return the commands that make Todoist match GitHub.

    Args:
        config: Sync configuration.
        workspace: Todoist projects and sections.
        wanted: Open GitHub items by URL.
        active: Active Todoist tasks carrying the sync label.
        completed: Recently completed Todoist tasks carrying the sync label. Their items are
            not recreated: completing a task in Todoist dismisses it.

    Returns:
        The plan. It is empty when Todoist already matches.
    """
    plan = Plan()
    by_key: dict[str, TaskInfo] = {}
    for task in active:
        key = task_key(task.description)
        if key is None:
            continue
        if key in by_key:
            plan.warnings.append(f"Two active tasks for {key}: {by_key[key].id} and {task.id}")
            continue
        by_key[key] = task
    dismissed = {key for task in completed if (key := task_key(task.description))}

    for url, entry in wanted.items():
        task = by_key.get(url)
        if task is not None:
            _plan_update(config, workspace, entry, task, plan)
        elif url not in dismissed:
            _plan_create(config, workspace, entry, plan)

    for url, task in by_key.items():
        if url not in wanted:
            plan.add(
                Command("item_close", {"id": task.id}, uuid=str(uuid.uuid4())),
                f"complete: {task.content}",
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
) -> Plan:
    """Fetch both sides, plan, and apply the plan unless ``dry_run``.

    GitHub is read first and completely, so a GitHub outage never completes Todoist tasks.
    """
    wanted = fetch_wanted(config, github)
    plan = build_plan(
        config,
        todoist.workspace(),
        wanted,
        todoist.active_tasks(config.sync_label),
        todoist.completed_tasks(config.sync_label, days=config.completed_lookback_days),
    )
    for warning in plan.warnings:
        logger.warning(warning)
    if plan.commands and not dry_run:
        todoist.run_commands(plan.commands)
    return plan
