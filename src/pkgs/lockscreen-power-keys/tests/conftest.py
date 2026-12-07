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
"""Shared fakes. Only the outside world (input devices, logind, the clock) is faked."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import TYPE_CHECKING

from evdev import ecodes
import pytest

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

    from lockscreen_power_keys.chord import Action

KEYBOARD_KEYS = [
    ecodes.KEY_LEFTMETA,
    ecodes.KEY_LEFTSHIFT,
    ecodes.KEY_Z,
    ecodes.KEY_R,
    ecodes.KEY_S,
]


@dataclass
class FakeEvent:
    """An input event."""

    type: int
    code: int
    value: int


@dataclass
class FakeKeyboard:
    """A keyboard backed by a pipe, so selectors can wait on it."""

    name: str = 'Fake keyboard'
    keys: list[int] = field(default_factory=lambda: list(KEYBOARD_KEYS))
    pending: list[FakeEvent] = field(default_factory=list)
    gone: bool = False
    empty: bool = False
    closed: bool = False

    def __post_init__(self) -> None:
        """Open the pipe."""
        self._read_fd, self._write_fd = os.pipe()
        os.set_blocking(self._read_fd, False)

    def fileno(self) -> int:
        """Return the pipe's read end."""
        return self._read_fd

    def capabilities(self) -> dict[int, list[int]]:
        """Return the keys it has."""
        return {ecodes.EV_SYN: [0], ecodes.EV_KEY: self.keys}

    def type(self, *events: tuple[int, int]) -> None:
        """
        Queue key events and make the device readable.

        :param events: (code, value) pairs
        """
        self.pending.extend(FakeEvent(ecodes.EV_KEY, code, value) for code, value in events)
        os.write(self._write_fd, b'x')

    def wake_empty(self) -> None:
        """Make the device readable with nothing to read, as evdev can be."""
        self.empty = True
        os.write(self._write_fd, b'x')

    def unplug(self) -> None:
        """Make the next read fail as a removed device does."""
        self.gone = True
        os.write(self._write_fd, b'x')

    def read(self) -> Iterator[FakeEvent]:
        """
        Return the queued events.

        :return: the events
        :raises OSError: the device was unplugged
        :raises BlockingIOError: nothing to read
        """
        if self.gone:
            raise OSError(19, 'No such device')
        os.read(self._read_fd, 4096)
        if self.empty:
            self.empty = False
            raise BlockingIOError(11, 'Resource temporarily unavailable')
        events, self.pending = self.pending, []
        return iter([FakeEvent(ecodes.EV_SYN, 0, 0), *events])

    def close(self) -> None:
        """Close the pipe."""
        if not self.closed:
            os.close(self._read_fd)
            os.close(self._write_fd)
        self.closed = True


@dataclass
class Devices:
    """A fake /dev/input and /sys/class/input with devices in them."""

    root: Path
    opened: dict[str, FakeKeyboard] = field(default_factory=dict)
    unreadable: set[str] = field(default_factory=set)

    @property
    def dev_input(self) -> Path:
        """The fake /dev/input."""
        return self.root / 'dev'

    @property
    def sys_class(self) -> Path:
        """The fake /sys/class/input."""
        return self.root / 'class'

    def add(self, name: str, keyboard: FakeKeyboard, *, sys_path: str) -> str:
        """
        Plug in a device.

        :param name: eventN
        :param keyboard: what opening it returns
        :param sys_path: where its sysfs device lives, under the fake /sys
        :return: its /dev/input path
        """
        self.dev_input.mkdir(exist_ok=True)
        (self.dev_input / name).touch()
        target = self.root / 'sys' / sys_path.strip('/')
        target.mkdir(parents=True, exist_ok=True)
        (self.sys_class / name).mkdir(parents=True, exist_ok=True)
        (self.sys_class / name / 'device').symlink_to(target)
        path = str(self.dev_input / name)
        self.opened[path] = keyboard
        return path

    def remove(self, name: str) -> None:
        """
        Unplug a device.

        :param name: eventN
        """
        (self.dev_input / name).unlink()

    def open(self, path: str) -> FakeKeyboard:
        """
        Open a device like evdev.InputDevice.

        :param path: its /dev/input path
        :return: the device
        :raises PermissionError: the device is not readable yet
        """
        if path in self.unreadable:
            raise PermissionError(13, 'Permission denied')
        return self.opened[path]


@pytest.fixture
def devices(tmp_path: Path) -> Iterable[Devices]:
    """
    Provide an empty fake device tree.

    :param tmp_path: pytest's temporary folder
    :return: the device tree, whose pipes are closed afterwards
    """
    tree = Devices(tmp_path)
    yield tree
    for keyboard in tree.opened.values():
        keyboard.close()


class Recorder:
    """Records the actions the daemon runs."""

    def __init__(self) -> None:
        """Start with none."""
        self.actions: list[Action] = []

    def __call__(self, action: Action) -> None:
        """
        Record one action.

        :param action: the action
        """
        self.actions.append(action)
