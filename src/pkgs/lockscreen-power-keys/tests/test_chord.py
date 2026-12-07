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
"""The chord: which key sequences act, and when."""

from __future__ import annotations

from evdev import ecodes
from lockscreen_power_keys.chord import Action, Chord
import pytest

KBD = '/dev/input/event3'
DOWN, UP, REPEAT = 1, 0, 2


class Lock:
    """A lock state the test sets."""

    def __init__(self, *, locked: bool) -> None:
        """
        Start locked or not.

        :param locked: the initial state
        """
        self.locked = locked
        self.calls = 0

    def __call__(self) -> bool:
        """
        Return the state.

        :return: whether locked
        """
        self.calls += 1
        return self.locked


def press(chord: Chord, *codes: int, now: float = 0.0) -> list[Action | None]:
    """
    Press and release each key in turn, holding the modifiers given before it.

    :param chord: the chord
    :param codes: keys; a tuple of modifier then key is pressed together
    :param now: the time of every event
    :return: what each key press returned
    """
    return [chord.feed(KBD, code, DOWN, now) for code in codes]


def super_z(chord: Chord, now: float = 0.0) -> None:
    """
    Press Super+Z and release both.

    :param chord: the chord
    :param now: the time
    """
    chord.feed(KBD, ecodes.KEY_LEFTMETA, DOWN, now)
    assert chord.feed(KBD, ecodes.KEY_Z, DOWN, now) is None
    chord.feed(KBD, ecodes.KEY_Z, UP, now)
    chord.feed(KBD, ecodes.KEY_LEFTMETA, UP, now)


@pytest.mark.parametrize(
    ('keys', 'expected'),
    [
        ([ecodes.KEY_S], Action.SUSPEND),
        ([ecodes.KEY_R], Action.REBOOT),
        ([ecodes.KEY_LEFTSHIFT, ecodes.KEY_S], Action.POWEROFF),
        ([ecodes.KEY_RIGHTSHIFT, ecodes.KEY_S], Action.POWEROFF),
    ],
)
def test_locked_chord_acts(keys: list[int], expected: Action) -> None:
    """While locked, Super+Z then s, r or Shift+s gives suspend, reboot or power off."""
    chord = Chord(Lock(locked=True))
    super_z(chord)
    assert press(chord, *keys, now=1.0)[-1] is expected


def test_super_still_held_counts() -> None:
    """Super may still be held when the second key is pressed."""
    chord = Chord(Lock(locked=True))
    chord.feed(KBD, ecodes.KEY_LEFTMETA, DOWN, 0)
    chord.feed(KBD, ecodes.KEY_Z, DOWN, 0)
    assert chord.feed(KBD, ecodes.KEY_S, DOWN, 0.5) is Action.SUSPEND


def test_unlocked_never_arms() -> None:
    """Unlocked at Super+Z, the chord does not arm, even if a lock starts before s."""
    lock = Lock(locked=False)
    chord = Chord(lock)
    super_z(chord)
    lock.locked = True  # i3's own `s` binding has just started i3lock
    assert press(chord, ecodes.KEY_S) == [None]


def test_unlocked_before_second_key_does_nothing() -> None:
    """Unlocked again before the second key, nothing happens."""
    lock = Lock(locked=True)
    chord = Chord(lock)
    super_z(chord)
    lock.locked = False
    assert press(chord, ecodes.KEY_S) == [None]


def test_shift_r_does_nothing() -> None:
    """Shift+r is not a binding."""
    chord = Chord(Lock(locked=True))
    super_z(chord)
    assert press(chord, ecodes.KEY_LEFTSHIFT, ecodes.KEY_R) == [None, None]


@pytest.mark.parametrize('key', [ecodes.KEY_A, ecodes.KEY_ESC, ecodes.KEY_ENTER])
def test_other_key_disarms(key: int) -> None:
    """Any other key after Super+Z cancels the chord."""
    chord = Chord(Lock(locked=True))
    super_z(chord)
    assert press(chord, key, ecodes.KEY_S) == [None, None]


def test_without_super_z_nothing_acts() -> None:
    """Plain s and r, or Z without Super, do nothing."""
    chord = Chord(Lock(locked=True))
    assert press(chord, ecodes.KEY_Z, ecodes.KEY_S, ecodes.KEY_R) == [None, None, None]


def test_timeout() -> None:
    """The second key counts only within the timeout."""
    chord = Chord(Lock(locked=True), timeout=5)
    super_z(chord, now=10)
    assert press(chord, ecodes.KEY_S, now=15.5) == [None]


def test_within_timeout() -> None:
    """A second key just inside the timeout acts."""
    chord = Chord(Lock(locked=True), timeout=5)
    super_z(chord, now=10)
    assert press(chord, ecodes.KEY_S, now=14.9) == [Action.SUSPEND]


def test_acts_once() -> None:
    """One chord gives one action."""
    chord = Chord(Lock(locked=True))
    super_z(chord)
    assert press(chord, ecodes.KEY_S, ecodes.KEY_S) == [Action.SUSPEND, None]


def test_autorepeat_is_ignored() -> None:
    """Autorepeat events neither act nor cancel."""
    chord = Chord(Lock(locked=True))
    super_z(chord)
    assert chord.feed(KBD, ecodes.KEY_A, REPEAT, 0) is None
    assert press(chord, ecodes.KEY_S) == [Action.SUSPEND]


def test_lock_checked_only_for_the_chord() -> None:
    """Ordinary typing never asks logind anything."""
    lock = Lock(locked=True)
    chord = Chord(lock)
    press(chord, ecodes.KEY_A, ecodes.KEY_B, ecodes.KEY_C)
    assert lock.calls == 0


def test_super_on_another_keyboard_counts() -> None:
    """Super held on one keyboard counts for Z on another."""
    chord = Chord(Lock(locked=True))
    chord.feed('/dev/input/event9', ecodes.KEY_RIGHTMETA, DOWN, 0)
    chord.feed(KBD, ecodes.KEY_Z, DOWN, 0)
    assert chord.feed(KBD, ecodes.KEY_S, DOWN, 0) is Action.SUSPEND


def test_forget_drops_a_keyboards_held_keys() -> None:
    """Keys held on an unplugged keyboard stop counting."""
    chord = Chord(Lock(locked=True))
    other = '/dev/input/event9'
    chord.feed(other, ecodes.KEY_LEFTMETA, DOWN, 0)
    chord.forget(other)
    chord.forget('/dev/input/never-seen')
    chord.feed(KBD, ecodes.KEY_Z, DOWN, 0)
    assert chord.feed(KBD, ecodes.KEY_S, DOWN, 0) is None
