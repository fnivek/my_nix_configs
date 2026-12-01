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
"""The focus command line clients."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest import mock

from i3_scripts import i3
from i3_scripts.focus import cli
import pytest
from tests.conftest import FakeConnection, info

if TYPE_CHECKING:
    from collections.abc import Iterator

HISTORY = [info(1, 'XTerm', focused=True), info(2, 'XTerm'), info(3, 'Firefox')]


@pytest.fixture
def sockets() -> Iterator[mock.MagicMock]:
    """Replace the history server client."""
    with mock.patch.object(cli, 'Sockets') as sockets_class:
        sockets_class.return_value.get_containers_history.return_value = HISTORY
        yield sockets_class


@pytest.fixture
def menu() -> Iterator[mock.MagicMock]:
    """Replace the menu, and i3 with a fake."""
    with (
        mock.patch.object(cli, 'Menu') as menu_class,
        mock.patch('i3_scripts.i3.connect', return_value=FakeConnection()),
    ):
        yield menu_class


@pytest.mark.parametrize('command', ['next', 'last'])
def test_next_and_last(sockets: mock.MagicMock, command: str) -> None:
    """focus_next and focus_last send their request to the socket given."""
    with mock.patch('sys.argv', ['x', '--socket-file', '/s']):
        getattr(cli, f'focus_{command}')()
    sockets.assert_called_once_with('/s')
    getattr(sockets.return_value, command).assert_called_once_with()


def test_focus_window(sockets: mock.MagicMock, menu: mock.MagicMock) -> None:
    """focus_window shows every window, and passes unknown arguments to the menu."""
    with mock.patch('sys.argv', ['x', '--menu', 'rofi', '-i']):
        cli.focus_window()
    sockets.assert_called_once_with(cli.SOCKET_FILE)
    assert menu.call_args.args[1:] == ('rofi', ['-i'])
    menu.return_value.show_menu_container_info.assert_called_once_with(HISTORY)


def test_focus_app(sockets: mock.MagicMock, menu: mock.MagicMock) -> None:  # noqa: ARG001
    """focus_app shows one entry per app."""
    with mock.patch('sys.argv', ['x']):
        cli.focus_app()
    apps = menu.return_value.show_menu_app.call_args.args[0]
    assert [a.get_con_id() for a in apps] == [1, 3]


def test_focus_current_app_window(
    sockets: mock.MagicMock,  # noqa: ARG001
    menu: mock.MagicMock,
) -> None:
    """focus_current_app_window shows the focused app's windows."""
    with mock.patch('sys.argv', ['x']):
        cli.focus_current_app_window()
    menu.return_value.show_menu_container_info.assert_called_once_with(HISTORY[:2])


def test_connect_uses_i3ipc() -> None:
    """Connect opens an i3ipc connection."""
    with mock.patch('i3ipc.Connection') as connection:
        assert i3.connect() is connection.return_value
