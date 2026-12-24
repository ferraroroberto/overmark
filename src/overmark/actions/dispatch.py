"""Running an action by name, for the toolbar menus and the settings page. Pure Python, no Qt.

A command with a global hotkey runs through the hotkey's own table; one with only an in-draw key
calls what the key calls.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from overmark.actions.groups import Group
from overmark.actions.registry import ACTIONS

log = logging.getLogger(__name__)


class ActionDispatch:
    """``groups`` lists the actions as they are now; ``by_hotkey`` and ``by_draw_key`` do them."""

    def __init__(
        self,
        groups: Callable[[], list[Group]],
        by_hotkey: Mapping[int, Callable[[], None]],
        by_draw_key: Mapping[str, Callable[[], None]],
    ) -> None:
        self._groups = groups
        self._by_hotkey = by_hotkey
        self._by_draw_key = by_draw_key

    def run(self, key: str) -> str | None:
        """Run the action called ``key`` as its key would; the reason when it cannot."""
        items = (item for group in self._groups() for item in group.items)
        item = next((item for item in items if item.key == key), None)
        if item is None:
            return "That action is gone."
        if item.unavailable:
            return item.unavailable
        log.info("ℹ️ action menu runs %s", key)
        action = next(action for action in ACTIONS if action.key == key)
        if action.hotkey_id:
            self._by_hotkey[action.hotkey_id]()
        else:
            self._by_draw_key[key]()
        return None
