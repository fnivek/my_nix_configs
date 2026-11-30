# Copyright 2026 Kevin French
"""Command line interface: ``sync`` for the timer, ``setup`` for the one-time interactive setup."""

from __future__ import annotations

import dataclasses
import logging
import subprocess
from pathlib import Path

import click

from gh_todoist_sync import __version__
from gh_todoist_sync.config import (
    CONFIG_FILE_NAME,
    Config,
    ConfigError,
    default_config_dir,
    load_config,
    load_token,
    save_config,
    save_token,
)
from gh_todoist_sync.github import GitHubClient, GitHubError, GitHubItem
from gh_todoist_sync.sync import run_sync
from gh_todoist_sync.todoist import TodoistClient, TodoistError, Workspace

KEEP_DEFAULT = 0
NO_SECTION = "-"


def _config_dir(ctx: click.Context) -> Path:
    return ctx.obj["config_dir"]


@click.group()
@click.version_option(__version__)
@click.option(
    "--config-dir",
    type=click.Path(file_okay=False, path_type=Path),
    envvar="GH_TODOIST_SYNC_CONFIG_DIR",
    default=None,
    help="Directory holding config.toml and the Todoist token.",
)
@click.option("-v", "--verbose", is_flag=True, help="Log debug detail.")
@click.pass_context
def main(ctx: click.Context, config_dir: Path | None, *, verbose: bool) -> None:
    """Sync GitHub Enterprise issues and pull requests into Todoist."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    ctx.ensure_object(dict)
    ctx.obj["config_dir"] = config_dir or default_config_dir()
    ctx.obj.setdefault("github_factory", GitHubClient)
    ctx.obj.setdefault("todoist_factory", TodoistClient)


@main.command()
@click.option("--dry-run", is_flag=True, help="Print the changes without making them.")
@click.pass_context
def sync(ctx: click.Context, *, dry_run: bool) -> None:
    """Bring Todoist in line with GitHub once."""
    config_dir = _config_dir(ctx)
    try:
        config = load_config(config_dir / CONFIG_FILE_NAME)
        token = load_token(config_dir)
        github = ctx.obj["github_factory"](config.github_host)
        todoist = ctx.obj["todoist_factory"](token)
        plan = run_sync(config, github, todoist, dry_run=dry_run)
    except (ConfigError, GitHubError, TodoistError) as error:
        raise click.ClickException(str(error)) from error
    prefix = "[dry run] " if dry_run else ""
    for line in plan.lines:
        click.echo(f"{prefix}{line}")
    click.echo(f"{prefix}{len(plan.commands)} change(s)")


def _choose(prompt: str, options: list[str], current: str | None, *, none_label: str) -> str | None:
    """Ask for one of ``options`` by number. 0 picks ``none_label``, meaning no value."""
    click.echo(f"\n{prompt}")
    click.echo(f"  0) {none_label}")
    for number, option in enumerate(options, start=1):
        click.echo(f"  {number}) {option}")
    default = options.index(current) + 1 if current in options else KEEP_DEFAULT
    choice = click.prompt("Choice", type=click.IntRange(0, len(options)), default=default)
    return options[choice - 1] if choice else None


def _ensure_gh_login(github: GitHubClient) -> None:
    if github.is_authenticated():
        return
    command = ["gh", "auth", "login", "--hostname", github.host, "--scopes", "read:project"]
    click.echo(f"gh is not logged in to {github.host}.")
    if not click.confirm(f"Run '{' '.join(command)}' now?", default=True):
        msg = f"Log in with: {' '.join(command)}"
        raise click.ClickException(msg)
    subprocess.run(command, check=False)  # noqa: S603 - fixed argument list, no shell
    if not github.is_authenticated():
        msg = "gh login did not succeed"
        raise click.ClickException(msg)


def _ensure_token(config_dir: Path) -> str:
    try:
        token = load_token(config_dir)
    except ConfigError:
        token = None
    if token and not click.confirm("Replace the saved Todoist token?", default=False):
        return token
    click.echo("Todoist token: Settings > Integrations > Developer > API token.")
    token = click.prompt("Todoist API token", hide_input=True).strip()
    path = save_token(config_dir, token)
    click.echo(f"Saved token to {path} (mode 600).")
    return token


def _discover(config: Config, github: GitHubClient) -> list[GitHubItem]:
    items: list[GitHubItem] = []
    for query in config.queries:
        click.echo(f"Searching GitHub: {query.search}")
        items += github.search(
            query.search,
            status_field=config.status_field,
            use_projects=config.use_projects,
        )
    return items


def _map_projects(
    title: str,
    keys: list[str],
    current: dict[str, str],
    projects: list[str],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for key in keys:
        choice = _choose(
            f"{title} '{key}' goes to:", projects, current.get(key), none_label="(skip)"
        )
        if choice:
            mapping[key] = choice
    return mapping


def _map_sections(
    statuses: list[str],
    current: dict[str, str],
    workspace: Workspace,
) -> dict[str, str]:
    known = workspace.section_names()
    if known:
        click.echo(f"\nYour Todoist sections: {', '.join(known)}")
    mapping: dict[str, str] = {}
    for status in statuses:
        section = click.prompt(
            f"Section for GitHub status '{status}' ('{NO_SECTION}' for none)",
            default=current.get(status, status if status in known else NO_SECTION),
        ).strip()
        if section and section != NO_SECTION:
            mapping[status] = section
    return mapping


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
        "GitHub Enterprise hostname",
        default=existing.github_host if existing else None,
    ).strip()
    config = (
        dataclasses.replace(existing, github_host=host) if existing else Config(github_host=host)
    )
    github = ctx.obj["github_factory"](host)
    _ensure_gh_login(github)

    todoist = ctx.obj["todoist_factory"](_ensure_token(config_dir))
    try:
        workspace = todoist.workspace()
        items = _discover(config, github)
    except GitHubError as error:
        if not config.use_projects:
            raise click.ClickException(str(error)) from error
        click.echo(f"GitHub search with Projects fields failed: {error}")
        if not click.confirm("Turn off GitHub Projects support and retry?", default=True):
            raise click.ClickException(str(error)) from error
        config = dataclasses.replace(config, use_projects=False)
        items = _discover(config, github)
    except TodoistError as error:
        raise click.ClickException(str(error)) from error

    projects = sorted(workspace.projects)
    default_project = _choose(
        "Default Todoist project for unmapped items:",
        projects,
        config.default_project,
        none_label="Inbox",
    )
    repos = sorted({item.repo for item in items} | set(config.repo_projects))
    gh_projects = sorted({p.project for item in items for p in item.projects})
    statuses = sorted(
        {p.status for item in items for p in item.projects if p.status}
        | set(config.status_sections),
    )
    config = dataclasses.replace(
        config,
        default_project=default_project,
        repo_projects=_map_projects("Repository", repos, config.repo_projects, projects),
        github_projects=_map_projects(
            "GitHub project",
            sorted(set(gh_projects) | set(config.github_projects)),
            config.github_projects,
            projects,
        ),
        status_sections=_map_sections(statuses, config.status_sections, workspace),
    )
    save_config(config, config_path)
    click.echo(f"\nSaved {config_path}. Searches and title templates can be edited there.")
    click.echo("Preview with: gh-todoist-sync sync --dry-run")
