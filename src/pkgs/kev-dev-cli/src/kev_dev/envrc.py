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
"""The project's .envrc: one `use flake` line, pointing at this machine's checkout."""

from __future__ import annotations

from pathlib import Path
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


def escape(text: str) -> str:
    """
    Escape text for inside double quotes in a shell script.

    :param text: the text
    :return: the text with backslash, double quote, dollar and backtick escaped
    """
    for char in ('\\', '"', '$', '`'):
        text = text.replace(char, '\\' + char)
    return text


def shell_path(path: Path, home: Path) -> str:
    """
    Write a path for inside double quotes: under the home directory as $HOME/..., else as it is.

    :param path: an absolute path
    :param home: the home directory
    :return: the path, escaped
    """
    if path == home:
        return '$HOME'
    if home in path.parents:
        return '$HOME/' + escape(path.relative_to(home).as_posix())
    return escape(str(path))


def render(flake: Path, shell: str, home: Path, args: Sequence[str] = ()) -> str:
    """
    Write the .envrc.

    :param flake: the flake's checkout
    :param shell: the dev shell's name
    :param home: the home directory
    :param args: extra arguments for `use flake`; a `path:` argument's path is made home relative
    :return: the file's text
    """
    words = [f'"{shell_path(flake, home)}#{shell}"']
    for arg in args:
        if arg.startswith('path:'):
            words.append(f'"path:{shell_path(Path(arg.removeprefix("path:")), home)}"')
        else:
            words.append(f'"{escape(arg)}"')
    return (
        f'# Dev shell: {shell}. Written by kev-dev (kev-dev --help).\n'
        f'use flake {" ".join(words)}\n'
    )


def rename(text: str, new: str) -> str:
    """
    Point an .envrc at another shell of the same flake, keeping everything else in it.

    :param text: the .envrc
    :param new: the new shell's name
    :return: the .envrc with its `use flake` line (and kev-dev's comment) naming the new shell
    """
    text = re.sub(
        r'^(use flake "(?:[^"\\]|\\.)*#)([^"]+)"',
        rf'\g<1>{new}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    return re.sub(
        r'^# Dev shell: [^.]+\.', f'# Dev shell: {new}.', text, count=1, flags=re.MULTILINE
    )
