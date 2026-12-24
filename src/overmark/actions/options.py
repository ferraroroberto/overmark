"""The ``menus`` settings block: which actions each group shows and in what order. Pure Python.

Only the differences from the default are kept: ``order`` lists action keys that come first, in
that order, and ``hidden`` the ones left out. An action named in neither (one added later, or a
newly saved scene) shows after the ordered ones, so the default is everything.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

GROUP_IDS = ("drawing", "recording", "screen")


@dataclass
class MenuChoice:
    order: list[str] = field(default_factory=list)
    hidden: list[str] = field(default_factory=list)

    def arrange(self, keys: Sequence[str]) -> list[str]:
        """``keys`` in the chosen order, the ones not ordered keeping their own after them."""
        first = [key for key in self.order if key in keys]
        return [*first, *(key for key in keys if key not in first)]


def default_menus() -> dict[str, MenuChoice]:
    return {group: MenuChoice() for group in GROUP_IDS}


def _keys(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(key for key in value if isinstance(key, str) and key))


def menus_from_dict(raw: Any) -> dict[str, MenuChoice]:
    block = raw if isinstance(raw, dict) else {}
    menus = default_menus()
    for group, choice in menus.items():
        entry = block.get(group)
        if isinstance(entry, dict):
            choice.order = _keys(entry.get("order"))
            choice.hidden = _keys(entry.get("hidden"))
    return menus


def menus_to_dict(menus: dict[str, MenuChoice]) -> dict[str, Any]:
    return {
        group: {"order": list(choice.order), "hidden": list(choice.hidden)}
        for group, choice in menus.items()
    }
