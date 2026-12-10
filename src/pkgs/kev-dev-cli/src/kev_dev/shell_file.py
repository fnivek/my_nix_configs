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
"""A shell's TOML file in the shells folder (src/devshells/lib/load-shells.nix reads it)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import click
import tomlkit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


def render(
    name: str,
    project: str,
    languages: Sequence[str],
    packages: Sequence[str],
    kind: Mapping[str, str] | None = None,
) -> str:
    """
    Write a new shell's TOML.

    :param name: the shell's name
    :param project: the project folder, for the header comment
    :param languages: language module names
    :param packages: nixpkgs attribute paths
    :param kind: the kind and its settings (kind, image, prefix, username), none for kev
    :return: the file's text
    """
    document = tomlkit.document()
    document.add(tomlkit.comment(f'The {name} shell, for {project}. Made by kev-dev create.'))
    document.add(
        tomlkit.comment('Edit with kev-dev add, remove and edit (src/devshells/README.md).')
    )
    for key, value in (kind or {}).items():
        document.add(key, value)
    document.add('languages', sorted(languages))
    document.add('packages', sorted(packages))
    return tomlkit.dumps(document)


def create(path: Path, text: str) -> None:
    """
    Write a shell file that must not exist yet.

    :param path: the shells folder's <name>.toml
    :param text: its content
    :raises click.ClickException: the file exists
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('x') as file:
            file.write(text)
    except FileExistsError:
        message = f'{path} exists'
        raise click.ClickException(message) from None
