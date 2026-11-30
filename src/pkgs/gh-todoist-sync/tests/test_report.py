# Copyright 2026 Kevin French
"""Tests for the change report: every property by name, before and after."""

from __future__ import annotations

import pytest

from gh_todoist_sync.report import (
    describe_create,
    describe_done,
    describe_update,
    plain,
    summary,
)
from gh_todoist_sync.todoist import Workspace
from tests.conftest import make_task

URL = "https://github.example.com/acme/robot/pull/5"
WORKSPACE = Workspace(
    projects={"Robot": "p-robot"},
    sections={("p-robot", "WIP"): "s-wip", ("p-robot", "Blocked"): "s-blocked"},
)


def test_plain_reduces_markdown_links_to_text() -> None:
    """Titles read as text in the journal, the URL gets its own line."""
    title = "Review [acme/robot](https://x/acme/robot) [PR#5 Fix](https://x/pull/5)"

    text = plain(title)

    assert text == "Review acme/robot PR#5 Fix"


def test_describe_create_shows_project_section_and_labels_by_name() -> None:
    """A new task lists where it goes and how it is labelled."""
    text = describe_create(
        WORKSPACE,
        title="Review [acme/robot](u) PR#5",
        url=URL,
        project_id="p-robot",
        section_id="s-wip",
        labels=["gh", "gh_review"],
    )

    assert text == (
        "CREATE  Review acme/robot PR#5\n"
        f"        {URL}\n"
        "        project: Robot | section: WIP | labels: gh, gh_review"
    )


def test_describe_create_without_project_or_section_says_inbox() -> None:
    """No project means the Inbox and no section is said in words."""
    text = describe_create(
        WORKSPACE,
        title="T",
        url=URL,
        project_id=None,
        section_id=None,
        labels=[],
    )

    assert text.endswith("project: Inbox | section: (no section) | labels: (none)")


def test_describe_update_shows_each_change_before_and_after() -> None:
    """Title, labels and section each get an old -> new line."""
    task = make_task(
        content="Mine [acme/robot](u) PR#5",
        project_id="p-robot",
        section_id="s-blocked",
        labels=("state_waiting", "gh", "gh_authored"),
    )

    text = describe_update(
        WORKSPACE,
        task,
        url=URL,
        title="Address review on [acme/robot](u) PR#5",
        labels=["state_waiting", "gh", "gh_changes_requested"],
        section_id="s-wip",
    )

    assert text == (
        "UPDATE  Address review on acme/robot PR#5\n"
        f"        {URL}\n"
        "        title: Mine acme/robot PR#5 -> Address review on acme/robot PR#5\n"
        "        labels: state_waiting, gh, gh_authored"
        " -> state_waiting, gh, gh_changes_requested\n"
        "        section: Blocked -> WIP (project Robot)"
    )


def test_describe_update_section_only_keeps_current_title() -> None:
    """A move alone names the task by its current title and shows only the section line."""
    task = make_task(content="Review PR#5", project_id="p-robot", section_id="s-blocked")

    text = describe_update(WORKSPACE, task, url=URL, title=None, labels=None, section_id="s-wip")

    assert text == (
        f"UPDATE  Review PR#5\n        {URL}\n        section: Blocked -> WIP (project Robot)"
    )


def test_describe_update_reopened_shows_where_and_why() -> None:
    """A reopened task says where it is and that GitHub still has it open."""
    task = make_task(content="Review PR#5", project_id="p-robot", section_id="s-wip")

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
        "REOPEN  Review PR#5\n"
        f"        {URL}\n"
        "        project: Robot | section: WIP\n"
        "        reason: completed in Todoist but still open on GitHub. Finish it on GitHub."
    )


def test_describe_done_shows_where_the_task_was_and_why() -> None:
    """Completing says which task, where it lived and the reason."""
    task = make_task(content="Review PR#5", project_id="p-robot", section_id="s-wip")

    text = describe_done(WORKSPACE, task, url=URL)

    assert text == (
        "DONE    Review PR#5\n"
        f"        {URL}\n"
        "        project: Robot | section: WIP\n"
        "        reason: no longer matches any search (closed, merged, reviewed or unassigned)"
    )


@pytest.mark.parametrize(
    ("project_id", "section_id", "expected"),
    [
        ("p-gone", None, "project: (unknown project p-gone) | section: (no section)"),
        ("p-robot", "s-gone", "project: Robot | section: (unknown section s-gone)"),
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
    ("count", "dry_run", "expected"),
    [
        (0, True, "No changes. Todoist already matches GitHub."),
        (0, False, "No changes. Todoist already matches GitHub."),
        (3, True, "Dry run: 3 change(s) planned. Nothing was sent to Todoist."),
        (3, False, "3 change(s) applied to Todoist."),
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
