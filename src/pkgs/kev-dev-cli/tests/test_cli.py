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
"""kev-dev create, shells and where, end to end on real git checkouts in a fake home folder."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from kev_dev.cli import main
import pytest
from tests.conftest import git, make_repo

if TYPE_CHECKING:
    from pathlib import Path

    from click.testing import CliRunner, Result
    from tests.conftest import Home

pytestmark = pytest.mark.usefixtures('path_dir')


def create(runner: CliRunner, *args: str, answer: str | None = None) -> Result:
    """
    Run kev-dev create.

    :param runner: the click runner
    :param args: its arguments
    :param answer: what to type at a prompt
    :return: the result
    """
    return runner.invoke(main, ['create', *args], input=answer)


def project(home: Home, name: str = 'robot', remote: str | None = None) -> Path:
    """
    Make a git project with Python, C++ and a bash script without an extension.

    :param home: the home folder
    :param name: the folder name
    :param remote: the origin URL, if any
    :return: the project folder
    """
    root = make_repo(
        home.path / 'src' / name,
        {
            'arm/main.py': 'print(1)\n',
            'arm/util.py': '\n',
            'driver/motor.cpp': '\n',
            'tools/flash': '#!/usr/bin/env bash\necho\n',
            '.gitignore': 'build/\n',
            'build/junk.rs': '\n',
        },
    )
    if remote:
        git(root, 'remote', 'add', 'origin', remote)
    return root


def shell_toml(home: Home, name: str) -> dict[str, object]:
    """
    Read a shell file from the configs repo.

    :param home: the home folder
    :param name: the shell
    :return: its data
    """
    path = home.configs / 'src' / 'devshells' / 'shells' / f'{name}.toml'
    return tomllib.loads(path.read_text())


def test_create_detects_and_names_from_remote(home: Home, runner: CliRunner) -> None:
    """The shell is named after the remote's repo, with the languages its files use."""
    root = project(home, remote='git@github.com:fnivek/Robot_Arm.git')
    result = create(runner, str(root))
    assert result.exit_code == 0, result.output
    assert 'Detected languages (files): python (2), bash (1), cpp (1)' in result.output
    assert shell_toml(home, 'robot-arm') == {
        'languages': ['bash', 'cpp', 'python'],
        'packages': [],
    }
    assert (root / '.envrc').read_text().splitlines()[1] == (
        'use flake "$HOME/src/my_nix_configs#robot-arm"'
    )
    staged = git(home.configs, 'diff', '--cached', '--name-only').split()
    assert staged == ['src/devshells/shells/robot-arm.toml']
    assert 'Staged, not committed' in result.output


def test_name_falls_back_to_folder(home: Home, runner: CliRunner) -> None:
    """Without a remote the folder names the shell, and --name overrides both."""
    root = project(home, name='My.Project')
    assert create(runner, str(root), '--no-allow').exit_code == 0
    assert 'my-project' in (root / '.envrc').read_text()
    other = project(home, name='other')
    # The first shell is staged, not committed, so the configs repo now asks: --yes.
    assert create(runner, str(other), '--name', 'chosen', '--yes').exit_code == 0
    assert '#chosen"' in (other / '.envrc').read_text()


def test_languages_given_replace_detection(home: Home, runner: CliRunner) -> None:
    """-l picks the languages, and --no-detect leaves none."""
    root = project(home)
    assert create(runner, str(root), '-l', 'rust', '-l', 'rust').exit_code == 0
    assert shell_toml(home, 'robot')['languages'] == ['rust']
    other = project(home, name='bare')
    result = create(runner, str(other), '--no-detect', '-p', 'jq', '--yes')
    assert result.exit_code == 0, result.output
    assert shell_toml(home, 'bare') == {'languages': [], 'packages': ['jq']}


def test_nothing_detected(home: Home, runner: CliRunner) -> None:
    """An empty folder gets a shell with the base tools only, and says so."""
    result = create(runner, str(home.path / 'empty'))
    assert result.exit_code == 0, result.output
    assert 'No languages detected' in result.output


def test_non_git_folder_is_made_a_repo(home: Home, runner: CliRunner) -> None:
    """A folder that is not a repo is made one, unless --no-git."""
    folder = home.path / 'scratch'
    folder.mkdir()
    (folder / 'x.py').write_text('\n')
    result = create(runner, str(folder))
    assert result.exit_code == 0, result.output
    assert (folder / '.git').is_dir()
    assert shell_toml(home, 'scratch')['languages'] == ['python']
    plain = home.path / 'plain'
    assert create(runner, str(plain), '--no-git', '--yes').exit_code == 0
    assert not (plain / '.git').exists()
    assert (plain / '.envrc').exists()


def test_commit(home: Home, runner: CliRunner) -> None:
    """--commit commits the shell file alone, leaving other staged work as it was."""
    (home.configs / 'flake.nix').write_text('{ staged = 1; }\n')
    git(home.configs, 'add', 'flake.nix')
    result = create(runner, str(project(home)), '--commit', '--yes')
    assert result.exit_code == 0, result.output
    assert git(home.configs, 'log', '-1', '--format=%s') == 'DEVSHELLS: Add the robot shell\n'
    shown = git(home.configs, 'show', '--name-only', '--format=').split()
    assert shown == ['src/devshells/shells/robot.toml']
    assert git(home.configs, 'diff', '--cached', '--name-only').split() == ['flake.nix']


def test_bad_package_undoes_the_shell(home: Home, runner: CliRunner) -> None:
    """A package nix does not know fails the command and leaves no file, staged or not."""
    root = project(home)
    result = create(runner, str(root), '-p', 'no-such-tool')
    assert result.exit_code == 1
    assert 'no package no-such-tool' in result.output
    assert not (home.configs / 'src/devshells/shells/robot.toml').exists()
    assert git(home.configs, 'status', '--short') == ''
    assert not (root / '.envrc').exists()


@pytest.mark.parametrize(
    ('args', 'message'),
    [
        (['-l', 'cobol'], 'unknown cobol. Languages: bash, cpp, nix, python, rust'),
        (['--name', 'kev-dev'], 'a shell named kev-dev exists in ~/src/my_nix_configs'),
        (['--name', 'Robot'], "'Robot': use lowercase letters"),
        (['--shell', 'nope'], 'no shell nope in ~/src/my_nix_configs. Shells: default, kev-dev'),
        (['--shell', 'kev-dev', '-l', 'cpp'], '--shell uses an existing shell'),
    ],
)
def test_refused(home: Home, runner: CliRunner, args: list[str], message: str) -> None:
    """Bad requests are refused with what to do instead, and nothing is written."""
    before = home.snapshot()
    result = create(runner, str(home.path / 'p'), *args)
    assert result.exit_code != 0
    assert message in result.output
    assert home.snapshot() == before
    assert not (home.path / 'p').exists()


def test_existing_shell(home: Home, runner: CliRunner) -> None:
    """--shell points at a shell that exists, and adds none."""
    result = create(runner, str(home.path / 'p'), '--shell', 'kev-dev')
    assert result.exit_code == 0, result.output
    assert '"$HOME/src/my_nix_configs#kev-dev"' in (home.path / 'p' / '.envrc').read_text()
    assert git(home.configs, 'status', '--short') == ''


def test_existing_envrc_is_kept(home: Home, runner: CliRunner) -> None:
    """An existing .envrc is not replaced without --force."""
    root = project(home)
    (root / '.envrc').write_text('mine\n')
    result = create(runner, str(root))
    assert result.exit_code == 1
    assert '--force replaces it' in result.output
    assert (root / '.envrc').read_text() == 'mine\n'
    assert create(runner, str(root), '--force').exit_code == 0


def test_dirty_repo_declined_changes_nothing(home: Home, runner: CliRunner) -> None:
    """Uncommitted changes are listed, and answering no writes nothing, not even git init."""
    (home.configs / 'flake.nix').write_text('{ edited = true; }\n')
    before = home.snapshot()
    result = create(runner, str(home.path / 'new'), answer='n\n')
    assert result.exit_code == 1
    assert (
        'Warning: ~/src/my_nix_configs has uncommitted changes:\n     M flake.nix' in result.output
    )
    assert 'Are you sure you want to continue?' in result.output
    assert home.snapshot() == before
    assert not (home.path / 'new').exists()


def test_dirty_repo_confirmed_or_yes(home: Home, runner: CliRunner) -> None:
    """Yes goes on, --yes warns without asking, and a long list is cut short."""
    for number in range(12):
        (home.configs / f'f{number:02}').write_text('x\n')
    result = create(runner, str(project(home)), answer='y\n')
    assert result.exit_code == 0, result.output
    result = create(runner, str(project(home, name='second')), '--yes')
    assert result.exit_code == 0, result.output
    assert 'Are you sure' not in result.output
    assert '... and 3 more' in result.output


def test_clean_repo_does_not_ask(home: Home, runner: CliRunner) -> None:
    """A clean repo gives no warning and no question."""
    result = create(runner, str(project(home)))
    assert 'Warning' not in result.output
    assert 'Are you sure' not in result.output


def test_work_profile(home: Home, runner: CliRunner) -> None:
    """At work the shell goes in the work repo, built on the local configs checkout."""
    root = project(home, name='fpga')
    result = create(runner, str(root), '--profile', 'work', '-l', 'nix')
    assert result.exit_code == 0, result.output
    assert (home.work / 'shells' / 'fpga.toml').exists()
    assert (root / '.envrc').read_text().splitlines()[1] == (
        'use flake "$HOME/work/kev_dev_project_specific#fpga" '
        '"--override-input" "my-nix-configs" "path:$HOME/src/my_nix_configs"'
    )
    assert git(home.configs, 'status', '--short') == ''


def test_where_with_profile_file(home: Home, runner: CliRunner) -> None:
    """The config file home-manager writes picks the work profile."""
    config = home.path / '.config' / 'kev-dev' / 'config.toml'
    config.parent.mkdir(parents=True)
    config.write_text('profile = "work"\n')
    result = runner.invoke(main, ['where'])
    assert result.exit_code == 0, result.output
    saved = 'found under ~, saved in ~/.local/state/kev-dev/repos.toml'
    assert result.output.splitlines() == [
        'Profile:     work',
        f'Configs:     ~/src/my_nix_configs ({saved})',
        f'Shells:      ~/work/kev_dev_project_specific/shells ({saved})',
    ]


def test_where_forget(home: Home, runner: CliRunner) -> None:
    """--forget clears the saved checkouts, and the next lookup searches and saves again."""
    first = runner.invoke(main, ['where', '--forget'])
    assert first.output.splitlines()[0] == 'Nothing saved.'
    assert 'found under ~, saved in' in first.output
    again = runner.invoke(main, ['where', '--forget'])
    assert again.output.splitlines()[0] == 'Forgot ~/.local/state/kev-dev/repos.toml.'
    given = runner.invoke(main, ['where', '--configs', str(home.configs)])
    assert '~/src/my_nix_configs (given)' in given.output


@pytest.mark.usefixtures('home')
def test_shells(runner: CliRunner) -> None:
    """Shells lists each repo's shells and the languages."""
    result = runner.invoke(main, ['shells', '--profile', 'work'])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        '~/src/my_nix_configs: default, kev-dev',
        '~/work/kev_dev_project_specific: default, team-tool',
        'Languages: bash, cpp, nix, python, rust',
    ]


def test_direnv_allow(home: Home, runner: CliRunner, direnv_log: Path) -> None:
    """With direnv on PATH the folder is allowed, --no-allow skips it, and without it says so."""
    root = project(home)
    assert create(runner, str(root)).exit_code == 0
    assert direnv_log.read_text().split() == ['allow', str(root)]
    direnv_log.unlink()
    result = create(runner, str(project(home, name='two')), '--no-allow', '--yes')
    assert not direnv_log.exists()
    assert 'direnv allow ~/src/two' in result.output


def test_no_direnv(home: Home, runner: CliRunner) -> None:
    """Without direnv the .envrc is written and the next step named."""
    result = create(runner, str(project(home)))
    assert 'direnv not found' in result.output


def test_configs_given_explicitly(home: Home, runner: CliRunner, tmp_path: Path) -> None:
    """--configs outside the home folder is used and written as an absolute path."""
    elsewhere = tmp_path / 'opt' / 'configs'
    elsewhere.parent.mkdir()
    home.configs.rename(elsewhere)
    result = create(
        runner, str(home.path / 'p'), '--configs', str(elsewhere), '--shell', 'kev-dev'
    )
    assert result.exit_code == 0, result.output
    assert f'"{elsewhere}#kev-dev"' in (home.path / 'p' / '.envrc').read_text()


@pytest.mark.usefixtures('home')
def test_help_has_examples(runner: CliRunner) -> None:
    """The help shows common usage, laid out as written."""
    top = runner.invoke(main, ['--help']).output.splitlines()
    assert '  Common usage:' in top
    assert '    kev-dev create --name arm -l cpp      choose the name and the languages' in top
    create_help = runner.invoke(main, ['create', '-h']).output.splitlines()
    assert '    kev-dev create --name arm -l cpp -l python -p cmake --commit' in create_help
    assert not [line for line in top + create_help if '\\b' in line]


@pytest.mark.parametrize(
    ('args', 'expected'),
    [
        (
            ['--kind', 'devcontainer', '--image', 'team:latest'],
            {'kind': 'devcontainer', 'image': 'team:latest', 'prefix': 'robot'},
        ),
        (
            ['--kind', 'devcontainer', '--image', 'debian:12', '--prefix', 'rb'],
            {'kind': 'devcontainer', 'image': 'debian:12', 'prefix': 'rb'},
        ),
        (['--kind', 'ros2', '--image', 'ros:jazzy'], {'kind': 'ros2', 'image': 'ros:jazzy'}),
        (
            ['--kind', 'moveit-pro', '--image', 'mp:dev'],
            {'kind': 'moveit-pro', 'image': 'mp:dev', 'username': 'kev'},
        ),
        (
            ['--kind', 'moveit-pro', '--image', 'mp:9', '--username', 'arm'],
            {'kind': 'moveit-pro', 'image': 'mp:9', 'username': 'arm'},
        ),
    ],
)
def test_kinds(
    home: Home,
    runner: CliRunner,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    expected: dict[str, str],
) -> None:
    """A container kind's settings go at the top of the shell file, with their defaults."""
    monkeypatch.setenv('USER', 'kev')
    result = create(runner, str(project(home)), *args)
    assert result.exit_code == 0, result.output
    data = shell_toml(home, 'robot')
    assert {key: data[key] for key in expected} == expected
    path = home.configs / 'src/devshells/shells/robot.toml'
    assert path.read_text().splitlines()[2].startswith('kind = ')


@pytest.mark.parametrize(
    ('args', 'message'),
    [
        (['--kind', 'devcontainer'], '--kind devcontainer needs --image'),
        (['--kind', 'moveit-pro'], '--kind moveit-pro needs --image'),
        (
            ['--kind', 'devcontainer', '--image', 'x', '--username', 'u'],
            '--username does not apply to --kind devcontainer',
        ),
        (['--image', 'x'], '--image does not apply to --kind kev'),
        (
            ['--kind', 'ros2', '--image', 'x', '--prefix', 'p'],
            '--prefix does not apply to --kind ros2',
        ),
        (['--shell', 'kev-dev', '--kind', 'ros2'], '--shell uses an existing shell'),
    ],
)
def test_kind_refused(home: Home, runner: CliRunner, args: list[str], message: str) -> None:
    """A kind's missing or misplaced options are refused before anything is written."""
    before = home.snapshot()
    result = create(runner, str(home.path / 'p'), *args)
    assert result.exit_code == 2
    assert message in result.output
    assert home.snapshot() == before
    assert not (home.path / 'p').exists()
