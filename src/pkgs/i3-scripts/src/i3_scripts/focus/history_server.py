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
"""The focus history server: records window focus changes and answers the focus clients."""

from __future__ import annotations

from argparse import ArgumentParser
import json
from pathlib import Path
import socket
import threading
from typing import TYPE_CHECKING

from i3_scripts import i3
from i3_scripts.focus.cli import SOCKET_FILE
import i3ipc

if TYPE_CHECKING:
    from i3_scripts.i3 import Con, Connection, ContainerInfo, WindowEvent

MAX_WIN_HISTORY = 50
# How long to wait for a request. A client that sends nothing in time asks for the history.
REQUEST_WAIT = 0.01


class FocusWatcher:
    """
    Keeps the window focus history and serves it on a Unix socket.

    Requests: "next" and "last" move through the history and focus that window. A connection that
    sends nothing gets the history as JSON, most recent window first.
    """

    def __init__(
        self, socket_file: str = SOCKET_FILE, connection: Connection | None = None
    ) -> None:
        """Listen on socket_file and subscribe to the i3 window events."""
        self.i3 = connection if connection is not None else i3.connect()
        self.i3.on(i3ipc.Event.WINDOW_FOCUS, self._on_window_focus)
        self.i3.on(i3ipc.Event.WINDOW_CLOSE, self._on_window_close)
        self.listening_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        Path(socket_file).unlink(missing_ok=True)
        self.listening_socket.bind(socket_file)
        self.listening_socket.listen(2)
        self.window_list: list[int] = []
        self.window_list_lock = threading.RLock()
        self._current_window_in_history = 0

    def run(self) -> None:
        """Start the i3 event loop and the socket server, each in its own thread."""
        for target in (self._launch_i3, self._launch_server):
            threading.Thread(target=target).start()

    def _on_window_focus(self, _i3conn: Connection, event: WindowEvent) -> None:
        window_id = event.container.id
        con = self.i3.get_tree().find_by_id(window_id)
        # The window can close before the tree is fetched.
        if con is None or not self._is_window(con):
            return

        with self.window_list_lock:
            if window_id in self.window_list:
                if self._current_window_in_history == self.window_list.index(window_id):
                    return
                self.window_list.remove(window_id)

            self.window_list.insert(0, window_id)
            self._current_window_in_history = 0
            del self.window_list[MAX_WIN_HISTORY:]

    def _on_window_close(self, _i3conn: Connection, event: WindowEvent) -> None:
        window_id = event.container.id
        with self.window_list_lock:
            if window_id in self.window_list:
                self.window_list.remove(window_id)
                self._current_window_in_history = min(
                    self._current_window_in_history, len(self.window_list) - 1
                )

    def _launch_i3(self) -> None:
        self.i3.main()

    def _launch_server(self) -> None:
        while True:
            self._accept()

    def _accept(self) -> None:
        """Answer one connection."""
        conn, _ = self.listening_socket.accept()
        with conn:
            conn.settimeout(REQUEST_WAIT)
            try:
                request: str | None = conn.recv(4096).decode()
            except TimeoutError:
                request = None
            if request == 'next':
                self.next()
            elif request == 'last':
                self.last()
            elif request is None:
                conn.sendall(json.dumps(self.history()).encode())

    def history(self) -> list[ContainerInfo]:
        """Return the windows of the history that still exist, most recent first."""
        tree = self.i3.get_tree()
        info: list[ContainerInfo] = []
        with self.window_list_lock:
            for window_id in self.window_list:
                con = tree.find_by_id(window_id)
                if con is not None:
                    info.append(
                        {
                            'id': con.id,
                            'window': con.window,
                            'window_title': con.window_title or '',
                            'window_class': con.window_class or '',
                            'window_role': con.window_role or '',
                            'focused': con.focused,
                        }
                    )
        return info

    @staticmethod
    def _is_window(con: Con) -> bool:
        """Return whether con is a leaf container, the kind that holds a window."""
        return not con.nodes and con.type == 'con'

    def _focus(self, window_id: int) -> None:
        """Focus a window from the history, skipping one that has closed since."""
        con = self.i3.get_tree().find_by_id(window_id)
        if con is not None:
            con.command('focus')

    def next(self) -> None:
        """Move to the more recent window of the history and focus it."""
        with self.window_list_lock:
            if not self.window_list:
                return
            self._current_window_in_history = max(self._current_window_in_history - 1, 0)
            self._focus(self.window_list[self._current_window_in_history])

    def last(self) -> None:
        """Move to the older window of the history and focus it."""
        with self.window_list_lock:
            if not self.window_list:
                return
            self._current_window_in_history = min(
                self._current_window_in_history + 1, len(self.window_list) - 1
            )
            self._focus(self.window_list[self._current_window_in_history])


def main() -> None:
    """Run the focus history server."""
    parser = ArgumentParser(prog='focus_history_server', description=__doc__)
    parser.add_argument('--socket-file', default=SOCKET_FILE, help='Socket file path')
    args, _ = parser.parse_known_args()
    FocusWatcher(args.socket_file).run()
