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
Watch every physical keyboard and run what a completed chord asks for.

Keys are read from the kernel (evdev), below X, so they arrive while i3lock holds the X keyboard
grab and when no monitor works. Keyboards made by software (uinput) are ignored, so a program
cannot press the keys. Key codes are never logged or kept, only the held modifiers and the chord's
state.
"""

from __future__ import annotations

import contextlib
import logging
from pathlib import Path
import selectors
import subprocess
import time
from typing import Protocol, TYPE_CHECKING

from evdev import ecodes

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from lockscreen_power_keys.chord import Action, Chord

log = logging.getLogger(__name__)

# Keys a keyboard must have to be watched: the chord's own.
CHORD_KEYS = frozenset({ecodes.KEY_LEFTMETA, ecodes.KEY_Z, ecodes.KEY_R, ecodes.KEY_S})


class Event(Protocol):
    """One input event, as evdev.InputEvent gives it."""

    type: int
    code: int
    value: int


class Keyboard(Protocol):
    """The part of evdev.InputDevice the daemon uses."""

    @property
    def name(self) -> str:
        """The device's name."""

    def fileno(self) -> int:
        """Return the file descriptor to wait on."""

    def capabilities(self) -> dict[int, list[int]]:
        """Return the event types and codes the device can send."""

    def read(self) -> Iterable[Event]:
        """Return the pending events."""

    def close(self) -> None:
        """Close the device."""


def is_software(event_path: str, sys_class: Path) -> bool:
    """
    Tell whether an input device was made by software (uinput).

    uinput devices live under /sys/devices/virtual/input, which a program cannot change.
    Bluetooth keyboards (uhid) live elsewhere and are kept.

    :param event_path: /dev/input/eventN
    :param sys_class: /sys/class/input
    :return: True for a software device
    """
    device = (sys_class / Path(event_path).name / 'device').resolve()
    return '/devices/virtual/input/' in f'{device}/'


def is_keyboard(device: Keyboard) -> bool:
    """
    Tell whether a device can type the chord.

    :param device: an open input device
    :return: True when it has Super, Z, R and S
    """
    return set(device.capabilities().get(ecodes.EV_KEY, [])) >= CHORD_KEYS


def systemctl(action: Action) -> None:
    """
    Ask systemd (logind) to suspend, reboot or power off.

    :param action: what to do
    """
    log.info('Lock screen keys: %s', action.value)
    result = subprocess.run(  # noqa: S603 (fixed systemctl arguments, no shell)
        ['systemctl', action.value],  # noqa: S607 (the host's systemd, from the unit's PATH)
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        log.error('systemctl %s failed: %s', action.value, result.stderr.strip())


class Daemon:
    """Watches the keyboards and feeds their key events to the chord."""

    def __init__(  # noqa: PLR0913 (each collaborator is replaced in tests)
        self,
        chord: Chord,
        *,
        act: Callable[[Action], None],
        opener: Callable[[str], Keyboard],
        dev_input: Path = Path('/dev/input'),
        sys_class: Path = Path('/sys/class/input'),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """
        Create a daemon. Nothing is opened until scan().

        :param chord: recognizes the chord
        :param act: runs a completed chord's action
        :param opener: opens a device path (evdev.InputDevice)
        :param dev_input: where the event devices are
        :param sys_class: the input class in sysfs
        :param clock: a monotonic clock in seconds
        """
        self._chord = chord
        self._act = act
        self._open = opener
        self._dev_input = dev_input
        self._sys_class = sys_class
        self._clock = clock
        self._selector = selectors.DefaultSelector()
        self._keyboards: dict[str, Keyboard] = {}
        # Devices checked and not watched, so they are not opened again on every scan.
        self._skipped: set[str] = set()

    @property
    def watched(self) -> list[str]:
        """The device paths being watched."""
        return sorted(self._keyboards)

    def scan(self) -> None:
        """Start watching new keyboards and stop watching those that went away."""
        present = {str(path) for path in self._dev_input.glob('event*')}
        for path in sorted(present - self._keyboards.keys() - self._skipped):
            self._add(path)
        self._skipped &= present
        for path in sorted(self._keyboards.keys() - present):
            self._remove(path)

    def step(self, timeout: float) -> None:
        """
        Wait for key events and handle them.

        :param timeout: the longest wait, in seconds
        """
        for key, _ in self._selector.select(timeout):
            path: str = key.data
            try:
                events = list(self._keyboards[path].read())
            except BlockingIOError:
                continue
            except OSError:
                log.info('Keyboard %s went away', path)
                self._remove(path)
                continue
            for event in events:
                if event.type != ecodes.EV_KEY:
                    continue
                action = self._chord.feed(path, event.code, event.value, self._clock())
                if action is not None:
                    self._act(action)

    def run_forever(self, rescan: float = 2.0) -> None:
        """
        Watch the keyboards until stopped, rescanning for new ones.

        :param rescan: seconds between scans for new keyboards
        """
        while True:
            self.scan()
            self.step(rescan)

    def _add(self, path: str) -> None:
        if is_software(path, self._sys_class):
            log.info('Ignoring software input device %s', path)
            self._skipped.add(path)
            return
        try:
            device = self._open(path)
        except OSError:
            # Not readable yet (udev may still be setting it up), so try again next scan.
            return
        if not is_keyboard(device):
            device.close()
            self._skipped.add(path)
            return
        self._keyboards[path] = device
        self._selector.register(device, selectors.EVENT_READ, path)
        log.info('Watching keyboard %s (%s)', device.name, path)

    def _remove(self, path: str) -> None:
        device = self._keyboards.pop(path)
        self._selector.unregister(device)
        with contextlib.suppress(OSError):
            device.close()
        self._chord.forget(path)
