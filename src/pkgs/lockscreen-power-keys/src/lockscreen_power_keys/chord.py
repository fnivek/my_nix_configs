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
The key chord: Super+Z, then r, s or Shift+s, the same keys as i3's system mode.

The chord only arms while the screen is locked. Unlocked, i3's own system mode handles these keys,
so acting here too would suspend or reboot twice.
"""

from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from evdev import ecodes

if TYPE_CHECKING:
    from collections.abc import Callable

# Key event values from the kernel: release, press, autorepeat.
KEY_UP = 0
KEY_DOWN = 1

SUPER = frozenset({ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA})
SHIFT = frozenset({ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT})
MODIFIERS = (
    SUPER
    | SHIFT
    | {ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL, ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT}
)


class Action(enum.Enum):
    """
    What the chord asks for.

    The value is the systemctl verb.
    """

    SUSPEND = 'suspend'
    REBOOT = 'reboot'
    POWEROFF = 'poweroff'


class Chord:
    """
    Recognizes Super+Z followed by r, s or Shift+s, from key events of every keyboard.

    :ivar timeout: seconds after Super+Z during which the second key counts
    """

    def __init__(self, is_locked: Callable[[], bool], timeout: float = 5.0) -> None:
        """
        Create a chord that arms only while ``is_locked()`` is true.

        :param is_locked: whether the screen is locked now
        :param timeout: seconds after Super+Z during which the second key counts
        """
        self._is_locked = is_locked
        self.timeout = timeout
        self._held: dict[str, set[int]] = {}
        self._armed_at: float | None = None

    def forget(self, device: str) -> None:
        """
        Drop the held keys of a keyboard that went away.

        :param device: the keyboard's device path
        """
        self._held.pop(device, None)

    def feed(self, device: str, code: int, value: int, now: float) -> Action | None:
        """
        Take one key event and return the action it completes, if any.

        :param device: the keyboard's device path
        :param code: the key code (``evdev.ecodes.KEY_*``)
        :param value: 0 released, 1 pressed, 2 autorepeat
        :param now: a monotonic time in seconds
        :return: the action to take, or None
        """
        held = self._held.setdefault(device, set())
        if value == KEY_UP:
            held.discard(code)
        elif value == KEY_DOWN:
            held.add(code)
            if code not in MODIFIERS:
                return self._press(code, now)
        return None

    def _press(self, code: int, now: float) -> Action | None:
        armed_at, self._armed_at = self._armed_at, None
        pressed = set().union(*self._held.values())
        if code == ecodes.KEY_Z and pressed & SUPER:
            # Checked when the chord starts, before i3's own `s` binding can start i3lock.
            if self._is_locked():
                self._armed_at = now
            return None
        if armed_at is None or now - armed_at > self.timeout:
            return None
        action = self._action(code, shifted=bool(pressed & SHIFT))
        if action is not None and not self._is_locked():
            return None
        return action

    @staticmethod
    def _action(code: int, *, shifted: bool) -> Action | None:
        if code == ecodes.KEY_S:
            return Action.POWEROFF if shifted else Action.SUSPEND
        if code == ecodes.KEY_R and not shifted:
            return Action.REBOOT
        return None
