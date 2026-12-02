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
"""Client for the focus history server's Unix socket."""

from __future__ import annotations

import json
import socket
from typing import cast, TYPE_CHECKING

if TYPE_CHECKING:
    from i3_scripts.i3 import ContainerInfo

# Seconds to wait for the server. A stuck server then raises TimeoutError instead of freezing the
# keybinding that ran the client.
TIMEOUT = 5.0


class Sockets:
    """Sends requests to the focus history server, one connection per request."""

    def __init__(self, socket_file: str, timeout: float = TIMEOUT) -> None:
        """Talk to the server listening on socket_file."""
        self._socket_file = socket_file
        self._timeout = timeout

    def _connect(self) -> socket.socket:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(self._timeout)
        client.connect(self._socket_file)
        return client

    def get_containers_history(self) -> list[ContainerInfo]:
        """Return the focus history, most recent window first."""
        with self._connect() as client:
            # The server closes the connection after the reply, which can exceed one recv().
            chunks = []
            while chunk := client.recv(4096):
                chunks.append(chunk)
        return cast('list[ContainerInfo]', json.loads(b''.join(chunks).decode()))

    def _send_cmd(self, cmd: bytes) -> None:
        with self._connect() as client:
            client.sendall(cmd)

    def next(self) -> None:
        """Ask the server to focus the more recent window in the history."""
        self._send_cmd(b'next')

    def last(self) -> None:
        """Ask the server to focus the older window in the history."""
        self._send_cmd(b'last')
