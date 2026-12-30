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
"""Find a project's shell from its .envrc: the nearest one at or above a folder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

import click

# The line kev-dev writes (envrc.render): use flake "<flake>#<shell>" ...
USE_FLAKE = re.compile(r'^use flake "((?:[^"\\]|\\.)*)#([^"]+)"', re.MULTILINE)


@dataclass(frozen=True)
class Project:
    """
    A project and the shell its .envrc uses.

    :ivar root: the folder holding .envrc
    :ivar flake: the shells repo's checkout
    :ivar shell: the shell's name
    """

    root: Path
    flake: Path
    shell: str

    @property
    def envrc(self) -> Path:
        """The project's .envrc."""
        return self.root / '.envrc'


def unescape(text: str, home: Path) -> Path:
    """
    Read back a path envrc.shell_path wrote.

    :param text: the quoted text, without its quotes
    :param home: the home directory, for $HOME
    :return: the path
    """
    if text == '$HOME' or text.startswith('$HOME/'):
        text = str(home) + text.removeprefix('$HOME')
    return Path(re.sub(r'\\(.)', r'\1', text))


def find(start: Path, home: Path | None = None) -> Project:
    """
    Find the project's shell from the nearest .envrc at or above a folder.

    :param start: where to start looking
    :param home: the home directory (Path.home() when None)
    :return: the project
    :raises click.ClickException: no .envrc, or none with a `use flake "<path>#<shell>"` line
    """
    home = home or Path.home()
    folder = start.expanduser().resolve()
    for candidate in (folder, *folder.parents):
        envrc = candidate / '.envrc'
        if not envrc.is_file():
            continue
        match = USE_FLAKE.search(envrc.read_text())
        if match is None:
            message = f'{envrc} has no `use flake "<path>#<shell>"` line kev-dev understands'
            raise click.ClickException(message)
        return Project(candidate, unescape(match.group(1), home), match.group(2))
    message = f'no .envrc at or above {folder}: run kev-dev create first'
    raise click.ClickException(message)
