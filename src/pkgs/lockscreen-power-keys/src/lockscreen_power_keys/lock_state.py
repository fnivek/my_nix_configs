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
Whether the screen in front of the keyboard is locked, from logind and the running lockers.

Locked means nobody is using the seat unlocked: a greeter or lock screen is showing, no session is
active, logind's LockedHint is set, or a screen locker (i3lock) runs as the active session's user.
Any error reads as unlocked, so a failure never turns the chord on.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
import logging
from pathlib import Path
import subprocess

log = logging.getLogger(__name__)

Runner = Callable[[Sequence[str]], str]

# Session classes that show a login or unlock prompt instead of a desktop.
PROMPT_CLASSES = frozenset({'greeter', 'lock-screen'})


def run(args: Sequence[str]) -> str:
    """
    Run a command and return its output.

    :param args: the command and its arguments, never through a shell
    :return: standard output
    :raises subprocess.CalledProcessError: the command failed
    """
    return subprocess.run(  # noqa: S603 (fixed loginctl arguments, no shell)
        list(args), capture_output=True, text=True, check=True, timeout=5
    ).stdout


def parse_properties(text: str) -> dict[str, str]:
    """
    Parse loginctl's ``Key=Value`` lines.

    :param text: loginctl show-session output
    :return: the properties by name
    """
    pairs = (line.partition('=') for line in text.splitlines() if '=' in line)
    return {key: value for key, _, value in pairs}


class LockState:
    """Answers whether the seat is locked, each time it is called."""

    def __init__(
        self,
        lockers: Collection[str],
        seat: str = 'seat0',
        runner: Runner = run,
        proc: Path = Path('/proc'),
    ) -> None:
        """
        Create a lock check for one seat.

        :param lockers: process names of screen lockers, as in /proc/<pid>/comm
        :param seat: the logind seat the keyboards belong to
        :param runner: runs loginctl (replaced in tests)
        :param proc: the proc file system (replaced in tests)
        """
        self._lockers = frozenset(lockers)
        self._seat = seat
        self._run = runner
        self._proc = proc

    def __call__(self) -> bool:
        """
        Check the seat now.

        :return: True when the seat is locked
        """
        try:
            return self._locked()
        except (KeyError, OSError, ValueError, subprocess.SubprocessError):
            log.exception('Could not read the lock state, treating the screen as unlocked')
            return False

    def _locked(self) -> bool:
        session = self._run(
            ['loginctl', 'show-seat', self._seat, '--property=ActiveSession', '--value']
        ).strip()
        if not session:
            return True
        props = parse_properties(
            self._run(
                [
                    'loginctl',
                    'show-session',
                    session,
                    '--property=Class',
                    '--property=LockedHint',
                    '--property=User',
                ]
            )
        )
        if props.get('Class') in PROMPT_CLASSES or props.get('LockedHint') == 'yes':
            return True
        return self._locker_running(int(props['User']))

    def _locker_running(self, uid: int) -> bool:
        for entry in self._proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                if entry.stat().st_uid != uid:
                    continue
                name = (entry / 'comm').read_text().strip()
            except OSError:
                # The process ended while we looked.
                continue
            if name in self._lockers:
                return True
        return False
