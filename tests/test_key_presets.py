"""Key presets: applying one, leaving a clashing key out, and the Shift-digit key events."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from overmark.canvas.overlay import key_combo
from overmark.displays.profiles import Layouts, Profile
from overmark.settings.config import Settings, settings_to_dict
from overmark.settings.key_presets import KEY_PRESETS
from overmark.settings.keymap import DEFAULT_KEYS, hotkey_clashes, normalize_combo, parse_hotkey
from overmark.web.settings_api import checked_update, key_preset_state

SLIDESHOW_KEYS = {"left", "right", "up", "down", "space", "pageup", "pagedown", "b", "w"}


def choose(current: Settings, preset_id: str, layouts: Layouts | None = None) -> Settings:
    raw = {**settings_to_dict(current), "key_preset": preset_id}
    return checked_update(current, raw, layouts)


def test_preset_keys_are_canonical_and_clear_of_slideshow_keys_and_each_other() -> None:
    for preset in KEY_PRESETS.values():
        combos = [*preset.keys.values(), preset.toggle_draw, preset.screenshot]
        assert [normalize_combo(c) for c in combos] == combos
        assert len(set(combos)) == len(combos)
        assert not SLIDESHOW_KEYS & set(combos)
        hotkeys = {"Draw": preset.toggle_draw, "Screenshot": preset.screenshot}
        for combo in hotkeys.values():
            parse_hotkey(combo)
        assert hotkey_clashes(hotkeys, {**DEFAULT_KEYS, **preset.keys}) == []


def test_choosing_a_preset_writes_its_keys_and_overmark_restores_the_defaults() -> None:
    other = choose(Settings(), "epic_pen")
    assert other.toggle_hotkey == "ctrl+shift+2"
    assert other.screenshot_hotkey == "ctrl+shift+printscreen"
    assert other.keys["pen"] == "ctrl+shift+3"
    assert other.keys["laser"] == DEFAULT_KEYS["laser"]
    assert key_preset_state(other, Layouts()) == {"active": "epic_pen", "left_out": []}

    other.keys["laser"] = "j"  # edited afterwards
    assert key_preset_state(other, Layouts())["active"] == "epic_pen"

    restored = choose(other, "overmark")
    assert restored.keys == DEFAULT_KEYS
    assert restored.toggle_hotkey == Settings().toggle_hotkey
    assert restored.screenshot_hotkey == Settings().screenshot_hotkey
    assert key_preset_state(restored, Layouts()) == {"active": "overmark", "left_out": []}


def test_a_key_another_hotkey_holds_is_left_out_and_named() -> None:
    current = Settings()
    current.record_hotkey = "ctrl+shift+2"
    layouts = Layouts([Profile("Desk", "ctrl+shift+4", [])])
    updated = choose(current, "epic_pen", layouts)
    assert updated.toggle_hotkey == current.toggle_hotkey
    assert updated.keys["highlighter"] == DEFAULT_KEYS["highlighter"]
    assert updated.keys["pen"] == "ctrl+shift+3"
    assert key_preset_state(updated, layouts) == {
        "active": "epic_pen",
        "left_out": [
            "Draw on and off: Ctrl+Shift+2 is the Start/stop recording hotkey",
            'Highlighter: Ctrl+Shift+4 is the Profile "Desk" hotkey',
        ],
    }


def test_a_ctrl_shift_digit_reads_as_the_digit_not_its_symbol() -> None:
    mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_NumberSign, mods, 0, ord("3"), 0, "#"
    )
    assert key_combo(event) == "ctrl+shift+3"
