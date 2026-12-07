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
"""Command line: run the daemon."""

from __future__ import annotations

import argparse
import logging
from typing import TYPE_CHECKING

from evdev import InputDevice
from lockscreen_power_keys.chord import Chord
from lockscreen_power_keys.daemon import Daemon, systemctl
from lockscreen_power_keys.lock_state import LockState

if TYPE_CHECKING:
    from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    """
    Run until stopped.

    :param argv: the arguments, without the program name (the real ones when None)
    """
    parser = argparse.ArgumentParser(
        prog='lockscreen-power-keys',
        description=(
            'While the screen is locked, Super+Z then r reboots, s suspends and Shift+s powers '
            'off. Reads every physical keyboard, so it needs read access to /dev/input.'
        ),
    )
    parser.add_argument(
        '--locker',
        action='append',
        help='process name of a screen locker; repeat for more (default: i3lock)',
    )
    parser.add_argument('--seat', default='seat0', help='logind seat (default: seat0)')
    parser.add_argument(
        '--timeout',
        type=float,
        default=5.0,
        help='seconds after Super+Z to press the second key (default: 5)',
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    lock_state = LockState(args.locker or ['i3lock'], seat=args.seat)
    daemon = Daemon(Chord(lock_state, args.timeout), act=systemctl, opener=InputDevice)
    daemon.run_forever()
