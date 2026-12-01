# Copyright 2026 Kevin French
"""An application window, named for the menu."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from i3_scripts.i3 import ContainerInfo

# The last part of a title, after the final " - " or " — ".
_TITLE_TAIL = re.compile(r"^.*?\s*(?P<title>[^-—]+)$")


class App:
    """One window, with a menu title derived from its class and title."""

    def __init__(self, container_info: ContainerInfo) -> None:
        """Wrap one window of the focus history."""
        self._container_info = container_info

    def get_con_id(self) -> int:
        """Return the i3 container id."""
        return self._container_info["id"]

    def get_window_class(self) -> str:
        """Return the X window class."""
        return self._container_info["window_class"]

    def get_title(self) -> str:
        """Return the menu title, using an app specific rule when there is one."""
        window_class = self._container_info["window_class"]
        method_name = "_get_title_" + window_class.replace("-", "_").lower()
        method: Callable[[], str] = getattr(self, method_name, self._get_title_based_on_class)
        return method()

    def _get_title_based_on_class(self) -> str:
        return self._container_info["window_class"].replace("-", " ").title()

    def _get_title_based_on_title(self) -> str:
        window_title = self._container_info["window_title"]
        match = _TITLE_TAIL.match(window_title)
        return match.group("title") if match else window_title

    # App specific rules, found by get_title from the window class.

    def _get_title_google_chrome(self) -> str:
        is_browser_in_app_mode = self._container_info["window_role"] == "pop-up"
        if is_browser_in_app_mode:
            return self._get_title_based_on_title() + " (Chrome)"

        return self._get_title_based_on_class()

    def _get_title_st_256color(self) -> str:
        title = self._get_title_based_on_title()

        if self._container_info["window_title"] != "Simple Terminal":
            return title + " (ST)"

        return title
