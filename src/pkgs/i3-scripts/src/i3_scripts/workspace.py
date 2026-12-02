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
Navigate grouped workspaces.

Workspaces are named `<position>:<number>:<group>`. Each group (a project) is one line of
~/.config/i3/resources/workspaces.txt, and holds numbered workspaces. `up` and `down` move between
groups, back to the number last used in that group. `next`, `prev` and a number move within the
current group.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING

import click
from i3_scripts import i3

if TYPE_CHECKING:
    from i3_scripts.i3 import Workspace

RESOURCE_DIR = Path.home() / '.config' / 'i3' / 'resources'
WORKSPACE_FILE = RESOURCE_DIR / 'workspaces.txt'
LAST_POSE_IN_WORKSPACE_FILE = RESOURCE_DIR / 'last_pose_in_workspace.txt'
# Spacing of the groups' positions, so i3 sorts workspaces by group, then by number.
OFFSET = 1000
NAME_PARTS = 3


def get_ws_second_key(ws: Workspace) -> int:
    """Return the workspace's number within its group, or 0 for a plain name."""
    try:
        return int(ws.name.split(':')[1])
    except (ValueError, IndexError):
        return 0


def get_ws_third_key(ws: Workspace) -> str:
    """Return the workspace's group, or "" for a plain name."""
    try:
        return ws.name.split(':')[2]
    except IndexError:
        return ''


def read_last_workspace(path: Path | None = None) -> dict[str, int]:
    """Return the number last used in each group."""
    path = path or LAST_POSE_IN_WORKSPACE_FILE
    if not path.exists():
        return {}
    with path.open() as file:
        return {group: int(num) for group, num in (line.strip().split(':') for line in file)}


def write_last_workspace(last_workspace: dict[str, int], path: Path | None = None) -> None:
    """Save the number last used in each group."""
    with (path or LAST_POSE_IN_WORKSPACE_FILE).open('w') as file:
        file.writelines(f'{key}:{value}\n' for key, value in last_workspace.items())


def _group_workspace(group_index: int, num: int, group: str) -> str:
    return f'{group_index * OFFSET + num}:{num}:{group}'


def target_workspace(
    command: str,
    workspaces: list[Workspace],
    named_workspaces: list[str],
    last_workspace: dict[str, int],
) -> str:
    """
    Return the name of the workspace the command goes to.

    :param command: up, down (other group), next, prev (same group) or a number (same group).
    :param workspaces: every workspace, one of them focused.
    :param named_workspaces: the groups, in order.
    :param last_workspace: the number last used in each group.
    """
    workspaces = sorted(workspaces, key=lambda ws: (ws.num, get_ws_second_key(ws)))
    current_workspace = next(ws for ws in workspaces if ws.focused)
    current_group = get_ws_third_key(current_workspace)
    try:
        group_index = named_workspaces.index(current_group)
    except ValueError:
        group_index = 0
    current_group_workspaces = [ws for ws in workspaces if get_ws_third_key(ws) == current_group]
    index = current_group_workspaces.index(current_workspace)

    if command == 'prev':
        return current_group_workspaces[index - 1].name
    if command == 'next':
        return current_group_workspaces[(index + 1) % len(current_group_workspaces)].name
    if command in {'up', 'down'}:
        step = -1 if command == 'up' else 1
        new_index = (group_index + step) % len(named_workspaces)
        group = named_workspaces[new_index]
        num = last_workspace.get(group, get_ws_second_key(current_workspace))
        return _group_workspace(new_index, num, group)
    try:
        return _group_workspace(group_index, int(command), current_group)
    except ValueError:
        return current_workspace.name


@click.command()
@click.argument('workspace', type=str)
@click.option('-m', '--move', is_flag=True, help='Move the focus window')
@click.option('-f', '--follow', is_flag=True, help='If moving then follow the moved window')
def main(workspace: str, *, move: bool, follow: bool) -> None:
    """
    WORKSPACE to go to.

    WORKSPACE [up, down - move to the next/prev workspace set |
    next, prev - move to the next/prev number in current workspace set |
    #]
    """
    connection = i3.connect()
    with WORKSPACE_FILE.open() as file:
        named_workspaces = [line.strip() for line in file]
    last_workspace = read_last_workspace()

    to_name = target_workspace(
        workspace, connection.get_workspaces(), named_workspaces, last_workspace
    )

    # Remember the position in the workspace set. Plain names such as i3's default "1" belong to
    # no set.
    parts = to_name.split(':')
    if len(parts) == NAME_PARTS:
        _, num, name = parts
        with contextlib.suppress(ValueError):
            last_workspace[name] = int(num)
            write_last_workspace(last_workspace)

    if move:
        connection.command(f'move container to workspace {to_name}')
        if follow:
            connection.command(f'workspace {to_name}')
    else:
        connection.command(f'workspace {to_name}')
