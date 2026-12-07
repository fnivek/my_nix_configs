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
"""The command line wires the parts together."""

from __future__ import annotations

from typing import Any

from lockscreen_power_keys import cli
from lockscreen_power_keys.daemon import Daemon
import pytest


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[Daemon]:
    """
    Record daemons started instead of running them.

    :param monkeypatch: pytest's monkeypatch
    :return: the daemons started
    """
    daemons: list[Daemon] = []

    def run_forever(self: Daemon, **_: Any) -> None:  # noqa: ANN401 (run_forever's options)
        daemons.append(self)

    monkeypatch.setattr(Daemon, 'run_forever', run_forever)
    return daemons


def test_defaults(started: list[Daemon]) -> None:
    """With no options: i3lock, seat0, a 5 second timeout."""
    cli.main([])
    chord = started[0]._chord
    assert chord.timeout == 5.0
    lock_state = chord._is_locked
    assert lock_state._lockers == frozenset({'i3lock'})  # type: ignore[attr-defined]
    assert lock_state._seat == 'seat0'  # type: ignore[attr-defined]


def test_options(started: list[Daemon]) -> None:
    """Each option reaches the daemon, and --locker repeats."""
    cli.main(
        ['--locker', 'i3lock', '--locker', 'xsecurelock', '--seat', 'seat1', '--timeout', '3']
    )
    chord = started[0]._chord
    assert chord.timeout == 3.0
    lock_state = chord._is_locked
    lockers = lock_state._lockers  # type: ignore[attr-defined]
    assert lockers == frozenset({'i3lock', 'xsecurelock'})
    assert lock_state._seat == 'seat1'  # type: ignore[attr-defined]
