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

git and nixfmt are real. nix is faked (tools.flake_shells): it cannot run in the build sandbox, and
the shells it would list are read from the shells file instead.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

from click.testing import CliRunner
from mk_kev_dev import tools
import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

SHELLS_NIX = """\
{ pkgs, mkKevShell, ... }:
{
  kev-dev = mkKevShell {
    name = "kev-dev";
    languages = [ "python" ];
  };
}
"""
WORK_SHELLS_NIX = """\
{ pkgs, mkKevShell, ... }:
{
  team-tool = mkKevShell {
    name = "team-tool";
    languages = [ "cpp" ];
  };
}
"""
LANGUAGES = ('cpp', 'nix', 'python', 'rust')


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
    git(root, 'add', '.')
    git(root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'init')
    return root


@dataclass
class Home:
    """A fake home folder with the repos in it."""

    path: Path
    configs: Path
    work: Path

    def snapshot(self) -> dict[str, bytes]:
        """
        Read every file under the home folder, outside .git.

        :return: content by relative path
        """
        return {
            str(path.relative_to(self.path)): path.read_bytes()
            for path in sorted(self.path.rglob('*'))
            if path.is_file() and '.git' not in path.parts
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
    configs_files = {'flake.nix': '{ }\n', 'src/devshells/shells.nix': SHELLS_NIX}
    configs_files |= {f'src/devshells/languages/{name}.nix': '{ }\n' for name in LANGUAGES}
    configs = make_repo(root / 'src' / 'my_nix_configs', configs_files)
    work = make_repo(
        root / 'work' / 'kev_dev_project_specific',
        {'flake.nix': '{ }\n', 'nix/shells.nix': WORK_SHELLS_NIX},
    )
    monkeypatch.setenv('HOME', str(root))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(root / '.config'))
    for name in ('KEV_DEV_CONFIGS', 'KEV_DEV_PROJECT_SPECIFIC'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tools, 'flake_shells', fake_flake_shells)
    return Home(root, configs, work)


def fake_flake_shells(flake: Path, args: Sequence[str] = ()) -> list[str]:  # noqa: ARG001
    """
    Stand in for nix: the shells are the entries of the flake's shells file, plus default.

    :param flake: the flake's folder
    :param args: ignored
    :return: the shell names
    """
    names = {'default'}
    for relative in ('src/devshells/shells.nix', 'nix/shells.nix'):
        path = flake / relative
        if path.exists():
            names |= set(re.findall(r'^  ([a-z][a-z0-9-]*) = ', path.read_text(), re.MULTILINE))
    return sorted(names)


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
    Make PATH one folder holding git and nixfmt (and so no direnv).

    :param monkeypatch: pytest's monkeypatch
    :param tmp_path: pytest's temporary folder
    :return: the folder, to add more programs to
    """
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for program in ('git', 'nixfmt'):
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
