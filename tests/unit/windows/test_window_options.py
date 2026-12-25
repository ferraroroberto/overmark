"""The ``windows`` block of config.json and the window hotkeys."""

from overmark.settings.config import Settings, settings_from_dict, settings_to_dict
from overmark.settings.keymap import parse_hotkey
from overmark.windows.options import WindowOptions, options_from_dict, options_to_dict


def test_defaults_round_trip() -> None:
    assert options_from_dict(options_to_dict(WindowOptions())) == WindowOptions()


def test_a_bad_value_takes_its_default() -> None:
    options = options_from_dict({"enabled": "yes", "grid_columns": 9, "grid_rows": True})
    assert options == WindowOptions()


def test_a_valid_grid_is_kept() -> None:
    assert options_from_dict({"grid_columns": 3, "grid_rows": 1}).grid_columns == 3


def test_a_window_hotkey_may_be_cleared_and_a_missing_one_takes_its_default() -> None:
    raw = settings_to_dict(Settings())
    raw["hotkey"]["window_pin"] = ""
    del raw["hotkey"]["window_left"]
    settings = settings_from_dict(raw)
    assert settings.window_hotkeys["window_pin"] == ""
    assert settings.window_hotkeys["window_left"] == "ctrl+alt+left"


def test_arrow_keys_register_as_global_hotkeys() -> None:
    assert parse_hotkey("ctrl+alt+left") == (0x0003, 0x25)
    assert parse_hotkey("ctrl+alt+down")[1] == 0x28
