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
"""The focus history server."""

from __future__ import annotations

import json
import socket
import threading
from typing import TYPE_CHECKING
from unittest import mock

from i3_scripts.focus import history_server
from i3_scripts.focus.history_server import FocusWatcher, MAX_WIN_HISTORY
import i3ipc
import pytest
from tests.conftest import FakeCon, FakeConnection, FakeEvent

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def watcher(socket_dir: Path, connection: FakeConnection) -> FocusWatcher:
    """Return a watcher on a fake i3, listening in socket_dir."""
    return FocusWatcher(str(socket_dir / 's'), connection)


def focus(watcher: FocusWatcher, connection: FakeConnection, con_id: int) -> None:
    """Send a focus event for a window that exists."""
    if con_id not in connection.tree.windows:
        connection.add_window(con_id)
    watcher._on_window_focus(connection, FakeEvent(FakeCon(id=con_id)))


def test_subscribes_and_replaces_a_stale_socket(socket_dir: Path) -> None:
    """A socket file left by a previous server is replaced, and both events are watched."""
    (socket_dir / 's').touch()
    connection = FakeConnection()

    FocusWatcher(str(socket_dir / 's'), connection)

    assert set(connection.handlers) == {i3ipc.Event.WINDOW_FOCUS, i3ipc.Event.WINDOW_CLOSE}


def test_default_connection_is_the_session_i3(socket_dir: Path) -> None:
    """Without a connection the watcher connects to the session's i3."""
    with mock.patch('i3_scripts.i3.connect', return_value=FakeConnection()) as connect:
        FocusWatcher(str(socket_dir / 's'))
    connect.assert_called_once_with()


def test_focus_records_most_recent_first(
    watcher: FocusWatcher, connection: FakeConnection
) -> None:
    """Focused windows go to the front, without duplicates."""
    for con_id in (1, 2, 3, 1):
        focus(watcher, connection, con_id)
    assert watcher.window_list == [1, 3, 2]


def test_focus_ignores_closed_windows_and_containers(
    watcher: FocusWatcher, connection: FakeConnection
) -> None:
    """A window that closed before the tree was read, and a split container, are not recorded."""
    watcher._on_window_focus(connection, FakeEvent(FakeCon(id=9)))
    connection.add_window(5, nodes=[FakeCon(id=6)])
    watcher._on_window_focus(connection, FakeEvent(FakeCon(id=5)))
    assert watcher.window_list == []


def test_history_is_capped(watcher: FocusWatcher, connection: FakeConnection) -> None:
    """Only the most recent MAX_WIN_HISTORY windows are kept."""
    for con_id in range(MAX_WIN_HISTORY + 5):
        focus(watcher, connection, con_id)
    assert len(watcher.window_list) == MAX_WIN_HISTORY
    assert watcher.window_list[0] == MAX_WIN_HISTORY + 4


def test_last_and_next_walk_the_history(watcher: FocusWatcher, connection: FakeConnection) -> None:
    """Last moves to older windows and next back, and the focus they cause does not reorder."""
    for con_id in (1, 2, 3):
        focus(watcher, connection, con_id)

    watcher.last()
    assert connection.tree.windows[2].commands == ['focus']
    focus(watcher, connection, 2)  # i3 reports the focus that last() caused
    watcher.last()
    watcher.last()  # stays on the oldest
    assert connection.tree.windows[1].commands == ['focus', 'focus']
    watcher.next()
    assert connection.tree.windows[2].commands == ['focus', 'focus']
    assert watcher.window_list == [3, 2, 1]


def test_empty_history_does_nothing(watcher: FocusWatcher) -> None:
    """Next and last on an empty history focus nothing."""
    watcher.next()
    watcher.last()
    assert watcher.window_list == []


@pytest.mark.parametrize('move', ['last', 'next'])
def test_jump_to_a_closed_window_is_skipped(
    watcher: FocusWatcher, connection: FakeConnection, move: str
) -> None:
    """A window can close after the history recorded it and before its close event arrives."""
    watcher.window_list = [1, 2]
    getattr(watcher, move)()
    assert connection.tree.windows == {}


def test_close_removes_and_keeps_the_position_valid(
    watcher: FocusWatcher, connection: FakeConnection
) -> None:
    """Closing the oldest window while on it moves the position to the new oldest."""
    for con_id in (1, 2):
        focus(watcher, connection, con_id)
    watcher.last()
    watcher._on_window_close(connection, FakeEvent(FakeCon(id=1)))
    watcher._on_window_close(connection, FakeEvent(FakeCon(id=7)))  # never recorded
    assert watcher.window_list == [2]
    assert watcher._current_window_in_history == 0


def test_history_lists_open_windows(watcher: FocusWatcher, connection: FakeConnection) -> None:
    """The history skips windows that closed, and fills missing names with ""."""
    focus(watcher, connection, 1)
    connection.add_window(2, window_title=None, window_class=None, focused=True)
    focus(watcher, connection, 2)
    watcher.window_list.append(3)

    assert watcher.history() == [
        {
            'id': 2,
            'window': None,
            'window_title': '',
            'window_class': '',
            'window_role': '',
            'focused': True,
        },
        {
            'id': 1,
            'window': None,
            'window_title': 'title',
            'window_class': 'XTerm',
            'window_role': '',
            'focused': False,
        },
    ]


def request(watcher: FocusWatcher, path: Path, payload: bytes | None) -> bytes:
    """Send one request and return the reply, with the server answering in a thread."""
    server = threading.Thread(target=watcher._accept)
    server.start()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(5)
        client.connect(str(path))
        if payload is not None:
            client.sendall(payload)
            client.shutdown(socket.SHUT_WR)
        reply = b''.join(iter(lambda: client.recv(4096), b''))
    server.join(5)
    return reply


def test_requests(socket_dir: Path, connection: FakeConnection) -> None:
    """Next and last move through the history, silence gets the history, anything else nothing."""
    watcher = FocusWatcher(str(socket_dir / 's'), connection)
    for con_id in (1, 2):
        focus(watcher, connection, con_id)

    assert request(watcher, socket_dir / 's', b'last') == b''
    assert watcher._current_window_in_history == 1
    assert request(watcher, socket_dir / 's', b'next') == b''
    assert watcher._current_window_in_history == 0
    assert request(watcher, socket_dir / 's', b'bogus') == b''
    assert [i['id'] for i in json.loads(request(watcher, socket_dir / 's', None))] == [2, 1]


def test_server_loop_answers_until_stopped(watcher: FocusWatcher) -> None:
    """The server answers connections one after another."""
    calls = 0

    def accept() -> None:
        nonlocal calls
        calls += 1
        if calls == 3:
            raise StopIteration

    with mock.patch.object(watcher, '_accept', accept), pytest.raises(StopIteration):
        watcher._launch_server()
    assert calls == 3


def test_run_starts_the_i3_loop_and_the_server(
    watcher: FocusWatcher, connection: FakeConnection
) -> None:
    """Run starts both loops in threads."""
    with mock.patch.object(watcher, '_launch_server') as launch_server:
        watcher.run()
    assert connection.ran_main
    launch_server.assert_called_once_with()


def test_main_uses_the_socket_option() -> None:
    """Main passes --socket-file to the watcher and runs it."""
    with (
        mock.patch.object(history_server, 'FocusWatcher') as watcher_class,
        mock.patch('sys.argv', ['focus_history_server', '--socket-file', '/x']),
    ):
        history_server.main()
    watcher_class.assert_called_once_with('/x')
    watcher_class.return_value.run.assert_called_once_with()
