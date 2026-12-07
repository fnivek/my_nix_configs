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
"""The lock check: logind's view of the seat, and the lockers running."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

from lockscreen_power_keys.lock_state import LockState, parse_properties, run
import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

UID = os.getuid()


class Logind:
    """Answers loginctl like a seat with one session."""

    def __init__(self, active: str = '2', props: str = '') -> None:
        """
        Set up the seat.

        :param active: the active session id, empty for none
        :param props: what show-session prints
        """
        self.active = active
        self.props = props
        self.calls: list[list[str]] = []

    def __call__(self, args: Sequence[str]) -> str:
        """
        Answer one loginctl call.

        :param args: the command
        :return: its output
        """
        self.calls.append(list(args))
        if args[1] == 'show-seat':
            return f'{self.active}\n'
        return self.props


def session(cls: str = 'user', locked_hint: str = 'no', user: int = UID) -> str:
    """
    Build show-session output.

    :param cls: the session class
    :param locked_hint: logind's LockedHint
    :param user: the session's uid
    :return: the output
    """
    return f'Class={cls}\nLockedHint={locked_hint}\nUser={user}\n'


def fake_proc(root: Path, processes: dict[int, str]) -> Path:
    """
    Make a /proc with processes owned by the test's user.

    :param root: where to make it
    :param processes: name by pid
    :return: the fake /proc
    """
    proc = root / 'proc'
    proc.mkdir()
    (proc / 'self').mkdir()
    (proc / 'meminfo').write_text('')
    for pid, name in processes.items():
        (proc / str(pid)).mkdir()
        (proc / str(pid) / 'comm').write_text(f'{name}\n')
    return proc


def test_parse_properties() -> None:
    """Parse loginctl Key=Value lines, where a value may hold =."""
    assert parse_properties('Class=user\nUser=1000\nnoise\nName=a=b\n') == {
        'Class': 'user',
        'User': '1000',
        'Name': 'a=b',
    }


def test_run_returns_output() -> None:
    """The runner returns the command output."""
    assert run(['echo', 'hello']) == 'hello\n'


def test_run_raises_on_failure() -> None:
    """The runner raises when the command fails."""
    with pytest.raises(subprocess.CalledProcessError):
        run(['false'])


def test_asks_logind_about_the_seat(tmp_path: Path) -> None:
    """The seat given is asked for its active session, then that session."""
    logind = Logind(props=session())
    LockState(['i3lock'], seat='seat1', runner=logind, proc=fake_proc(tmp_path, {}))()
    assert logind.calls[0] == [
        'loginctl',
        'show-seat',
        'seat1',
        '--property=ActiveSession',
        '--value',
    ]
    assert logind.calls[1][:3] == ['loginctl', 'show-session', '2']


def test_no_active_session_is_locked(tmp_path: Path) -> None:
    """With no active session on the seat, nobody is using it."""
    logind = Logind(active='')
    assert LockState(['i3lock'], runner=logind, proc=fake_proc(tmp_path, {}))()


@pytest.mark.parametrize('cls', ['greeter', 'lock-screen'])
def test_greeter_is_locked(tmp_path: Path, cls: str) -> None:
    """A greeter or lock screen session counts as locked."""
    logind = Logind(props=session(cls=cls))
    assert LockState(['i3lock'], runner=logind, proc=fake_proc(tmp_path, {}))()


def test_locked_hint_is_locked(tmp_path: Path) -> None:
    """The logind LockedHint counts as locked."""
    logind = Logind(props=session(locked_hint='yes'))
    assert LockState(['i3lock'], runner=logind, proc=fake_proc(tmp_path, {}))()


def test_desktop_without_locker_is_unlocked(tmp_path: Path) -> None:
    """A user session with no locker running is unlocked."""
    logind = Logind(props=session())
    proc = fake_proc(tmp_path, {10: 'i3', 11: 'bash'})
    assert not LockState(['i3lock'], runner=logind, proc=proc)()


def test_users_locker_is_locked(tmp_path: Path) -> None:
    """i3lock running as the session user counts as locked."""
    logind = Logind(props=session())
    proc = fake_proc(tmp_path, {10: 'i3', 12: 'i3lock'})
    assert LockState(['i3lock'], runner=logind, proc=proc)()


def test_another_users_locker_does_not_count(tmp_path: Path) -> None:
    """A locker of another user does not lock this session."""
    logind = Logind(props=session(user=UID + 1))
    proc = fake_proc(tmp_path, {12: 'i3lock'})
    assert not LockState(['i3lock'], runner=logind, proc=proc)()


def test_process_that_ends_while_looking_is_skipped(tmp_path: Path) -> None:
    """A process that exits during the scan is skipped."""
    logind = Logind(props=session())
    proc = fake_proc(tmp_path, {10: 'i3'})
    (proc / '11').mkdir()  # no comm: it ended
    assert not LockState(['i3lock'], runner=logind, proc=proc)()


def test_real_proc_has_no_locker_for_this_test() -> None:
    """The real /proc is read without error."""
    logind = Logind(props=session())
    assert not LockState(['no-such-locker-name'], runner=logind)()


def failing(args: Sequence[str]) -> str:
    """
    Fail like loginctl without logind.

    :param args: the command
    :raises subprocess.CalledProcessError: always
    """
    raise subprocess.CalledProcessError(1, list(args))


def test_loginctl_failure_is_unlocked(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A logind failure reads as unlocked, so the chord stays off."""
    assert not LockState(['i3lock'], runner=failing, proc=fake_proc(tmp_path, {}))()
    assert 'treating the screen as unlocked' in caplog.text


def test_missing_user_is_unlocked(tmp_path: Path) -> None:
    """A session without a User reads as unlocked."""
    logind = Logind(props='Class=user\n')
    assert not LockState(['i3lock'], runner=logind, proc=fake_proc(tmp_path, {12: 'i3lock'}))()
