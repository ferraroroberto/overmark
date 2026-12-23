"""The tray's global hotkeys, offscreen, with Windows' registration faked."""

import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.altgr.collision import AltGrTable  # noqa: E402
from overmark.app import (  # noqa: E402
    ANNOTATE_HOTKEY_ID,
    DRAW_HOTKEY_ID,
    PRESENTER_HOTKEY_IDS,
    PRESET_HOTKEY_IDS,
    PROFILE_HOTKEY_IDS,
    SCENE_HOTKEY_IDS,
    SNAP_HOTKEY_ID,
    WINDOW_HOTKEY_IDS,
    WORKSPACE_HOTKEY_IDS,
    OvermarkApp,
)
from overmark.displays.profiles import Layouts, Profile, Screen  # noqa: E402
from overmark.scenes.model import Scene, Step  # noqa: E402
from overmark.settings.config import Settings  # noqa: E402
from overmark.settings.keymap import parse_hotkey  # noqa: E402
from overmark.system import win32  # noqa: E402
from overmark.workspaces.model import Spot, Workspace  # noqa: E402


class Windows:
    """Stands in for RegisterHotKey: refuses the ``taken`` combos, remembers the rest."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.taken: set[tuple[int, int]] = set()
        self.registered: dict[int, int] = {}  # id to virtual key
        self.pressed = 0
        self.altgr: AltGrTable = {}  # what AltGr types: none, whatever keyboard runs the tests
        monkeypatch.setattr("overmark.app.altgr_table", lambda: self.altgr)
        monkeypatch.setattr(win32, "register_hotkey", self.register)
        monkeypatch.setattr(win32, "unregister_hotkey", lambda i: self.registered.pop(i, None))
        monkeypatch.setattr(win32, "hotkey_id_from_msg", lambda _message: self.pressed)

    def take(self, combo: str) -> None:
        self.taken.add(parse_hotkey(combo))

    def register(self, hotkey_id: int, modifiers: int, vk: int) -> bool:
        if (modifiers, vk) in self.taken:
            return False
        self.registered[hotkey_id] = vk
        return True


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> Windows:
    return Windows(monkeypatch)


@pytest.fixture
def make_app(qapp, windows: Windows, tmp_path):
    made: list[OvermarkApp] = []

    def make(**preset_hotkeys: str) -> OvermarkApp:
        settings = Settings()
        for name, combo in preset_hotkeys.items():
            settings.preset_hotkeys[int(name.removeprefix("preset_")) - 1] = combo
        app = OvermarkApp(qapp, settings, tmp_path / "config.json")
        app.notices = []
        app.tray.showMessage = lambda _title, text: app.notices.append(text)
        made.append(app)
        app.register_startup_hotkeys()
        return app

    yield make
    for app in made:
        qapp.removeNativeEventFilter(app.hotkey_filter)


def edited(app: OvermarkApp, **changes) -> Settings:
    settings = copy.deepcopy(app.controller.settings)
    for name, value in changes.items():
        setattr(settings, name, value)
    return settings


def presets(**combos: str) -> list[str]:
    return [combos.get(f"preset_{n}", "") for n in range(1, 8)]


def press(app: OvermarkApp, windows: Windows, hotkey_id: int) -> None:
    windows.pressed = hotkey_id
    app.hotkey_filter.nativeEventFilter(b"windows_generic_MSG", 0)


def test_no_preset_hotkey_is_registered_by_default(make_app, windows: Windows) -> None:
    make_app()
    assert not set(windows.registered) & set(PRESET_HOTKEY_IDS)
    assert DRAW_HOTKEY_ID in windows.registered


def test_a_preset_hotkey_picks_the_preset_and_starts_drawing(make_app, windows: Windows) -> None:
    app = make_app(preset_3="ctrl+alt+3", preset_7="ctrl+alt+7")

    press(app, windows, PRESET_HOTKEY_IDS[2])
    assert app.controller.drawing
    assert app.controller.cycler.index == 2

    press(app, windows, PRESET_HOTKEY_IDS[6])  # already drawing: only the preset changes
    assert app.controller.drawing
    assert app.controller.cycler.index == 6


def test_every_hotkey_refused_at_startup_is_named_in_one_notice(make_app, windows) -> None:
    windows.take("ctrl+alt+1")
    windows.take("ctrl+alt+2")
    app = make_app(preset_1="ctrl+alt+1", preset_2="ctrl+alt+2")
    assert app.notices == [
        "Hotkey not registered: Preset 1 (CTRL+ALT+1), Preset 2 (CTRL+ALT+2). "
        "Pick another in Settings."
    ]


def test_a_refused_combo_changes_nothing(make_app, windows: Windows) -> None:
    app = make_app(preset_1="ctrl+alt+1")
    before = dict(windows.registered)
    windows.take("ctrl+alt+9")

    problem = app.apply_settings(edited(app, preset_hotkeys=presets(preset_1="ctrl+alt+9")))

    assert problem == "Used by another app: Ctrl+Alt+9"
    assert windows.registered == before
    assert app.controller.settings.preset_hotkeys == presets(preset_1="ctrl+alt+1")


def test_hotkeys_refused_earlier_do_not_block_a_save(make_app, windows: Windows) -> None:
    windows.take("ctrl+alt+1")
    windows.take("ctrl+alt+2")
    app = make_app(preset_1="ctrl+alt+1", preset_2="ctrl+alt+2")

    # Move one off its taken combo while the other is still refused, then clear that one.
    first = presets(preset_1="ctrl+alt+5", preset_2="ctrl+alt+2")
    assert app.apply_settings(edited(app, preset_hotkeys=first)) is None
    assert PRESET_HOTKEY_IDS[0] in windows.registered
    assert app.apply_settings(edited(app, preset_hotkeys=presets(preset_1="ctrl+alt+5"))) is None
    assert PRESET_HOTKEY_IDS[1] not in windows.registered


def test_clearing_and_swapping_preset_hotkeys(make_app, windows: Windows) -> None:
    app = make_app(preset_1="ctrl+alt+1", preset_2="ctrl+alt+2")

    swapped = presets(preset_1="ctrl+alt+2", preset_2="ctrl+alt+1")
    assert app.apply_settings(edited(app, preset_hotkeys=swapped)) is None
    assert windows.registered[PRESET_HOTKEY_IDS[0]] == ord("2")
    assert windows.registered[PRESET_HOTKEY_IDS[1]] == ord("1")

    assert app.apply_settings(edited(app, preset_hotkeys=presets())) is None
    assert not set(windows.registered) & set(PRESET_HOTKEY_IDS)


def test_the_screenshot_hotkey_follows_its_switch(make_app, windows: Windows) -> None:
    app = make_app()
    assert windows.registered[SNAP_HOTKEY_ID] == ord("S")
    assert app.snap_action.isVisible()

    off = edited(app)
    off.snap.enabled = False
    assert app.apply_settings(off) is None
    assert SNAP_HOTKEY_ID not in windows.registered
    assert not app.snap_action.isVisible()

    on = edited(app)
    on.snap.enabled = True
    assert app.apply_settings(on) is None
    assert SNAP_HOTKEY_ID in windows.registered


def test_window_hotkeys_register_and_leave_when_the_tools_are_off(make_app, windows) -> None:
    app = make_app()
    assert set(WINDOW_HOTKEY_IDS.values()) <= set(windows.registered)
    off = copy.deepcopy(app.controller.settings)
    off.windows.enabled = False
    assert app.apply_settings(off) is None
    assert not set(WINDOW_HOTKEY_IDS.values()) & set(windows.registered)


def test_display_profile_hotkeys_follow_the_saved_profiles(make_app, windows, tmp_path) -> None:
    app = make_app()
    screen = Screen("ABC1234", "Desk Screen", 0, 0, 1920, 1080, 60, 0, True)
    layouts = Layouts([Profile("Desk", "ctrl+alt+1", [screen]), Profile("Away", "", [screen])])
    assert app.apply_layouts(layouts) is None
    assert windows.registered[PROFILE_HOTKEY_IDS[0]] == ord("1")
    assert PROFILE_HOTKEY_IDS[1] not in windows.registered
    assert (tmp_path / "layouts.json").exists()

    windows.take("ctrl+alt+2")
    layouts.profiles[0].hotkey = "ctrl+alt+2"
    assert app.apply_layouts(layouts) == "Used by another app: Ctrl+Alt+2"
    assert windows.registered[PROFILE_HOTKEY_IDS[0]] == ord("1")
    assert app.displays.layouts.profiles[0].hotkey == "ctrl+alt+1"


def test_a_workspace_hotkey_registers_and_is_bound_to_that_workspace(make_app, windows) -> None:
    app = make_app()
    spot = Spot(r"C:\Apps\Notes\notes.exe", "NotesWindow", "*", 1, 0, 0, 800, 600)
    layouts = Layouts([], [Workspace("Writing", "ctrl+alt+w", spots=[spot])])
    assert app.apply_layouts(layouts) is None
    assert windows.registered[WORKSPACE_HOTKEY_IDS[0]] == ord("W")
    # Pressing it would apply against this PC's real windows, so the test reads what it calls.
    action = app.hotkey_filter._callbacks[WORKSPACE_HOTKEY_IDS[0]]
    assert (action.func, action.args) == (app.workspaces.apply, (0,))


def test_a_scene_hotkey_runs_that_scene_and_its_outcome_is_a_notice(make_app, windows) -> None:
    app = make_app()
    # Unpinning with nothing pinned is the one step that leaves this PC as it was.
    layouts = Layouts(scenes=[Scene("Talk", "ctrl+alt+j", [Step("unpin_all")])])
    assert app.apply_layouts(layouts) is None
    assert windows.registered[SCENE_HOTKEY_IDS[0]] == ord("J")
    app.hotkey_filter._callbacks[SCENE_HOTKEY_IDS[0]]()
    assert app.notices == ['Scene "Talk": 1 skipped.']
    assert app.run_scene("talk") is None
    assert app.run_scene("Lecture") == 'There is no scene named "Lecture".'


def test_presenter_and_sweep_hotkeys_register_and_an_empty_cue_card_says_so(
    make_app, windows
) -> None:
    app = make_app()
    assert set(PRESENTER_HOTKEY_IDS.values()) <= set(windows.registered)
    assert windows.registered[PRESENTER_HOTKEY_IDS["presenter_timer"]] == ord("T")
    # The sweep would act on this PC's real windows, so the test reads what it calls.
    assert app.hotkey_filter._callbacks[PRESENTER_HOTKEY_IDS["share_sweep"]] == app.run_sweep
    press(app, windows, PRESENTER_HOTKEY_IDS["presenter_cues"])
    assert app.notices == ["The cue card is empty: write your cues in Settings."]
    assert not app.presenter.cues_shown

    cleared = copy.deepcopy(app.controller.settings)
    cleared.presenter_hotkeys["presenter_timer"] = ""
    assert app.apply_settings(cleared) is None
    assert PRESENTER_HOTKEY_IDS["presenter_timer"] not in windows.registered


def test_a_hotkey_the_keyboard_types_is_not_registered_and_is_named_at_startup(
    make_app, windows: Windows
) -> None:
    windows.altgr = {"es": {(ord("2"), False): "@"}}
    app = make_app(preset_1="ctrl+alt+1", preset_2="ctrl+alt+2")
    assert PRESET_HOTKEY_IDS[0] in windows.registered
    assert PRESET_HOTKEY_IDS[1] not in windows.registered
    assert app.notices == [
        "Hotkey not registered: Preset 2 (CTRL+ALT+2). Pick another in Settings."
    ]
    # The saved key is kept for the owner to replace, not rebound.
    assert app.controller.settings.preset_hotkeys[1] == "ctrl+alt+2"


def test_a_save_may_not_register_a_hotkey_the_keyboard_types(make_app, windows: Windows) -> None:
    app = make_app(preset_1="ctrl+alt+1")
    windows.altgr = {"es": {(ord("2"), False): "@"}}
    problem = app.apply_settings(edited(app, preset_hotkeys=presets(preset_1="ctrl+alt+2")))
    assert problem == "Ctrl+Alt+2 types @ on this keyboard; pick another"
    assert windows.registered[PRESET_HOTKEY_IDS[0]] == ord("1")


def test_the_annotate_hotkey_is_its_own_and_can_be_cleared(make_app, windows: Windows) -> None:
    app = make_app()
    assert windows.registered[ANNOTATE_HOTKEY_ID] == windows.registered[SNAP_HOTKEY_ID]

    assert app.apply_settings(edited(app, annotate_hotkey="")) is None
    assert ANNOTATE_HOTKEY_ID not in windows.registered
    assert SNAP_HOTKEY_ID in windows.registered
    assert "Annotate screenshot" not in [entry.name for entry in app.palette_entries()]
