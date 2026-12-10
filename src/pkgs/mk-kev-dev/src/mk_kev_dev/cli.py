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
"""Command line: mk-kev-dev init, shells and where."""

from __future__ import annotations

import functools
from pathlib import Path
import shutil
from typing import Any, TYPE_CHECKING

import click
from mk_kev_dev import envrc, settings, shells_file, tools
from mk_kev_dev.locate import find_repo
from mk_kev_dev.profiles import CONFIGS, GENERIC_SHELL, LANGUAGES_DIR

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from mk_kev_dev.profiles import Profile

CONTEXT = {'help_option_names': ['-h', '--help'], 'max_content_width': 99}
# How many uncommitted changes to show before "and N more".
SHOWN_CHANGES = 10


class Setup:
    """The profile and the repos one command uses, found once and on demand."""

    def __init__(self, profile: Profile, configs: Path | None, shells_repo: Path | None) -> None:
        """
        Keep what the command line gave.

        :param profile: the machine's profile
        :param configs: --configs, if given
        :param shells_repo: --shells-repo, if given
        """
        self.profile = profile
        self._configs = configs
        self._shells_repo = shells_repo

    @functools.cached_property
    def configs(self) -> Path:
        """The my_nix_configs checkout."""
        return find_repo(CONFIGS, self._configs)

    @functools.cached_property
    def shells_repo(self) -> Path:
        """Where this profile's project-specific shells live."""
        if self.profile.shells_repo == CONFIGS:
            return self.configs
        return find_repo(self.profile.shells_repo, self._shells_repo)

    @property
    def shells_args(self) -> list[str]:
        """Extra nix arguments for the shells repo's flake."""
        return self.profile.flake_args(self.configs) if self.shells_repo != self.configs else []

    def languages(self) -> list[str]:
        """
        List the languages a shell can have.

        :return: the language names, sorted
        """
        folder = self.configs / LANGUAGES_DIR
        return sorted(path.stem for path in folder.glob('*.nix'))


def repo_options(command: Callable[..., Any]) -> Callable[..., Any]:
    """
    Add the options that pick the profile and the repos.

    :param command: the command function
    :return: the command with the options
    """
    options = [
        click.option(
            '--profile',
            type=click.Choice(['personal', 'work']),
            help='Kind of machine. [default: ~/.config/mk-kev-dev/config.toml, else personal]',
        ),
        click.option(
            '--configs',
            type=click.Path(file_okay=False, path_type=Path),
            help='my_nix_configs checkout. [default: $KEV_DEV_CONFIGS, else found under ~]',
        ),
        click.option(
            '--shells-repo',
            type=click.Path(file_okay=False, path_type=Path),
            help='Work shells repo. [default: $KEV_DEV_PROJECT_SPECIFIC, else found under ~]',
        ),
    ]
    for option in reversed(options):
        command = option(command)
    return command


def setup(profile: str | None, configs: Path | None, shells_repo: Path | None) -> Setup:
    """
    Resolve the repo options.

    :param profile: --profile
    :param configs: --configs
    :param shells_repo: --shells-repo
    :return: the setup
    """
    return Setup(settings.profile(profile), configs, shells_repo)


def tilde(path: Path) -> str:
    """
    Show a path with the home directory as ~.

    :param path: the path
    :return: the path for messages
    """
    home = Path.home()
    return '~/' + path.relative_to(home).as_posix() if home in path.parents else str(path)


MAIN_HELP = """\
Set up a project's dev shell: its .envrc, and a new shell when the project needs one.

\b
Common usage:
  mk-kev-dev init                       kev-dev shell for this folder
  mk-kev-dev init ~/src/robot           ... for another folder (made if missing)
  mk-kev-dev init --shell i3-scripts    an existing shell
  mk-kev-dev init --new robot -l cpp -l python
                                        add shell "robot" to the shells repo and use it
  mk-kev-dev shells                     shells and languages to pick from
  mk-kev-dev where                      the profile and repos this machine uses

The repos are in different places on each machine, so they are found, never assumed:
--configs and --shells-repo, else $KEV_DEV_CONFIGS and $KEV_DEV_PROJECT_SPECIFIC, else a search of
your home folder. Personal machines add new shells to my_nix_configs, work machines (--profile
work) to kev_dev_project_specific.
"""

INIT_HELP = """\
Point DIR (default: here) at a dev shell with an .envrc, then `direnv allow` it.

\b
Examples:
  mk-kev-dev init
  mk-kev-dev init --new robot -l cpp -l python
  mk-kev-dev init --profile work --new fpga -l systemrdl -l tcl
"""


@click.group(context_settings=CONTEXT, help=MAIN_HELP)
@click.version_option(package_name='mk-kev-dev')
def main() -> None:
    """Group the commands (the help is MAIN_HELP)."""


@main.command(context_settings=CONTEXT, help=INIT_HELP)
@click.argument(
    'directory', default='.', type=click.Path(file_okay=False, path_type=Path), metavar='[DIR]'
)
@click.option(
    '--shell', metavar='NAME', help=f'Use this existing shell. [default: {GENERIC_SHELL}]'
)
@click.option(
    '--new', metavar='NAME', help='Add a shell with this name to the shells repo, use it.'
)
@click.option(
    '-l',
    '--lang',
    'languages',
    multiple=True,
    metavar='LANG',
    help='A language of the --new shell. Repeat for more (mk-kev-dev shells lists them).',
)
@click.option('-f', '--force', is_flag=True, help='Replace an existing .envrc.')
@click.option('-y', '--yes', is_flag=True, help='Do not ask, even about uncommitted changes.')
@click.option('--no-allow', is_flag=True, help='Leave out `direnv allow`.')
@repo_options
def init(  # noqa: PLR0913 (one parameter per option)
    directory: Path,
    shell: str | None,
    new: str | None,
    languages: tuple[str, ...],
    *,
    force: bool,
    yes: bool,
    no_allow: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Set up DIR (the help is INIT_HELP)."""
    if shell and new:
        message = 'use --shell or --new, not both'
        raise click.UsageError(message)
    if languages and not new:
        message = '--lang only goes with --new'
        raise click.UsageError(message)
    found = setup(profile, configs, shells_repo)
    target = directory.expanduser().resolve()
    envrc_file = target / '.envrc'
    if envrc_file.exists() and not force:
        message = f'{tilde(envrc_file)} exists. --force replaces it.'
        raise click.ClickException(message)

    name, flake, args = _choose_shell(found, shell, new, languages)
    _confirm_clean({flake, found.configs}, yes=yes, editing=new is not None)

    if new:
        shells = flake / found.profile.shells_file
        shells_file.add_shell(shells, new, languages, tools.nixfmt)
        click.echo(f'Added shell {new} to {tilde(shells)}')
    target.mkdir(parents=True, exist_ok=True)
    envrc_file.write_text(envrc.render(flake, name, Path.home(), args))
    click.echo(f'Wrote {tilde(envrc_file)} (shell {name}, from {tilde(flake)})')
    _allow(target, skip=no_allow)
    if new:
        click.echo(f'Next: commit the new shell in {tilde(flake)}.')


def _choose_shell(
    found: Setup, shell: str | None, new: str | None, languages: Sequence[str]
) -> tuple[str, Path, list[str]]:
    """
    Check the shell to use and return it with its flake and the flake's extra arguments.

    :param found: the setup
    :param shell: --shell
    :param new: --new
    :param languages: --lang
    :return: the shell name, its flake's checkout, extra nix arguments
    """
    if new:
        shells_file.check_name(new)
        known = found.languages()
        unknown = [language for language in languages if language not in known]
        if unknown:
            message = f'unknown {", ".join(unknown)}. Languages: {", ".join(known)}'
            raise click.BadParameter(message, param_hint="'--lang'")
        if new in tools.flake_shells(found.shells_repo, found.shells_args):
            message = f'shell {new} exists in {tilde(found.shells_repo)}: use --shell {new}'
            raise click.ClickException(message)
        return new, found.shells_repo, found.shells_args
    name = shell or GENERIC_SHELL
    if name == GENERIC_SHELL:
        return name, found.configs, []
    available = tools.flake_shells(found.shells_repo, found.shells_args)
    if name not in available:
        message = f'no shell {name} in {tilde(found.shells_repo)}. Shells: {", ".join(available)}'
        raise click.ClickException(message)
    return name, found.shells_repo, found.shells_args


def _confirm_clean(repos: set[Path], *, yes: bool, editing: bool) -> None:
    """
    Warn about each repo with uncommitted changes, and ask before going on.

    :param repos: the repos the shell is built from
    :param yes: --yes, do not ask
    :param editing: a new shell will be added, so the shells repo changes too
    :raises click.Abort: the answer was no
    """
    dirty = False
    for repo in sorted(repos):
        changes = tools.uncommitted(repo)
        if not changes:
            continue
        dirty = True
        more = len(changes) - SHOWN_CHANGES
        lines = ''.join(f'\n    {line}' for line in changes[:SHOWN_CHANGES])
        tail = f'\n    ... and {more} more' if more > 0 else ''
        warning = f'Warning: {tilde(repo)} has uncommitted changes:{lines}{tail}'
        click.secho(warning, fg='yellow', err=True)
    if not dirty:
        return
    consequence = 'The shell is built from them as they are'
    consequence += ', and the new shell is added beside them.' if editing else '.'
    click.echo(consequence, err=True)
    if not yes:
        click.confirm('Are you sure you want to continue?', abort=True, err=True)


def _allow(directory: Path, *, skip: bool) -> None:
    """
    Run `direnv allow`, so the shell loads on the next cd.

    :param directory: the project folder
    :param skip: --no-allow
    """
    if skip:
        click.echo(f'Run `direnv allow {tilde(directory)}` to load it.')
        return
    if shutil.which('direnv') is None:
        click.echo('direnv not found: install it, then `direnv allow` the folder.')
        return
    tools.run(['direnv', 'allow', str(directory)])
    click.echo('Allowed. The shell loads on the next cd there (the first build takes a while).')


@main.command(context_settings=CONTEXT)
@repo_options
def shells(profile: str | None, configs: Path | None, shells_repo: Path | None) -> None:
    """List the shells init can use, and the languages a new shell can have."""
    found = setup(profile, configs, shells_repo)
    click.echo(f'{tilde(found.configs)}: {", ".join(tools.flake_shells(found.configs))}')
    if found.shells_repo != found.configs:
        names = tools.flake_shells(found.shells_repo, found.shells_args)
        click.echo(f'{tilde(found.shells_repo)}: {", ".join(names)}')
    click.echo(f'Languages: {", ".join(found.languages())}')


@main.command(context_settings=CONTEXT)
@repo_options
def where(profile: str | None, configs: Path | None, shells_repo: Path | None) -> None:
    """Show this machine's profile and the repos it found."""
    found = setup(profile, configs, shells_repo)
    click.echo(f'Profile:     {found.profile.name}')
    click.echo(f'Configs:     {tilde(found.configs)}')
    click.echo(f'New shells:  {tilde(found.shells_repo / found.profile.shells_file)}')
