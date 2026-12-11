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
"""kev-dev add, remove and edit on a project made by kev-dev create."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from kev_dev.cli import main
import pytest
from tests.conftest import git, make_repo

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import CliRunner, Result
    from tests.conftest import Home

pytestmark = pytest.mark.usefixtures('path_dir')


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


def shell_text(home: Home) -> str:
    """
    Read the arm shell's file.

    :param home: the home folder
    :return: its text
    """
    return (home.configs / 'src/devshells/shells/arm.toml').read_text()


def test_add_everything(home: Home, runner: CliRunner, made: Path) -> None:
    """Packages, languages, variables and commands are added, comments kept, file staged."""
    result = run(
        runner,
        'add',
        'ripgrep',
        'jq',
        '-l',
        'rust',
        '-e',
        'MODE=dev',
        '-s',
        'refresh=make',
        '-C',
        str(made / 'sub'),
    )
    assert result.exit_code == 0, result.output
    assert 'Added ripgrep, jq, rust, MODE, refresh (arm:' in result.output
    assert shell_text(home).splitlines() == [
        '# The arm shell, for ~/src/arm. Made by kev-dev create.',
        '# Edit with kev-dev add, remove and edit (src/devshells/README.md).',
        'languages = ["python", "rust"]',
        'packages = ["jq", "ripgrep"]',
        '',
        '[env]',
        'MODE = "dev"',
        '',
        '[scripts]',
        'refresh = "make"',
    ]
    assert git(home.configs, 'diff', '--cached', '--name-only').split() == [
        'src/devshells/shells/arm.toml'
    ]


def test_add_reloads_and_commits(home: Home, runner: CliRunner, made: Path) -> None:
    """--commit commits the file, and .envrc is touched so direnv reloads."""
    os.utime(made / '.envrc', (0, 0))
    result = run(runner, 'add', 'jq', '--commit', '-C', str(made))
    assert result.exit_code == 0, result.output
    assert git(home.configs, 'log', '-1', '--format=%s') == 'DEVSHELLS: Update the arm shell\n'
    assert (made / '.envrc').stat().st_mtime > 0


def test_add_nothing_new(runner: CliRunner, made: Path) -> None:
    """Adding what is there already changes nothing."""
    result = run(runner, 'add', '-l', 'python', '-C', str(made))
    assert result.exit_code == 0
    assert 'Nothing to change in arm.' in result.output


def test_remove(home: Home, runner: CliRunner, made: Path) -> None:
    """Removing leaves sorted lists and drops emptied tables."""
    assert (
        run(runner, 'add', 'jq', 'ripgrep', '-e', 'A=1', '-C', str(made), '--yes').exit_code == 0
    )
    result = run(
        runner, 'remove', 'jq', 'absent', '-l', 'python', '-e', 'A', '-C', str(made), '-y'
    )
    assert result.exit_code == 0, result.output
    assert 'Removed jq, python, A' in result.output
    text = shell_text(home)
    assert 'languages = []' in text
    assert 'packages = ["ripgrep"]' in text
    assert '[env]' not in text


def test_bad_package_is_undone(home: Home, runner: CliRunner, made: Path) -> None:
    """A package nix refuses fails the command and leaves the file as it was."""
    before = shell_text(home)
    result = run(runner, 'add', 'no-such-thing', '-C', str(made))
    assert result.exit_code == 1
    assert 'no package no-such-thing' in result.output
    assert shell_text(home) == before
    assert git(home.configs, 'status', '--short') == ''


@pytest.mark.parametrize(
    ('args', 'message'),
    [
        (['add', '-l', 'cobol'], 'unknown cobol'),
        (['add', '-e', 'NOEQUALS'], "'NOEQUALS': use KEY=VALUE"),
        (['add', '-s', '=x'], "'=x': use KEY=VALUE"),
    ],
)
def test_refused(runner: CliRunner, made: Path, args: list[str], message: str) -> None:
    """Bad options are refused with the right form."""
    result = run(runner, *args, '-C', str(made))
    assert result.exit_code == 2
    assert message in result.output


def test_other_changes_are_asked_about(home: Home, runner: CliRunner, made: Path) -> None:
    """Other uncommitted work in the shells repo is warned about, and no stops the change."""
    (home.configs / 'flake.nix').write_text('{ x = 1; }\n')
    before = shell_text(home)
    result = run(runner, 'add', 'jq', '-C', str(made), answer='n\n')
    assert result.exit_code == 1
    assert 'M flake.nix' in result.output
    assert shell_text(home) == before


def test_own_changes_are_not_asked_about(runner: CliRunner, made: Path) -> None:
    """A second change to the same shell does not ask about the first."""
    assert run(runner, 'add', 'jq', '-C', str(made)).exit_code == 0
    result = run(runner, 'add', 'ripgrep', '-C', str(made))
    assert result.exit_code == 0, result.output
    assert 'Are you sure' not in result.output


def test_no_envrc(home: Home, runner: CliRunner) -> None:
    """Outside a project, the command says to create one first."""
    result = run(runner, 'add', 'jq', '-C', str(home.path))
    assert result.exit_code == 1
    assert 'run kev-dev create first' in result.output


def test_hand_written_shell(home: Home, runner: CliRunner) -> None:
    """A shell written in Nix is not edited as data."""
    root = home.path / 'p'
    assert run(runner, 'create', str(root), '--shell', 'kev-dev').exit_code == 0
    result = run(runner, 'add', 'jq', '-C', str(root))
    assert result.exit_code == 1
    assert 'written by hand in Nix: change it with kev-dev edit' in result.output


def test_missing_shell_file(home: Home, runner: CliRunner) -> None:
    """An .envrc naming a shell with no file says so."""
    root = home.path / 'p'
    root.mkdir()
    (root / '.envrc').write_text('use flake "$HOME/src/my_nix_configs#ghost"\n')
    result = run(runner, 'add', 'jq', '-C', str(root))
    assert 'no file for shell ghost in ~/src/my_nix_configs' in result.output


def test_edit_opens_the_file(
    home: Home, runner: CliRunner, made: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Edit opens the TOML file, stages and checks it."""
    opened: list[str] = []

    def fake_edit(filename: str) -> None:
        opened.append(filename)
        with open(filename, 'a') as file:  # noqa: PTH123 (as an editor would)
            file.write('description = "edited"\n')

    monkeypatch.setattr('click.edit', fake_edit)
    result = run(runner, 'edit', '-C', str(made))
    assert result.exit_code == 0, result.output
    assert opened == [str(home.configs / 'src/devshells/shells/arm.toml')]
    assert 'checks out' in result.output
    assert 'src/devshells/shells/arm.toml' in git(home.configs, 'diff', '--cached', '--name-only')


def test_edit_nix_creates_the_extra_file(
    home: Home, runner: CliRunner, made: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--nix opens the .nix of extra arguments, made from a template when missing."""
    monkeypatch.setattr('click.edit', lambda **_: None)
    result = run(runner, 'edit', '--nix', '-C', str(made))
    assert result.exit_code == 0, result.output
    text = (home.configs / 'src/devshells/shells/arm.nix').read_text()
    assert text.startswith("# Extra arguments for the shell's builder, beside its .toml.")


def test_edit_hand_written_and_missing(
    home: Home, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Edit opens a hand-written shell's .nix, and says when there is no file."""
    opened: list[str] = []
    monkeypatch.setattr('click.edit', lambda **kwargs: opened.append(kwargs['filename']))
    root = home.path / 'p'
    assert run(runner, 'create', str(root), '--shell', 'kev-dev').exit_code == 0
    assert run(runner, 'edit', '-C', str(root)).exit_code == 0
    assert opened == [str(home.configs / 'src/devshells/shells/kev-dev.nix')]
    (root / '.envrc').write_text('use flake "/elsewhere#ghost"\n')
    result = run(runner, 'edit', '-C', str(root))
    assert 'no file for shell ghost in /elsewhere' in result.output


def test_hooks_keep_their_order(home: Home, runner: CliRunner, made: Path) -> None:
    """Hooks are added at the end in the order given, never twice, and removed keeping order."""
    first = run(runner, 'add', '-k', 'make setup', '-k', 'echo b', '-C', str(made))
    assert first.exit_code == 0, first.output
    assert "Added hook 'make setup', hook 'echo b'" in first.output
    again = run(runner, 'add', '-k', 'echo a', '-k', 'make setup', '-C', str(made))
    assert again.exit_code == 0, again.output
    assert "Added hook 'echo a' (arm:" in again.output
    assert 'hooks = ["make setup", "echo b", "echo a"]' in shell_text(home)

    middle = run(runner, 'remove', '-k', 'echo b', '-C', str(made))
    assert middle.exit_code == 0, middle.output
    assert 'hooks = ["make setup", "echo a"]' in shell_text(home)
    every = run(runner, 'remove', '-k', 'make setup', '-k', 'echo a', '-C', str(made))
    assert every.exit_code == 0, every.output
    assert 'hooks' not in shell_text(home)


def test_hooks_in_info(runner: CliRunner, made: Path) -> None:
    """Info lists each hook, in order, under one Hooks title."""
    assert run(runner, 'add', '-k', 'make setup', '-k', 'echo b', '-C', str(made)).exit_code == 0
    lines = run(runner, 'info', '-C', str(made)).output.splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith('Hooks:'))
    assert lines[start].split(None, 1)[1] == 'make setup'
    assert lines[start + 1].split(None) == ['echo', 'b']
    assert lines[start + 1].startswith(' ')
