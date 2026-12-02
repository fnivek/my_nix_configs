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
"""The focus clients: each talks to the history server, and the menus also to i3."""

from __future__ import annotations

from argparse import ArgumentParser, Namespace
from functools import reduce

from i3_scripts import i3
from i3_scripts.focus.tools import App, Lists, Menu, Sockets

SOCKET_FILE = '/tmp/i3-app-focus.socket'  # noqa: S108 - the path the history server listens on


def _parse(prog: str, description: str, *, menu: bool) -> tuple[Namespace, list[str]]:
    """Parse the options. With a menu, arguments the parser does not know go to the menu."""
    parser = ArgumentParser(
        prog=prog,
        description=description,
        epilog='Additional arguments after "--" are passed to the menu.' if menu else None,
    )
    if menu:
        parser.add_argument('--menu', default='dmenu', help='The menu command (ex: --menu=rofi)')
    parser.add_argument('--socket-file', default=SOCKET_FILE, help='Socket file path')
    return parser.parse_known_args()


def focus_next() -> None:
    """Focus the next (more recent) window of the focus history."""
    args, _ = _parse('focus_next', 'Focus the next window of the focus history.', menu=False)
    Sockets(args.socket_file).next()


def focus_last() -> None:
    """Focus the last (older) window of the focus history."""
    args, _ = _parse('focus_last', 'Focus the last window of the focus history.', menu=False)
    Sockets(args.socket_file).last()


def focus_window() -> None:
    """Pick any window of the focus history from a menu."""
    args, menu_args = _parse('focus_window', 'Pick a window from the history.', menu=True)
    containers_info = Sockets(args.socket_file).get_containers_history()
    Menu(i3.connect(), args.menu, menu_args).show_menu_container_info(containers_info)


def focus_app() -> None:
    """Pick an application from a menu, one entry per app, most recent first."""
    args, menu_args = _parse('focus_app', 'Pick an app from the history.', menu=True)
    apps = [App(info) for info in Sockets(args.socket_file).get_containers_history()]
    apps_uniq: list[App] = reduce(Lists.accum_uniq_apps, apps, [])
    Menu(i3.connect(), args.menu, menu_args).show_menu_app(apps_uniq)


def focus_current_app_window() -> None:
    """Pick one of the focused app's windows from a menu."""
    args, menu_args = _parse(
        'focus_current_app_window', 'Pick a window of the focused app.', menu=True
    )
    containers_info = Sockets(args.socket_file).get_containers_history()
    Menu(i3.connect(), args.menu, menu_args).show_menu_container_info(
        Lists.find_all_by_focused_app(containers_info)
    )
