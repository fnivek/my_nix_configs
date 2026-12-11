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
"""Command line: the kev-dev commands (kev-dev --help lists them)."""

from __future__ import annotations

import functools
import os
from pathlib import Path
import shutil
from typing import Any, TYPE_CHECKING

import click
from click.shell_completion import CompletionItem, get_completion_class
from kev_dev import (
    detect,
    envrc,
    locate,
    naming,
    project,
    settings,
    shell_edit,
    shell_file,
    status,
    tools,
)
from kev_dev import search as search_mod
from kev_dev.locate import find_repo
from kev_dev.profiles import CONFIGS, GENERIC_SHELL, LANGUAGES_DIR, PROFILES

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from kev_dev.profiles import Profile
    from tomlkit.toml_document import TOMLDocument

CONTEXT = {'help_option_names': ['-h', '--help'], 'max_content_width': 99}
# Kinds of shell (src/devshells/lib/load-shells.nix): a host shell, or Helix in a team container.
KINDS = ('kev', 'devcontainer', 'ros2', 'moveit-pro')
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
  kev-dev add ripgrep -l rust           add packages and languages to this project's shell
  kev-dev add -s 'refresh=task clean build'   ... a project command
  kev-dev remove ripgrep -e DEBUG       remove a package and an environment variable
  kev-dev search ripgrep                find a package's name for add and --pkg
  kev-dev run test                      a project command (or any: run -- CMD), no direnv
  kev-dev edit                          open this project's shell file in $EDITOR
  kev-dev rename arm2                   rename this project's shell
  kev-dev delete                        delete this project's shell and its .envrc
  kev-dev info                          what this project's shell is and is built from
  kev-dev doctor                        check nix, direnv and the repos, with fixes
  kev-dev shells                        the shells and languages there are
  kev-dev where                         the profile and repos this machine uses

The repos are in different places on each machine, so they are found, never assumed:
--configs and --shells-repo, else $KEV_DEV_CONFIGS and $KEV_DEV_PROJECT_SPECIFIC, else where a
search of your home folder found them before (kev-dev where --forget), else that search.
Personal machines keep shells in my_nix_configs (src/devshells/shells/), work machines
(--profile work) in kev_dev_project_specific.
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


def _complete_quietly(compute: Callable[[], list[str]], incomplete: str) -> list[CompletionItem]:
    """
    Offer completions, or none when the repos cannot be found.

    :param compute: lists the candidates
    :param incomplete: what has been typed
    :return: the matching candidates
    """
    try:
        candidates = compute()
    except click.ClickException:
        return []
    return [CompletionItem(item) for item in candidates if item.startswith(incomplete)]


def complete_languages(
    _ctx: click.Context, _param: click.Parameter, incomplete: str
) -> list[CompletionItem]:
    """
    Complete a language name from the configs repo's modules.

    :param _ctx: click's context
    :param _param: the option
    :param incomplete: what has been typed
    :return: the matching languages
    """
    return _complete_quietly(lambda: setup(None, None, None).languages(), incomplete)


def complete_shells(
    _ctx: click.Context, _param: click.Parameter, incomplete: str
) -> list[CompletionItem]:
    """
    Complete a shell name from the files in the shells folders, without asking nix.

    :param _ctx: click's context
    :param _param: the option
    :param incomplete: what has been typed
    :return: the matching shell names
    """

    def names() -> list[str]:
        found = setup(None, None, None)
        folders = {found.configs / 'src/devshells/shells', found.shells_dir}
        return sorted({path.stem for folder in folders for path in folder.glob('*.*')})

    return _complete_quietly(names, incomplete)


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
    shell_complete=complete_languages,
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
@click.option(
    '--shell',
    metavar='NAME',
    shell_complete=complete_shells,
    help='Use this existing shell instead of creating one.',
)
@click.option(
    '--kind',
    type=click.Choice(KINDS),
    default='kev',
    show_default=True,
    help='A host shell (kev), or Helix in a team container: devcontainer, ros2, moveit-pro.',
)
@click.option('--image', help='The container image (devcontainer, ros2, moveit-pro).')
@click.option('--prefix', help='Command prefix, <prefix>-up ... (devcontainer). [default: name]')
@click.option(
    '--username', help='USERNAME the image was built with (moveit-pro). [default: $USER]'
)
@click.option('--commit', is_flag=True, help='Commit the new shell file in the shells repo.')
@click.option('--no-git', is_flag=True, help='Leave a DIR that is not a git repo as it is.')
@click.option('-f', '--force', is_flag=True, help='Replace an existing .envrc.')
@click.option('-y', '--yes', is_flag=True, help='Do not ask, even about uncommitted changes.')
@click.option('--no-allow', is_flag=True, help='Leave out `direnv allow`.')
@repo_options
def create(  # noqa: PLR0913 (one parameter per option)
    directory: Path,
    *,
    name: str | None,
    languages: tuple[str, ...],
    packages: tuple[str, ...],
    shell: str | None,
    kind: str,
    image: str | None,
    prefix: str | None,
    username: str | None,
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
    if shell and (name or languages or packages or no_detect or commit or image or kind != 'kev'):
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
        kind_settings = _kind_settings(kind, chosen, image, prefix, username)
        chosen_languages = _languages(found, target, languages, no_detect=no_detect)
        _refuse_taken(found, chosen)
        _confirm_clean({found.shells_repo, found.configs}, yes=yes, adding=True)
        flake, args = found.shells_repo, found.shells_args

    target.mkdir(parents=True, exist_ok=True)
    if not no_git and not tools.is_repo(target):
        tools.git_init(target)
        click.echo(f'Made {tilde(target)} a git repo.')
    if not shell:
        _add_shell(
            found, chosen, target, chosen_languages, packages, kind=kind_settings, commit=commit
        )

    envrc_file.write_text(envrc.render(flake, chosen, Path.home(), args))
    click.echo(f'Wrote {tilde(envrc_file)} (shell {chosen}, from {tilde(flake)})')
    _allow(target, skip=no_allow)


def _kind_settings(
    kind: str, name: str, image: str | None, prefix: str | None, username: str | None
) -> dict[str, str]:
    """
    Check a kind's options and return what its shell file holds for them.

    :param kind: --kind
    :param name: the shell's name, the default prefix
    :param image: --image
    :param prefix: --prefix
    :param username: --username
    :return: the kind and its settings, empty for kev
    :raises click.UsageError: an option is missing for the kind, or does not apply to it
    """
    allowed = {
        'kev': set(),
        'devcontainer': {'image', 'prefix'},
        'ros2': {'image'},
        'moveit-pro': {'image', 'username'},
    }[kind]
    given = {'image': image, 'prefix': prefix, 'username': username}
    extra = [f'--{option}' for option, value in given.items() if value and option not in allowed]
    if extra:
        message = f'{", ".join(extra)} does not apply to --kind {kind}'
        raise click.UsageError(message)
    if kind == 'kev':
        return {}
    if not image:
        message = f'--kind {kind} needs --image'
        raise click.UsageError(message)
    result = {'kind': kind, 'image': image}
    if kind == 'devcontainer':
        result['prefix'] = prefix or name
    if kind == 'moveit-pro':
        result['username'] = username or os.environ.get('USER', 'user')
    return result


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
    kind: dict[str, str],
    commit: bool,
) -> None:
    """
    Write the shell's file, stage it, check it evaluates, and commit it when asked.

    :param found: the setup
    :param name: the shell's name
    :param target: the project folder
    :param languages: its languages
    :param packages: its packages
    :param kind: its kind and the kind's settings, empty for kev
    :param commit: --commit
    """
    path = found.shells_dir / f'{name}.toml'
    shell_file.create(path, shell_file.render(name, tilde(target), languages, packages, kind))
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


def _confirm_clean(
    repos: set[Path], *, yes: bool, adding: bool, ignore: Collection[str] = ()
) -> None:
    """
    Warn about each repo with uncommitted changes, and ask before going on.

    :param repos: the repos the shell is built from
    :param yes: --yes, do not ask
    :param adding: a new shell will be added beside the changes
    :param ignore: paths (relative to the repo) whose own changes do not count
    :raises click.Abort: the answer was no
    """
    dirty = False
    for repo in sorted(repos):
        changes = [line for line in tools.uncommitted(repo) if line[3:] not in ignore]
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
@click.option(
    '--forget', is_flag=True, help='Forget the checkouts found before, and search again.'
)
@repo_options
def where(
    profile: str | None, configs: Path | None, shells_repo: Path | None, *, forget: bool
) -> None:
    """
    Show this machine's profile, the repos, and how they were found.

    A checkout found by searching ~ is saved (~/.local/state/kev-dev/repos.toml) and used while it
    is still there. --forget makes the next command search again, after a second clone.
    """
    state = locate.state_path()
    if forget:
        click.echo(f'Forgot {tilde(state)}.' if locate.forget(state) else 'Nothing saved.')
    found = setup(profile, configs, shells_repo)
    how = {
        'given': 'given',
        'saved': f'saved in {tilde(state)}',
        'found': f'found under ~, saved in {tilde(state)}',
    }
    configs_path, configs_how = locate.locate(CONFIGS, configs)
    click.echo(f'Profile:     {found.profile.name}')
    click.echo(f'Configs:     {tilde(configs_path)} ({how.get(configs_how, configs_how)})')
    if found.profile.shells_repo == CONFIGS:
        shells_how = configs_how
    else:
        _, shells_how = locate.locate(found.profile.shells_repo, shells_repo)
    click.echo(f'Shells:      {tilde(found.shells_dir)} ({how.get(shells_how, shells_how)})')


NIX_TEMPLATE = """\
# Extra arguments for the shell's builder, beside its .toml. Values here win.
{ pkgs, ... }:
{
}
"""

ADD_HELP = """\
Add packages (PKG: nixpkgs attribute paths), languages, environment variables, project commands
or hooks to the shell of the project around DIR (default: here), found from its .envrc. Hooks run
in order each time the shell loads, in the project root.

\b
Examples:
  kev-dev add ripgrep python3Packages.numpy
  kev-dev add -l rust -l toml
  kev-dev add -e ROS_DOMAIN_ID=7
  kev-dev add -s 'refresh=kevdev-refresh && make clean && make' --commit
  kev-dev add -k 'source .venv/bin/activate'
"""

REMOVE_HELP = """\
Remove packages, languages, environment variables, project commands or hooks from the shell of
the project around DIR (default: here).

\b
Examples:
  kev-dev remove ripgrep
  kev-dev remove -l toml -e ROS_DOMAIN_ID -s refresh
  kev-dev remove -k 'source .venv/bin/activate'
"""


def _shell_files(proj: project.Project) -> tuple[Path | None, Path | None]:
    """
    Find a shell's TOML file and .nix file in its shells repo, under either profile's folder.

    :param proj: the project
    :return: the TOML file and the .nix file, each None when missing
    """
    found: dict[str, Path | None] = {'toml': None, 'nix': None}
    for profile_ in PROFILES.values():
        for suffix, current in found.items():
            path = proj.flake / profile_.shells_dir / f'{proj.shell}.{suffix}'
            if current is None and path.exists():
                found[suffix] = path
    return found['toml'], found['nix']


def _flake_args(found: Setup, proj: project.Project) -> list[str]:
    """
    Return the extra nix arguments for a project's shells repo.

    :param found: the setup
    :param proj: the project
    :return: none for the configs repo, the work override otherwise
    """
    return [] if proj.flake == found.configs else PROFILES['work'].flake_args(found.configs)


def _locate_shell(found: Setup, here: Path) -> tuple[project.Project, Path, list[str]]:
    """
    Find the project around a folder, its shell's TOML file, and its flake's extra arguments.

    :param found: the setup
    :param here: a folder in the project
    :return: the project, the shell file, extra nix arguments
    :raises click.ClickException: the shell has no TOML file (hand-written, or not found)
    """
    proj = project.find(here)
    toml, nix = _shell_files(proj)
    if toml is not None:
        return proj, toml, _flake_args(found, proj)
    if nix is not None:
        message = f'shell {proj.shell} is written by hand in Nix: change it with kev-dev edit'
        raise click.ClickException(message)
    message = f'no file for shell {proj.shell} in {tilde(proj.flake)}'
    raise click.ClickException(message)


def _change(  # noqa: PLR0913 (what changes and how)
    found: Setup,
    here: Path,
    change: Callable[[TOMLDocument], list[str]],
    *,
    verb: str,
    commit: bool,
    yes: bool,
) -> None:
    """
    Change a project's shell file: warn, change, stage, check with nix, commit, reload.

    The file goes back to how it was when nix refuses the change.

    :param found: the setup
    :param here: a folder in the project
    :param change: changes the document and says what it changed
    :param verb: Added or Removed, for the message
    :param commit: --commit
    :param yes: --yes
    """
    proj, path, args = _locate_shell(found, here)
    original = path.read_text()
    document = shell_edit.load(path)
    changed = change(document)
    if not changed:
        click.echo(f'Nothing to change in {proj.shell}.')
        return
    own = path.relative_to(proj.flake).as_posix()
    _confirm_clean({proj.flake}, yes=yes, adding=True, ignore={own})
    path.write_text(shell_edit.dump(document))
    tools.stage(proj.flake, path)
    try:
        tools.check_shell(proj.flake, proj.shell, args)
    except click.ClickException:
        path.write_text(original)
        tools.stage(proj.flake, path)
        raise
    click.echo(f'{verb} {", ".join(changed)} ({proj.shell}: {tilde(path)})')
    if commit:
        tools.commit(proj.flake, path, f'DEVSHELLS: Update the {proj.shell} shell')
        click.echo(f'Committed it in {tilde(proj.flake)}.')
    # nix-direnv watches .envrc, not the shells folder: touching it reloads on the next prompt.
    proj.envrc.touch()
    click.echo('The shell reloads on your next prompt in the project.')


def edit_options(command: Callable[..., Any]) -> Callable[..., Any]:
    """
    Add the options add and remove share.

    :param command: the command function
    :return: the command with the options
    """
    options = [
        click.option(
            '-C',
            '--dir',
            'here',
            default='.',
            type=click.Path(file_okay=False, path_type=Path),
            help='A folder in the project. [default: here]',
        ),
        click.option('--commit', is_flag=True, help='Commit the shell file.'),
        click.option('-y', '--yes', is_flag=True, help='Do not ask about uncommitted changes.'),
    ]
    for option in reversed(options):
        command = option(command)
    return repo_options(command)


@main.command(context_settings=CONTEXT, help=ADD_HELP)
@click.argument('packages', nargs=-1, metavar='[PKG]...')
@click.option(
    '-l',
    '--lang',
    'languages',
    multiple=True,
    metavar='LANG',
    shell_complete=complete_languages,
    help='A language.',
)
@click.option('-e', '--env', 'env', multiple=True, metavar='KEY=VALUE', help='A variable.')
@click.option(
    '-s', '--script', 'scripts', multiple=True, metavar='NAME=COMMAND', help='A command.'
)
@click.option(
    '-k',
    '--hook',
    'hooks',
    multiple=True,
    metavar='COMMAND',
    help='A command run each time the shell loads, after the others.',
)
@edit_options
def add(  # noqa: PLR0913 (one parameter per option)
    packages: tuple[str, ...],
    languages: tuple[str, ...],
    env: tuple[str, ...],
    scripts: tuple[str, ...],
    here: Path,
    *,
    hooks: tuple[str, ...],
    commit: bool,
    yes: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Add to the project's shell (the help is ADD_HELP)."""
    found = setup(profile, configs, shells_repo)
    known = found.languages()
    unknown = [language for language in languages if language not in known]
    if unknown:
        message = f'unknown {", ".join(unknown)}. Languages: {", ".join(known)}'
        raise click.BadParameter(message, param_hint="'--lang'")
    variables = shell_edit.pairs(env, '--env')
    commands = shell_edit.pairs(scripts, '--script')

    def change(document: TOMLDocument) -> list[str]:
        return [
            *shell_edit.add_list(document, 'packages', packages),
            *shell_edit.add_list(document, 'languages', languages),
            *shell_edit.set_table(document, 'env', variables),
            *shell_edit.set_table(document, 'scripts', commands),
            *(
                f'hook {hook!r}'
                for hook in shell_edit.add_list(document, 'hooks', hooks, ordered=True)
            ),
        ]

    _change(found, here, change, verb='Added', commit=commit, yes=yes)


@main.command(context_settings=CONTEXT, help=REMOVE_HELP)
@click.argument('packages', nargs=-1, metavar='[PKG]...')
@click.option(
    '-l',
    '--lang',
    'languages',
    multiple=True,
    metavar='LANG',
    shell_complete=complete_languages,
    help='A language.',
)
@click.option('-e', '--env', 'env', multiple=True, metavar='KEY', help='A variable.')
@click.option('-s', '--script', 'scripts', multiple=True, metavar='NAME', help='A command.')
@click.option('-k', '--hook', 'hooks', multiple=True, metavar='COMMAND', help='A hook.')
@edit_options
def remove(  # noqa: PLR0913 (one parameter per option)
    packages: tuple[str, ...],
    languages: tuple[str, ...],
    env: tuple[str, ...],
    scripts: tuple[str, ...],
    here: Path,
    *,
    hooks: tuple[str, ...],
    commit: bool,
    yes: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Remove from the project's shell (the help is REMOVE_HELP)."""
    found = setup(profile, configs, shells_repo)

    def change(document: TOMLDocument) -> list[str]:
        return [
            *shell_edit.remove_list(document, 'packages', packages),
            *shell_edit.remove_list(document, 'languages', languages),
            *shell_edit.unset_table(document, 'env', env),
            *shell_edit.unset_table(document, 'scripts', scripts),
            *(
                f'hook {hook!r}'
                for hook in shell_edit.remove_list(document, 'hooks', hooks, ordered=True)
            ),
        ]

    _change(found, here, change, verb='Removed', commit=commit, yes=yes)


@main.command(context_settings=CONTEXT)
@click.option(
    '-C',
    '--dir',
    'here',
    default='.',
    type=click.Path(file_okay=False, path_type=Path),
    help='A folder in the project. [default: here]',
)
@click.option('--nix', 'nix_file', is_flag=True, help='Open the .nix file of extra arguments.')
@repo_options
def edit(
    here: Path,
    *,
    nix_file: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Open the project's shell file in $EDITOR, then check it with nix."""
    found = setup(profile, configs, shells_repo)
    proj = project.find(here)
    toml, nix = _shell_files(proj)
    path = nix if nix_file else (toml or nix)
    if path is None and nix_file and (proj.flake / found.profile.shells_dir).is_dir():
        path = proj.flake / found.profile.shells_dir / f'{proj.shell}.nix'
        path.write_text(NIX_TEMPLATE)
    if path is None:
        message = f'no file for shell {proj.shell} in {tilde(proj.flake)}'
        raise click.ClickException(message)
    click.edit(filename=str(path))
    tools.stage(proj.flake, path)
    tools.check_shell(proj.flake, proj.shell, _flake_args(found, proj))
    proj.envrc.touch()
    click.echo(f'{tilde(path)} checks out. The shell reloads on your next prompt in the project.')


RENAME_HELP = """\
Rename the shell of the project around DIR (default: here): its files in the shells repo, and
the project's .envrc. Another project using the same shell needs
`kev-dev create --shell NEW --force` after.

\b
Examples:
  kev-dev rename arm2
  kev-dev rename arm2 --commit
"""

DELETE_HELP = """\
Delete the shell of the project around DIR (default: here), its files in the shells repo, and the
project's .envrc (--keep-envrc keeps it). With NAME, delete that shell of the shells repo and
touch no project. Asks first (--yes does not). Committed files come back with git.

\b
Examples:
  kev-dev delete
  kev-dev delete old-robot --commit
"""


def _project_shell_files(proj: project.Project) -> list[Path]:
    """
    List a project's shell files, refusing the shared shells.

    :param proj: the project
    :return: its .toml and .nix files, at least one
    :raises click.ClickException: a shared shell, or no file for the shell
    """
    if proj.shell in {GENERIC_SHELL, 'default'}:
        message = (
            f"{proj.shell} is a shared shell, not this project's own: kev-dev create makes one"
        )
        raise click.ClickException(message)
    files = [path for path in _shell_files(proj) if path is not None]
    if not files:
        message = f'no file for shell {proj.shell} in {tilde(proj.flake)}'
        raise click.ClickException(message)
    return files


@main.command(context_settings=CONTEXT, help=RENAME_HELP)
@click.argument('new_name', metavar='NEW')
@edit_options
def rename(  # noqa: PLR0913 (one parameter per option)
    new_name: str,
    here: Path,
    *,
    commit: bool,
    yes: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Rename the project's shell (the help is RENAME_HELP)."""
    found = setup(profile, configs, shells_repo)
    proj = project.find(here)
    new = naming.check(new_name)
    files = _project_shell_files(proj)
    if files == [path for path in files if path.suffix == '.nix']:
        message = f'shell {proj.shell} is written by hand in Nix: rename its file and name by hand'
        raise click.ClickException(message)
    args = _flake_args(found, proj)
    moves = [(path, path.with_name(f'{new}{path.suffix}')) for path in files]
    taken = [new_path for _, new_path in moves if new_path.exists()]
    if taken or new in tools.flake_shells(proj.flake, args):
        message = f'a shell named {new} exists in {tilde(proj.flake)}: pick another name'
        raise click.ClickException(message)
    own = {path.relative_to(proj.flake).as_posix() for path in files}
    _confirm_clean({proj.flake}, yes=yes, adding=True, ignore=own)

    envrc_text = proj.envrc.read_text()
    for old_path, new_path in moves:
        tools.move(proj.flake, old_path, new_path)
    toml = next(new_path for _, new_path in moves if new_path.suffix == '.toml')
    toml.write_text(
        toml.read_text().replace(f'# The {proj.shell} shell,', f'# The {new} shell,', 1)
    )
    tools.stage(proj.flake, toml)
    proj.envrc.write_text(envrc.rename(envrc_text, new))
    try:
        tools.check_shell(proj.flake, new, args)
    except click.ClickException:
        for old_path, new_path in moves:
            tools.move(proj.flake, new_path, old_path)
        toml_back = next(old for old, _ in moves if old.suffix == '.toml')
        toml_back.write_text(
            toml_back.read_text().replace(f'# The {new} shell,', f'# The {proj.shell} shell,', 1)
        )
        tools.stage(proj.flake, toml_back)
        proj.envrc.write_text(envrc_text)
        raise
    click.echo(f'Renamed shell {proj.shell} to {new} ({tilde(toml)}), and {tilde(proj.envrc)}.')
    if commit:
        paths = [path for move_ in moves for path in move_]
        tools.commit(proj.flake, paths, f'DEVSHELLS: Rename the {proj.shell} shell to {new}')
        click.echo(f'Committed it in {tilde(proj.flake)}.')
    click.echo(
        f'Another project using {proj.shell} needs: kev-dev create --shell {new} --force. '
        'The shell reloads on your next prompt here.'
    )


@main.command(context_settings=CONTEXT, help=DELETE_HELP)
@click.argument('name', required=False, shell_complete=complete_shells)
@click.option('--keep-envrc', is_flag=True, help="Keep the project's .envrc.")
@edit_options
def delete(  # noqa: PLR0913 (one parameter per option)
    name: str | None,
    here: Path,
    *,
    keep_envrc: bool,
    commit: bool,
    yes: bool,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Delete a shell (the help is DELETE_HELP)."""
    found = setup(profile, configs, shells_repo)
    if name is not None:
        proj = project.Project(Path(), found.shells_repo, name)
        envrc_file = None
    else:
        proj = project.find(here)
        envrc_file = None if keep_envrc else proj.envrc
    files = _project_shell_files(proj)
    own = {path.relative_to(proj.flake).as_posix() for path in files}
    _confirm_clean({proj.flake}, yes=yes, adding=False, ignore=own)
    listing = ''.join(f'\n  {tilde(path)}' for path in [*files, *filter(None, [envrc_file])])
    click.echo(f'Deleting shell {proj.shell}:{listing}')
    if not yes:
        click.confirm('Delete them?', abort=True)
    for path in files:
        tools.remove(proj.flake, path)
    if envrc_file is not None and envrc_file.exists():
        envrc_file.unlink()
        if (envrc_file.parent / '.direnv').is_dir():
            click.echo(
                f"{tilde(envrc_file.parent / '.direnv')} is direnv's cache of the shell: "
                'delete it to let nix garbage-collect the shell.'
            )
    click.echo(f'Deleted shell {proj.shell}.')
    if commit:
        tools.commit(proj.flake, files, f'DEVSHELLS: Delete the {proj.shell} shell')
        click.echo(f'Committed it in {tilde(proj.flake)}.')
    else:
        click.echo(f'Staged, not committed: commit it in {tilde(proj.flake)} (or --commit).')


def _shell_rows(
    toml: Path | None, nix: Path | None, proj: project.Project
) -> list[tuple[str, str]]:
    """
    Describe a shell's files and contents for info.

    :param toml: its TOML file
    :param nix: its .nix file
    :param proj: the project
    :return: (title, value) rows; a repeated title is left empty
    """
    if toml is None:
        where = f'{tilde(nix)} (written by hand in Nix)' if nix else f'none in {tilde(proj.flake)}'
        return [('File', where)]
    data = status.shell_data(toml)
    rows = [
        ('File', tilde(toml) + (f' (+ {nix.name})' if nix else '')),
        ('Kind', str(data.get('kind', 'kev'))),
    ]
    if data.get('description'):
        rows.append(('Description', str(data['description'])))
    for key, title in (('languages', 'Languages'), ('packages', 'Packages')):
        values = data.get(key)
        listed = ', '.join(map(str, values)) if isinstance(values, list) and values else '(none)'
        rows.append((title, listed))
    label = 'Hooks'
    hooks = data.get('hooks')
    for hook in hooks if isinstance(hooks, list) else []:
        rows.append((label, str(hook)))
        label = ''
    for table, title in (('env', 'Env'), ('scripts', 'Commands')):
        values = data.get(table)
        label = title
        for key, value in (values if isinstance(values, dict) else {}).items():
            text = value.get('exec', '') if isinstance(value, dict) else value
            rows.append((label, f'{key} = {text}'))
            label = ''
    return rows


@main.command(context_settings=CONTEXT)
@click.option(
    '-C',
    '--dir',
    'here',
    default='.',
    type=click.Path(file_okay=False, path_type=Path),
    help='A folder in the project. [default: here]',
)
@repo_options
def info(here: Path, profile: str | None, configs: Path | None, shells_repo: Path | None) -> None:
    """Show the project's shell: what is in it and what it is built from."""
    found = setup(profile, configs, shells_repo)
    proj = project.find(here)
    rows: list[tuple[str, str]] = [('Project', tilde(proj.root)), ('Shell', proj.shell)]
    rows += _shell_rows(*_shell_files(proj), proj)
    rows.append(
        ('Shells repo', f'{tilde(proj.flake)} @ {status.commit_of(proj.flake).describe()}')
    )
    if proj.flake != found.configs:
        described = status.commit_of(found.configs).describe()
        rows.append(('Configs', f'{tilde(found.configs)} @ {described}'))
    rows.append(('nixpkgs', status.locked_input(found.configs) or 'not in flake.lock'))
    allowed = status.direnv_allowed(proj.root)
    state = {True: 'allowed', False: 'not allowed: run direnv allow', None: 'unknown'}[allowed]
    rows.append(('.envrc', f'{tilde(proj.envrc)} ({state})'))
    width = max(len(title) for title, _ in rows) + 1
    for title, value in rows:
        click.echo(f'{title + ":" if title else "":<{width}}  {value}')


@main.command(context_settings=CONTEXT)
@click.option(
    '-C',
    '--dir',
    'here',
    default='.',
    type=click.Path(file_okay=False, path_type=Path),
    help='A folder in a project to check too. [default: here]',
)
@repo_options
def doctor(
    here: Path, profile: str | None, configs: Path | None, shells_repo: Path | None
) -> None:
    """Check what shells need: nix, flakes, direnv, nix-direnv, the repos, and this project."""
    checks = [
        status.program('nix', ['--version'], 'install nix (https://nixos.org/download)'),
        status.flakes_enabled() if shutil.which('nix') else None,
        status.program('direnv', ['version'], 'enable programs.direnv (src/modules/direnv.nix)'),
        status.nix_direnv(settings.config_path().parent.parent),
    ]
    found = setup(profile, configs, shells_repo)
    for name, attribute in (('configs repo', 'configs'), ('shells repo', 'shells_dir')):
        try:
            checks.append(status.Check(name, ok=True, detail=tilde(getattr(found, attribute))))
        except click.ClickException as error:
            checks.append(status.Check(name, ok=False, detail=error.message))
    try:
        proj = project.find(here)
    except click.ClickException:
        proj = None
    if proj is not None:
        allowed = status.direnv_allowed(proj.root)
        checks.append(
            status.Check(
                '.envrc',
                ok=allowed is not False,
                detail=f'{tilde(proj.envrc)}' + ('' if allowed is not False else ': direnv allow'),
            )
        )
        try:
            tools.check_shell(proj.flake, proj.shell, _flake_args(found, proj))
            checks.append(status.Check(f'shell {proj.shell}', ok=True, detail='evaluates'))
        except click.ClickException as error:
            checks.append(status.Check(f'shell {proj.shell}', ok=False, detail=error.message))
    failed = 0
    for check in checks:
        if check is None:
            continue
        mark = click.style('ok  ', fg='green') if check.ok else click.style('FAIL', fg='red')
        failed += not check.ok
        click.echo(f'{mark} {check.name}: {check.detail}')
    if failed:
        raise SystemExit(1)


RUN_HELP = """\
Run a command in the shell of the project around DIR (default: here), without direnv: in a
script, over ssh, from another shell. The shell's hook runs in the project root, as under
direnv, and the command runs here. Only the command's output goes to stdout, so it can be piped.
The exit code is the command's. With no COMMAND, lists the shell's project commands.

\b
Examples:
  kev-dev run                   the project commands there are
  kev-dev run refresh           a project command
  kev-dev run -- pytest -x      any command: put options after --
  kev-dev run -C ~/src/arm -- cargo build
"""


@main.command(
    context_settings={**CONTEXT, 'ignore_unknown_options': True, 'allow_interspersed_args': False},
    help=RUN_HELP,
)
@click.argument('command', nargs=-1, type=click.UNPROCESSED, metavar='[COMMAND [ARG]...]')
@click.option(
    '-C',
    '--dir',
    'here',
    default='.',
    type=click.Path(file_okay=False, path_type=Path),
    help='A folder in the project. [default: here]',
)
@repo_options
def run(
    command: tuple[str, ...],
    here: Path,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Run a command in the project's shell (the help is RUN_HELP)."""
    found = setup(profile, configs, shells_repo)
    proj = project.find(here)
    if not command:
        _list_commands(proj)
        return
    tools.exec_in_shell(
        f'{proj.flake}#{proj.shell}',
        _flake_args(found, proj),
        proj.root,
        here.expanduser().resolve(),
        command,
    )


def _list_commands(proj: project.Project) -> None:
    """
    List a project's commands, from its shell's TOML file.

    :param proj: the project
    """
    toml, _ = _shell_files(proj)
    scripts = status.shell_data(toml).get('scripts') if toml else None
    if not isinstance(scripts, dict) or not scripts:
        click.echo(
            f'Shell {proj.shell} has no project commands (add one: kev-dev add -s NAME=COMMAND). '
            'kev-dev run -- COMMAND runs any command in it.'
        )
        return
    click.echo(f'Commands of shell {proj.shell} (kev-dev run NAME):')
    for name, script in scripts.items():
        text = (
            script.get('description') or script.get('exec', '')
            if isinstance(script, dict)
            else script
        )
        click.echo(f'  {name:<16} {text}')


SEARCH_HELP = """\
Search the nixpkgs the shells are built from (the configs' flake.lock) for packages. TERM is a
regular expression matched against names and descriptions, and all must match. The names
printed are what kev-dev add and --pkg take. The first search of a nixpkgs takes about a minute.

\b
Examples:
  kev-dev search ripgrep
  kev-dev search numpy -n 5
  kev-dev search '^clang' tools
"""


@main.command(context_settings=CONTEXT, help=SEARCH_HELP)
@click.argument('terms', nargs=-1, required=True, metavar='TERM...')
@click.option(
    '-n',
    '--limit',
    default=20,
    show_default=True,
    type=click.IntRange(min=0),
    help='Show at most this many (0: all).',
)
@repo_options
def search(
    terms: tuple[str, ...],
    limit: int,
    profile: str | None,
    configs: Path | None,
    shells_repo: Path | None,
) -> None:
    """Search nixpkgs (the help is SEARCH_HELP)."""
    found = setup(profile, configs, shells_repo)
    packages = search_mod.search(found.configs, terms)
    if not packages:
        message = f'no package matches {" ".join(terms)}'
        raise click.ClickException(message)
    shown = packages[:limit] if limit else packages
    name_width = max(len(package.attr) for package in shown)
    version_width = max(len(package.version) for package in shown)
    columns = shutil.get_terminal_size().columns
    for package in shown:
        line = f'{package.attr:<{name_width}}  {package.version:<{version_width}}  '
        room = max(columns - len(line), 20)
        description = package.description
        if len(description) > room:
            description = description[: room - 3] + '...'
        click.echo(f'{line}{description}'.rstrip())
    if len(shown) < len(packages):
        click.echo(f'... {len(packages) - len(shown)} more (-n 0 shows all, or narrow the search)')
    click.echo(f'Add one: kev-dev add {shown[0].attr}')


@main.command(context_settings=CONTEXT)
@click.argument('shell_name', type=click.Choice(['bash', 'zsh', 'fish']), metavar='SHELL')
def completion(shell_name: str) -> None:
    """
    Print the completion script for SHELL (bash, zsh or fish).

    The package installs these already. By hand: eval "$(kev-dev completion bash)".
    """
    cls = get_completion_class(shell_name)
    assert cls is not None  # noqa: S101 (click has all three)
    click.echo(cls(main, {}, 'kev-dev', '_KEV_DEV_COMPLETE').source())
