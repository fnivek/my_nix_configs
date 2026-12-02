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
"""A dmenu (or rofi) picker that focuses the chosen window."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from i3_scripts.focus.tools.app import App
from i3_scripts.focus.tools.lists import Lists

if TYPE_CHECKING:
    from i3_scripts.i3 import Connection, ContainerInfo


class Menu:
    """Shows a menu of windows and focuses the one picked."""

    def __init__(self, i3: Connection, menu: str, menu_args: list[str]) -> None:
        """Use the menu command (dmenu, rofi) with extra arguments."""
        self._i3 = i3
        self._menu = menu
        self._menu_args = menu_args

    def show_menu(self, items: list[str]) -> str:
        """Show items one per line and return the line picked."""
        menu_input = '\n'.join(items).encode()
        menu_cmd = [self._menu, '-l', str(len(items)), *self._menu_args]
        # The menu command is the user's own choice.
        menu_result = subprocess.check_output(menu_cmd, input=menu_input)  # noqa: S603
        return menu_result.decode().strip()

    def _focus(self, con_id: int) -> None:
        con = self._i3.get_tree().find_by_id(con_id)
        # The window can close while the menu is open.
        if con is not None:
            con.command('focus')

    def show_menu_app(self, apps: list[App]) -> None:
        """Pick an app by title and focus its window."""
        selected_title = self.show_menu([a.get_title() for a in apps])
        selected_app = Lists.find_app_by_title(selected_title, apps)
        # dmenu also returns typed text that matches no entry.
        if selected_app is not None:
            self._focus(selected_app.get_con_id())

    def show_menu_container_info(self, containers_info: list[ContainerInfo]) -> None:
        """Pick a window by app and title and focus it."""
        titles = self._get_titles_with_app_prefix(containers_info)
        titles_with_suffix = self._add_uniqu_suffix(titles)
        infos_by_title = dict(zip(titles_with_suffix, containers_info, strict=True))
        selected_info = infos_by_title.get(self.show_menu(titles_with_suffix))
        if selected_info is not None:
            self._focus(selected_info['id'])

    def _get_titles_with_app_prefix(self, containers_info: list[ContainerInfo]) -> list[str]:
        return [App(i).get_title() + ': ' + i['window_title'] for i in containers_info]

    def _add_uniqu_suffix(self, titles: list[str]) -> list[str]:
        counters: dict[str, int] = {}
        titles_with_suffix = []
        for title in titles:
            counters[title] = counters.get(title, 0) + 1
            titles_with_suffix.append(
                f'{title} ({counters[title]})' if counters[title] > 1 else title
            )
        return titles_with_suffix
