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
given on the command line, else the repo's environment variable, else a search of the home
directory for a folder holding the repo's marker files.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from mk_kev_dev.profiles import RepoKind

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


def find_repo(
    kind: RepoKind,
    explicit: Path | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """
    Find the checkout of a repo.

    :param kind: which repo
    :param explicit: a path given on the command line
    :param environ: the environment (os.environ when None)
    :param home: the home directory to search (Path.home() when None)
    :return: the checkout's root, resolved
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
        return path

    root = home or Path.home()
    found = [path for path in candidates(root) if kind.matches(path)]
    if len(found) == 1:
        return found[0].resolve()
    hint = f'Pass its path, or set ${kind.env_var}.'
    if not found:
        message = f'No {kind.name} checkout found under {root} ({SEARCH_DEPTH} levels). {hint}'
        raise RepoNotFoundError(message)
    listing = ''.join(f'\n  {path}' for path in found)
    message = f'Several {kind.name} checkouts found:{listing}\n{hint}'
    raise RepoNotFoundError(message)
