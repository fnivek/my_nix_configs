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
"""
Shared fixtures: a home folder with real git checkouts of the two repos.

git is real. nix is faked (tools.flake_shells, tools.check_shell): it cannot run in the build
sandbox, so the shells are read from the shells folders instead.
"""

from __future__ import annotations

from dataclasses import dataclass
import shutil
import subprocess
import tomllib
from typing import TYPE_CHECKING

import click
from click.testing import CliRunner
from kev_dev import tools
from kev_dev.cli import main
import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

WORK_SHELL = """\
languages = ["cpp"]
packages = []
"""
LANGUAGES = ('bash', 'cpp', 'nix', 'python', 'rust')


def git(repo: Path, *args: str) -> str:
    """
    Run git in a repo.

    :param repo: the repo
    :param args: git's arguments
    :return: its output
    """
    return subprocess.run(  # noqa: S603 (test helper, fixed program)
        ['git', '-C', str(repo), *args],  # noqa: S607 (git from the test PATH)
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def make_repo(root: Path, files: dict[str, str]) -> Path:
    """
    Make a git repo with files, committed.

    :param root: where
    :param files: content by relative path
    :return: the repo
    """
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, 'init', '-q')
    git(root, 'config', 'user.name', 't')
    git(root, 'config', 'user.email', 't@t')
    git(root, 'add', '.')
    git(root, 'commit', '-q', '-m', 'init')
    return root


@dataclass
class Home:
    """A fake home folder with the repos in it."""

    path: Path
    configs: Path
    work: Path

    def snapshot(self) -> dict[str, bytes]:
        """
        Read every file under the home folder, outside .git and kev-dev's saved checkouts.

        Any command that looks the repos up may save them, refused or not.

        :return: content by relative path
        """
        state = self.path / '.local' / 'state'
        return {
            str(path.relative_to(self.path)): path.read_bytes()
            for path in sorted(self.path.rglob('*'))
            if path.is_file() and '.git' not in path.parts and state not in path.parents
        }


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Home:
    """
    Provide a home folder with my_nix_configs at ~/src and the work repo at ~/work, as $HOME.

    :param tmp_path: pytest's temporary folder
    :param monkeypatch: pytest's monkeypatch
    :return: the home folder
    """
    root = tmp_path / 'home'
    configs_files = {
        'flake.nix': '{ }\n',
        'src/devshells/lib/load-shells.nix': '{ }\n',
        'src/devshells/shells/kev-dev.nix': '{ }\n',
    }
    configs_files |= {f'src/devshells/languages/{name}.nix': '{ }\n' for name in LANGUAGES}
    configs = make_repo(root / 'src' / 'my_nix_configs', configs_files)
    work = make_repo(
        root / 'work' / 'kev_dev_project_specific',
        {'flake.nix': '{ }\n', 'shells/team-tool.toml': WORK_SHELL},
    )
    monkeypatch.setenv('HOME', str(root))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(root / '.config'))
    monkeypatch.setenv('XDG_STATE_HOME', str(root / '.local' / 'state'))
    for name in ('KEV_DEV_CONFIGS', 'KEV_DEV_PROJECT_SPECIFIC'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tools, 'flake_shells', fake_flake_shells)
    monkeypatch.setattr(tools, 'check_shell', fake_check_shell)
    return Home(root, configs, work)


def fake_flake_shells(flake: Path, args: Sequence[str] = ()) -> list[str]:  # noqa: ARG001
    """
    Stand in for nix: a flake's shells are the files in its shells folder, plus default.

    :param flake: the flake's folder
    :param args: ignored
    :return: the shell names
    """
    names = {'default'}
    for folder in ('src/devshells/shells', 'shells'):
        names |= {path.stem for path in (flake / folder).glob('*.*')}
    return sorted(names)


def fake_check_shell(flake: Path, name: str, args: Sequence[str] = ()) -> None:  # noqa: ARG001
    """
    Stand in for nix evaluating a shell: a package named no-such-* does not exist.

    :param flake: the flake's folder
    :param name: the shell
    :param args: ignored
    :raises click.ClickException: like the loader, for a missing package
    """
    for folder in ('src/devshells/shells', 'shells'):
        path = flake / folder / f'{name}.toml'
        if path.exists():
            for package in tomllib.loads(path.read_text()).get('packages', []):
                if package.startswith('no-such-'):
                    message = f'nix eval failed:\nshell {name}: no package {package} in nixpkgs'
                    raise click.ClickException(message)


@pytest.fixture
def runner() -> CliRunner:
    """
    Provide a click test runner.

    :return: the runner
    """
    return CliRunner()


@pytest.fixture
def path_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """
    Make PATH one folder holding git (and so no direnv).

    :param monkeypatch: pytest's monkeypatch
    :param tmp_path: pytest's temporary folder
    :return: the folder, to add more programs to
    """
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for program in ('git',):
        found = shutil.which(program)
        assert found is not None, f'{program} is needed by the tests'
        (bin_dir / program).symlink_to(found)
    monkeypatch.setenv('PATH', str(bin_dir))
    return bin_dir


@pytest.fixture
def direnv_log(path_dir: Path) -> Path:
    """
    Put a direnv on PATH that records its arguments.

    :param path_dir: the PATH folder
    :return: the file it writes its arguments to
    """
    log = path_dir.parent / 'direnv.log'
    script = path_dir / 'direnv'
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
    script.chmod(0o755)
    return log


@pytest.fixture
def made(home: Home, runner: CliRunner, path_dir: Path) -> Path:  # noqa: ARG001 (PATH)
    """
    Make a project with kev-dev create --commit, so the configs repo is clean again.

    :param home: the home folder
    :param runner: the click runner
    :param path_dir: PATH, so no real direnv runs
    :return: the project folder
    """
    root = make_repo(home.path / 'src' / 'arm', {'a.py': '', 'sub/b.py': ''})
    result = runner.invoke(main, ['create', str(root), '--commit'])
    assert result.exit_code == 0, result.output
    return root
