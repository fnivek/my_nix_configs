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
"""Shared builders for tests. Only external systems (gh, the Todoist HTTP API) are faked."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import subprocess
from typing import Any

from gh_todoist_sync.config import Config, QueryConfig
from gh_todoist_sync.github import GitHubItem, ProjectStatus
from gh_todoist_sync.todoist import TaskInfo, Workspace
import httpx
import pytest

HOST = 'github.example.com'
REVIEW = QueryConfig(
    name='review',
    search='is:open review-requested:@me',
    title='Review {repo} #{number} {title}',
    labels=('gh_review',),
)
ASSIGNED = QueryConfig(
    name='assigned',
    search='is:open assignee:@me',
    title='{kind}#{number} {title}',
    labels=('gh_assigned',),
)


def make_item(  # noqa: PLR0913 - test builder with defaults
    number: int = 5,
    *,
    repo: str = 'acme/robot',
    state: str = 'OPEN',
    title: str = 'Fix motor',
    kind: str = 'PR',
    projects: tuple[ProjectStatus, ...] = (),
) -> GitHubItem:
    """Build a GitHub item with a URL derived from repo and number."""
    return GitHubItem(
        kind=kind,
        number=number,
        title=title,
        url=f'https://{HOST}/{repo}/pull/{number}',
        state=state,
        repo=repo,
        repo_url=f'https://{HOST}/{repo}',
        projects=projects,
    )


def make_task(  # noqa: PLR0913 - test builder with defaults
    task_id: str = 't1',
    *,
    url: str | None = None,
    content: str = 'Review acme/robot #5 Fix motor',
    project_id: str = 'p-robot',
    section_id: str | None = None,
    labels: tuple[str, ...] = ('gh', 'gh_review'),
    extra_description: str = '',
) -> TaskInfo:
    """Build a Todoist task tied to ``url`` (the default item's URL when omitted)."""
    key_url = url or f'https://{HOST}/acme/robot/pull/5'
    return TaskInfo(
        id=task_id,
        content=content,
        description=f'{extra_description}gh-todoist-sync: {key_url}',
        project_id=project_id,
        section_id=section_id,
        labels=labels,
    )


@pytest.fixture
def config() -> Config:
    """Return a configuration with every mapping kind filled in."""
    return Config(
        github_host=HOST,
        default_project='Work',
        queries=(REVIEW, ASSIGNED),
        repo_projects={'acme/robot': 'Robot'},
        github_projects={'Sprint': 'Sprint board'},
        status_sections={'In Progress': 'WIP', 'Blocked': 'Blocked'},
    )


@pytest.fixture
def workspace() -> Workspace:
    """Return Todoist projects and sections matching the ``config`` fixture."""
    return Workspace(
        projects={
            'Inbox': 'p-inbox',
            'Work': 'p-work',
            'Robot': 'p-robot',
            'Sprint board': 'p-sprint',
        },
        inbox_id='p-inbox',
        sections={
            ('p-robot', 'WIP'): 's-robot-wip',
            ('p-robot', 'Blocked'): 's-robot-blocked',
            ('p-sprint', 'WIP'): 's-sprint-wip',
        },
    )


@dataclass
class FakeGh:
    """
    Stand-in for ``subprocess.run`` that answers ``gh`` calls from a queue.

    :ivar responses: ``(returncode, stdout, stderr)`` answers, consumed in order.
    :ivar calls: Argument lists received.
    """

    responses: list[tuple[int, str, str]] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)

    def __call__(
        self,
        args: list[str],
        **_: Any,  # noqa: ANN401
    ) -> subprocess.CompletedProcess[str]:
        """Record the call and return the next queued answer."""
        self.calls.append(args)
        returncode, stdout, stderr = self.responses.pop(0)
        return subprocess.CompletedProcess(args, returncode, stdout, stderr)


def search_page(
    nodes: list[dict[str, Any] | None],
    *,
    has_next: bool = False,
    cursor: str | None = None,
) -> tuple[int, str, str]:
    """Return a successful gh answer holding one page of search results."""
    payload = {
        'data': {
            'search': {
                'pageInfo': {'hasNextPage': has_next, 'endCursor': cursor},
                'nodes': nodes,
            },
        },
    }
    return (0, json.dumps(payload), '')


def issue_node(number: int = 7, *, status: str | None = 'In Progress') -> dict[str, Any]:
    """Return a GraphQL Issue node in one project."""
    return {
        '__typename': 'Issue',
        'number': number,
        'title': 'Calibrate arm',
        'url': f'https://{HOST}/acme/arm/issues/{number}',
        'state': 'OPEN',
        'repository': {'nameWithOwner': 'acme/arm', 'url': f'https://{HOST}/acme/arm'},
        'projectItems': {
            'nodes': [{'project': {'title': 'Sprint'}, 'status': {'name': status}}],
        },
    }


def api_task(
    task_id: str,
    description: str,
    *,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Return a task as the Todoist API v1 sends it."""
    return {
        'id': task_id,
        'content': f'Task {task_id}',
        'description': description,
        'project_id': 'p-work',
        'section_id': None,
        'parent_id': None,
        'labels': labels if labels is not None else ['gh'],
        'priority': 1,
        'due': None,
        'deadline': None,
        'duration': None,
        'is_collapsed': False,
        'child_order': 1,
        'responsible_uid': None,
        'assigned_by_uid': None,
        'completed_at': None,
        'added_by_uid': 'u1',
        'added_at': '2026-11-01T10:00:00.000000Z',
        'updated_at': '2026-11-01T10:00:00.000000Z',
    }


@dataclass
class FakeTodoist:
    """
    Todoist HTTP API stand-in served through ``httpx.MockTransport``.

    :ivar tasks: Active tasks returned by ``GET /tasks``.
    :ivar completed: Tasks returned by the completed-tasks endpoint.
    :ivar sync_status: Override for a command uuid's status. Missing uuids answer ``ok``.
    :ivar sync_http_status: HTTP status of the sync endpoint.
    :ivar requests: Every request received.
    """

    tasks: list[dict[str, Any]] = field(default_factory=list)
    completed: list[dict[str, Any]] = field(default_factory=list)
    sync_status: dict[str, Any] = field(default_factory=dict)
    sync_http_status: int = 200
    requests: list[httpx.Request] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        """Answer one request by path."""
        self.requests.append(request)
        routes = {
            '/api/v1/tasks': {'results': self.tasks, 'next_cursor': None},
            '/api/v1/tasks/completed/by_completion_date': {
                'items': self.completed,
                'next_cursor': None,
            },
            '/api/v1/projects': {
                'results': [_project('p-inbox', 'Inbox', inbox=True), _project('p-work', 'Work')],
                'next_cursor': None,
            },
            '/api/v1/sections': {
                'results': [_section('s-wip', 'p-work', 'WIP')],
                'next_cursor': None,
            },
        }
        if request.url.path == '/api/v1/sync':
            commands = json.loads(dict(httpx.QueryParams(request.content.decode()))['commands'])
            status = {c['uuid']: self.sync_status.get(c['uuid'], 'ok') for c in commands}
            return httpx.Response(self.sync_http_status, json={'sync_status': status})
        return httpx.Response(200, json=routes[request.url.path])

    def client(self) -> httpx.Client:
        """Return an HTTP client wired to this fake."""
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def sync_commands(self) -> list[dict[str, Any]]:
        """Return every command sent to the sync endpoint."""
        return [
            command
            for request in self.requests
            if request.url.path == '/api/v1/sync'
            for command in json.loads(
                dict(httpx.QueryParams(request.content.decode()))['commands'],
            )
        ]


def _project(project_id: str, name: str, *, inbox: bool = False) -> dict[str, Any]:
    return {
        'id': project_id,
        'name': name,
        'inbox_project': inbox,
        'description': '',
        'child_order': 1,
        'color': 'grey',
        'is_collapsed': False,
        'is_shared': False,
        'is_favorite': False,
        'is_archived': False,
        'can_assign_tasks': False,
        'view_style': 'list',
        'created_at': '2026-01-01T00:00:00.000000Z',
        'updated_at': '2026-01-01T00:00:00.000000Z',
    }


def _section(section_id: str, project_id: str, name: str) -> dict[str, Any]:
    return {
        'id': section_id,
        'name': name,
        'project_id': project_id,
        'is_collapsed': False,
        'section_order': 1,
    }
