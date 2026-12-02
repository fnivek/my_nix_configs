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
"""Tests for the Todoist client. The Todoist HTTP API is faked with httpx.MockTransport."""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

from gh_todoist_sync.todoist import Command, SYNC_BATCH_SIZE, TodoistClient, TodoistError
import pytest
from tests.conftest import api_task, FakeTodoist


def _command(number: int) -> Command:
    return Command('item_close', {'id': str(number)}, uuid=f'uuid-{number}')


def test_active_tasks_queries_by_label_and_maps_fields() -> None:
    """Active tasks are read through the SDK, filtered by the sync label."""
    fake = FakeTodoist(tasks=[api_task('t1', 'gh-todoist-sync: url', labels=['gh', 'mine'])])
    client = TodoistClient('token', client=fake.client())

    tasks = client.active_tasks('gh')

    assert [(t.id, t.labels, t.description) for t in tasks] == [
        ('t1', ('gh', 'mine'), 'gh-todoist-sync: url'),
    ]
    assert fake.requests[0].url.params['label'] == 'gh'


def test_completed_tasks_filters_by_label_and_keeps_completion_time() -> None:
    """Completed tasks come from the completion-date endpoint with an @label filter."""
    done = api_task('c1', 'gh-todoist-sync: url') | {'completed_at': '2026-11-20T10:00:00.000000Z'}
    fake = FakeTodoist(completed=[done])
    client = TodoistClient('token', client=fake.client())

    tasks = client.completed_tasks('gh')

    assert [t.id for t in tasks] == ['c1']
    assert tasks[0].completed_at == datetime(2026, 11, 20, 10, tzinfo=UTC)
    assert fake.requests[0].url.params['filter_query'] == '@gh'


def test_completed_tasks_asks_for_the_longest_window() -> None:
    """The window is 89 days, the most Todoist answers, so old completions can be reopened."""
    fake = FakeTodoist()
    client = TodoistClient('token', client=fake.client())

    client.completed_tasks('gh')

    params = fake.requests[0].url.params
    since = datetime.fromisoformat(params['since'])
    until = datetime.fromisoformat(params['until'])
    assert until - since == timedelta(days=89)


def test_workspace_maps_projects_and_sections_by_name() -> None:
    """Names from config resolve to ids through one projects and one sections read."""
    client = TodoistClient('token', client=FakeTodoist().client())

    workspace = client.workspace()

    assert workspace.projects == {'Inbox': 'p-inbox', 'Work': 'p-work'}
    assert workspace.inbox_id == 'p-inbox'
    assert workspace.sections == {('p-work', 'WIP'): 's-wip'}
    assert workspace.section_names() == ['WIP']


def test_run_commands_sends_uuid_and_temp_id_with_bearer_token() -> None:
    """Commands reach the Sync endpoint in wire format with the caller's uuid."""
    fake = FakeTodoist()
    client = TodoistClient('secret-token', client=fake.client())
    command = Command('item_add', {'content': 'x'}, uuid='fixed-uuid', temp_id='tmp')

    client.run_commands([command])

    assert fake.sync_commands() == [
        {'type': 'item_add', 'uuid': 'fixed-uuid', 'args': {'content': 'x'}, 'temp_id': 'tmp'},
    ]
    assert fake.requests[0].headers['Authorization'] == 'Bearer secret-token'


def test_run_commands_splits_large_plans_into_batches() -> None:
    """More commands than one request allows go out in several requests."""
    fake = FakeTodoist()
    client = TodoistClient('token', client=fake.client())

    client.run_commands([_command(n) for n in range(SYNC_BATCH_SIZE + 1)])

    assert len(fake.requests) == 2
    assert len(fake.sync_commands()) == SYNC_BATCH_SIZE + 1


def test_run_commands_rejected_command_raises_with_its_error() -> None:
    """A command Todoist rejects is reported, not swallowed."""
    error = {'error_code': 22, 'error': 'Item not found'}
    fake = FakeTodoist(sync_status={'uuid-1': error})
    client = TodoistClient('token', client=fake.client())

    with pytest.raises(TodoistError, match='Item not found'):
        client.run_commands([_command(1)])


def test_run_commands_http_error_raises_todoist_error() -> None:
    """An HTTP failure becomes TodoistError so the CLI exits non-zero cleanly."""
    fake = FakeTodoist(sync_http_status=503)
    client = TodoistClient('token', client=fake.client())

    with pytest.raises(TodoistError, match='request failed'):
        client.run_commands([_command(1)])


def test_run_commands_empty_plan_makes_no_request() -> None:
    """Nothing to do means no call to Todoist."""
    fake = FakeTodoist()
    client = TodoistClient('token', client=fake.client())

    client.run_commands([])

    assert fake.requests == []
