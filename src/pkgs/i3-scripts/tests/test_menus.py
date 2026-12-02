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
"""Window titles, history filters and the menus."""

from __future__ import annotations

from functools import reduce
from unittest import mock

from i3_scripts.focus.tools import App, Lists, Menu
import pytest
from tests.conftest import FakeConnection, info


@pytest.mark.parametrize(
    ('container', 'title'),
    [
        (info(1, 'gnome-terminal'), 'Gnome Terminal'),
        (info(1, 'Google-chrome', 'Inbox - Mail'), 'Google Chrome'),
        (info(1, 'Google-chrome', 'Inbox - Mail', window_role='pop-up'), 'Mail (Chrome)'),
        (info(1, 'st-256color', 'vim - notes'), 'notes (ST)'),
        (info(1, 'st-256color', 'Simple Terminal'), 'Simple Terminal'),
        (info(1, 'st-256color', 'ends with -'), 'ends with - (ST)'),
    ],
)
def test_app_title(container: object, title: str) -> None:
    """Titles come from the class, or from the window title for apps with a rule."""
    app = App(container)  # type: ignore[arg-type]
    assert app.get_title() == title
    assert app.get_con_id() == 1
    assert app.get_window_class() == container['window_class']  # type: ignore[index]


def test_lists() -> None:
    """Unique apps, the focused app's windows, and lookup by title."""
    infos = [info(1, 'XTerm'), info(2, 'Firefox', focused=True), info(3, 'firefox')]
    apps: list[App] = reduce(Lists.accum_uniq_apps, [App(i) for i in infos], [])
    assert [a.get_con_id() for a in apps] == [1, 2]
    assert [i['id'] for i in Lists.find_all_by_focused_app(infos)] == [2, 3]
    assert Lists.find_all_by_focused_app([info(1)]) == []
    assert Lists.find_app_by_title('Xterm', apps) is apps[0]
    assert Lists.find_app_by_title('nope', apps) is None


def menu_returning(choice: str) -> tuple[Menu, FakeConnection, mock.MagicMock]:
    """Return a menu on a fake i3 whose menu command prints choice."""
    connection = FakeConnection()
    menu = Menu(connection, 'dmenu', ['-i'])
    run = mock.MagicMock(return_value=f'{choice}\n'.encode())
    return menu, connection, run


def test_show_menu_runs_the_menu_command() -> None:
    """Items go to the menu one per line, with the line count and extra arguments."""
    menu, _, run = menu_returning('b')
    with mock.patch('subprocess.check_output', run):
        assert menu.show_menu(['a', 'b']) == 'b'
    run.assert_called_once_with(['dmenu', '-l', '2', '-i'], input=b'a\nb')


def test_show_menu_app_focuses_the_pick() -> None:
    """Picking an app focuses its window, and text matching no app focuses nothing."""
    menu, connection, run = menu_returning('Xterm')
    window = connection.add_window(1)
    with mock.patch('subprocess.check_output', run):
        menu.show_menu_app([App(info(1))])
        run.return_value = b'typed\n'
        menu.show_menu_app([App(info(1))])
    assert window.commands == ['focus']


def test_show_menu_container_info_numbers_duplicates() -> None:
    """Same titles get (2), (3) suffixes, and the pick is focused if it is still open."""
    menu, connection, run = menu_returning('Xterm: title (2)')
    window = connection.add_window(2)
    infos = [info(1), info(2), info(3)]
    with mock.patch('subprocess.check_output', run):
        menu.show_menu_container_info(infos)
        run.return_value = b'typed\n'
        menu.show_menu_container_info(infos)
        run.return_value = b'Xterm: title (3)\n'
        menu.show_menu_container_info(infos)  # window 3 has closed
    assert run.call_args.kwargs['input'] == b'Xterm: title\nXterm: title (2)\nXterm: title (3)'
    assert window.commands == ['focus']
