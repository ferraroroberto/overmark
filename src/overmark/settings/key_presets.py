"""Key presets: a named set of keys written into the in-draw key map and the global hotkeys.

A preset is applied once; every key stays editable afterwards. A preset key that one of the
user's other hotkeys already holds is left as it was, and named.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from overmark.settings.config import DEFAULT_HOTKEY, DEFAULT_SCREENSHOT_HOTKEY, Settings
from overmark.settings.keymap import ACTION_LABELS, DEFAULT_KEYS, combo_label, normalize_combo


@dataclass(frozen=True)
class KeyPreset:
    label: str
    keys: dict[str, str]  # in-draw action to combo; an action not named keeps its key
    toggle_draw: str
    screenshot: str


KEY_PRESETS: dict[str, KeyPreset] = {
    "overmark": KeyPreset("Overmark", DEFAULT_KEYS, DEFAULT_HOTKEY, DEFAULT_SCREENSHOT_HOTKEY),
    # The vendor's shipped defaults, as the hotkey list in the "Changing hotkeys" animation of
    # https://epicpen.com/userguide shows them. Its "Cursor" key is the draw toggle here.
    "epic_pen": KeyPreset(
        "Epic Pen-style",
        {
            "pen": "ctrl+shift+3",
            "highlighter": "ctrl+shift+4",
            "eraser": "ctrl+shift+5",
            "arrow": "ctrl+shift+a",
            "text": "ctrl+shift+t",
            "undo": "ctrl+shift+6",
            "clear": "ctrl+shift+7",
            "hide": "ctrl+shift+1",
        },
        "ctrl+shift+2",
        "ctrl+shift+printscreen",
    ),
}
# The global hotkeys a preset sets: the name used in notices, the key under ``hotkey`` in
# config.json (also the ``KeyPreset`` field), and the ``Settings`` field.
PRESET_GLOBALS = (
    ("Draw on and off", "toggle_draw", "toggle_hotkey"),
    ("Screenshot", "screenshot", "screenshot_hotkey"),
)


def apply_preset(
    settings: Settings, preset_id: str, other_hotkeys: dict[str, str]
) -> tuple[Settings, list[str]]:
    """A copy of ``settings`` with the preset's keys, and why any key was left as it was.

    ``other_hotkeys`` maps a label to the combo of every global hotkey no preset sets.
    """
    preset = KEY_PRESETS[preset_id]
    taken = {normalize_combo(combo): label for label, combo in other_hotkeys.items() if combo}
    new = copy.deepcopy(settings)
    left_out: list[str] = []

    def free(what: str, combo: str) -> bool:
        holder = taken.get(combo)
        if holder is not None:
            left_out.append(f"{what}: {combo_label(combo)} is the {holder} hotkey")
        return holder is None

    for what, key, field in PRESET_GLOBALS:
        combo = getattr(preset, key)
        if free(what, combo):
            setattr(new, field, combo)
    for action, combo in preset.keys.items():
        if free(ACTION_LABELS[action], combo):
            new.keys[action] = combo
    return new, left_out


def preset_state(settings: Settings, other_hotkeys: dict[str, str]) -> tuple[str, list[str]]:
    """The preset the keys are on (``"custom"`` for none) and the keys it left out."""
    for preset_id in KEY_PRESETS:
        new, left_out = apply_preset(settings, preset_id, other_hotkeys)
        if (new.keys, new.toggle_hotkey, new.screenshot_hotkey) == (
            settings.keys,
            settings.toggle_hotkey,
            settings.screenshot_hotkey,
        ):
            return preset_id, left_out
    return "custom", []
