"""Key combos, the in-draw key map and global hotkey parsing."""

import pytest

from overmark.settings.keymap import (
    DEFAULT_KEYS,
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    KeyMap,
    hotkey_clashes,
    normalize_combo,
    parse_hotkey,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Ctrl+Alt+D", "ctrl+alt+d"),
        ("alt + control + d", "ctrl+alt+d"),
        ("Escape", "esc"),
        ("Meta+F2", "win+f2"),
        ("shift+ctrl+z", "ctrl+shift+z"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize_combo(raw) == expected


@pytest.mark.parametrize("raw", ["", "ctrl+alt", "a+b"])
def test_normalize_rejects_not_exactly_one_key(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_combo(raw)


def test_default_map_covers_every_action() -> None:
    keys = KeyMap(DEFAULT_KEYS)
    assert keys.action_for("e") == "clear"
    assert keys.action_for("Ctrl+Z") == "undo"
    assert keys.action_for("esc") == "exit"
    assert [keys.action_for(str(n)) for n in range(1, 8)] == [f"preset_{n}" for n in range(1, 8)]
    assert keys.action_for("x") is None


def test_rebinding_and_duplicates() -> None:
    keys = KeyMap({**DEFAULT_KEYS, "clear": "c", "pin": "c"})
    assert keys.action_for("c") == "clear"
    assert keys.action_for("e") is None


def test_parse_hotkey() -> None:
    assert parse_hotkey("ctrl+alt+d") == (MOD_CONTROL | MOD_ALT, ord("D"))
    assert parse_hotkey("ctrl+shift+f9") == (MOD_CONTROL | MOD_SHIFT, 0x78)
    assert parse_hotkey("alt+7") == (MOD_ALT, ord("7"))


@pytest.mark.parametrize(
    ("key", "vk"),
    [
        ("backquote", 0xC0),  # º on a Spanish keyboard
        ("minus", 0xBD),
        ("equal", 0xBB),
        ("bracketleft", 0xDB),
        ("bracketright", 0xDD),
        ("backslash", 0xDC),
        ("intlbackslash", 0xE2),
        ("semicolon", 0xBA),
        ("quote", 0xDE),
        ("comma", 0xBC),
        ("period", 0xBE),
        ("slash", 0xBF),
        ("numpad0", 0x60),
        ("numpad9", 0x69),
        ("numpadmultiply", 0x6A),
        ("numpadadd", 0x6B),
        ("numpadsubtract", 0x6D),
        ("numpaddecimal", 0x6E),
        ("numpaddivide", 0x6F),
        ("pageup", 0x21),
        ("pagedown", 0x22),
        ("delete", 0x2E),
        ("backspace", 0x08),
        ("tab", 0x09),
        ("enter", 0x0D),
        ("esc", 0x1B),
        ("capslock", 0x14),
        ("numlock", 0x90),
        ("scrolllock", 0x91),
        ("contextmenu", 0x5D),
    ],
)
def test_parse_hotkey_maps_the_physical_keys(key: str, vk: int) -> None:
    assert parse_hotkey(f"ctrl+{key}") == (MOD_CONTROL, vk)


# Where the Spanish layout puts its virtual keys, by scan code (from MapVirtualKeyExW on es-ES).
_SPANISH = {0x29: 0xDC, 0x0C: 0xDB, 0x0D: 0xDD, 0x27: 0xC0, 0x2B: 0xBF}


def _layout(monkeypatch: pytest.MonkeyPatch, keys: dict[int, int]) -> None:
    monkeypatch.setattr("overmark.system.win32.layout_virtual_key", lambda scan: keys.get(scan, 0))


def test_punctuation_resolves_through_the_active_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    # The key left of 1 (º on Spanish) is VK_OEM_5 there, not the US VK_OEM_3, which is ñ.
    _layout(monkeypatch, _SPANISH)
    assert parse_hotkey("ctrl+backquote") == (MOD_CONTROL, 0xDC)
    assert parse_hotkey("ctrl+semicolon") == (MOD_CONTROL, 0xC0)
    assert parse_hotkey("ctrl+alt+q") == (MOD_CONTROL | MOD_ALT, ord("Q"))
    assert parse_hotkey("ctrl+pageup") == (MOD_CONTROL, 0x21)


def test_punctuation_keeps_the_us_key_on_the_us_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    _layout(monkeypatch, {0x29: 0xC0, 0x27: 0xBA})
    assert parse_hotkey("ctrl+backquote") == (MOD_CONTROL, 0xC0)
    assert parse_hotkey("ctrl+semicolon") == (MOD_CONTROL, 0xBA)


def test_two_names_the_layout_puts_on_one_key_clash(monkeypatch: pytest.MonkeyPatch) -> None:
    # On AZERTY the key where US has ``;`` is M: both combos register Ctrl+M.
    _layout(monkeypatch, {0x27: ord("M")})
    problems = hotkey_clashes({"Draw": "ctrl+semicolon", "Record": "ctrl+m"}, DEFAULT_KEYS)
    assert problems == ["Draw and Record both use CTRL+M"]


def test_a_layout_character_is_not_a_hotkey_key() -> None:
    # The page names the key by position, never by what a layout prints on it.
    with pytest.raises(ValueError):
        parse_hotkey("ctrl+º")


def test_a_hotkey_on_a_physical_key_clashes_like_any_other() -> None:
    problems = hotkey_clashes({"Draw": "ctrl+backquote", "Record": "Ctrl+BackQuote"}, DEFAULT_KEYS)
    assert problems == ["Draw and Record both use CTRL+BACKQUOTE"]


@pytest.mark.parametrize("raw", ["d", "shift+d", "backquote", "shift+minus", "ctrl+alt+?"])
def test_parse_hotkey_rejects_unsafe_or_unknown(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(raw)


DEFAULT_HOTKEYS = {
    "Draw": "ctrl+alt+d",
    "Start/stop recording": "ctrl+alt+f9",
    "Pause recording": "ctrl+alt+f10",
}


def test_default_hotkeys_do_not_clash() -> None:
    assert hotkey_clashes(DEFAULT_HOTKEYS, DEFAULT_KEYS) == []


def test_two_hotkeys_on_one_combo_clash() -> None:
    problems = hotkey_clashes({**DEFAULT_HOTKEYS, "Pause recording": "Alt+Ctrl+D"}, DEFAULT_KEYS)
    assert problems == ["Draw and Pause recording both use CTRL+ALT+D"]


def test_a_hotkey_on_an_in_draw_key_clashes() -> None:
    problems = hotkey_clashes({**DEFAULT_HOTKEYS, "Start/stop recording": "ctrl+z"}, DEFAULT_KEYS)
    assert problems == ["Start/stop recording uses CTRL+Z, the in-draw key for Undo"]


def test_rebound_in_draw_keys_are_what_counts() -> None:
    keys = {**DEFAULT_KEYS, "clear": "ctrl+alt+f9"}
    assert hotkey_clashes(DEFAULT_HOTKEYS, keys) == [
        "Start/stop recording uses CTRL+ALT+F9, the in-draw key for Clear all ink"
    ]
