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
Load and save the sync configuration and the Todoist token.

The configuration holds no secrets and lives in ``$XDG_CONFIG_HOME/gh-todoist-sync/config.toml``.
The Todoist token lives beside it in ``todoist_token`` with mode 0600, or in the
``TODOIST_API_TOKEN`` environment variable. GitHub credentials stay in the ``gh`` CLI's own store.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import tomllib
from typing import Any

import tomli_w

APP_NAME = 'gh-todoist-sync'
CONFIG_FILE_NAME = 'config.toml'
TOKEN_FILE_NAME = 'todoist_token'  # noqa: S105 - a file name, not a secret
TOKEN_ENV_VAR = 'TODOIST_API_TOKEN'  # noqa: S105 - a variable name, not a secret
TOKEN_FILE_MODE = 0o600

DEFAULT_SYNC_LABEL = 'gh'
DEFAULT_STATUS_FIELD = 'Status'
DEFAULT_COMPLETED_LOOKBACK_DAYS = 0
# Todoist answers completed-task queries for at most this many days at once.
MAX_COMPLETED_LOOKBACK_DAYS = 89
# Status key for items on no project board, or with the status field unset.
NO_STATUS = '(no status)'
# Status key that matches every status not listed, and no status when NO_STATUS is not listed.
ANY_STATUS = '*'


class ConfigError(ValueError):
    """The configuration file or token is missing or invalid."""


@dataclass(frozen=True)
class QueryConfig:
    """
    One GitHub search whose results become Todoist tasks.

    :ivar name: Short identifier shown in logs.
    :ivar search: GitHub issue search string, for example ``is:open review-requested:@me``.
    :ivar title: Template for the task content. Placeholders: ``{repo}``, ``{repo_url}``,
        ``{number}``, ``{title}``, ``{url}`` and ``{kind}`` (``PR`` or ``Issue``).
    :ivar labels: Todoist labels the sync owns and applies to tasks from this query.
    :ivar status_sections: GitHub status to Todoist section for this query only. Checked before
        the global table. Keys match case-insensitively. ``"(no status)"`` matches items on
        no project board, ``"*"`` matches anything else.
    """

    name: str
    search: str
    title: str
    labels: tuple[str, ...] = ()
    status_sections: dict[str, str] = field(default_factory=dict)


_MY_OPEN_PRS = 'is:open is:pr archived:false author:@me'
_PR_LINKS = '[{repo}]({repo_url}) [PR#{number} {title}]({url})'

# Order is priority: an item takes the first query it matches, so the narrow "you are holding it
# up" searches come before the broad ones.
DEFAULT_QUERIES: tuple[QueryConfig, ...] = (
    QueryConfig(
        name='changes_requested',
        search=f'{_MY_OPEN_PRS} review:changes_requested',
        title=f'Address review on {_PR_LINKS}',
        labels=('gh_changes_requested',),
        status_sections={ANY_STATUS: 'WIP'},
    ),
    QueryConfig(
        name='ci_failing',
        search=f'{_MY_OPEN_PRS} status:failure',
        title=f'Fix CI on {_PR_LINKS}',
        labels=('gh_ci_failing',),
        status_sections={ANY_STATUS: 'WIP'},
    ),
    QueryConfig(
        name='approved',
        search=f'{_MY_OPEN_PRS} review:approved',
        title=f'Merge {_PR_LINKS}',
        labels=('gh_approved',),
        status_sections={ANY_STATUS: 'WIP'},
    ),
    QueryConfig(
        name='drafts',
        search=f'{_MY_OPEN_PRS} draft:true',
        title=f'Finish draft {_PR_LINKS}',
        labels=('gh_draft',),
        status_sections={ANY_STATUS: 'WIP'},
    ),
    QueryConfig(
        name='review',
        search='is:open is:pr archived:false review-requested:@me',
        title=f'Review {_PR_LINKS}',
        labels=('gh_review',),
        # A review is actionable once the PR is in review, or when it is on no board (the
        # request itself says it is ready). Any other status means it still waits on others.
        status_sections={'In Review': 'WIP', NO_STATUS: 'WIP', ANY_STATUS: 'Blocked'},
    ),
    QueryConfig(
        name='assigned',
        search='is:open archived:false assignee:@me',
        title='[{repo}]({repo_url}) [{kind}#{number} {title}]({url})',
        labels=('gh_assigned',),
        # Your own work in review waits on the reviewers.
        status_sections={'In Review': 'Blocked'},
    ),
    QueryConfig(
        name='authored',
        search=_MY_OPEN_PRS,
        title=_PR_LINKS,
        labels=('gh_authored',),
        # A PR's author owns it. Ready for review and on no board, it waits on reviewers.
        status_sections={'In Review': 'Blocked', NO_STATUS: 'Blocked'},
    ),
    QueryConfig(
        name='no_project',
        search='is:open archived:false no:project',
        title='Add a project to [{repo}]({repo_url}) [{kind}#{number} {title}]({url})',
        labels=('gh_no_project',),
        # On no board there is no status, so these wait in Backlog until triaged.
        status_sections={NO_STATUS: 'Backlog', ANY_STATUS: 'Backlog'},
    ),
)


@dataclass(frozen=True)
class Config:
    """
    Everything the sync needs except secrets.

    :ivar github_host: Hostname of the GitHub Enterprise server, as known to ``gh``.
    :ivar default_project: Todoist project for tasks no mapping covers. ``None`` means Inbox.
    :ivar sync_label: Label that marks a task as owned by this tool.
    :ivar status_field: Name of the GitHub Projects single select field to read.
    :ivar use_projects: Read GitHub Projects fields. Turn off for servers without Projects.
    :ivar completed_lookback_days: How long completing a task in Todoist dismisses it while the
        GitHub item still matches a search. ``0`` (the default) means only GitHub decides:
        a task completed in Todoist is reopened while its item is still open. Up to 89.
    :ivar queries: Searches to run, in priority order. An item matching several uses the first.
    :ivar repo_projects: ``owner/repo`` to Todoist project name.
    :ivar github_projects: GitHub project title to Todoist project name. Wins over repo_projects.
    :ivar status_sections: GitHub status value to Todoist section name, for every query. A
        query's own table wins over this one. Same keys as a query's table.
    """

    github_host: str
    default_project: str | None = None
    sync_label: str = DEFAULT_SYNC_LABEL
    status_field: str = DEFAULT_STATUS_FIELD
    use_projects: bool = True
    completed_lookback_days: int = DEFAULT_COMPLETED_LOOKBACK_DAYS
    queries: tuple[QueryConfig, ...] = DEFAULT_QUERIES
    repo_projects: dict[str, str] = field(default_factory=dict)
    github_projects: dict[str, str] = field(default_factory=dict)
    status_sections: dict[str, str] = field(default_factory=dict)

    @property
    def managed_labels(self) -> frozenset[str]:
        """Labels this tool adds and removes. Every other label belongs to the user."""
        labels = {self.sync_label}
        for query in self.queries:
            labels.update(query.labels)
        return frozenset(labels)

    def section_for(self, query: QueryConfig, status: str | None) -> str | None:
        """
        Return the Todoist section name for an item of ``query`` with ``status``.

        Lookup order, first in the query's table and then in the global one: the status itself
        (ignoring case), ``"(no status)"`` when the item has no status, then ``"*"``. ``None``
        means no mapping, so the section is left alone.
        """
        for table in (query.status_sections, self.status_sections):
            folded = {key.casefold(): section for key, section in table.items()}
            key = status.casefold() if status else NO_STATUS
            if key in folded:
                return folded[key]
            if ANY_STATUS in folded:
                return folded[ANY_STATUS]
        return None


def default_config_dir() -> Path:
    """Return the configuration directory, honouring ``XDG_CONFIG_HOME``."""
    base = os.environ.get('XDG_CONFIG_HOME') or str(Path.home() / '.config')
    return Path(base) / APP_NAME


def _require_str(data: dict[str, Any], key: str, *, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        msg = f"{where}: '{key}' must be a non-empty string"
        raise ConfigError(msg)
    return value


def _str_map(data: dict[str, Any], key: str, *, where: str = 'config') -> dict[str, str]:
    value = data.get(key, {})
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        msg = f"{where}: '{key}' must be a table of strings"
        raise ConfigError(msg)
    return dict(value)


def _parse_query(data: Any, index: int) -> QueryConfig:  # noqa: ANN401 - raw TOML value
    where = f'queries[{index}]'
    if not isinstance(data, dict):
        msg = f'{where} must be a table'
        raise ConfigError(msg)
    labels = data.get('labels', [])
    if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
        msg = f"{where}: 'labels' must be a list of strings"
        raise ConfigError(msg)
    return QueryConfig(
        name=_require_str(data, 'name', where=where),
        search=_require_str(data, 'search', where=where),
        title=_require_str(data, 'title', where=where),
        labels=tuple(labels),
        status_sections=_str_map(data, 'status_sections', where=where),
    )


def config_from_dict(data: dict[str, Any]) -> Config:
    """
    Build a :class:`Config` from parsed TOML, validating every field.

    :raises ConfigError: A field is missing or has the wrong type.
    """
    raw_queries = data.get('queries')
    queries = (
        DEFAULT_QUERIES
        if raw_queries is None
        else tuple(_parse_query(query, index) for index, query in enumerate(raw_queries))
    )
    default_project = data.get('default_project')
    if default_project is not None and not isinstance(default_project, str):
        msg = "'default_project' must be a string"
        raise ConfigError(msg)
    lookback = data.get('completed_lookback_days', DEFAULT_COMPLETED_LOOKBACK_DAYS)
    if (
        not isinstance(lookback, int)
        or isinstance(lookback, bool)
        or not 0 <= lookback <= MAX_COMPLETED_LOOKBACK_DAYS
    ):
        msg = (
            f"'completed_lookback_days' must be an integer from 0 to {MAX_COMPLETED_LOOKBACK_DAYS}"
        )
        raise ConfigError(msg)
    use_projects = data.get('use_projects', True)
    if not isinstance(use_projects, bool):
        msg = "'use_projects' must be true or false"
        raise ConfigError(msg)
    return Config(
        github_host=_require_str(data, 'github_host', where='config'),
        default_project=default_project or None,
        sync_label=data.get('sync_label', DEFAULT_SYNC_LABEL),
        status_field=data.get('status_field', DEFAULT_STATUS_FIELD),
        use_projects=use_projects,
        completed_lookback_days=lookback,
        queries=queries,
        repo_projects=_str_map(data, 'repo_projects'),
        github_projects=_str_map(data, 'github_projects'),
        status_sections=_str_map(data, 'status_sections'),
    )


def config_to_dict(config: Config) -> dict[str, Any]:
    """Convert a :class:`Config` to plain data for TOML output."""
    data: dict[str, Any] = {'github_host': config.github_host}
    if config.default_project:
        data['default_project'] = config.default_project
    data.update(
        {
            'sync_label': config.sync_label,
            'status_field': config.status_field,
            'use_projects': config.use_projects,
            'completed_lookback_days': config.completed_lookback_days,
            'repo_projects': dict(sorted(config.repo_projects.items())),
            'github_projects': dict(sorted(config.github_projects.items())),
            'status_sections': dict(sorted(config.status_sections.items())),
            'queries': [
                {
                    'name': query.name,
                    'search': query.search,
                    'title': query.title,
                    'labels': list(query.labels),
                    'status_sections': dict(sorted(query.status_sections.items())),
                }
                for query in config.queries
            ],
        },
    )
    return data


def load_config(path: Path) -> Config:
    """
    Read and validate the configuration file.

    :raises ConfigError: The file is missing, is not valid TOML, or has invalid fields.
    """
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError as error:
        msg = f"No configuration at {path}. Run 'gh-todoist-sync setup' first."
        raise ConfigError(msg) from error
    except OSError as error:
        msg = f'Cannot read {path}: {error.strerror}'
        raise ConfigError(msg) from error
    except tomllib.TOMLDecodeError as error:
        msg = f'{path} is not valid TOML: {error}'
        raise ConfigError(msg) from error
    return config_from_dict(data)


def save_config(config: Config, path: Path) -> None:
    """Write the configuration file, creating its directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(tomli_w.dumps(config_to_dict(config)), encoding='utf-8')


def load_token(config_dir: Path) -> str:
    """
    Return the Todoist token from the environment or the token file.

    :raises ConfigError: Neither source holds a token.
    """
    token = os.environ.get(TOKEN_ENV_VAR, '').strip()
    if token:
        return token
    path = config_dir / TOKEN_FILE_NAME
    try:
        token = path.read_text(encoding='utf-8').strip()
    except FileNotFoundError as error:
        msg = f"No Todoist token in ${TOKEN_ENV_VAR} or {path}. Run 'gh-todoist-sync setup'."
        raise ConfigError(msg) from error
    if not token:
        msg = f'{path} is empty'
        raise ConfigError(msg)
    return token


def save_token(config_dir: Path, token: str) -> Path:
    """Write the Todoist token readable only by the owner and return its path."""
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / TOKEN_FILE_NAME
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, TOKEN_FILE_MODE)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        handle.write(token.strip() + '\n')
    path.chmod(TOKEN_FILE_MODE)
    return path
