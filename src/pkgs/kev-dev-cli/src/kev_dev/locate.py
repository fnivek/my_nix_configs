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
Find a repo's checkout on this machine.

The checkout is in a different place on each machine, so it is found, never assumed: the path
given on the command line, else the repo's environment variable, else the path a search found
before (saved in $XDG_STATE_HOME/kev-dev/repos.toml) while it is still the repo, else a search of
the home directory for a folder holding the repo's marker files, whose answer is saved.
"""

from __future__ import annotations

import os
from pathlib import Path
import tomllib
from typing import TYPE_CHECKING

import click
import tomlkit

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from kev_dev.profiles import RepoKind

# How deep under the home directory to look (~/src/my_nix_configs is depth 2).
SEARCH_DEPTH = 3
# Folders never worth descending into.
SKIP = frozenset({'node_modules', '__pycache__', 'result', 'target', 'build', 'venv'})


class RepoNotFoundError(click.ClickException):
    """A repo has no checkout, or more than one, and nothing says which."""


def candidates(root: Path, depth: int = SEARCH_DEPTH) -> Iterator[Path]:
    """
    Yield the folders under a root, breadth first, skipping hidden and build folders.

    :param root: where to start (not yielded)
    :param depth: how many levels down to go
    :return: the folders
    """
    level = [root]
    for _ in range(depth):
        below: list[Path] = []
        for folder in level:
            try:
                children = sorted(folder.iterdir())
            except OSError:
                continue
            for child in children:
                if child.name.startswith('.') or child.name in SKIP:
                    continue
                if child.is_dir() and not child.is_symlink():
                    yield child
                    below.append(child)
        level = below


def state_path(environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """
    Return where found checkouts are saved.

    :param environ: the environment (os.environ when None)
    :param home: the home directory (Path.home() when None)
    :return: $XDG_STATE_HOME/kev-dev/repos.toml, or under ~/.local/state
    """
    env = os.environ if environ is None else environ
    if env.get('XDG_STATE_HOME'):
        return Path(env['XDG_STATE_HOME']) / 'kev-dev' / 'repos.toml'
    return (home or Path.home()) / '.local' / 'state' / 'kev-dev' / 'repos.toml'


def saved(path: Path) -> dict[str, str]:
    """
    Read the saved checkouts.

    :param path: the state file
    :return: checkout path by repo name, empty when the file is missing or unreadable
    """
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    return {str(name): str(value) for name, value in data.items() if isinstance(value, str)}


def save(path: Path, name: str, checkout: Path) -> None:
    """
    Save a found checkout. A state file that cannot be written is not an error.

    :param path: the state file
    :param name: the repo's name
    :param checkout: where it is
    """
    data = saved(path)
    data[name] = str(checkout)
    document = tomlkit.document()
    document.add(
        tomlkit.comment('Checkouts kev-dev found under ~. kev-dev where --forget clears.')
    )
    for key in sorted(data):
        document.add(key, data[key])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(tomlkit.dumps(document))
    except OSError:
        pass


def forget(path: Path) -> bool:
    """
    Forget every saved checkout.

    :param path: the state file
    :return: True when there was something to forget
    """
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def locate(
    kind: RepoKind,
    explicit: Path | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> tuple[Path, str]:
    """
    Find the checkout of a repo, and say how it was found.

    :param kind: which repo
    :param explicit: a path given on the command line
    :param environ: the environment (os.environ when None)
    :param home: the home directory to search (Path.home() when None)
    :return: the checkout's root, resolved, and how: given, $VAR, saved or found
    :raises RepoNotFoundError: nothing found, a given path is not the repo, or several found
    """
    env = os.environ if environ is None else environ
    given = explicit or (Path(env[kind.env_var]) if env.get(kind.env_var) else None)
    if given is not None:
        source = 'the given path' if explicit else f'${kind.env_var}'
        path = given.expanduser().resolve()
        if not kind.matches(path):
            message = f'{path} ({source}) is not a {kind.name} checkout: it lacks '
            raise RepoNotFoundError(message + ', '.join(kind.markers))
        return path, 'given' if explicit else f'${kind.env_var}'

    state = state_path(env, home)
    remembered = saved(state).get(kind.name)
    if remembered and kind.matches(Path(remembered)):
        return Path(remembered), 'saved'

    root = home or Path.home()
    found = [path for path in candidates(root) if kind.matches(path)]
    if len(found) == 1:
        path = found[0].resolve()
        save(state, kind.name, path)
        return path, 'found'
    hint = f'Pass its path, or set ${kind.env_var}.'
    if not found:
        message = f'No {kind.name} checkout found under {root} ({SEARCH_DEPTH} levels). {hint}'
        raise RepoNotFoundError(message)
    listing = ''.join(f'\n  {path}' for path in found)
    message = f'Several {kind.name} checkouts found:{listing}\n{hint}'
    raise RepoNotFoundError(message)


def find_repo(
    kind: RepoKind,
    explicit: Path | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """
    Find the checkout of a repo (see locate).

    :param kind: which repo
    :param explicit: a path given on the command line
    :param environ: the environment (os.environ when None)
    :param home: the home directory to search (Path.home() when None)
    :return: the checkout's root, resolved
    """
    return locate(kind, explicit, environ, home)[0]
