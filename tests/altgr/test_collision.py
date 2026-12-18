"""Which Ctrl+Alt hotkeys are AltGr characters, on an invented layout table."""

from overmark.altgr.collision import AltGrTable, altgr_character, altgr_message, blocked_combos

ONE, TWO, E = ord("1"), ord("2"), ord("E")
# An invented layout where AltGr+1 types a bar, AltGr+2 an at sign and AltGr+E a euro sign,
# and Shift+AltGr+3 a pound sign; a second layout types a hash on AltGr+3.
TABLE: AltGrTable = {
    "layout-a": {(ONE, False): "|", (TWO, False): "@", (E, False): "€", (ord("3"), True): "£"},
    "layout-b": {(ord("3"), False): "#"},
}


def test_ctrl_alt_and_a_key_that_types_a_character_is_a_collision() -> None:
    assert altgr_character("ctrl+alt+2", TABLE) == "@"
    assert altgr_character("Alt+Ctrl+E", TABLE) == "€"


def test_any_installed_layout_counts() -> None:
    assert altgr_character("ctrl+alt+3", TABLE) == "#"


def test_shift_picks_the_shifted_character() -> None:
    assert altgr_character("ctrl+alt+shift+3", TABLE) == "£"
    assert altgr_character("ctrl+alt+shift+2", TABLE) is None


def test_a_key_that_types_nothing_is_free() -> None:
    assert altgr_character("ctrl+alt+d", TABLE) is None
    assert altgr_character("ctrl+alt+f9", TABLE) is None


def test_only_ctrl_and_alt_together_are_altgr() -> None:
    for combo in ("ctrl+2", "alt+2", "win+alt+2", "ctrl+alt+win+2", "shift+alt+2"):
        assert altgr_character(combo, TABLE) is None, combo


def test_a_combo_that_is_not_a_hotkey_is_not_a_collision() -> None:
    assert altgr_character("ctrl+alt+nope", TABLE) is None
    assert altgr_character("", TABLE) is None


def test_no_layouts_read_means_nothing_is_refused() -> None:
    assert altgr_character("ctrl+alt+2", {}) is None


def test_the_message_names_the_combo_and_the_character() -> None:
    assert altgr_message("alt+ctrl+2", TABLE) == "Ctrl+Alt+2 types @ on this keyboard; pick another"
    assert altgr_message("ctrl+alt+d", TABLE) is None


def test_blocked_combos_lists_each_saved_combo_by_its_normalised_spelling() -> None:
    blocked = blocked_combos(["Alt+Ctrl+2", "ctrl+alt+d", "", "ctrl+alt+1"], TABLE)
    assert blocked == {
        "ctrl+alt+2": "Ctrl+Alt+2 types @ on this keyboard; pick another",
        "ctrl+alt+1": "Ctrl+Alt+1 types | on this keyboard; pick another",
    }
