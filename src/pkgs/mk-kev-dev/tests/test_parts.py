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
from mk_kev_dev import envrc, settings, shells_file, tools
from mk_kev_dev.profiles import PROFILES
import pytest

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
        '# Dev shell: fpga. Written by mk-kev-dev (mk-kev-dev --help).',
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
    assert settings.config_path({'XDG_CONFIG_HOME': '/x'}) == Path('/x/mk-kev-dev/config.toml')
    monkeypatch.setenv('HOME', '/h')
    assert settings.config_path({}) == Path('/h/.config/mk-kev-dev/config.toml')


def test_add_shell_without_closing_brace(tmp_path: Path) -> None:
    """A file that is not an attribute set is refused."""
    path = tmp_path / 'shells.nix'
    path.write_text('nothing here\n')
    with pytest.raises(click.ClickException, match='does not end in an attribute set'):
        shells_file.add_shell(path, 'x', [], lambda _: None)


def test_add_shell_restores_on_format_failure(tmp_path: Path) -> None:
    """When the formatter rejects the result, the file goes back to how it was."""
    path = tmp_path / 'shells.nix'
    path.write_text('{ }\n')

    def reject(_: Path) -> None:
        message = 'parse error'
        raise click.ClickException(message)

    with pytest.raises(click.ClickException, match='parse error'):
        shells_file.add_shell(path, 'x', [], reject)
    assert path.read_text() == '{ }\n'


def test_nixfmt_rejects_broken_nix(tmp_path: Path) -> None:
    """The real nixfmt fails on Nix that does not parse, which is what add_shell relies on."""
    path = tmp_path / 'broken.nix'
    path.write_text('{ a = ; }\n')
    with pytest.raises(click.ClickException, match='nixfmt'):
        tools.nixfmt(path)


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
