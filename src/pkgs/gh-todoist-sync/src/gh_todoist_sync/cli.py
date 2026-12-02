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
"""Command line interface: ``sync`` for the timer, ``setup`` for the one-time interactive setup."""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
import subprocess

import click
from gh_todoist_sync import __version__, report
from gh_todoist_sync.config import (
    ANY_STATUS,
    Config,
    CONFIG_FILE_NAME,
    ConfigError,
    default_config_dir,
    DEFAULT_QUERIES,
    load_config,
    load_token,
    NO_STATUS,
    QueryConfig,
    save_config,
    save_token,
)
from gh_todoist_sync.github import GitHubClient, GitHubError, GitHubItem
from gh_todoist_sync.sync import MassCloseError, run_sync
from gh_todoist_sync.todoist import TodoistClient, TodoistError

KEEP_DEFAULT = 0
NO_SECTION = '-'


def _config_dir(ctx: click.Context) -> Path:
    config_dir: Path = ctx.obj['config_dir']
    return config_dir


@click.group()
@click.version_option(__version__)
@click.option(
    '--config-dir',
    type=click.Path(file_okay=False, path_type=Path),
    envvar='GH_TODOIST_SYNC_CONFIG_DIR',
    default=None,
    help='Directory holding config.toml and the Todoist token.',
)
@click.option('-v', '--verbose', is_flag=True, help='Log debug detail.')
@click.pass_context
def main(ctx: click.Context, config_dir: Path | None, *, verbose: bool) -> None:
    """Sync GitHub Enterprise issues and pull requests into Todoist."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format='%(levelname)s %(message)s',
    )
    ctx.ensure_object(dict)
    ctx.obj['config_dir'] = config_dir or default_config_dir()
    ctx.obj.setdefault('github_factory', GitHubClient)
    ctx.obj.setdefault('todoist_factory', TodoistClient)


@main.command()
@click.option('--dry-run', is_flag=True, help='Print the changes without making them.')
@click.option(
    '--allow-mass-close',
    is_flag=True,
    help='Complete more than half of the managed tasks in one run.',
)
@click.pass_context
def sync(ctx: click.Context, *, dry_run: bool, allow_mass_close: bool) -> None:
    """Bring Todoist in line with GitHub once."""
    config_dir = _config_dir(ctx)
    try:
        config = load_config(config_dir / CONFIG_FILE_NAME)
        token = load_token(config_dir)
        github = ctx.obj['github_factory'](config.github_host)
        todoist = ctx.obj['todoist_factory'](token)
        plan = run_sync(
            config,
            github,
            todoist,
            dry_run=dry_run,
            allow_mass_close=allow_mass_close,
        )
    except (ConfigError, GitHubError, MassCloseError, TodoistError) as error:
        raise click.ClickException(str(error)) from error
    for change in plan.changes:
        click.echo(change)
    click.echo(report.summary(len(plan.changes), dry_run=dry_run))


def _load(ctx: click.Context) -> Config:
    try:
        return load_config(_config_dir(ctx) / CONFIG_FILE_NAME)
    except ConfigError as error:
        raise click.ClickException(str(error)) from error


@main.command()
@click.pass_context
def sections(ctx: click.Context) -> None:
    """
    Print each search's priority, query and the section every status goes to.

    Reads only config.toml: no GitHub or Todoist calls. Searches run top to bottom and an item
    takes the first one it matches. '-' means the section is left alone.
    """
    click.echo(report.sections_table(_load(ctx)))


@main.command()
@click.pass_context
def projects(ctx: click.Context) -> None:
    """
    Print which Todoist project each task belongs in, in the order the rules are tried.

    Reads only config.toml. A GitHub project mapping wins over a repository mapping, which wins
    over the default. Every sync moves tasks to these projects, so a changed mapping moves
    existing tasks.
    """
    click.echo(report.projects_table(_load(ctx)))


def _choose(
    prompt: str, options: list[str], current: str | None, *, none_label: str
) -> str | None:
    """Ask for one of ``options`` by number. 0 picks ``none_label``, meaning no value."""
    click.echo(f'\n{prompt}')
    click.echo(f'  0) {none_label}')
    for number, option in enumerate(options, start=1):
        click.echo(f'  {number}) {option}')
    default = options.index(current) + 1 if current in options else KEEP_DEFAULT
    choice = click.prompt('Choice', type=click.IntRange(0, len(options)), default=default)
    return options[choice - 1] if choice else None


def _ensure_gh_login(github: GitHubClient) -> None:
    if github.is_authenticated():
        return
    command = ['gh', 'auth', 'login', '--hostname', github.host, '--scopes', 'read:project']
    click.echo(f'gh is not logged in to {github.host}.')
    if not click.confirm(f"Run '{' '.join(command)}' now?", default=True):
        msg = f'Log in with: {" ".join(command)}'
        raise click.ClickException(msg)
    subprocess.run(command, check=False)  # noqa: S603 - fixed argument list, no shell
    if not github.is_authenticated():
        msg = 'gh login did not succeed'
        raise click.ClickException(msg)


def _ensure_token(config_dir: Path) -> str:
    try:
        token = load_token(config_dir)
    except ConfigError:
        token = None
    if token and not click.confirm('Replace the saved Todoist token?', default=False):
        return token
    click.echo('Todoist token: Settings > Integrations > Developer > API token.')
    token = click.prompt('Todoist API token', hide_input=True).strip()
    path = save_token(config_dir, token)
    click.echo(f'Saved token to {path} (mode 600).')
    return token


Results = list[tuple[QueryConfig, list[GitHubItem]]]


def _discover(config: Config, github: GitHubClient) -> Results:
    results: Results = []
    for query in config.queries:
        click.echo(f'Searching GitHub ({query.name}): {query.search}')
        items = github.search(
            query.search,
            status_field=config.status_field,
            use_projects=config.use_projects,
        )
        results.append((query, items))
    return results


def _statuses(items: list[GitHubItem]) -> set[str]:
    return {p.status for item in items for p in item.projects if p.status}


def _offer_default_queries(config: Config) -> Config:
    """Offer the built-in searches when the saved ones differ. Never replaces silently."""
    if config.queries == DEFAULT_QUERIES:
        return config
    names = ', '.join(query.name for query in DEFAULT_QUERIES)
    click.echo(f'\nYour searches differ from the built-in ones ({names}).')
    if click.confirm('Replace your searches with the built-in ones?', default=False):
        return dataclasses.replace(config, queries=DEFAULT_QUERIES)
    return config


def _map_projects(
    title: str,
    keys: list[str],
    current: dict[str, str],
    projects: list[str],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for key in keys:
        choice = _choose(
            f"{title} '{key}' goes to:", projects, current.get(key), none_label='(skip)'
        )
        if choice:
            mapping[key] = choice
    return mapping


def _status_keys(discovered: set[str], current: dict[str, str]) -> list[str]:
    """
    Return the statuses to ask about, once each ignoring case, then the two special keys.

    A status already in the table keeps its spelling.
    """
    keys: dict[str, str] = {}
    for status in [*current, *sorted(discovered)]:
        if status not in {NO_STATUS, ANY_STATUS}:
            keys.setdefault(status.casefold(), status)
    return [*sorted(keys.values(), key=str.casefold), NO_STATUS, ANY_STATUS]


def _describe_status(status: str) -> str:
    if status == NO_STATUS:
        return 'items on no project board'
    if status == ANY_STATUS:
        return 'any other status'
    return f"status '{status}'"


def _map_sections(
    statuses: list[str],
    current: dict[str, str],
    known: list[str],
    *,
    scope: str,
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for status in statuses:
        section = click.prompt(
            f"[{scope}] Section for {_describe_status(status)} ('{NO_SECTION}' for none)",
            default=current.get(status, status if status in known else NO_SECTION),
        ).strip()
        if section and section != NO_SECTION:
            mapping[status] = section
    return mapping


def _map_query_sections(results: Results, known: list[str]) -> tuple[QueryConfig, ...]:
    """Ask, per search, for sections that override the global table."""
    click.echo(
        '\nA search can have its own sections, checked before the global ones. '
        'Statuses match ignoring case.',
    )
    queries: list[QueryConfig] = []
    for query, items in results:
        if not click.confirm(
            f"Give '{query.name}' its own sections?",
            default=bool(query.status_sections),
        ):
            queries.append(dataclasses.replace(query, status_sections={}))
            continue
        sections = _map_sections(
            _status_keys(_statuses(items), query.status_sections),
            query.status_sections,
            known,
            scope=query.name,
        )
        queries.append(dataclasses.replace(query, status_sections=sections))
    return tuple(queries)


def _search(config: Config, github: GitHubClient) -> tuple[Config, Results]:
    """Run the searches, offering to turn Projects off if the server rejects them."""
    try:
        return config, _discover(config, github)
    except GitHubError as error:
        if not config.use_projects:
            raise click.ClickException(str(error)) from error
        click.echo(f'GitHub search with Projects fields failed: {error}')
        if not click.confirm('Turn off GitHub Projects support and retry?', default=True):
            raise click.ClickException(str(error)) from error
    config = dataclasses.replace(config, use_projects=False)
    try:
        return config, _discover(config, github)
    except GitHubError as error:
        raise click.ClickException(str(error)) from error


@main.command()
@click.pass_context
def setup(ctx: click.Context) -> None:
    """Create or update the configuration interactively. Safe to rerun."""
    config_dir = _config_dir(ctx)
    config_path = config_dir / CONFIG_FILE_NAME
    try:
        existing = load_config(config_path) if config_path.exists() else None
    except ConfigError as error:
        raise click.ClickException(str(error)) from error

    host = click.prompt(
        'GitHub Enterprise hostname',
        default=existing.github_host if existing else None,
    ).strip()
    config = (
        dataclasses.replace(existing, github_host=host) if existing else Config(github_host=host)
    )
    github = ctx.obj['github_factory'](host)
    _ensure_gh_login(github)

    todoist = ctx.obj['todoist_factory'](_ensure_token(config_dir))
    try:
        workspace = todoist.workspace()
    except TodoistError as error:
        raise click.ClickException(str(error)) from error
    if existing:
        config = _offer_default_queries(config)
    config, results = _search(config, github)
    items = [item for _, found in results for item in found]

    projects = sorted(workspace.projects)
    default_project = _choose(
        'Default Todoist project for unmapped items:',
        projects,
        config.default_project,
        none_label='Inbox',
    )
    repos = sorted({item.repo for item in items} | set(config.repo_projects))
    gh_projects = sorted({p.project for item in items for p in item.projects})
    known = workspace.section_names()
    if known:
        click.echo(f'\nYour Todoist sections: {", ".join(known)}')
    config = dataclasses.replace(
        config,
        default_project=default_project,
        repo_projects=_map_projects('Repository', repos, config.repo_projects, projects),
        github_projects=_map_projects(
            'GitHub project',
            sorted(set(gh_projects) | set(config.github_projects)),
            config.github_projects,
            projects,
        ),
        status_sections=_map_sections(
            _status_keys(_statuses(items), config.status_sections),
            config.status_sections,
            known,
            scope='all searches',
        ),
        queries=_map_query_sections(results, known),
    )
    save_config(config, config_path)
    click.echo(f'\nSaved {config_path}. Searches and title templates can be edited there.')
    click.echo('Preview with: gh-todoist-sync sync --dry-run')
