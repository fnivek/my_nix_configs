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
"""Naming a shell: the remote's repo name, the folder's name, or --name."""

from __future__ import annotations

from typing import TYPE_CHECKING

import click
from kev_dev import naming
import pytest
from tests.conftest import git, make_repo

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('Robot_Arm', 'robot-arm'),
        ('my.project--v2', 'my-project-v2'),
        ('2024-app', 'app'),
        ('___', ''),
    ],
)
def test_slug(text: str, expected: str) -> None:
    """Names become lowercase words joined by dashes, starting with a letter."""
    assert naming.slug(text) == expected


@pytest.mark.parametrize(
    'url',
    [
        'git@github.com:fnivek/Robot_Arm.git',
        'https://github.com/fnivek/Robot_Arm',
        'https://github.com/fnivek/Robot_Arm.git/',
        'ssh://git@host:2222/team/Robot_Arm.git',
    ],
)
def test_remote_name(tmp_path: Path, url: str) -> None:
    """The repo name comes from any form of remote URL."""
    root = make_repo(tmp_path / 'r', {'a': ''})
    git(root, 'remote', 'add', 'origin', url)
    assert naming.remote_name(root) == 'Robot_Arm'


def test_default_name_falls_back(tmp_path: Path) -> None:
    """Without a remote, or outside git, the folder names the shell."""
    root = make_repo(tmp_path / 'Folder_Name', {'a': ''})
    assert naming.remote_name(root) is None
    assert naming.default_name(root) == 'folder-name'
    assert naming.default_name(tmp_path / 'not-a-repo') == 'not-a-repo'


def test_default_name_unusable(tmp_path: Path) -> None:
    """A folder whose name gives nothing usable asks for --name."""
    with pytest.raises(click.UsageError, match='pass --name'):
        naming.default_name(tmp_path / '123')


def test_check() -> None:
    """A good name passes, a bad one is refused."""
    assert naming.check('ok-1') == 'ok-1'
    with pytest.raises(click.BadParameter, match='lowercase'):
        naming.check('Bad')
