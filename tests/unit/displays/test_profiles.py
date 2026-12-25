"""Display profiles without Windows: EDID fingerprints, layouts.json, and matching screens."""

import json

import pytest

from overmark.displays import profiles
from overmark.displays.profiles import (
    Connected,
    Layouts,
    LayoutsError,
    Present,
    Profile,
    Screen,
    assign_sources,
    choose,
    device_path_parts,
    free_hotkey,
    hotkey_problems,
    layouts_from_dict,
    layouts_to_dict,
    parse_edid,
    plan,
    summary,
)


def edid(maker: str = "ABC", product: int = 0x1234, number: int = 0, serial: str = "") -> bytes:
    """An invented EDID block: header, maker, model, serial number and one text descriptor."""
    data = bytearray(128)
    data[0:8] = bytes.fromhex("00ffffffffffff00")
    packed = sum(
        (ord(c) - ord("A") + 1) << shift for c, shift in zip(maker, (10, 5, 0), strict=True)
    )
    data[8:10] = packed.to_bytes(2, "big")
    data[10:12] = product.to_bytes(2, "little")
    data[12:16] = number.to_bytes(4, "little")
    data[54:59] = b"\x00\x00\x00\xfc\x00"
    data[59:72] = b"Desk Screen\n "
    if serial:
        data[72:77] = b"\x00\x00\x00\xff\x00"
        data[77:90] = serial.encode().ljust(13, b" ")
    return bytes(data)


def screen(fingerprint: str, x: int, y: int = 0, primary: bool = False, **mode) -> Screen:
    return Screen(
        fingerprint=fingerprint,
        name=mode.pop("name", fingerprint),
        x=x,
        y=y,
        width=mode.pop("width", 1920),
        height=mode.pop("height", 1080),
        refresh_hz=mode.pop("refresh_hz", 60),
        orientation=mode.pop("orientation", 0),
        primary=primary,
    )


def test_the_edid_gives_maker_model_and_serial() -> None:
    assert parse_edid(edid(serial="SN42")) == ("ABC1234-SN42", "Desk Screen")
    assert parse_edid(edid(number=0xBEEF)) == ("ABC1234-0000BEEF", "Desk Screen")
    assert parse_edid(edid()) == ("ABC1234", "Desk Screen")
    assert parse_edid(b"not an edid") is None


def test_the_device_path_names_the_registry_key() -> None:
    path = r"\\?\DISPLAY#ABC1234#5&1a2b3c&0&UID256#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}"
    assert device_path_parts(path) == ("ABC1234", "5&1a2b3c&0&UID256")
    assert device_path_parts("") is None


def test_a_profile_follows_its_screens_not_the_ports() -> None:
    laptop, left, right = "LAP0001-1", "ABC1234-SN1", "ABC1234-SN2"
    desk = Profile(
        "Desk",
        "ctrl+alt+1",
        [screen(left, 0, primary=True), screen(right, 1920), screen(laptop, 3840, width=1366)],
    )
    # Docked again, the screens came back on other devices, and one is missing.
    now = [
        Connected(r"\\.\DISPLAY1", screen(laptop, 0, primary=True)),
        Connected(r"\\.\DISPLAY3", screen(left, 1366)),
    ]
    steps = plan(desk, now)
    assert [(c.device, c.screen.fingerprint) for c in steps.changes] == [
        (r"\\.\DISPLAY3", left),
        (r"\\.\DISPLAY1", laptop),
    ]
    assert steps.changes[1].screen.x == 3840
    assert steps.missing == [right]
    assert steps.untouched == []


def test_identical_screens_without_a_serial_pair_left_to_right() -> None:
    twin = "ABC1234"
    profile = Profile("Twins", "", [screen(twin, 1920), screen(twin, 0, primary=True)])
    now = [Connected("B", screen(twin, 2560)), Connected("A", screen(twin, 0, primary=True))]
    steps = plan(profile, now)
    assert [(c.device, c.screen.x) for c in steps.changes] == [("A", 0), ("B", 1920)]


def test_a_connected_screen_the_profile_lacks_is_left_alone() -> None:
    profile = Profile("Solo", "", [screen("ONE", 0, primary=True)])
    steps = plan(profile, [Connected("A", screen("ONE", 0)), Connected("B", screen("TWO", 1920))])
    assert steps.untouched == ["TWO"]


def test_a_screen_that_is_plugged_in_but_off_is_chosen_and_the_others_go_off() -> None:
    profile = Profile("Pair", "", [screen("ONE", 0, primary=True), screen("TWO", 1920)])
    present = [
        Present("k1", "ONE", "One"),
        Present("k2", "TWO", "Two", Connected("A", screen("TWO", 0, primary=True))),
        Present("k3", "THREE", "Three", Connected("B", screen("THREE", 1920))),
    ]
    choice = choose(profile, present)
    assert [(item.key, wanted.x) for item, wanted in choice.on] == [("k1", 0), ("k2", 1920)]
    assert choice.missing == []
    assert choice.off == ["Three"]


def test_a_profile_screen_with_no_monitor_is_missing_not_chosen() -> None:
    profile = Profile("Solo", "", [screen("ONE", 0, primary=True), screen("GONE", 1920)])
    choice = choose(profile, [Present("k1", "ONE", "One")])
    assert [item.key for item, _wanted in choice.on] == ["k1"]
    assert choice.missing == ["GONE"]


def test_identical_monitors_that_are_on_pair_before_those_that_are_off() -> None:
    twin = "ABC1234"
    profile = Profile("Twins", "", [screen(twin, 0, primary=True)])
    present = [
        Present("off", twin, "Off"),
        Present("on", twin, "On", Connected("A", screen(twin, 0, primary=True))),
    ]
    assert [item.key for item, _ in choose(profile, present).on] == ["on"]


def test_sources_keep_what_a_monitor_has_and_fill_the_lowest_free_one() -> None:
    allowed = {"a": {0, 1, 2}, "b": {0, 1, 2}, "c": {0, 1, 2}}
    assert assign_sources([("a", 1), ("b", None), ("c", None)], allowed) == {"a": 1, "b": 0, "c": 2}
    assert assign_sources([("a", 0), ("b", 0)], allowed) == {"a": 0, "b": 1}
    assert assign_sources([("a", None), ("b", None)], {"a": {0}, "b": {0}}) is None


def test_layouts_round_trip_and_name_the_first_problem() -> None:
    layouts = Layouts([Profile("Desk", "ctrl+alt+1", [screen("ONE", 0, primary=True)])])
    assert layouts_from_dict(layouts_to_dict(layouts)) == layouts

    raw = layouts_to_dict(layouts)
    raw["display_profiles"][0]["screens"][0]["primary"] = False
    with pytest.raises(LayoutsError, match="exactly one primary"):
        layouts_from_dict(raw)
    raw = layouts_to_dict(layouts)
    raw["display_profiles"].append(raw["display_profiles"][0])
    with pytest.raises(LayoutsError, match="Two profiles"):
        layouts_from_dict(raw)
    with pytest.raises(LayoutsError, match="version"):
        layouts_from_dict({"version": 99})
    raw = layouts_to_dict(layouts)
    raw["display_profiles"][0]["hotkey"] = "ctrl+alt+nope"
    with pytest.raises(LayoutsError, match="hotkey"):
        layouts_from_dict(raw)


def test_a_profile_hotkey_may_not_take_another_hotkey() -> None:
    layouts = Layouts([Profile("Desk", "ctrl+alt+d", [screen("ONE", 0, primary=True)])])
    problems = hotkey_problems(layouts, {"Draw": "ctrl+alt+d"}, {})
    assert problems == ['Draw and Profile "Desk" both use CTRL+ALT+D']
    # A clash among the other hotkeys alone is not the profiles' to report.
    assert hotkey_problems(Layouts(), {"A": "ctrl+alt+x", "B": "ctrl+alt+x"}, {}) == []


def test_a_new_profile_takes_the_first_free_default_hotkey() -> None:
    layouts = Layouts([Profile("Desk", "ctrl+alt+1", [])])
    assert free_hotkey(layouts, ["Ctrl+Alt+2"]) == "ctrl+alt+3"


def test_the_suggested_hotkey_skips_what_the_keyboard_types() -> None:
    table = {"es": {(ord("1"), False): "|", (ord("2"), False): "@"}}
    assert free_hotkey(Layouts(), [], table) == "ctrl+alt+3"
    every_digit = {"es": {(ord(str(n)), False): "x" for n in range(1, 10)}}
    assert free_hotkey(Layouts(), [], every_digit) == "ctrl+alt+shift+1"
    both = {"es": {**every_digit["es"], (ord("1"), True): "y"}}
    assert free_hotkey(Layouts(), [], both) == "ctrl+alt+shift+2"


def test_a_summary_names_the_primary_screen_first() -> None:
    screens = [
        screen("TWO", 1920, width=2560, height=1440, refresh_hz=144),
        screen("ONE", 0, primary=True),
    ]
    assert summary(screens) == "1920×1080 60 Hz, 2560×1440 144 Hz"


def test_an_unreadable_layouts_file_is_moved_aside_never_overwritten(tmp_path) -> None:
    path = tmp_path / "layouts.json"
    path.write_text("{ not json", encoding="utf-8")
    assert profiles.load(path) == Layouts()
    assert not path.exists()
    assert len(list(tmp_path.glob("layouts.json.unreadable-*"))) == 1

    layouts = Layouts([Profile("Desk", "", [screen("ONE", 0, primary=True)])])
    profiles.save(layouts, path)
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == profiles.VERSION
    assert profiles.load(path) == layouts
