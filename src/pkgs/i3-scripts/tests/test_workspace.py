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
"""Grouped workspace navigation."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest import mock

from click.testing import CliRunner
from i3_scripts import workspace
from i3_scripts.workspace import target_workspace
import pytest
from tests.conftest import FakeConnection, FakeWorkspace

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from i3_scripts.i3 import Workspace

GROUPS = ['web', 'code', 'chat']


def group(current: str, *names: str) -> list[Workspace]:
    """Workspaces with these names, the one named current focused."""
    return [
        FakeWorkspace(name=name, num=int(name.split(':')[0]), focused=name == current)
        for name in names
    ]


CODE = group('1002:2:code', '1:1:code', '1002:2:code', '1003:3:code', '5:5:web')


@pytest.mark.parametrize(
    ('command', 'last', 'expected'),
    [
        ('prev', {}, '1:1:code'),
        ('next', {}, '1003:3:code'),
        ('7', {}, '1007:7:code'),
        ('up', {}, '2:2:web'),
        ('up', {'web': 4}, '4:4:web'),
        ('down', {}, '2002:2:chat'),
        ('bogus', {}, '1002:2:code'),
    ],
)
def test_target(command: str, last: dict[str, int], expected: str) -> None:
    """Each command picks the expected workspace."""
    assert target_workspace(command, CODE, GROUPS, last) == expected


def test_next_wraps_and_plain_names_have_no_group() -> None:
    """Next wraps around the group, and a plain name counts as the first group, number 0."""
    workspaces = group('1003:3:code', '1:1:code', '1003:3:code')
    assert target_workspace('next', workspaces, GROUPS, {}) == '1:1:code'
    plain = group('1', '1', '2')
    assert target_workspace('down', plain, GROUPS, {}) == '1000:0:code'
    assert target_workspace('next', plain, GROUPS, {}) == '2'


def test_last_workspace_round_trip(tmp_path: Path) -> None:
    """The last number used in each group is saved and read back."""
    path = tmp_path / 'last'
    assert workspace.read_last_workspace(path) == {}
    workspace.write_last_workspace({'web': 3, 'code': 1}, path)
    assert workspace.read_last_workspace(path) == {'web': 3, 'code': 1}


@pytest.fixture
def files(tmp_path: Path) -> Iterator[Path]:
    """Point the module at a workspaces file and a last-position file in tmp_path."""
    (tmp_path / 'workspaces.txt').write_text('web\ncode\nchat\n')
    with (
        mock.patch.object(workspace, 'WORKSPACE_FILE', tmp_path / 'workspaces.txt'),
        mock.patch.object(workspace, 'LAST_POSE_IN_WORKSPACE_FILE', tmp_path / 'last'),
    ):
        yield tmp_path


@pytest.mark.parametrize(
    ('args', 'commands'),
    [
        (['next'], ['workspace 1003:3:code']),
        (['-m', 'next'], ['move container to workspace 1003:3:code']),
        (
            ['-m', '-f', 'next'],
            ['move container to workspace 1003:3:code', 'workspace 1003:3:code'],
        ),
    ],
)
def test_main(files: Path, args: list[str], commands: list[str]) -> None:
    """Main switches or moves, and remembers the number used in the group."""
    connection = FakeConnection(workspaces=list(CODE))
    with mock.patch('i3_scripts.i3.connect', return_value=connection):
        result = CliRunner().invoke(workspace.main, args)
    assert result.exit_code == 0, result.output
    assert connection.commands == commands
    assert workspace.read_last_workspace(files / 'last') == {'code': 3}


def test_main_plain_name_is_not_remembered(files: Path) -> None:
    """A plain workspace name belongs to no group, so nothing is saved."""
    connection = FakeConnection(workspaces=group('1', '1', '2'))
    with mock.patch('i3_scripts.i3.connect', return_value=connection):
        result = CliRunner().invoke(workspace.main, ['next'])
    assert result.exit_code == 0, result.output
    assert connection.commands == ['workspace 2']
    assert not (files / 'last').exists()
