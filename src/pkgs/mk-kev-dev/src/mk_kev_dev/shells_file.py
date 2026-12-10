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
"""Add a project-specific shell to a shells file (src/devshells/shells.nix and the like)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

# Shell names become flake attributes and command-line arguments: keep them plain.
NAME = re.compile(r'^[a-z][a-z0-9-]*$')


def check_name(name: str) -> None:
    """
    Refuse a shell name that is not lowercase letters, digits and dashes.

    :param name: the proposed name
    :raises click.BadParameter: the name is not allowed
    """
    if not NAME.match(name):
        message = 'use lowercase letters, digits and dashes, starting with a letter'
        raise click.BadParameter(message, param_hint="'--new'")


def render(name: str, languages: Sequence[str]) -> str:
    """
    Write one shell entry, as README "Adding a shell" shows it.

    :param name: the shell's name
    :param languages: its languages (files in src/devshells/languages)
    :return: the Nix text, ending in a newline
    """
    langs = ' '.join(f'"{language}"' for language in languages)
    return (
        f'\n  # {name}: a project shell, added by mk-kev-dev.\n'
        f'  {name} = mkKevShell {{\n'
        f'    name = "{name}";\n'
        f'    languages = [ {langs} ];\n'
        '  };\n'
    )


def add_shell(
    path: Path,
    name: str,
    languages: Sequence[str],
    formatter: Callable[[Path], None],
) -> None:
    """
    Add a shell as the last entry of the file's attribute set, then format the file.

    The file is restored when the formatter fails, so a bad edit never stays behind.

    :param path: the shells file, an attribute set ending in its closing brace
    :param name: the shell's name
    :param languages: its languages
    :param formatter: formats the file in place and fails when it does not parse
    :raises click.ClickException: the file has no closing brace, or does not format
    """
    original = path.read_text()
    end = original.rstrip().rfind('}')
    if end < 0:
        message = f'{path} does not end in an attribute set'
        raise click.ClickException(message)
    path.write_text(original[:end].rstrip() + '\n' + render(name, languages) + original[end:])
    try:
        formatter(path)
    except click.ClickException:
        path.write_text(original)
        raise
