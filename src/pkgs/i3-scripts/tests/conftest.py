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
"""Fakes for the i3 connection, shared by the tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tempfile
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from i3_scripts.i3 import Con, Connection, ContainerInfo, WindowEvent, Workspace


@dataclass
class FakeCon:
    """A window, or another layout node when it has nodes or another type."""

    id: int
    type: str = 'con'
    nodes: list[Con] = field(default_factory=list)
    focused: bool = False
    window: int | None = None
    window_title: str | None = 'title'
    window_class: str | None = 'XTerm'
    window_role: str | None = None
    commands: list[str] = field(default_factory=list)

    def command(self, payload: str) -> object:
        """Record the command."""
        self.commands.append(payload)
        return None


@dataclass
class FakeTree(FakeCon):
    """A tree holding the given windows."""

    windows: dict[int, FakeCon] = field(default_factory=dict)

    def find_by_id(self, con_id: int) -> Con | None:
        """Return the window, or None when it is not in the tree."""
        return self.windows.get(con_id)


@dataclass
class FakeWorkspace:
    """A get_workspaces entry."""

    name: str
    num: int
    focused: bool = False


@dataclass
class FakeEvent:
    """A window event."""

    container: Con


@dataclass
class FakeConnection:
    """An i3 connection with a fixed tree and workspaces, recording commands and handlers."""

    tree: FakeTree = field(default_factory=lambda: FakeTree(id=0, type='root'))
    workspaces: list[Workspace] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    handlers: dict[object, Callable[[Connection, WindowEvent], None]] = field(default_factory=dict)
    ran_main: bool = False

    def add_window(self, con_id: int, **kwargs: object) -> FakeCon:
        """Put a window in the tree."""
        con = FakeCon(id=con_id, **kwargs)  # type: ignore[arg-type]
        self.tree.windows[con_id] = con
        return con

    def get_tree(self) -> FakeTree:
        """Return the tree."""
        return self.tree

    def get_workspaces(self) -> list[Workspace]:
        """Return the workspaces."""
        return self.workspaces

    def command(self, payload: str) -> object:
        """Record the command."""
        self.commands.append(payload)
        return None

    def on(self, event: object, handler: Callable[[Connection, WindowEvent], None]) -> None:
        """Record the handler."""
        self.handlers[event] = handler

    def main(self) -> None:
        """Record that the event loop ran."""
        self.ran_main = True


def info(
    con_id: int,
    window_class: str = 'XTerm',
    window_title: str = 'title',
    *,
    focused: bool = False,
    window_role: str = '',
) -> ContainerInfo:
    """Return one window of the focus history."""
    return {
        'id': con_id,
        'window': con_id,
        'window_title': window_title,
        'window_class': window_class,
        'window_role': window_role,
        'focused': focused,
    }


@pytest.fixture
def socket_dir() -> Iterator[Path]:
    """Yield a short directory for Unix sockets, whose paths are limited to about 100 bytes."""
    with tempfile.TemporaryDirectory(prefix='i3t') as path:
        yield Path(path)


@pytest.fixture
def connection() -> FakeConnection:
    """Return a fresh fake i3 connection."""
    return FakeConnection()
