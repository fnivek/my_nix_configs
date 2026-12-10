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
"""Name a new shell: the git remote's repo name, else the folder's name."""

from __future__ import annotations

import re
import subprocess
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from pathlib import Path

# Shell names become flake attributes, file names and arguments: keep them plain.
NAME = re.compile(r'^[a-z][a-z0-9-]*$')


def check(name: str) -> str:
    """
    Refuse a shell name that is not lowercase letters, digits and dashes, starting with a letter.

    :param name: the proposed name
    :return: the name
    :raises click.BadParameter: the name is not allowed
    """
    if not NAME.match(name):
        message = f'{name!r}: use lowercase letters, digits and dashes, starting with a letter'
        raise click.BadParameter(message, param_hint="'--name'")
    return name


def slug(text: str) -> str:
    """
    Turn a repo or folder name into a shell name.

    :param text: e.g. My_Robot.Arm
    :return: e.g. my-robot-arm, or '' when nothing usable is left
    """
    words = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
    return words.lstrip('0123456789-')


def remote_name(root: Path) -> str | None:
    """
    Read the repo name from the origin remote's URL.

    :param root: the project folder
    :return: the last part of the URL without .git, or None without a git origin
    """
    try:
        url = subprocess.run(  # noqa: S603 (fixed git arguments, no shell)
            ['git', '-C', str(root), 'remote', 'get-url', 'origin'],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    last = re.split(r'[/:]', url.rstrip('/'))[-1]
    return last.removesuffix('.git') or None


def default_name(root: Path) -> str:
    """
    Name a project's shell: the origin remote's repo name, else the folder's name.

    :param root: the project folder
    :return: the shell name
    :raises click.UsageError: neither gives a usable name
    """
    for candidate in (remote_name(root), root.name):
        if candidate and slug(candidate):
            return slug(candidate)
    message = f'cannot make a shell name from {root}: pass --name'
    raise click.UsageError(message)
