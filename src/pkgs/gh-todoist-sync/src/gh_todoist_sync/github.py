# Copyright 2026 Kevin French
"""Read issues and pull requests through the official ``gh`` CLI.

``gh`` holds the GitHub Enterprise credentials (``gh auth login --hostname``), so this tool never
sees or stores a GitHub token.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

GH_EXECUTABLE = "gh"
SEARCH_PAGE_SIZE = 50
PROJECT_ITEMS_LIMIT = 10

_ITEM_FIELDS = """
        number
        title
        url
        state
        repository { nameWithOwner url }
        {project_items}
"""

_PROJECT_ITEMS = """
        projectItems(first: {limit}) {{
          nodes {{
            project {{ title }}
            status: fieldValueByName(name: $statusField) {{
              ... on ProjectV2ItemFieldSingleSelectValue {{ name }}
            }}
          }}
        }}
"""

_SEARCH_QUERY = """
query($searchQuery: String!, $cursor: String{status_variable}) {{
  search(query: $searchQuery, type: ISSUE, first: {page_size}, after: $cursor) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{
      __typename
      ... on Issue {{ {fields} }}
      ... on PullRequest {{ {fields} }}
    }}
  }}
}}
"""

Runner = Callable[..., subprocess.CompletedProcess[str]]


class GitHubError(RuntimeError):
    """A ``gh`` call failed or returned data this tool does not understand."""


@dataclass(frozen=True)
class ProjectStatus:
    """Membership of an item in one GitHub project.

    Attributes:
        project: Title of the GitHub project.
        status: Value of the status field, or ``None`` when unset.
    """

    project: str
    status: str | None


@dataclass(frozen=True)
class GitHubItem:
    """An issue or pull request returned by a search.

    Attributes:
        kind: ``PR`` or ``Issue``.
        number: Issue or pull request number.
        title: Title on GitHub.
        url: Web URL. This is the item's identity in Todoist.
        state: ``OPEN``, ``CLOSED`` or ``MERGED``.
        repo: ``owner/repo``.
        repo_url: Web URL of the repository.
        projects: GitHub projects the item belongs to.
    """

    kind: str
    number: int
    title: str
    url: str
    state: str
    repo: str
    repo_url: str
    projects: tuple[ProjectStatus, ...] = ()

    @property
    def is_open(self) -> bool:
        """Whether the item is still open on GitHub."""
        return self.state == "OPEN"


def build_search_query(*, use_projects: bool) -> str:
    """Return the GraphQL search document, with or without GitHub Projects fields."""
    project_items = _PROJECT_ITEMS.format(limit=PROJECT_ITEMS_LIMIT) if use_projects else ""
    fields = _ITEM_FIELDS.replace("{project_items}", project_items)
    return _SEARCH_QUERY.format(
        status_variable=", $statusField: String!" if use_projects else "",
        page_size=SEARCH_PAGE_SIZE,
        fields=fields,
    )


def parse_item(node: dict[str, Any]) -> GitHubItem | None:
    """Convert one search result node to a :class:`GitHubItem`.

    Returns:
        The item, or ``None`` for result types that are neither issues nor pull requests.

    Raises:
        GitHubError: A required field is missing.
    """
    typename = node.get("__typename")
    if typename not in {"Issue", "PullRequest"}:
        return None
    try:
        projects = tuple(
            ProjectStatus(
                project=project_item["project"]["title"],
                status=(project_item.get("status") or {}).get("name"),
            )
            for project_item in (node.get("projectItems") or {}).get("nodes", [])
            if project_item and project_item.get("project")
        )
        return GitHubItem(
            kind="PR" if typename == "PullRequest" else "Issue",
            number=int(node["number"]),
            title=node["title"],
            url=node["url"],
            state=node["state"],
            repo=node["repository"]["nameWithOwner"],
            repo_url=node["repository"]["url"],
            projects=projects,
        )
    except (KeyError, TypeError, ValueError) as error:
        msg = f"Unexpected search result shape: {error!r}"
        raise GitHubError(msg) from error


class GitHubClient:
    """Run GraphQL searches against one GitHub host through ``gh``."""

    def __init__(
        self,
        host: str,
        *,
        gh_path: str | None = None,
        runner: Runner = subprocess.run,
    ) -> None:
        """Create a client.

        Args:
            host: GitHub Enterprise hostname, for example ``github.example.com``.
            gh_path: Path to ``gh``. Looked up on ``PATH`` when omitted.
            runner: Replacement for :func:`subprocess.run`, used by tests.
        """
        self.host = host
        self._gh_path = gh_path
        self._runner = runner

    def _gh(self) -> str:
        path = self._gh_path or shutil.which(GH_EXECUTABLE)
        if path is None:
            msg = "The gh CLI is not on PATH"
            raise GitHubError(msg)
        return path

    def _run(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        # Arguments go as a list, never through a shell.
        return self._runner([self._gh(), *args], capture_output=True, text=True, check=False)

    def is_authenticated(self) -> bool:
        """Whether ``gh`` holds working credentials for the host."""
        return self._run(["auth", "status", "--hostname", self.host]).returncode == 0

    def graphql(self, query: str, variables: dict[str, str]) -> dict[str, Any]:
        """Run one GraphQL request and return its ``data`` object.

        Raises:
            GitHubError: ``gh`` failed or the response is not the expected JSON.
        """
        args = ["api", "graphql", "--hostname", self.host, "-f", f"query={query}"]
        for name, value in variables.items():
            args += ["-f", f"{name}={value}"]
        result = self._run(args)
        if result.returncode != 0:
            msg = f"gh api graphql failed: {result.stderr.strip() or result.stdout.strip()}"
            raise GitHubError(msg)
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            msg = f"gh returned invalid JSON: {error}"
            raise GitHubError(msg) from error
        if payload.get("errors"):
            msg = f"GraphQL errors: {payload['errors']}"
            raise GitHubError(msg)
        data = payload.get("data")
        if not isinstance(data, dict):
            msg = "GraphQL response has no data"
            raise GitHubError(msg)
        return data

    def search(
        self,
        search_query: str,
        *,
        status_field: str,
        use_projects: bool,
    ) -> list[GitHubItem]:
        """Return every issue and pull request matching ``search_query``, all pages.

        Raises:
            GitHubError: Any page fails. Partial results are never returned.
        """
        document = build_search_query(use_projects=use_projects)
        variables = {"searchQuery": search_query}
        if use_projects:
            variables["statusField"] = status_field
        items: list[GitHubItem] = []
        while True:
            data = self.graphql(document, variables)
            try:
                search = data["search"]
                nodes = search["nodes"]
                page_info = search["pageInfo"]
            except (KeyError, TypeError) as error:
                msg = f"Unexpected search response shape: {error!r}"
                raise GitHubError(msg) from error
            items.extend(item for node in nodes if node and (item := parse_item(node)))
            if not page_info.get("hasNextPage"):
                return items
            variables["cursor"] = page_info["endCursor"]
