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
"""kev-dev run: the command it builds, and a real process with a fake nix."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

from kev_dev import tools
from kev_dev.cli import main
import pytest
from tests.conftest import make_repo

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from click.testing import CliRunner
    from tests.conftest import Home

pytestmark = pytest.mark.usefixtures('path_dir')

# Stands in for nix develop: prints a banner to stdout, as a shell's hook does, notes where it
# started, then runs what follows --command.
FAKE_NIX = """\
#!/bin/sh
echo BANNER
pwd > "$NIX_LOG"
echo "$@" >> "$NIX_LOG"
while [ "$1" != --command ]; do shift; done
shift
exec "$@"
"""


@pytest.fixture
def made(home: Home, runner: CliRunner) -> Path:
    """
    Make a project whose shell has a project command, committed.

    :param home: the home folder
    :param runner: the click runner
    :return: the project folder
    """
    root = make_repo(home.path / 'src' / 'arm', {'a.py': '', 'sub/b.py': ''})
    assert runner.invoke(main, ['create', str(root), '--commit']).exit_code == 0
    args = ['add', '-s', 'refresh=make', '-C', str(root), '--commit']
    assert runner.invoke(main, args).exit_code == 0
    return root


@pytest.fixture
def execs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    """
    Record exec_in_shell calls instead of replacing the test process.

    :param monkeypatch: pytest's monkeypatch
    :return: the recorded calls
    """
    calls: list[tuple[object, ...]] = []

    def fake(*args: object) -> None:
        calls.append(args)

    monkeypatch.setattr(tools, 'exec_in_shell', fake)
    return calls


def test_run_execs_in_the_project_shell(
    home: Home, runner: CliRunner, made: Path, execs: list[tuple[object, ...]]
) -> None:
    """The shell from .envrc, its root, here, and the command with its own options."""
    result = runner.invoke(main, ['run', '-C', str(made / 'sub'), 'pytest', '-x', '-C', 'y'])
    assert result.exit_code == 0, result.output
    assert execs == [
        (
            f'{home.configs}#arm',
            [],
            made,
            made / 'sub',
            ('pytest', '-x', '-C', 'y'),
        )
    ]


@pytest.mark.usefixtures('execs')
def test_run_lists_commands(runner: CliRunner, made: Path) -> None:
    """With no command, run lists the project commands."""
    result = runner.invoke(main, ['run', '-C', str(made)])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        'Commands of shell arm (kev-dev run NAME):',
        '  refresh          make',
    ]


@pytest.mark.usefixtures('execs')
def test_run_lists_described_commands(runner: CliRunner, home: Home, made: Path) -> None:
    """A command with a description is listed by its description."""
    path = home.configs / 'src/devshells/shells/arm.toml'
    path.write_text(
        path.read_text().replace(
            'refresh = "make"', 'refresh = { exec = "make", description = "Rebuild" }'
        )
    )
    result = runner.invoke(main, ['run', '-C', str(made)])
    assert result.output.splitlines()[1] == '  refresh          Rebuild'


@pytest.mark.usefixtures('execs')
def test_run_without_commands(runner: CliRunner, home: Home) -> None:
    """A shell with no commands says how to add one, and how to run anything."""
    root = make_repo(home.path / 'src' / 'plain', {'a.py': ''})
    assert runner.invoke(main, ['create', str(root), '--commit']).exit_code == 0
    result = runner.invoke(main, ['run', '-C', str(root)])
    assert result.exit_code == 0, result.output
    assert 'has no project commands' in result.output
    assert 'kev-dev run -- COMMAND' in result.output


@pytest.mark.usefixtures('home')
def test_run_needs_a_project(runner: CliRunner, tmp_path: Path) -> None:
    """Outside a project, run says to create one."""
    result = runner.invoke(main, ['run', '-C', str(tmp_path), 'ls'])
    assert result.exit_code == 1
    assert 'run kev-dev create first' in result.output


def exec_for_real(
    path_dir: Path, tmp_path: Path, command: Sequence[str]
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """
    Call exec_in_shell in a child Python, with the fake nix on PATH.

    :param path_dir: the PATH folder
    :param tmp_path: pytest's temporary folder
    :param command: the command to run in the shell
    :return: the child's result, and what the fake nix logged (where it started, its args)
    """
    nix = path_dir / 'nix'
    nix.write_text(FAKE_NIX)
    nix.chmod(0o755)
    (path_dir / 'sh').symlink_to('/bin/sh')
    root = tmp_path / 'root'
    here = root / 'sub'
    here.mkdir(parents=True)
    log = tmp_path / 'nix.log'
    code = (
        'import sys\n'
        'from pathlib import Path\n'
        'from kev_dev import tools\n'
        'tools.exec_in_shell("flake#arm", ["--override-input", "x", "path:/y"],'
        ' Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])\n'
    )
    result = subprocess.run(  # noqa: S603 (test helper, the test's own Python)
        [sys.executable, '-c', code, str(root), str(here), *command],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, 'NIX_LOG': str(log)},
    )
    return result, log.read_text().splitlines() if log.exists() else []


def test_exec_in_shell_for_real(path_dir: Path, tmp_path: Path) -> None:
    """Only the command's output is on stdout, the hook's is on stderr, nix starts in the root."""
    result, log = exec_for_real(path_dir, tmp_path, ['sh', '-c', 'pwd'])
    assert result.returncode == 0, result.stderr
    assert result.stdout == f'{tmp_path / "root" / "sub"}\n'
    assert 'BANNER' in result.stderr
    assert log[0] == str(tmp_path / 'root')
    assert log[1].startswith('develop flake#arm --override-input x path:/y --command sh -c')


def test_exec_in_shell_exit_code(path_dir: Path, tmp_path: Path) -> None:
    """The exit code is the command's."""
    result, _ = exec_for_real(path_dir, tmp_path, ['sh', '-c', 'exit 7'])
    assert result.returncode == 7


def test_exec_in_shell_without_nix() -> None:
    """No nix on PATH (it holds git only) is a clear error, not a traceback."""
    code = (
        'from pathlib import Path\n'
        'from kev_dev import tools\n'
        'tools.exec_in_shell("f#s", [], Path("/"), Path("/"), ["ls"])\n'
    )
    result = subprocess.run(  # noqa: S603 (test helper, the test's own Python)
        [sys.executable, '-c', code], capture_output=True, text=True, check=False
    )
    assert result.returncode != 0
    assert 'nix not found on PATH' in result.stderr
