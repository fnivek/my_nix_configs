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
"""Command line: kev-dev create, shells and where."""

from __future__ import annotations

import functools
from pathlib import Path
import shutil
from typing import Any, TYPE_CHECKING

import click
from kev_dev import detect, envrc, naming, settings, shell_file, tools
from kev_dev.locate import find_repo
from kev_dev.profiles import CONFIGS, GENERIC_SHELL, LANGUAGES_DIR

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from kev_dev.profiles import Profile

CONTEXT = {'help_option_names': ['-h', '--help'], 'max_content_width': 99}
# How many uncommitted changes to show before "and N more".
SHOWN_CHANGES = 10

MAIN_HELP = """\
Create and edit per-project Nix dev shells, kept outside the project.

\b
Common usage:
  kev-dev create                        new shell for this folder: languages detected,
                                        named after the git repo (else the folder)
  kev-dev create ~/src/robot -p cmake   ... for another folder, with an extra package
  kev-dev create --name arm -l cpp      choose the name and the languages
  kev-dev create --shell kev-dev        use an existing shell (kev-dev: every language)
  kev-dev shells                        the shells and languages there are
  kev-dev where                         the profile and repos this machine uses

The repos are in different places on each machine, so they are found, never assumed:
--configs and --shells-repo, else $KEV_DEV_CONFIGS and $KEV_DEV_PROJECT_SPECIFIC, else a search of
your home folder. Personal machines keep shells in my_nix_configs (src/devshells/shells/), work
machines (--profile work) in kev_dev_project_specific.
"""

CREATE_HELP = """\
Give DIR (default: here) its own shell: a shells/<name>.toml in the shells repo, and an .envrc
pointing at it, then `direnv allow`. A folder that is not a git repo is made one (--no-git: not).

\b
Examples:
  kev-dev create
  kev-dev create --name arm -l cpp -l python -p cmake --commit
  kev-dev create --no-detect -p jq
  kev-dev create --shell kev-dev
"""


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
        """Where this profile's project shells live."""
        if self.profile.shells_repo == CONFIGS:
            return self.configs
        return find_repo(self.profile.shells_repo, self._shells_repo)

    @property
    def shells_dir(self) -> Path:
        """The folder with a file per shell."""
        return self.shells_repo / self.profile.shells_dir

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
            help='Kind of machine. [default: ~/.config/kev-dev/config.toml, else personal]',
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


@click.group(context_settings=CONTEXT, help=MAIN_HELP)
@click.version_option(package_name='kev-dev')
def main() -> None:
    """Group the commands (the help is MAIN_HELP)."""


@main.command(context_settings=CONTEXT, help=CREATE_HELP)
@click.argument(
    'directory', default='.', type=click.Path(file_okay=False, path_type=Path), metavar='[DIR]'
)
@click.option(
    '-n', '--name', help='Shell name. [default: the git remote repo name, else DIR name]'
)
@click.option(
    '-l',
    '--lang',
    'languages',
    multiple=True,
    metavar='LANG',
    help='A language. Repeat for more. Given, it replaces detection.',
)
@click.option('--no-detect', is_flag=True, help='Do not detect languages from the files.')
@click.option(
    '-p',
    '--pkg',
    'packages',
    multiple=True,
    metavar='PKG',
    help='A nixpkgs package (attribute path, e.g. python3Packages.numpy). Repeat for more.',
)
@click.option('--shell', metavar='NAME', help='Use this existing shell instead of creating one.')
@click.option('--commit', is_flag=True, help='Commit the new shell file in the shells repo.')
@click.option('--no-git', is_flag=True, help='Leave a DIR that is not a git repo as it is.')
@click.option('-f', '--force', is_flag=True, help='Replace an existing .envrc.')
@click.option('-y', '--yes', is_flag=True, help='Do not ask, even about uncommitted changes.')
@click.option('--no-allow', is_flag=True, help='Leave out `direnv allow`.')
@repo_options
def create(  # noqa: PLR0913 (one parameter per option)
    directory: Path,
    name: str | None,
    languages: tuple[str, ...],
    packages: tuple[str, ...],
    shell: str | None,
    *,
    no_detect: bool,
    commit: bool,
    no_git: bool,
    force: bool,
    yes: bool,
    no_allow: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Create DIR's shell (the help is CREATE_HELP)."""
    if shell and (name or languages or packages or no_detect or commit):
        message = (
            '--shell uses an existing shell, so --name, --lang, --pkg and --commit do not apply'
        )
        raise click.UsageError(message)
    found = setup(profile, configs, shells_repo)
    target = directory.expanduser().resolve()
    envrc_file = target / '.envrc'
    if envrc_file.exists() and not force:
        message = f'{tilde(envrc_file)} exists. --force replaces it.'
        raise click.ClickException(message)
    # Everything is checked and asked before anything is written.
    if shell:
        flake, args = _existing(found, shell)
        _confirm_clean({flake, found.configs}, yes=yes, adding=False)
        chosen = shell
    else:
        chosen = naming.check(name or naming.default_name(target))
        chosen_languages = _languages(found, target, languages, no_detect=no_detect)
        _refuse_taken(found, chosen)
        _confirm_clean({found.shells_repo, found.configs}, yes=yes, adding=True)
        flake, args = found.shells_repo, found.shells_args

    target.mkdir(parents=True, exist_ok=True)
    if not no_git and not tools.is_repo(target):
        tools.git_init(target)
        click.echo(f'Made {tilde(target)} a git repo.')
    if not shell:
        _add_shell(found, chosen, target, chosen_languages, packages, commit=commit)

    envrc_file.write_text(envrc.render(flake, chosen, Path.home(), args))
    click.echo(f'Wrote {tilde(envrc_file)} (shell {chosen}, from {tilde(flake)})')
    _allow(target, skip=no_allow)


def _existing(found: Setup, shell: str) -> tuple[Path, list[str]]:
    """
    Check an existing shell and return its flake and the flake's extra arguments.

    :param found: the setup
    :param shell: the shell's name
    :return: its flake's checkout, extra nix arguments
    :raises click.ClickException: there is no such shell
    """
    if shell == GENERIC_SHELL:
        return found.configs, []
    available = tools.flake_shells(found.shells_repo, found.shells_args)
    if shell not in available:
        message = f'no shell {shell} in {tilde(found.shells_repo)}. Shells: {", ".join(available)}'
        raise click.ClickException(message)
    return found.shells_repo, found.shells_args


def _languages(found: Setup, target: Path, given: Sequence[str], *, no_detect: bool) -> list[str]:
    """
    Pick the new shell's languages: those given, else those detected.

    :param found: the setup
    :param target: the project folder
    :param given: --lang
    :param no_detect: --no-detect
    :return: the languages
    :raises click.BadParameter: a given language has no module
    """
    known = found.languages()
    unknown = [language for language in given if language not in known]
    if unknown:
        message = f'unknown {", ".join(unknown)}. Languages: {", ".join(known)}'
        raise click.BadParameter(message, param_hint="'--lang'")
    if given or no_detect:
        return list(dict.fromkeys(given))
    counts = detect.detect(target, known)
    if counts:
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        listing = ', '.join(f'{language} ({count})' for language, count in ranked)
        click.echo(f'Detected languages (files): {listing}')
    else:
        click.echo('No languages detected: the shell has the base tools only (add some with -l).')
    return sorted(counts)


def _refuse_taken(found: Setup, name: str) -> None:
    """
    Refuse a name a shell already has.

    :param found: the setup
    :param name: the new shell's name
    :raises click.ClickException: the name is taken
    """
    files = [found.shells_dir / f'{name}.toml', found.shells_dir / f'{name}.nix']
    if any(path.exists() for path in files) or name in tools.flake_shells(
        found.shells_repo, found.shells_args
    ):
        message = (
            f'a shell named {name} exists in {tilde(found.shells_repo)}: use --shell {name}, '
            'or pick another --name'
        )
        raise click.ClickException(message)


def _add_shell(  # noqa: PLR0913 (the new shell's parts)
    found: Setup,
    name: str,
    target: Path,
    languages: Sequence[str],
    packages: Sequence[str],
    *,
    commit: bool,
) -> None:
    """
    Write the shell's file, stage it, check it evaluates, and commit it when asked.

    :param found: the setup
    :param name: the shell's name
    :param target: the project folder
    :param languages: its languages
    :param packages: its packages
    :param commit: --commit
    """
    path = found.shells_dir / f'{name}.toml'
    shell_file.create(path, shell_file.render(name, tilde(target), languages, packages))
    # A git flake (as .envrc uses it) sees only files git knows.
    tools.stage(found.shells_repo, path)
    try:
        tools.check_shell(found.shells_repo, name, found.shells_args)
    except click.ClickException:
        tools.run(['git', '-C', str(found.shells_repo), 'rm', '-q', '--cached', '--', str(path)])
        path.unlink()
        raise
    click.echo(f'Added shell {name}: {tilde(path)}')
    if commit:
        tools.commit(found.shells_repo, path, f'DEVSHELLS: Add the {name} shell')
        click.echo(f'Committed it in {tilde(found.shells_repo)}.')
    else:
        click.echo(
            f'Staged, not committed: commit it in {tilde(found.shells_repo)} (or --commit).'
        )


def _confirm_clean(repos: set[Path], *, yes: bool, adding: bool) -> None:
    """
    Warn about each repo with uncommitted changes, and ask before going on.

    :param repos: the repos the shell is built from
    :param yes: --yes, do not ask
    :param adding: a new shell will be added beside the changes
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
        click.secho(
            f'Warning: {tilde(repo)} has uncommitted changes:{lines}{tail}', fg='yellow', err=True
        )
    if not dirty:
        return
    consequence = 'The shell is built from them as they are'
    consequence += ', and the new shell is added beside them.' if adding else '.'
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
    """List the shells there are, and the languages a shell can have."""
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
    click.echo(f'Shells:      {tilde(found.shells_dir)}')
