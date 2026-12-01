# Copyright 2026 Kevin French
"""Filters over the focus history."""

from __future__ import annotations

from typing import TYPE_CHECKING

from i3_scripts.focus.tools.app import App

if TYPE_CHECKING:
    from i3_scripts.i3 import ContainerInfo


class Lists:
    """Filters over the focus history."""

    @staticmethod
    def accum_uniq_apps(result: list[App], app: App) -> list[App]:
        """Append app to result unless an app with the same title is already there."""
        if all(a.get_title() != app.get_title() for a in result):
            result.append(app)
        return result

    @staticmethod
    def find_all_by_focused_app(infos: list[ContainerInfo]) -> list[ContainerInfo]:
        """Return the windows of the focused window's app, or none when no window has focus."""
        focused_info = next((i for i in infos if i["focused"]), None)
        if focused_info is None:
            return []
        focused_title = App(focused_info).get_title()
        return [i for i in infos if App(i).get_title() == focused_title]

    @staticmethod
    def find_app_by_title(title: str, apps: list[App]) -> App | None:
        """Return the first app with this title, or None."""
        return next((a for a in apps if a.get_title() == title), None)
