# Copyright 2026 Kevin French
"""Describe planned changes in words: names instead of ids, before and after values.

Each function returns one block of text per task. The first line names the action and the task,
the following lines are indented details, so the journal reads like a change log.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gh_todoist_sync.todoist import TaskInfo, Workspace

INDENT = " " * 8
NONE_TEXT = "(none)"
DONE_REASON = "no longer matches any search (closed, merged, reviewed or unassigned)"
REOPEN_REASON = "completed in Todoist but still open on GitHub. Finish it on GitHub."
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def plain(title: str) -> str:
    """Return a task title with Markdown links reduced to their text."""
    return _MARKDOWN_LINK.sub(r"\1", title)


def _labels(labels: Sequence[str]) -> str:
    return ", ".join(labels) if labels else NONE_TEXT


def _block(action: str, title: str, url: str | None, details: list[str]) -> str:
    lines = [f"{action:<8}{plain(title)}"]
    if url:
        lines.append(f"{INDENT}{url}")
    lines += [f"{INDENT}{detail}" for detail in details]
    return "\n".join(lines)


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
        f"project: {workspace.project_name(project_id)} | "
        f"section: {workspace.section_name(section_id)} | labels: {_labels(labels)}"
    )
    return _block("CREATE", title, url, [where])


def describe_update(  # noqa: PLR0913 - before and after of each changed property
    workspace: Workspace,
    task: TaskInfo,
    *,
    url: str,
    title: str | None,
    labels: Sequence[str] | None,
    section_id: str | None,
    reopened: bool = False,
) -> str:
    """Describe the changes to an existing task. ``None`` means that property is unchanged.

    A reopened task also shows where it is and why it came back.
    """
    details: list[str] = []
    if reopened:
        details.append(
            f"project: {workspace.project_name(task.project_id)} | "
            f"section: {workspace.section_name(task.section_id)}",
        )
    if title is not None:
        details.append(f"title: {plain(task.content)} -> {plain(title)}")
    if labels is not None:
        details.append(f"labels: {_labels(task.labels)} -> {_labels(labels)}")
    if section_id is not None:
        details.append(
            f"section: {workspace.section_name(task.section_id)} -> "
            f"{workspace.section_name(section_id)} "
            f"(project {workspace.project_name(task.project_id)})",
        )
    if reopened:
        details.append(f"reason: {REOPEN_REASON}")
    return _block("REOPEN" if reopened else "UPDATE", title or task.content, url, details)


def describe_done(workspace: Workspace, task: TaskInfo, *, url: str) -> str:
    """Describe completing a task whose GitHub item no longer needs you."""
    where = (
        f"project: {workspace.project_name(task.project_id)} | "
        f"section: {workspace.section_name(task.section_id)}"
    )
    return _block("DONE", task.content, url, [where, f"reason: {DONE_REASON}"])


def summary(count: int, *, dry_run: bool) -> str:
    """Return the closing line of a run."""
    if count == 0:
        return "No changes. Todoist already matches GitHub."
    if dry_run:
        return f"Dry run: {count} change(s) planned. Nothing was sent to Todoist."
    return f"{count} change(s) applied to Todoist."
