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
"""kev-dev info, doctor and completion."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import click
from click.shell_completion import BashComplete
from kev_dev import status, tools
from kev_dev.cli import complete_languages, complete_shells, main
import pytest
from tests.conftest import git

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import CliRunner
    from tests.conftest import Home

pytestmark = pytest.mark.usefixtures('path_dir')

LOCK = {
    'nodes': {
        'nixpkgs-unstable': {'locked': {'rev': 'f13cc2263db2abcdef', 'lastModified': 1765238400}}
    }
}


@pytest.fixture
def full(home: Home, runner: CliRunner, made: Path) -> Path:
    """
    Give the arm project's shell every kind of entry, and the configs repo a flake.lock.

    :param home: the home folder
    :param runner: the click runner
    :param made: the project
    :return: the project folder
    """
    (home.configs / 'flake.lock').write_text(json.dumps(LOCK))
    git(home.configs, 'add', 'flake.lock')
    git(home.configs, 'commit', '-q', '-m', 'Lock')
    args = ['add', 'jq', '-e', 'MODE=dev', '-e', 'LEVEL=3', '-s', 'refresh=make', '--commit']
    assert runner.invoke(main, [*args, '-C', str(made)]).exit_code == 0
    return made


def test_info(home: Home, runner: CliRunner, full: Path) -> None:
    """Info shows the shell's contents and the commit and nixpkgs it is built from."""
    result = runner.invoke(main, ['info', '-C', str(full)])
    assert result.exit_code == 0, result.output
    head = git(home.configs, 'log', '-1', '--format=%h').strip()
    assert result.output.splitlines() == [
        'Project:      ~/src/arm',
        'Shell:        arm',
        'File:         ~/src/my_nix_configs/src/devshells/shells/arm.toml',
        'Kind:         kev',
        'Languages:    python',
        'Packages:     jq',
        'Env:          MODE = dev',
        '              LEVEL = 3',
        'Commands:     refresh = make',
        f'Shells repo:  ~/src/my_nix_configs @ {head} DEVSHELLS: Update the arm shell (clean)',
        'nixpkgs:      f13cc2263db2 (2025-12-09)',
        '.envrc:       ~/src/arm/.envrc (unknown)',
    ]


def test_info_hand_written_and_dirty(home: Home, runner: CliRunner) -> None:
    """A hand-written shell is named as such, and uncommitted changes are counted."""
    root = home.path / 'p'
    assert runner.invoke(main, ['create', str(root), '--shell', 'kev-dev']).exit_code == 0
    (home.configs / 'x').write_text('')
    output = runner.invoke(main, ['info', '-C', str(root)]).output
    assert 'kev-dev.nix (written by hand in Nix)' in output
    assert '(1 uncommitted changes)' in output
    assert 'nixpkgs:      not in flake.lock' in output


def test_info_work_and_missing_file(home: Home, runner: CliRunner) -> None:
    """At work the configs commit is shown too, and a shell with no file says so."""
    root = home.path / 'p'
    root.mkdir()
    (root / '.envrc').write_text('use flake "$HOME/work/kev_dev_project_specific#ghost"\n')
    output = runner.invoke(main, ['info', '-C', str(root)]).output
    assert 'File:         none in ~/work/kev_dev_project_specific' in output
    assert 'Configs:      ~/src/my_nix_configs @' in output


def test_info_toml_with_nix_and_description(home: Home, runner: CliRunner, full: Path) -> None:
    """A .nix beside the TOML, a description, and a script table are all shown."""
    shells = home.configs / 'src/devshells/shells'
    (shells / 'arm.nix').write_text('{ ... }: { }\n')
    text = (shells / 'arm.toml').read_text()
    (shells / 'arm.toml').write_text(
        'description = "Arm"\n' + text.replace('refresh = "make"', 'refresh = { exec = "make" }')
    )
    output = runner.invoke(main, ['info', '-C', str(full)]).output
    assert '(+ arm.nix)' in output
    assert 'Description:  Arm' in output
    assert 'Commands:     refresh = make' in output


def test_direnv_allowed(home: Home, path_dir: Path) -> None:
    """Direnv's JSON status says whether the project's .envrc is allowed."""
    folder = home.path / 'p'
    script = path_dir / 'direnv'
    for answer, expected in ((0, True), (1, False)):
        reply = json.dumps(
            {'state': {'foundRC': {'path': str(folder / '.envrc'), 'allowed': answer}}}
        )
        script.write_text(f"#!/bin/sh\necho '{reply}'\n")
        script.chmod(0o755)
        assert status.direnv_allowed(folder) is expected
    script.write_text('#!/bin/sh\necho \'{"state": {"foundRC": null}}\'\n')
    assert status.direnv_allowed(folder) is None
    script.write_text('#!/bin/sh\nexit 1\n')
    assert status.direnv_allowed(folder) is None


def test_doctor_all_good(home: Home, runner: CliRunner, full: Path, path_dir: Path) -> None:
    """With every tool and repo in place, each check passes."""
    for name, output in (('nix', 'nix (Nix) 2.36.0'), ('direnv', '2.37.1')):
        script = path_dir / name
        body = 'echo "flakes nix-command"' if name == 'nix' else ''
        script.write_text(
            f'#!/bin/sh\n[ "$1" = config ] && {{ {body or "true"}; exit; }}\necho "{output}"\n'
        )
        script.chmod(0o755)
    lib = home.path / '.config' / 'direnv' / 'lib'
    lib.mkdir(parents=True)
    (lib / 'hm-nix-direnv.sh').write_text('# nix-direnv\n')
    result = runner.invoke(main, ['doctor', '-C', str(full)])
    assert result.exit_code == 0, result.output
    assert [line.split(':')[0] for line in result.output.splitlines()] == [
        'ok   nix',
        'ok   nix flakes',
        'ok   direnv',
        'ok   nix-direnv',
        'ok   configs repo',
        'ok   shells repo',
        'ok   .envrc',
        'ok   shell arm',
    ]


def test_doctor_failures(home: Home, runner: CliRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing tools, a missing work repo and a shell nix refuses fail, with fixes."""

    def refuse(*_: object) -> None:
        message = 'no package x'
        raise click.ClickException(message)

    monkeypatch.setattr(tools, 'check_shell', refuse)
    root = home.path / 'p'
    root.mkdir()
    (root / '.envrc').write_text('use flake "$HOME/src/my_nix_configs#ghost"\n')
    monkeypatch.setenv('KEV_DEV_PROJECT_SPECIFIC', str(home.path))
    result = runner.invoke(main, ['doctor', '--profile', 'work', '-C', str(root)])
    assert result.exit_code == 1
    lines = result.output.splitlines()
    assert 'FAIL nix: not on PATH: install nix (https://nixos.org/download)' in lines
    assert 'FAIL direnv: not on PATH: enable programs.direnv (src/modules/direnv.nix)' in lines
    assert lines[2].startswith('FAIL nix-direnv: enable programs.direnv.nix-direnv')
    assert any(line.startswith('FAIL shells repo:') for line in lines)
    assert 'FAIL shell ghost: no package x' in lines


def test_program_and_flakes_checks(path_dir: Path) -> None:
    """A tool that fails, and nix without flakes, are reported with what to do."""
    script = path_dir / 'nix'
    script.write_text('#!/bin/sh\nexit 1\n')
    script.chmod(0o755)
    assert not status.program('nix', ['--version'], 'fix it').ok
    assert status.flakes_enabled().detail == 'nix config show failed'
    script.write_text('#!/bin/sh\necho "nix-command"\n')
    assert status.flakes_enabled().detail == 'add flakes to experimental-features in nix.conf'


def test_locked_input_missing(tmp_path: Path) -> None:
    """No flake.lock, or no such input, gives nothing."""
    assert status.locked_input(tmp_path) is None


@pytest.mark.parametrize(
    ('shell', 'line'),
    [
        ('bash', 'complete -o nosort -F _kev_dev_completion kev-dev'),
        ('zsh', '#compdef kev-dev'),
        ('fish', 'complete --no-files --command kev-dev'),
    ],
)
def test_completion_script(runner: CliRunner, shell: str, line: str) -> None:
    """Completion prints the script for the shell asked, in that shell's own syntax."""
    result = runner.invoke(main, ['completion', shell])
    assert result.exit_code == 0
    assert line in result.output


@pytest.mark.usefixtures('home')
def test_complete_languages_and_shells() -> None:
    """Languages and shell names complete from the files, without nix."""
    languages = complete_languages(click.Context(main), click.Option(['-l']), 'p')
    assert [item.value for item in languages] == ['python']
    shells = complete_shells(click.Context(main), click.Option(['--shell']), 'kev')
    assert [item.value for item in shells] == ['kev-dev']


def test_completion_without_repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a configs repo, completion offers nothing rather than an error."""
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('KEV_DEV_CONFIGS', raising=False)
    assert complete_languages(click.Context(main), click.Option(['-l']), '') == []


@pytest.mark.usefixtures('home')
@pytest.mark.parametrize(
    ('args', 'incomplete', 'expected'),
    [
        (['create', '-l'], 'p', ['python']),
        (['add', '-l'], 'r', ['rust']),
        (['remove', '--lang'], 'n', ['nix']),
        (['create', '--shell'], 'kev', ['kev-dev']),
    ],
)
def test_completion_through_the_commands(
    args: list[str], incomplete: str, expected: list[str]
) -> None:
    """Completion of -l and --shell works on each command, as a shell would ask for it."""
    complete = BashComplete(main, {}, 'kev-dev', '_KEV_DEV_COMPLETE')
    assert [item.value for item in complete.get_completions(args, incomplete)] == expected
