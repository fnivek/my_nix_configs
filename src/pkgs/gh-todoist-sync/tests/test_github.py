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
"""Tests for the gh-backed GitHub client. ``gh`` itself is faked."""

from __future__ import annotations

import json

from gh_todoist_sync.github import (
    build_search_query,
    GitHubClient,
    GitHubError,
    parse_item,
    ProjectStatus,
)
import pytest
from tests.conftest import FakeGh, HOST, issue_node, search_page


def test_search_single_page_returns_parsed_items() -> None:
    """An issue node becomes an item with its project status."""
    gh = FakeGh(responses=[search_page([issue_node(7)])])
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=gh)

    items = client.search('is:open', status_field='Status', use_projects=True)

    assert len(items) == 1
    assert items[0].kind == 'Issue'
    assert items[0].repo == 'acme/arm'
    assert items[0].projects == (ProjectStatus('Sprint', 'In Progress'),)


def test_search_follows_cursor_across_pages() -> None:
    """Every page is read: hasNextPage drives a second call with the end cursor."""
    gh = FakeGh(
        responses=[
            search_page([issue_node(1)], has_next=True, cursor='CUR1'),
            search_page([issue_node(2)]),
        ],
    )
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=gh)

    items = client.search('is:open', status_field='Status', use_projects=True)

    assert [item.number for item in items] == [1, 2]
    assert 'cursor=CUR1' in gh.calls[1]


def test_search_passes_host_and_variables_as_separate_arguments() -> None:
    """Arguments go as a list to gh with the configured host, never through a shell."""
    gh = FakeGh(responses=[search_page([])])
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=gh)

    client.search('is:open author:@me', status_field='Stage', use_projects=True)

    call = gh.calls[0]
    assert call[:5] == ['/bin/gh', 'api', 'graphql', '--hostname', HOST]
    assert 'searchQuery=is:open author:@me' in call
    assert 'statusField=Stage' in call


def test_search_without_projects_omits_status_variable() -> None:
    """Servers without Projects get a query that never mentions projectItems."""
    gh = FakeGh(responses=[search_page([])])
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=gh)

    client.search('is:open', status_field='Status', use_projects=False)

    assert not any(arg.startswith('statusField=') for arg in gh.calls[0])
    assert 'projectItems' not in build_search_query(use_projects=False)


def test_search_skips_nodes_that_are_not_issues_or_prs() -> None:
    """Discussions or empty nodes in results are ignored."""
    gh = FakeGh(responses=[search_page([{'__typename': 'Discussion'}, None, issue_node(3)])])
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=gh)

    items = client.search('q', status_field='Status', use_projects=True)

    assert [item.number for item in items] == [3]


@pytest.mark.parametrize(
    'response',
    [
        (1, '', 'HTTP 401: Bad credentials'),
        (0, 'not json', ''),
        (0, json.dumps({'errors': [{'message': "Field 'projectItems' doesn't exist"}]}), ''),
        (0, json.dumps({'data': None}), ''),
        (0, json.dumps({'data': {'search': {}}}), ''),
    ],
)
def test_search_bad_gh_response_raises_github_error(response: tuple[int, str, str]) -> None:
    """Every failure shape surfaces as GitHubError so the run stops before Todoist."""
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=FakeGh(responses=[response]))

    with pytest.raises(GitHubError):
        client.search('q', status_field='Status', use_projects=True)


def test_parse_item_missing_field_raises_github_error() -> None:
    """A node without a URL cannot be keyed and must not pass silently."""
    node = issue_node()
    del node['url']

    with pytest.raises(GitHubError):
        parse_item(node)


def test_parse_item_pull_request_without_status_has_none_status() -> None:
    """An unset status field reads as None, not as an error."""
    node = issue_node(status=None) | {'__typename': 'PullRequest'}
    node['projectItems']['nodes'][0]['status'] = None

    item = parse_item(node)

    assert item is not None
    assert item.kind == 'PR'
    assert item.projects == (ProjectStatus('Sprint', None),)


@pytest.mark.parametrize(('returncode', 'expected'), [(0, True), (1, False)])
def test_is_authenticated_follows_gh_auth_status(returncode: int, *, expected: bool) -> None:
    """Login state comes from `gh auth status --hostname`."""
    gh = FakeGh(responses=[(returncode, '', '')])
    client = GitHubClient(HOST, gh_path='/bin/gh', runner=gh)

    authenticated = client.is_authenticated()

    assert authenticated is expected
    assert gh.calls[0] == ['/bin/gh', 'auth', 'status', '--hostname', HOST]


def test_gh_missing_from_path_raises_github_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without gh on PATH the error says so instead of a FileNotFoundError trace."""
    monkeypatch.setenv('PATH', '')
    client = GitHubClient(HOST, runner=FakeGh())

    with pytest.raises(GitHubError, match='not on PATH'):
        client.is_authenticated()
