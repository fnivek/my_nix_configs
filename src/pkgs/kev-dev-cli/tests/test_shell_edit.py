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
"""Reading a project's .envrc, and editing TOML in place."""

from __future__ import annotations

from pathlib import Path

import click
from kev_dev import project, shell_edit
import pytest
import tomlkit

HOME = Path('/home/k')


def test_find_walks_up(tmp_path: Path) -> None:
    """The nearest .envrc at or above the folder names the shell and its flake."""
    (tmp_path / 'a' / 'b').mkdir(parents=True)
    (tmp_path / '.envrc').write_text(
        '# x\nuse flake "$HOME/src/my configs#arm" "--override-input" "a" "b"\n'
    )
    found = project.find(tmp_path / 'a' / 'b', home=HOME)
    assert found == project.Project(tmp_path, HOME / 'src' / 'my configs', 'arm')
    assert found.envrc == tmp_path / '.envrc'


def test_unescape() -> None:
    """Paths come back as envrc.shell_path wrote them."""
    assert project.unescape('$HOME', HOME) == HOME
    assert project.unescape('/opt/nix\\$cfg', HOME) == Path('/opt/nix$cfg')


def test_find_without_use_flake(tmp_path: Path) -> None:
    """An .envrc kev-dev did not write is named."""
    (tmp_path / '.envrc').write_text('use nix\n')
    with pytest.raises(click.ClickException, match='no `use flake'):
        project.find(tmp_path, home=HOME)


def test_lists_and_tables_keep_comments() -> None:
    """Edits keep comments, sort lists, and drop a table left empty."""
    document = tomlkit.parse('# keep me\nlanguages = ["python"]\n')
    assert shell_edit.add_list(document, 'packages', ['b', 'a', 'a']) == ['b', 'a']
    assert shell_edit.add_list(document, 'packages', ['a']) == []
    assert shell_edit.remove_list(document, 'packages', ['a', 'zz']) == ['a']
    assert shell_edit.remove_list(document, 'packages', []) == []
    assert shell_edit.set_table(document, 'env', {'X': '1'}) == ['X']
    assert shell_edit.set_table(document, 'env', {}) == []
    assert shell_edit.unset_table(document, 'scripts', ['x']) == []
    assert shell_edit.unset_table(document, 'env', ['X', 'Y']) == ['X']
    assert shell_edit.dump(document) == '# keep me\nlanguages = ["python"]\npackages = ["b"]\n'


def test_ordered_lists() -> None:
    """An ordered list keeps the order given and drops its key when emptied, a sorted one sorts."""
    document = tomlkit.parse('packages = []\n')
    assert shell_edit.add_list(document, 'hooks', ['b', 'a', 'b'], ordered=True) == ['b', 'a']
    assert shell_edit.add_list(document, 'packages', ['b', 'a']) == ['b', 'a']
    assert document['hooks'] == ['b', 'a']
    assert document['packages'] == ['a', 'b']
    assert shell_edit.remove_list(document, 'hooks', ['b', 'a'], ordered=True) == ['b', 'a']
    assert 'hooks' not in document
    assert shell_edit.remove_list(document, 'packages', ['a', 'b']) == ['a', 'b']
    assert document['packages'] == []
