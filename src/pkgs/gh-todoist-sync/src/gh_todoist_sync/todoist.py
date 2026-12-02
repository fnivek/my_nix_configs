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
Talk to Todoist: reads through the official SDK, writes through the official Sync endpoint.

Writes use ``/api/v1/sync`` because only its command ``uuid`` is idempotent: Todoist skips a
command
whose ``uuid`` already succeeded and remembers it for at least 14 days. The REST endpoints ignore
``X-Request-Id``, so two machines creating the same task through them would make a duplicate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, UTC
import json
from typing import Any, TYPE_CHECKING

from gh_todoist_sync.config import MAX_COMPLETED_LOOKBACK_DAYS
import httpx
from todoist_api_python.api import TodoistAPI

if TYPE_CHECKING:
    from collections.abc import Iterable

SYNC_URL = 'https://api.todoist.com/api/v1/sync'
SYNC_BATCH_SIZE = 100
SYNC_TIMEOUT_SECONDS = 60.0
PAGE_LIMIT = 200
INBOX_NAME = 'Inbox'
NO_SECTION_NAME = '(no section)'


class TodoistError(RuntimeError):
    """A Todoist request failed or one of its commands was rejected."""


@dataclass(frozen=True)
class TaskInfo:
    """
    The parts of a Todoist task the sync reads.

    :ivar id: Task id.
    :ivar content: Task title.
    :ivar description: Task description, which carries the GitHub key line.
    :ivar project_id: Project the task is in now.
    :ivar section_id: Section the task is in now, if any.
    :ivar labels: Labels on the task.
    :ivar completed_at: When it was completed, for completed tasks.
    """

    id: str
    content: str
    description: str
    project_id: str
    section_id: str | None
    labels: tuple[str, ...]
    completed_at: datetime | None = None


@dataclass(frozen=True)
class Command:
    """
    One Sync API command.

    :ivar type: Command name, for example ``item_add``.
    :ivar args: Command arguments.
    :ivar uuid: Idempotency key. Todoist skips a command whose uuid already succeeded.
    :ivar temp_id: Temporary id for created resources.
    """

    type: str
    args: dict[str, Any]
    uuid: str
    temp_id: str | None = None

    def to_json(self) -> dict[str, Any]:
        """Return the command in the Sync API's wire format."""
        data: dict[str, Any] = {'type': self.type, 'uuid': self.uuid, 'args': self.args}
        if self.temp_id is not None:
            data['temp_id'] = self.temp_id
        return data


@dataclass(frozen=True)
class Workspace:
    """
    Projects and sections, looked up by name.

    :ivar projects: Project name to id. The first project with a name wins.
    :ivar sections: ``(project id, section name)`` to section id.
    :ivar inbox_id: Id of the Inbox, where tasks no mapping covers go. ``None`` when unknown.
    """

    projects: dict[str, str] = field(default_factory=dict)
    sections: dict[tuple[str, str], str] = field(default_factory=dict)
    inbox_id: str | None = None

    def section_names(self) -> list[str]:
        """Return every distinct section name, sorted."""
        return sorted({name for _, name in self.sections})

    def project_name(self, project_id: str | None) -> str:
        """Return a project's name for display. No project means the Inbox."""
        if project_id is None:
            return INBOX_NAME
        names = [name for name, known_id in self.projects.items() if known_id == project_id]
        return names[0] if names else f'(unknown project {project_id})'

    def section_name(self, section_id: str | None) -> str:
        """Return a section's name for display."""
        if section_id is None:
            return NO_SECTION_NAME
        names = [name for (_, name), known_id in self.sections.items() if known_id == section_id]
        return names[0] if names else f'(unknown section {section_id})'


def _task_info(task: Any) -> TaskInfo:  # noqa: ANN401 - SDK Task model
    return TaskInfo(
        id=task.id,
        content=task.content,
        description=task.description or '',
        project_id=task.project_id,
        section_id=task.section_id,
        labels=tuple(task.labels or ()),
        completed_at=task.completed_at,
    )


class TodoistClient:
    """The Todoist calls the sync makes."""

    def __init__(self, token: str, *, client: httpx.Client | None = None) -> None:
        """
        Create a client.

        :param token: Todoist API token.
        :param client: HTTP client shared by the SDK and the Sync calls. Tests pass a mock
            transport.
        """
        self._token = token
        self._http = client or httpx.Client(timeout=SYNC_TIMEOUT_SECONDS)
        self._api = TodoistAPI(token, client=self._http)

    def active_tasks(self, label: str) -> list[TaskInfo]:
        """Return every active task carrying ``label``."""
        return [
            _task_info(task)
            for page in self._api.get_tasks(label=label, limit=PAGE_LIMIT)
            for task in page
        ]

    def completed_tasks(self, label: str) -> list[TaskInfo]:
        """Return tasks with ``label`` completed in the longest window Todoist allows."""
        until = datetime.now(tz=UTC)
        since = until - timedelta(days=MAX_COMPLETED_LOOKBACK_DAYS)
        pages = self._api.get_completed_tasks_by_completion_date(
            since=since,
            until=until,
            filter_query=f'@{label}',
            limit=PAGE_LIMIT,
        )
        return [_task_info(task) for page in pages for task in page]

    def workspace(self) -> Workspace:
        """Return every active project and section."""
        projects: dict[str, str] = {}
        inbox_id = None
        for page in self._api.get_projects(limit=PAGE_LIMIT):
            for project in page:
                projects.setdefault(project.name, project.id)
                if project.is_inbox_project:
                    inbox_id = project.id
        sections: dict[tuple[str, str], str] = {}
        for section_page in self._api.get_sections(limit=PAGE_LIMIT):
            for section in section_page:
                sections.setdefault((section.project_id, section.name), section.id)
        return Workspace(projects=projects, sections=sections, inbox_id=inbox_id)

    def run_commands(self, commands: Iterable[Command]) -> None:
        """
        Send commands to the Sync endpoint in batches.

        :raises TodoistError: The request failed or Todoist rejected a command. Commands in other
            batches may already have run. Rerunning is safe.
        """
        pending = list(commands)
        errors: list[str] = []
        for start in range(0, len(pending), SYNC_BATCH_SIZE):
            end = start + SYNC_BATCH_SIZE
            batch = pending[start:end]
            try:
                response = self._http.post(
                    SYNC_URL,
                    headers={'Authorization': f'Bearer {self._token}'},
                    data={'commands': json.dumps([command.to_json() for command in batch])},
                )
                response.raise_for_status()
                statuses = response.json().get('sync_status', {})
            except (httpx.HTTPError, ValueError) as error:
                msg = f'Todoist sync request failed: {error}'
                raise TodoistError(msg) from error
            errors.extend(
                f'{command.type} {command.args}: {statuses.get(command.uuid)}'
                for command in batch
                if statuses.get(command.uuid) != 'ok'
            )
        if errors:
            msg = 'Todoist rejected commands:\n' + '\n'.join(errors)
            raise TodoistError(msg)
