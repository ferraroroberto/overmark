"""The three action groups as they are now: names, keys, what is shown and in which order.

Pure Python, no Qt. The toolbar menus and tooltips and the settings page all read this.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from overmark.actions.registry import ACTIONS, GROUPS, Action, wanted_hotkeys
from overmark.displays.profiles import Layouts
from overmark.palette.model import NOT_BOUND, Entry
from overmark.settings.config import Settings
from overmark.settings.keymap import combo_label


@dataclass(frozen=True)
class Item:
    """One action as listed: ``keys`` is its key text, ``unavailable`` why it cannot run now
    (empty if it can), ``shown`` whether the group's menu lists it."""

    key: str
    name: str
    icon: str
    keys: str
    unavailable: str = ""
    shown: bool = True

    @property
    def tooltip(self) -> str:
        reason = f"\n{self.unavailable}" if self.unavailable else ""
        return f"{self.name} ({self.keys}){reason}"


@dataclass(frozen=True)
class Group:
    id: str
    label: str
    icon: str
    items: tuple[Item, ...]

    @property
    def menu(self) -> tuple[Item, ...]:
        return tuple(item for item in self.items if item.shown)


def key_text(global_combo: str, registered: bool, draw_combo: str) -> str:
    """The keys that run an action: its global hotkey, its in-draw key, or ``not bound``."""
    parts = []
    if global_combo:
        parts.append(Entry(0, "", global_combo, registered).key_text)  # as the palette says it
    if draw_combo:
        parts.append(f"{combo_label(draw_combo)} while drawing")
    return ", ".join(parts) or NOT_BOUND


def _names(settings: Settings, layouts: Layouts) -> dict[str, str | None]:
    """The names that come from what is saved; None for an action that does not exist now."""
    names: dict[str, str | None] = {
        f"preset_{n}": f"Preset {n}: {preset.name}" for n, preset in enumerate(settings.presets, 1)
    }
    for kind, label, saved in (
        ("profile", "Display profile", layouts.profiles),
        ("workspace", "Workspace", layouts.workspaces),
        ("scene", "Scene", layouts.scenes),
    ):
        names.update({a.key: None for a in ACTIONS if a.key.startswith(f"{kind}_")})
        names.update({f"{kind}_{n}": f"{label}: {one.name}" for n, one in enumerate(saved, 1)})
    if not settings.annotate_hotkey:
        names["screenshot_annotate"] = None  # no hotkey, no feature
    return names


def build_groups(
    settings: Settings,
    layouts: Layouts | None = None,
    *,
    registered: Mapping[int, str] | None = None,
    unavailable: Mapping[int, str] | None = None,
) -> list[Group]:
    """The groups for these settings. ``registered`` is the combo Windows holds for each hotkey
    id (None: not known, so none is called refused); ``unavailable`` the reasons by id."""
    layouts = layouts or Layouts()
    wanted = wanted_hotkeys(settings, layouts)
    names = _names(settings, layouts)
    reasons = unavailable or {}

    def item(action: Action, hidden: list[str]) -> Item:
        combo = wanted.get(action.hotkey_id, "")
        held = registered is None or registered.get(action.hotkey_id) == combo
        return Item(
            action.key,
            names.get(action.key) or action.label,
            action.icon,
            key_text(combo, held, settings.keys.get(action.draw_key, "")),
            reasons.get(action.hotkey_id, ""),
            action.key not in hidden,
        )

    groups = []
    for group_id, label, icon in GROUPS:
        choice = settings.menus[group_id]
        listed = {
            a.key: a
            for a in ACTIONS
            if a.group == group_id and names.get(a.key, a.label) is not None
        }
        items = tuple(item(listed[key], choice.hidden) for key in choice.arrange(list(listed)))
        groups.append(Group(group_id, label, icon, items))
    return groups
