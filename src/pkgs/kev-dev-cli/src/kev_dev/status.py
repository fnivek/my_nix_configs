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
"""What info and doctor report: a shell's contents, the repos' state, and the tools' health."""

from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
import json
from pathlib import Path
import shutil
import tomllib
from typing import TYPE_CHECKING

import click
from kev_dev import tools

if TYPE_CHECKING:
    from collections.abc import Callable

    from kev_dev.tools import Runner

# The nixpkgs the dev shells are built from (src/devshells uses nixpkgs-unstable).
SHELLS_NIXPKGS = 'nixpkgs-unstable'
# direnv status: foundRC.allowed is 0 for an allowed .envrc.
DIRENV_ALLOWED = 0


@dataclass(frozen=True)
class Commit:
    """
    Where a checkout stands.

    :ivar rev: the HEAD commit, short
    :ivar subject: its subject line
    :ivar dirty: uncommitted changes, as `git status --short` lines
    """

    rev: str
    subject: str
    dirty: list[str]

    def describe(self) -> str:
        """
        Say it in one line.

        :return: e.g. 'a1b2c3d Add the arm shell (2 uncommitted changes)'
        """
        state = f'{len(self.dirty)} uncommitted changes' if self.dirty else 'clean'
        return f'{self.rev} {self.subject} ({state})'


def commit_of(repo: Path, runner: Runner = tools.run) -> Commit:
    """
    Read a checkout's HEAD and its uncommitted changes.

    :param repo: the checkout
    :param runner: runs git
    :return: the commit
    """
    line = runner(['git', '-C', str(repo), 'log', '-1', '--format=%h %s']).strip()
    rev, _, subject = line.partition(' ')
    return Commit(rev, subject, tools.uncommitted(repo, runner))


def locked_input(flake: Path, name: str = SHELLS_NIXPKGS) -> str | None:
    """
    Read a flake input's locked revision and date from flake.lock.

    :param flake: the flake's checkout
    :param name: the input
    :return: e.g. 'f13cc2263db2 (2026-12-09)', or None when the input or lock is missing
    """
    try:
        locked = json.loads((flake / 'flake.lock').read_text())['nodes'][name]['locked']
    except (OSError, KeyError, ValueError):
        return None
    date = dt.datetime.fromtimestamp(locked.get('lastModified', 0), tz=dt.UTC)
    return f'{locked.get("rev", "?")[:12]} ({date:%Y-%m-%d})'


def direnv_allowed(folder: Path, runner: Runner = tools.run) -> bool | None:
    """
    Ask direnv whether a folder's .envrc is allowed.

    :param folder: the project folder
    :param runner: runs direnv
    :return: True or False, or None without direnv or an answer
    """
    if shutil.which('direnv') is None:
        return None
    try:
        status = json.loads(runner(['direnv', 'status', '--json']).strip() or '{}')
    except (click.ClickException, ValueError):
        return None
    found = (status.get('state') or {}).get('foundRC') or {}
    if Path(found.get('path', '')) != folder / '.envrc':
        return None
    return bool(found.get('allowed') == DIRENV_ALLOWED)


def shell_data(path: Path) -> dict[str, object]:
    """
    Read a shell's TOML file.

    :param path: the file
    :return: its data
    """
    return tomllib.loads(path.read_text())


@dataclass(frozen=True)
class Check:
    """
    One doctor check.

    :ivar name: what was checked
    :ivar ok: whether it passed
    :ivar detail: what was found, or how to fix it
    """

    name: str
    ok: bool
    detail: str


def attempt(name: str, action: Callable[[], str]) -> Check:
    """
    Check that something works: it returns the detail, or fails with what is wrong.

    :param name: what is checked
    :param action: does it
    :return: the check
    """
    try:
        return Check(name, ok=True, detail=action())
    except click.ClickException as error:
        return Check(name, ok=False, detail=error.message)


def program(name: str, args: list[str], fix: str, runner: Runner = tools.run) -> Check:
    """
    Check a program is on PATH and runs.

    :param name: the program
    :param args: arguments that print its version
    :param fix: what to do when it is missing
    :param runner: runs it
    :return: the check
    """
    if shutil.which(name) is None:
        return Check(name, ok=False, detail=f'not on PATH: {fix}')
    try:
        version = runner([name, *args]).strip().splitlines()[0]
    except (click.ClickException, IndexError):
        return Check(name, ok=False, detail=f'{name} {" ".join(args)} failed: {fix}')
    return Check(name, ok=True, detail=version)


def flakes_enabled(runner: Runner = tools.run) -> Check:
    """
    Check nix has flakes and the nix command on.

    :param runner: runs nix
    :return: the check
    """
    name = 'nix flakes'
    try:
        features = runner(['nix', 'config', 'show', 'experimental-features']).split()
    except click.ClickException:
        return Check(name, ok=False, detail='nix config show failed')
    missing = [feature for feature in ('flakes', 'nix-command') if feature not in features]
    if missing:
        fix = f'add {" ".join(missing)} to experimental-features in nix.conf'
        return Check(name, ok=False, detail=fix)
    return Check(name, ok=True, detail='flakes and nix-command on')


def nix_direnv(config_home: Path) -> Check:
    """
    Check nix-direnv is installed for direnv (it caches shells; plain direnv rebuilds each time).

    :param config_home: $XDG_CONFIG_HOME
    :return: the check
    """
    folder = config_home / 'direnv'
    found = (
        [
            path
            for path in sorted(folder.rglob('*'))
            if path.is_file() and 'nix-direnv' in path.read_text(errors='replace')
        ]
        if folder.is_dir()
        else []
    )
    if found:
        return Check('nix-direnv', ok=True, detail=f'used by {found[0]}')
    fix = 'enable programs.direnv.nix-direnv (src/modules/direnv.nix) and switch'
    return Check('nix-direnv', ok=False, detail=fix)
