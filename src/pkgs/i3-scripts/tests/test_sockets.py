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
"""The client side of the history server protocol."""

from __future__ import annotations

import json
import socket
import threading
from typing import TYPE_CHECKING

from i3_scripts.focus.tools import Sockets
import pytest

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def serve_once(path: Path, handle: Callable[[socket.socket], object]) -> threading.Thread:
    """Accept one connection on path in a thread and pass it to handle."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def run() -> None:
        with server:
            conn, _ = server.accept()
            with conn:
                handle(conn)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


@pytest.fixture
def path(socket_dir: Path) -> Path:
    """Return the socket path."""
    return socket_dir / 's'


def test_history_larger_than_one_recv(path: Path) -> None:
    """The client reads the whole reply, not only the first 4 KB."""
    history = [{'id': i, 'window_title': 'x' * 200} for i in range(100)]
    serve_once(path, lambda conn: conn.sendall(json.dumps(history).encode()))

    assert Sockets(str(path)).get_containers_history() == history


@pytest.mark.parametrize('command', ['next', 'last'])
def test_command_is_sent(path: Path, command: str) -> None:
    """Next and last send their name."""
    received: list[bytes] = []
    thread = serve_once(path, lambda conn: received.append(conn.recv(16)))

    getattr(Sockets(str(path)), command)()
    thread.join(5)

    assert received == [command.encode()]


def test_stuck_server_times_out(path: Path) -> None:
    """A server that never answers raises TimeoutError instead of hanging the keybinding."""
    release = threading.Event()
    serve_once(path, lambda _conn: release.wait(10))
    errors: list[BaseException] = []

    def ask() -> None:
        try:
            Sockets(str(path), timeout=0.2).get_containers_history()
        except TimeoutError as error:
            errors.append(error)

    client = threading.Thread(target=ask, daemon=True)
    client.start()
    client.join(3)
    release.set()

    assert not client.is_alive(), 'the client hung on a stuck server'
    assert len(errors) == 1
