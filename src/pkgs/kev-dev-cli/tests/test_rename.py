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
"""kev-dev rename and delete, on projects made by kev-dev create."""

from __future__ import annotations

from typing import TYPE_CHECKING

from kev_dev import envrc
from kev_dev.cli import main
import pytest
from tests.conftest import git, make_repo

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import CliRunner, Result
    from tests.conftest import Home

pytestmark = pytest.mark.usefixtures('path_dir')

SHELLS = 'src/devshells/shells'


@pytest.fixture
def made(home: Home, runner: CliRunner) -> Path:
    """
    Make a project with kev-dev create --commit, so the configs repo is clean again.

    :param home: the home folder
    :param runner: the click runner
    :return: the project folder
    """
    root = make_repo(home.path / 'src' / 'arm', {'a.py': '', 'sub/b.py': ''})
    result = runner.invoke(main, ['create', str(root), '--commit'])
    assert result.exit_code == 0, result.output
    return root


def run(runner: CliRunner, *args: str, answer: str | None = None) -> Result:
    """
    Run kev-dev.

    :param runner: the click runner
    :param args: its arguments
    :param answer: what to type at a prompt
    :return: the result
    """
    return runner.invoke(main, list(args), input=answer)


def test_rename(home: Home, runner: CliRunner, made: Path) -> None:
    """The file moves, its comment and the .envrc follow, and the rename is staged."""
    result = run(runner, 'rename', 'arm2', '-C', str(made / 'sub'))
    assert result.exit_code == 0, result.output
    assert 'Renamed shell arm to arm2' in result.output
    assert not (home.configs / SHELLS / 'arm.toml').exists()
    text = (home.configs / SHELLS / 'arm2.toml').read_text()
    assert text.startswith('# The arm2 shell, for ~/src/arm.')
    assert '#arm2"' in (made / '.envrc').read_text()
    assert '# Dev shell: arm2.' in (made / '.envrc').read_text()
    status = git(home.configs, 'status', '--short').splitlines()
    assert status == [f'R  {SHELLS}/arm.toml -> {SHELLS}/arm2.toml']


def test_rename_with_nix_file_and_commit(home: Home, runner: CliRunner, made: Path) -> None:
    """A .nix beside the .toml moves too, and --commit leaves the repo clean."""
    (home.configs / SHELLS / 'arm.nix').write_text('{ ... }: { }\n')
    git(home.configs, 'add', '.')
    git(home.configs, 'commit', '-q', '-m', 'nix')
    result = run(runner, 'rename', 'arm2', '-C', str(made), '--commit')
    assert result.exit_code == 0, result.output
    assert sorted(path.name for path in (home.configs / SHELLS).glob('arm*')) == [
        'arm2.nix',
        'arm2.toml',
    ]
    assert git(home.configs, 'status', '--short') == ''
    assert git(home.configs, 'log', '-1', '--format=%s') == (
        'DEVSHELLS: Rename the arm shell to arm2\n'
    )


def test_rename_an_uncommitted_shell(home: Home, runner: CliRunner) -> None:
    """A shell only staged (create without --commit) is renamed too."""
    root = make_repo(home.path / 'src' / 'arm', {'a.py': ''})
    assert run(runner, 'create', str(root)).exit_code == 0
    result = run(runner, 'rename', 'arm2', '-C', str(root), '-y')
    assert result.exit_code == 0, result.output
    assert git(home.configs, 'status', '--short').splitlines() == [f'A  {SHELLS}/arm2.toml']


def test_rename_rolls_back(home: Home, runner: CliRunner, made: Path) -> None:
    """When nix refuses the renamed shell, the files and the .envrc are as they were."""
    path = home.configs / SHELLS / 'arm.toml'
    path.write_text(path.read_text().replace('packages = []', 'packages = ["no-such-pkg"]'))
    git(home.configs, 'commit', '-q', '-am', 'broken')
    before = home.snapshot()
    result = run(runner, 'rename', 'arm2', '-C', str(made))
    assert result.exit_code == 1
    assert 'no package no-such-pkg' in result.output
    assert home.snapshot() == before
    assert git(home.configs, 'status', '--short') == ''


@pytest.mark.parametrize(
    ('args', 'error'),
    [
        (['rename', 'Bad Name'], 'Invalid value'),
        (['rename', 'team-tool'], 'pick another name'),
        (['rename', 'default'], 'pick another name'),
    ],
)
def test_rename_refuses(
    home: Home, runner: CliRunner, made: Path, args: list[str], error: str
) -> None:
    """A bad or taken name is refused before anything changes."""
    (home.configs / SHELLS / 'team-tool.toml').write_text('languages = []\n')
    git(home.configs, 'add', '.')
    git(home.configs, 'commit', '-q', '-m', 'team')
    before = home.snapshot()
    result = run(runner, *args, '-C', str(made))
    assert result.exit_code != 0
    assert error in result.output
    assert home.snapshot() == before


def test_rename_refuses_shared_and_hand_written(home: Home, runner: CliRunner) -> None:
    """The shared kev-dev shell and a shell written in Nix are not renamed."""
    shared = make_repo(home.path / 'src' / 'shared', {'a.py': ''})
    assert run(runner, 'create', str(shared), '--shell', 'kev-dev').exit_code == 0
    result = run(runner, 'rename', 'x', '-C', str(shared))
    assert result.exit_code == 1
    assert 'kev-dev is a shared shell' in result.output

    (home.configs / SHELLS / 'hand.nix').write_text('{ ... }: { }\n')
    hand = make_repo(home.path / 'src' / 'hand', {'a.py': ''})
    assert run(runner, 'create', str(hand), '--shell', 'hand', '-y').exit_code == 0
    result = run(runner, 'rename', 'x', '-C', str(hand))
    assert result.exit_code == 1
    assert 'written by hand in Nix' in result.output


def test_delete_declined(home: Home, runner: CliRunner, made: Path) -> None:
    """Answering no changes nothing."""
    before = home.snapshot()
    result = run(runner, 'delete', '-C', str(made), answer='n\n')
    assert result.exit_code == 1
    assert f'~/src/my_nix_configs/{SHELLS}/arm.toml' in result.output
    assert '~/src/arm/.envrc' in result.output
    assert home.snapshot() == before
    assert git(home.configs, 'status', '--short') == ''


def test_delete(home: Home, runner: CliRunner, made: Path) -> None:
    """The shell file and the .envrc go, the deletion staged, and .direnv is pointed out."""
    (made / '.direnv').mkdir()
    result = run(runner, 'delete', '-C', str(made / 'sub'), answer='y\n')
    assert result.exit_code == 0, result.output
    assert not (home.configs / SHELLS / 'arm.toml').exists()
    assert not (made / '.envrc').exists()
    assert "~/src/arm/.direnv is direnv's cache" in result.output
    assert (made / '.direnv').is_dir()
    assert git(home.configs, 'status', '--short').splitlines() == [f'D  {SHELLS}/arm.toml']


def test_delete_keep_envrc_and_commit(home: Home, runner: CliRunner, made: Path) -> None:
    """--keep-envrc keeps it, --commit commits, --yes does not ask."""
    result = run(runner, 'delete', '-C', str(made), '--keep-envrc', '--commit', '-y')
    assert result.exit_code == 0, result.output
    assert (made / '.envrc').exists()
    assert git(home.configs, 'status', '--short') == ''
    assert git(home.configs, 'log', '-1', '--format=%s') == 'DEVSHELLS: Delete the arm shell\n'


def test_delete_by_name(home: Home, runner: CliRunner, made: Path) -> None:
    """With NAME, the shell goes and no project's .envrc is touched."""
    result = run(runner, 'delete', 'arm', '-y', '-C', str(home.path))
    assert result.exit_code == 0, result.output
    assert not (home.configs / SHELLS / 'arm.toml').exists()
    assert (made / '.envrc').exists()


def test_delete_uncommitted(home: Home, runner: CliRunner) -> None:
    """A shell only staged is deleted, leaving nothing behind in git."""
    root = make_repo(home.path / 'src' / 'arm', {'a.py': ''})
    assert run(runner, 'create', str(root)).exit_code == 0
    git(home.configs, 'rm', '-q', '--cached', f'{SHELLS}/arm.toml')
    result = run(runner, 'delete', '-C', str(root), '-y')
    assert result.exit_code == 0, result.output
    assert git(home.configs, 'status', '--short') == ''


@pytest.mark.parametrize('name', ['kev-dev', 'default', 'nothing-here'])
def test_delete_refuses(home: Home, runner: CliRunner, name: str) -> None:
    """The shared shells are not deleted, and a missing one is an error."""
    before = home.snapshot()
    result = run(runner, 'delete', name, '-y')
    assert result.exit_code == 1
    assert home.snapshot() == before


def test_envrc_rename_keeps_the_rest() -> None:
    """Only the shell name changes: the flake, the override and other lines stay."""
    text = (
        '# Dev shell: arm. Written by kev-dev (kev-dev --help).\n'
        'use flake "$HOME/work/k#arm" "--override-input" "my-nix-configs" "path:$HOME/c"\n'
        'export EXTRA=1\n'
    )
    assert envrc.rename(text, 'arm2') == (
        '# Dev shell: arm2. Written by kev-dev (kev-dev --help).\n'
        'use flake "$HOME/work/k#arm2" "--override-input" "my-nix-configs" "path:$HOME/c"\n'
        'export EXTRA=1\n'
    )
