"""A save from the settings page: the checks the settings window used to run, kept."""

import pytest

from overmark.displays.profiles import Layouts, Profile, Screen, layouts_to_dict
from overmark.scenes.model import Scene
from overmark.settings.config import Settings, settings_to_dict
from overmark.web.settings_api import (
    SettingsError,
    blocked_hotkeys,
    checked_layouts,
    checked_update,
)


def saved(**changes) -> dict:
    """The page's save: the full settings shape with ``changes`` applied by dotted path."""
    raw = settings_to_dict(Settings())
    for path, value in changes.items():
        node = raw
        *parents, last = path.split("__")
        for key in parents:
            node = node[key]
        node[last] = value
    return raw


def test_a_valid_save_round_trips() -> None:
    raw = saved(fade__delay_seconds=3.5, screens__cover_all=False, hotkey__toggle_draw="ctrl+alt+q")
    updated = checked_update(Settings(), raw)
    assert updated.fade.delay_seconds == 3.5
    assert updated.cover_all_screens is False
    assert updated.toggle_hotkey == "ctrl+alt+q"


def test_keys_sizes_and_toolbar_positions_come_from_the_running_app() -> None:
    current = Settings()
    current.keys["pen"] = "j"
    current.toolbar_positions = {"layout-a": (10, 20)}
    raw = saved(keys={"pen": "p"}, toolbar__positions={})
    updated = checked_update(current, raw)
    assert updated.keys["pen"] == "j"
    assert updated.toolbar_positions == {"layout-a": (10, 20)}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"hotkey__toggle_draw": "d"}, "Draw hotkey: a global hotkey needs ctrl, alt or win"),
        ({"hotkey__record_pause": ""}, "Pause recording hotkey: press a key combination"),
        ({"hotkey__record_toggle": "ctrl+alt+d"}, "Hotkeys clash: Draw and Start/stop recording"),
        ({"keep_awake__interval_seconds": 2}, "Keep-awake: Interval must be between 5"),
        ({"keep_awake__mode": "shake"}, "Keep-awake: Mode must be one of"),
        ({"recording__name_pattern": "{nope}"}, "Recording: Name pattern has unknown token"),
        ({"recording__bitrate_kbps": -1}, "Recording: Bitrate must be from 0"),
        ({"recording__screen": 99}, "Recording: Screen number must be from 1"),
        ({"toolbar__fold": "up"}, "Toolbar: Unfold side must be one of"),
        ({"snap__jpeg_quality": 101}, "Screenshot: JPEG quality must be a whole number"),
        ({"snap__file_prefix": "a|b"}, "Screenshot: File prefix cannot contain |"),
        ({"hotkey__screenshot": "ctrl+alt+d"}, "Hotkeys clash: Draw and Screenshot both use"),
    ],
)
def test_an_invalid_save_is_refused_with_its_reason(changes: dict, message: str) -> None:
    with pytest.raises(SettingsError, match="^" + message.replace("(", r"\(")):
        checked_update(Settings(), saved(**changes))


def test_preset_hotkeys_are_optional_and_saved_normalised() -> None:
    assert checked_update(Settings(), saved()).preset_hotkeys == [""] * 7
    updated = checked_update(Settings(), saved(hotkey__preset_2="Alt+Ctrl+2"))
    assert updated.preset_hotkeys == ["", "ctrl+alt+2", "", "", "", "", ""]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"hotkey__preset_1": "5"}, "Preset 1 hotkey: a global hotkey needs ctrl, alt or win"),
        ({"hotkey__preset_4": None}, "Preset 4 hotkey: press a key combination"),
        ({"hotkey__preset_1": "ctrl+alt+d"}, "Hotkeys clash: Draw and Preset 1 both use"),
        ({"hotkey__preset_3": "ctrl+alt+f9"}, "Hotkeys clash: Start/stop recording and Preset 3"),
        (
            {"hotkey__preset_5": "ctrl+alt+k", "hotkey__preset_6": "alt+ctrl+k"},
            "Hotkeys clash: Preset 5 and Preset 6 both use",
        ),
        ({"hotkey__preset_2": "ctrl+z"}, "Hotkeys clash: Preset 2 uses CTRL\\+Z, the in-draw key"),
    ],
)
def test_a_clashing_preset_hotkey_is_refused(changes: dict, message: str) -> None:
    with pytest.raises(SettingsError, match="^" + message):
        checked_update(Settings(), saved(**changes))


def test_a_hotkey_on_an_in_draw_key_is_refused() -> None:
    current = Settings()
    current.keys["pen"] = "ctrl+alt+p"
    with pytest.raises(SettingsError, match="the in-draw key for Pen"):
        checked_update(current, saved(hotkey__toggle_draw="ctrl+alt+p"))


def test_the_microphone_needs_a_device_when_it_is_on() -> None:
    raw = saved(recording__microphone={"enabled": True, "device": " "})
    with pytest.raises(SettingsError, match="pick a microphone"):
        checked_update(Settings(), raw)


def test_a_save_missing_a_block_is_refused() -> None:
    raw = saved()
    del raw["keep_awake"]
    with pytest.raises(SettingsError, match="no keep_awake block"):
        checked_update(Settings(), raw)
    with pytest.raises(SettingsError, match="not a settings object"):
        checked_update(Settings(), [])


def test_a_window_hotkey_may_be_cleared_but_not_shared() -> None:
    updated = checked_update(Settings(), saved(hotkey__window_grid=""))
    assert updated.window_hotkeys["window_grid"] == ""
    with pytest.raises(SettingsError, match="Draw and Pin on top both use CTRL\\+ALT\\+D"):
        checked_update(Settings(), saved(hotkey__window_pin="ctrl+alt+d"))


def test_an_unknown_grid_size_is_refused() -> None:
    with pytest.raises(SettingsError, match="Windows: grid columns"):
        checked_update(Settings(), saved(windows__grid_columns=7))


# ----- AltGr: a Ctrl+Alt hotkey that is a character on the keyboard ------------------------

AT_SIGN = {"es": {(ord("2"), False): "@", (ord("D"), False): "ð"}}


def test_a_new_hotkey_that_types_a_character_is_refused_naming_it() -> None:
    with pytest.raises(SettingsError, match=r"Draw hotkey: Ctrl\+Alt\+2 types @ on this keyboard"):
        checked_update(Settings(), saved(hotkey__toggle_draw="ctrl+alt+2"), None, AT_SIGN)


def test_a_new_preset_hotkey_is_checked_the_same_way() -> None:
    with pytest.raises(SettingsError, match="Preset 3 hotkey: Ctrl.Alt.2 types @"):
        checked_update(Settings(), saved(hotkey__preset_3="ctrl+alt+2"), None, AT_SIGN)


def test_a_saved_hotkey_that_types_a_character_does_not_block_another_save() -> None:
    current = Settings()
    current.toggle_hotkey = "ctrl+alt+d"
    raw = saved(hotkey__toggle_draw="ctrl+alt+d", fade__delay_seconds=4)
    updated = checked_update(current, raw, None, AT_SIGN)
    assert updated.toggle_hotkey == "ctrl+alt+d"
    assert updated.fade.delay_seconds == 4


def test_the_defaults_are_checked_by_the_same_rule() -> None:
    table = {"es": {(ord("E"), False): "€"}}
    assert set(blocked_hotkeys(Settings(), Layouts(), table)) == set()
    current = Settings()
    current.window_hotkeys["window_distribute"] = "ctrl+alt+e"
    assert set(blocked_hotkeys(current, Layouts(), table)) == {"ctrl+alt+e"}


def test_saved_profile_and_scene_hotkeys_are_listed_too() -> None:
    layouts = Layouts([Profile("Desk", "ctrl+alt+2", [])], [], [Scene("Go", "ctrl+alt+d", [])])
    assert set(blocked_hotkeys(Settings(), layouts, AT_SIGN)) == {"ctrl+alt+2", "ctrl+alt+d"}


def test_a_new_profile_hotkey_is_refused_and_a_saved_one_is_not() -> None:
    desk = Profile("Desk", "ctrl+alt+2", [Screen("ONE", "One", 0, 0, 1920, 1080, 60, 0, True)])
    raw = layouts_to_dict(Layouts([desk]))
    with pytest.raises(SettingsError, match=r'Profile "Desk" hotkey: Ctrl\+Alt\+2 types @'):
        checked_layouts(Settings(), raw, Layouts(), AT_SIGN)
    assert checked_layouts(Settings(), raw, Layouts([desk]), AT_SIGN).profiles == [desk]
