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
"""The outside programs the tool calls: git, nix and nixfmt. Never through a shell."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    Runner = Callable[[Sequence[str]], str]


def run(args: Sequence[str]) -> str:
    """
    Run a program and return its output.

    :param args: the program and its arguments
    :return: standard output
    :raises click.ClickException: the program is missing or failed, with its error output
    """
    try:
        result = subprocess.run(  # noqa: S603 (fixed programs, arguments as a list, no shell)
            list(args), capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        message = f'{args[0]} not found on PATH'
        raise click.ClickException(message) from None
    if result.returncode:
        message = f'{" ".join(args[:3])} failed:\n{result.stderr.strip()}'
        raise click.ClickException(message)
    return result.stdout


def uncommitted(repo: Path, runner: Runner = run) -> list[str]:
    """
    List a repo's uncommitted changes.

    :param repo: the checkout
    :param runner: runs git
    :return: `git status --short` lines, empty when clean
    """
    return runner(['git', '-C', str(repo), 'status', '--short']).splitlines()


def flake_shells(flake: Path, args: Sequence[str] = (), runner: Runner = run) -> list[str]:
    """
    List the dev shells a flake has for this machine.

    :param flake: the flake's folder
    :param args: extra nix arguments (--override-input ...)
    :param runner: runs nix
    :return: the shell names, sorted
    """
    system = runner(['nix', 'eval', '--impure', '--raw', '--expr', 'builtins.currentSystem'])
    output = runner(
        [
            'nix',
            'eval',
            '--json',
            *args,
            f'path:{flake}#devShells.{system}',
            '--apply',
            'builtins.attrNames',
        ]
    )
    names: list[str] = json.loads(output)
    return sorted(names)


def nixfmt(path: Path, runner: Runner = run) -> None:
    """
    Format a Nix file in place, which also proves it parses.

    :param path: the file
    :param runner: runs nixfmt
    """
    runner(['nixfmt', str(path)])
