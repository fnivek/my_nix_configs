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
"""The outside programs the tool calls: git and nix. Never through a shell."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import NoReturn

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


def is_repo(folder: Path, runner: Runner = run) -> bool:
    """
    Tell whether a folder is inside a git work tree.

    :param folder: the folder
    :param runner: runs git
    :return: True inside a work tree
    """
    try:
        return runner(
            ['git', '-C', str(folder), 'rev-parse', '--is-inside-work-tree']
        ).strip() == ('true')
    except click.ClickException:
        return False


def git_init(folder: Path, runner: Runner = run) -> None:
    """
    Make a folder a git repo.

    :param folder: the folder
    :param runner: runs git
    """
    runner(['git', 'init', '-q', str(folder)])


def uncommitted(repo: Path, runner: Runner = run) -> list[str]:
    """
    List a repo's uncommitted changes.

    :param repo: the checkout
    :param runner: runs git
    :return: `git status --short` lines, empty when clean
    """
    return runner(['git', '-C', str(repo), 'status', '--short']).splitlines()


def stage(repo: Path, path: Path, runner: Runner = run) -> None:
    """
    Add a file to the index, so a git flake (as .envrc uses it) sees it.

    :param repo: the checkout
    :param path: the file
    :param runner: runs git
    """
    runner(['git', '-C', str(repo), 'add', '--', str(path)])


def commit(repo: Path, paths: Path | Sequence[Path], message: str, runner: Runner = run) -> None:
    """
    Commit some files (a removed one too), leaving anything else staged or changed alone.

    :param repo: the checkout
    :param paths: the files
    :param message: the commit message
    :param runner: runs git
    """
    files = [str(path) for path in ([paths] if isinstance(paths, Path) else paths)]
    runner(['git', '-C', str(repo), 'commit', '-q', '-m', message, '--only', '--', *files])


def tracked(repo: Path, path: Path, runner: Runner = run) -> bool:
    """
    Tell whether git knows a file (committed or staged).

    :param repo: the checkout
    :param path: the file
    :param runner: runs git
    :return: True when it is in the index
    """
    return bool(runner(['git', '-C', str(repo), 'ls-files', '--', str(path)]).strip())


def move(repo: Path, old: Path, new: Path, runner: Runner = run) -> None:
    """
    Rename a file and stage the rename, whether git knew the file or not.

    :param repo: the checkout
    :param old: the file
    :param new: its new path
    :param runner: runs git
    """
    if tracked(repo, old, runner):
        runner(['git', '-C', str(repo), 'mv', '--', str(old), str(new)])
    else:
        old.rename(new)
        stage(repo, new, runner)


def remove(repo: Path, path: Path, runner: Runner = run) -> None:
    """
    Delete a file and stage the deletion, whether git knew the file or not.

    :param repo: the checkout
    :param path: the file
    :param runner: runs git
    """
    if tracked(repo, path, runner):
        runner(['git', '-C', str(repo), 'rm', '-q', '-f', '--', str(path)])
    else:
        path.unlink()


def system(runner: Runner = run) -> str:
    """
    Ask nix for this machine's system.

    :param runner: runs nix
    :return: e.g. x86_64-linux
    """
    return runner(['nix', 'eval', '--impure', '--raw', '--expr', 'builtins.currentSystem'])


def flake_shells(flake: Path, args: Sequence[str] = (), runner: Runner = run) -> list[str]:
    """
    List the dev shells a flake has for this machine.

    :param flake: the flake's folder
    :param args: extra nix arguments (--override-input ...)
    :param runner: runs nix
    :return: the shell names, sorted
    """
    output = runner(
        [
            'nix',
            'eval',
            '--json',
            *args,
            f'path:{flake}#devShells.{system(runner)}',
            '--apply',
            'builtins.attrNames',
        ]
    )
    names: list[str] = json.loads(output)
    return sorted(names)


def check_shell(flake: Path, name: str, args: Sequence[str] = (), runner: Runner = run) -> None:
    """
    Evaluate a shell, which fails with the loader's message on a bad language or package.

    :param flake: the flake's folder
    :param name: the shell
    :param args: extra nix arguments
    :param runner: runs nix
    """
    runner(
        ['nix', 'eval', '--raw', *args, f'path:{flake}#devShells.{system(runner)}.{name}.drvPath']
    )


def develop_command(
    flake_ref: str,
    nix_args: Sequence[str],
    here: Path,
    command: Sequence[str],
    saved_stdout: int,
) -> list[str]:
    """
    Build the nix develop command that runs a command in a shell.

    The shell's hook prints its banner and command menu to stdout, so stdout points at stderr
    while the hook runs, and the command gets the real stdout back from saved_stdout: what it
    prints can be piped. The hook runs where nix develop starts (the project root, as under
    direnv), then the command runs in here.

    :param flake_ref: <flake>#<shell>
    :param nix_args: extra nix arguments (--override-input ...)
    :param here: where the command runs
    :param command: the command and its arguments
    :param saved_stdout: the file descriptor holding the real stdout
    :return: the program and its arguments
    """
    script = f'exec 1>&{saved_stdout} {saved_stdout}>&-; cd "$1" && shift && exec "$@"'
    return [
        'nix',
        'develop',
        flake_ref,
        *nix_args,
        '--command',
        'sh',
        '-c',
        script,
        'sh',
        str(here),
        *command,
    ]


def exec_in_shell(
    flake_ref: str, nix_args: Sequence[str], root: Path, here: Path, command: Sequence[str]
) -> NoReturn:
    """
    Replace this process with the command, run in a dev shell. Its exit code is the command's.

    :param flake_ref: <flake>#<shell>
    :param nix_args: extra nix arguments (--override-input ...)
    :param root: the project root, where the shell's hook runs
    :param here: where the command runs
    :param command: the command and its arguments
    :raises click.ClickException: nix is not on PATH
    """
    if shutil.which('nix') is None:
        message = 'nix not found on PATH'
        raise click.ClickException(message)
    sys.stdout.flush()
    sys.stderr.flush()
    saved = os.dup(1)
    os.set_inheritable(saved, True)  # noqa: FBT003 (os's own signature)
    os.dup2(2, 1)
    args = develop_command(flake_ref, nix_args, here, command, saved)
    os.chdir(root)
    os.execvp(args[0], args)  # noqa: S606 (fixed program, arguments as a list, no shell)
