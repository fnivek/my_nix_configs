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
"""The parts of the i3ipc API these scripts use, with types. i3ipc ships no type information."""

from __future__ import annotations

from typing import cast, Protocol, TYPE_CHECKING, TypedDict

import i3ipc

if TYPE_CHECKING:
    from collections.abc import Callable


class Con(Protocol):
    """A node of the i3 layout tree."""

    id: int
    type: str
    nodes: list[Con]
    focused: bool
    window: int | None
    window_title: str | None
    window_class: str | None
    window_role: str | None

    def command(self, payload: str) -> object:
        """Run an i3 command on this node, such as `focus`."""


class Tree(Con, Protocol):
    """The root of the layout tree."""

    def find_by_id(self, con_id: int) -> Con | None:
        """Return the node with this id, or None when it no longer exists."""


class Workspace(Protocol):
    """One reply entry of `get_workspaces`."""

    name: str
    num: int
    focused: bool


class Connection(Protocol):
    """A connection to the i3 IPC socket."""

    def get_tree(self) -> Tree:
        """Return the current layout tree."""

    def get_workspaces(self) -> list[Workspace]:
        """Return every workspace."""

    def command(self, payload: str) -> object:
        """Run an i3 command."""

    def on(self, event: object, handler: Callable[[Connection, WindowEvent], None]) -> None:
        """Call handler for every event of this type."""

    def main(self) -> None:
        """Dispatch events until the connection closes."""


class WindowEvent(Protocol):
    """A window event: the container is the window it is about."""

    container: Con


class ContainerInfo(TypedDict):
    """One window of the focus history, as the history server sends it."""

    id: int
    window: int | None
    window_title: str
    window_class: str
    window_role: str
    focused: bool


def connect() -> Connection:
    """Connect to the i3 of this session."""
    return cast('Connection', i3ipc.Connection())
