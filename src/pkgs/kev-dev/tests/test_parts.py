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
"""The parts: .envrc text, the profile setting, the shells file edit and the outside programs."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import TYPE_CHECKING

import click
from kev_dev import envrc, settings, shell_file, tools
from kev_dev.profiles import PROFILES
import pytest
from tests.conftest import git

if TYPE_CHECKING:
    from collections.abc import Sequence

HOME = Path('/home/k')


@pytest.mark.parametrize(
    ('path', 'expected'),
    [
        (HOME, '$HOME'),
        (HOME / 'src' / 'my configs', '$HOME/src/my configs'),
        (Path('/opt/nix$cfg'), '/opt/nix\\$cfg'),
        (Path('/home/kevin'), '/home/kevin'),
    ],
)
def test_shell_path(path: Path, expected: str) -> None:
    """Paths under home use $HOME, others stay absolute, and quotes and $ are escaped."""
    assert envrc.shell_path(path, HOME) == expected


def test_escape() -> None:
    """Every character special inside double quotes is escaped."""
    assert envrc.escape('a\\b"c$d`e') == 'a\\\\b\\"c\\$d\\`e'


def test_render_with_override() -> None:
    """A path: argument is made home relative, others are quoted."""
    text = envrc.render(
        HOME / 'w', 'fpga', HOME, ['--override-input', 'x', f'path:{HOME / "src" / "c"}']
    )
    assert text.splitlines() == [
        '# Dev shell: fpga. Written by kev-dev (kev-dev --help).',
        'use flake "$HOME/w#fpga" "--override-input" "x" "path:$HOME/src/c"',
    ]


def test_profile_flake_args() -> None:
    """Only the work profile overrides the configs input."""
    assert PROFILES['personal'].flake_args(HOME) == []
    assert PROFILES['work'].flake_args(HOME) == [
        '--override-input',
        'my-nix-configs',
        f'path:{HOME}',
    ]


def test_profile_default_and_option(tmp_path: Path) -> None:
    """No config file means personal, and --profile wins over the file."""
    missing = tmp_path / 'none.toml'
    assert settings.profile(None, missing).name == 'personal'
    config = tmp_path / 'config.toml'
    config.write_text('profile = "work"\n')
    assert settings.profile(None, config).name == 'work'
    assert settings.profile('personal', config).name == 'personal'


@pytest.mark.parametrize(
    ('text', 'message'),
    [('profile = "home"\n', "unknown profile 'home'"), ('profile = \n', 'cannot read')],
)
def test_profile_errors(tmp_path: Path, text: str, message: str) -> None:
    """A bad config file is an error that names the file."""
    config = tmp_path / 'config.toml'
    config.write_text(text)
    with pytest.raises(click.ClickException, match=message):
        settings.profile(None, config)


def test_config_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """The config file follows XDG_CONFIG_HOME, else ~/.config."""
    assert settings.config_path({'XDG_CONFIG_HOME': '/x'}) == Path('/x/kev-dev/config.toml')
    monkeypatch.setenv('HOME', '/h')
    assert settings.config_path({}) == Path('/h/.config/kev-dev/config.toml')


def test_run_missing_program() -> None:
    """A program that is not installed is a clear error."""
    with pytest.raises(click.ClickException, match='no-such-program not found on PATH'):
        tools.run(['no-such-program'])


def test_run_output() -> None:
    """A program's output is returned."""
    assert tools.run(['echo', 'hi']) == 'hi\n'


def test_flake_shells_asks_nix_for_this_system(tmp_path: Path) -> None:
    """The shells are listed for this machine's system, with the extra arguments."""
    calls: list[list[str]] = []

    def nix(args: Sequence[str]) -> str:
        calls.append(list(args))
        return 'x86_64-linux' if '--raw' in args else '["kev-dev", "default"]'

    shells = tools.flake_shells(tmp_path, ['--override-input', 'a', 'b'], runner=nix)
    assert shells == ['default', 'kev-dev']
    assert calls[1] == [
        'nix',
        'eval',
        '--json',
        '--override-input',
        'a',
        'b',
        f'path:{tmp_path}#devShells.x86_64-linux',
        '--apply',
        'builtins.attrNames',
    ]


def test_uncommitted_reads_git(tmp_path: Path) -> None:
    """Git status --short lines come back as a list."""
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)  # noqa: S603, S607
    assert tools.uncommitted(tmp_path) == []
    (tmp_path / 'a').write_text('x')
    assert tools.uncommitted(tmp_path) == ['?? a']


def test_shell_file_render_and_create(tmp_path: Path) -> None:
    """A new shell file has its header and sorted lists, and is never written over."""
    text = shell_file.render('arm', '~/src/arm', ['python', 'cpp'], ['jq'])
    assert text.splitlines() == [
        '# The arm shell, for ~/src/arm. Made by kev-dev create.',
        '# Edit with kev-dev add, remove and edit (src/devshells/README.md).',
        'languages = ["cpp", "python"]',
        'packages = ["jq"]',
    ]
    path = tmp_path / 'shells' / 'arm.toml'
    shell_file.create(path, text)
    assert path.read_text() == text
    with pytest.raises(click.ClickException, match='exists'):
        shell_file.create(path, 'other')
    assert path.read_text() == text


def test_git_helpers(tmp_path: Path) -> None:
    """is_repo, git_init, stage and commit act on a real repo."""
    repo = tmp_path / 'r'
    repo.mkdir()
    assert not tools.is_repo(repo)
    tools.git_init(repo)
    assert tools.is_repo(repo)
    (repo / 'a').write_text('x')
    tools.stage(repo, repo / 'a')
    assert tools.uncommitted(repo) == ['A  a']
    git(repo, 'config', 'user.email', 't@t')
    git(repo, 'config', 'user.name', 't')
    tools.commit(repo, repo / 'a', 'add a')
    assert tools.uncommitted(repo) == []


def test_check_shell_asks_nix_for_the_drv(tmp_path: Path) -> None:
    """A shell is checked by evaluating its derivation, with the extra arguments."""
    calls: list[list[str]] = []

    def nix(args: Sequence[str]) -> str:
        calls.append(list(args))
        return 'x86_64-linux'

    tools.check_shell(tmp_path, 'arm', ['--x'], runner=nix)
    assert calls[1] == [
        'nix',
        'eval',
        '--raw',
        '--x',
        f'path:{tmp_path}#devShells.x86_64-linux.arm.drvPath',
    ]
