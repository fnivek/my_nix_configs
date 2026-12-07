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
"""The daemon: which devices it watches, and the chord end to end through them."""

from __future__ import annotations

import logging
import subprocess
from typing import Any

from evdev import ecodes
from lockscreen_power_keys import daemon as daemon_module
from lockscreen_power_keys.chord import Action, Chord
from lockscreen_power_keys.daemon import Daemon, systemctl
import pytest
from tests.conftest import Devices, FakeKeyboard, Recorder

USB = 'devices/pci0000:00/0000:00:14.0/usb1/1-1/1-1:1.0/0003:046D:C31C.0001/input/input5'
BLUETOOTH = 'devices/virtual/misc/uhid/0005:046D:B342.0002/input/input9'
UINPUT = 'devices/virtual/input/input12'
DOWN, UP = 1, 0


def make(devices: Devices, recorder: Recorder, *, locked: bool = True) -> Daemon:
    """
    Build a daemon on the fake device tree.

    :param devices: the fake tree
    :param recorder: records actions
    :param locked: what the lock check answers
    :return: the daemon
    """
    return Daemon(
        Chord(lambda: locked),
        act=recorder,
        opener=devices.open,
        dev_input=devices.dev_input,
        sys_class=devices.sys_class,
        clock=lambda: 0.0,
    )


def chord_keys(keyboard: FakeKeyboard, key: int = ecodes.KEY_S) -> None:
    """
    Type Super+Z, then a key.

    :param keyboard: the keyboard to type on
    :param key: the second key
    """
    keyboard.type(
        (ecodes.KEY_LEFTMETA, DOWN),
        (ecodes.KEY_Z, DOWN),
        (ecodes.KEY_Z, UP),
        (ecodes.KEY_LEFTMETA, UP),
        (key, DOWN),
        (key, UP),
    )


def test_watches_usb_and_bluetooth_keyboards(devices: Devices) -> None:
    """USB and Bluetooth (uhid) keyboards are watched."""
    usb = devices.add('event3', FakeKeyboard(), sys_path=USB)
    bt = devices.add('event9', FakeKeyboard(), sys_path=BLUETOOTH)
    daemon = make(devices, Recorder())
    daemon.scan()
    assert daemon.watched == sorted([usb, bt])


def test_ignores_software_keyboards(devices: Devices, caplog: pytest.LogCaptureFixture) -> None:
    """A uinput keyboard is not watched, so its chord does nothing."""
    caplog.set_level(logging.INFO)
    fake = FakeKeyboard()
    path = devices.add('event12', fake, sys_path=UINPUT)
    recorder = Recorder()
    daemon = make(devices, recorder)
    daemon.scan()
    chord_keys(fake)
    daemon.step(0)
    assert daemon.watched == []
    assert recorder.actions == []
    assert f'Ignoring software input device {path}' in caplog.text


def test_ignores_devices_without_the_chord_keys(devices: Devices) -> None:
    """Devices without the chord keys are closed and not opened again."""
    mouse = FakeKeyboard(keys=[ecodes.BTN_LEFT])
    devices.add('event4', mouse, sys_path=USB)
    daemon = make(devices, Recorder())
    daemon.scan()
    daemon.scan()
    assert daemon.watched == []
    assert mouse.closed


def test_retries_a_device_not_readable_yet(devices: Devices) -> None:
    """A device not readable yet is tried again on the next scan."""
    path = devices.add('event3', FakeKeyboard(), sys_path=USB)
    devices.unreadable.add(path)
    daemon = make(devices, Recorder())
    daemon.scan()
    assert daemon.watched == []
    devices.unreadable.clear()
    daemon.scan()
    assert daemon.watched == [path]


@pytest.mark.parametrize(
    ('key', 'expected'), [(ecodes.KEY_S, Action.SUSPEND), (ecodes.KEY_R, Action.REBOOT)]
)
def test_locked_chord_runs_the_action(devices: Devices, key: int, expected: Action) -> None:
    """A locked chord typed on a keyboard runs its action."""
    keyboard = FakeKeyboard()
    devices.add('event3', keyboard, sys_path=USB)
    recorder = Recorder()
    daemon = make(devices, recorder)
    daemon.scan()
    chord_keys(keyboard, key)
    daemon.step(0)
    assert recorder.actions == [expected]


def test_unlocked_chord_does_nothing(devices: Devices) -> None:
    """Unlocked, the chord typed on a keyboard runs nothing."""
    keyboard = FakeKeyboard()
    devices.add('event3', keyboard, sys_path=USB)
    recorder = Recorder()
    daemon = make(devices, recorder, locked=False)
    daemon.scan()
    chord_keys(keyboard)
    daemon.step(0)
    assert recorder.actions == []


def test_nothing_to_read_is_not_an_unplug(devices: Devices) -> None:
    """A wakeup with nothing to read keeps the keyboard."""
    keyboard = FakeKeyboard()
    path = devices.add('event3', keyboard, sys_path=USB)
    daemon = make(devices, Recorder())
    daemon.scan()
    keyboard.wake_empty()
    daemon.step(0)
    assert daemon.watched == [path]


def test_read_error_drops_the_keyboard(devices: Devices) -> None:
    """A read error (unplugged) drops and closes the keyboard."""
    keyboard = FakeKeyboard()
    devices.add('event3', keyboard, sys_path=USB)
    daemon = make(devices, Recorder())
    daemon.scan()
    keyboard.unplug()
    daemon.step(0)
    assert daemon.watched == []
    assert keyboard.closed


def test_removed_node_drops_the_keyboard(devices: Devices) -> None:
    """A device node that disappears is dropped on the next scan."""
    keyboard = FakeKeyboard()
    devices.add('event3', keyboard, sys_path=USB)
    daemon = make(devices, Recorder())
    daemon.scan()
    devices.remove('event3')
    daemon.scan()
    assert daemon.watched == []


def test_run_forever_scans_then_waits(devices: Devices, monkeypatch: pytest.MonkeyPatch) -> None:
    """run_forever alternates scans and waits of the rescan period."""
    daemon = make(devices, Recorder())
    steps: list[float] = []

    def step(timeout: float) -> None:
        steps.append(timeout)
        if len(steps) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(daemon, 'step', step)
    with pytest.raises(KeyboardInterrupt):
        daemon.run_forever(rescan=1.5)
    assert steps == [1.5, 1.5]


def test_never_logs_key_codes(devices: Devices, caplog: pytest.LogCaptureFixture) -> None:
    """Typed keys never reach the log."""
    caplog.set_level(logging.DEBUG)
    keyboard = FakeKeyboard()
    devices.add('event3', keyboard, sys_path=USB)
    daemon = make(devices, Recorder())
    daemon.scan()
    keyboard.type((ecodes.KEY_H, DOWN), (ecodes.KEY_U, DOWN), (ecodes.KEY_N, DOWN))
    chord_keys(keyboard)
    daemon.step(0)
    for record in caplog.records:
        assert 'KEY_' not in record.getMessage()
        assert str(ecodes.KEY_H) not in record.getMessage().split()


class Completed:
    """A finished systemctl."""

    def __init__(self, returncode: int, stderr: str = '') -> None:
        """
        Set the result.

        :param returncode: the exit status
        :param stderr: its error output
        """
        self.returncode = returncode
        self.stderr = stderr


def test_systemctl_runs_the_verb(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Each action runs systemctl with its verb, and is logged."""
    """Each action runs systemctl with its verb, and is logged."""
    caplog.set_level(logging.INFO)
    calls: list[list[str]] = []

    def fake_run(args: list[str], **_: Any) -> Completed:  # noqa: ANN401 (subprocess.run's kwargs)
        calls.append(args)
        return Completed(0)

    monkeypatch.setattr(subprocess, 'run', fake_run)
    systemctl(Action.POWEROFF)
    assert calls == [['systemctl', 'poweroff']]
    assert 'Lock screen keys: poweroff' in caplog.text


def test_systemctl_failure_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed systemctl (polkit denied) is logged with its error."""
    """A failed systemctl (polkit denied) is logged with its error."""
    monkeypatch.setattr(
        subprocess,
        'run',
        lambda *_, **__: Completed(1, 'Access denied\n'),
    )
    systemctl(Action.SUSPEND)
    assert 'systemctl suspend failed: Access denied' in caplog.text


def test_module_logger_name() -> None:
    """The daemon logs under its module name."""
    assert daemon_module.log.name == 'lockscreen_power_keys.daemon'
