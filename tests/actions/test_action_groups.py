"""The action groups: nothing with a key is left out of the toolbar menus or the settings page."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collections import Counter  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolTip, QWidget  # noqa: E402

from overmark.actions.registry import (  # noqa: E402
    ACTIONS,
    RECORD_HOTKEY_ID,
    SCENE_HOTKEY_IDS,
)
from overmark.app import OvermarkApp  # noqa: E402
from overmark.canvas.toolbar import Toolbar  # noqa: E402
from overmark.displays.profiles import Layouts  # noqa: E402
from overmark.scenes.model import Scene, Step  # noqa: E402
from overmark.settings import config  # noqa: E402
from overmark.settings.config import Settings, settings_from_dict, settings_to_dict  # noqa: E402
from overmark.settings.keymap import DEFAULT_KEYS  # noqa: E402
from overmark.system import win32  # noqa: E402
from overmark.web.server import create_app  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def excluded(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Fakes Windows: hotkeys register, and the windows kept out of captures are recorded."""
    calls: list[int] = []
    monkeypatch.setattr("overmark.app.altgr_table", dict)
    monkeypatch.setattr(win32, "register_hotkey", lambda *_args: True)
    monkeypatch.setattr(win32, "unregister_hotkey", lambda _i: None)
    monkeypatch.setattr(win32, "exclude_from_capture", lambda hwnd: calls.append(hwnd) or True)
    return calls


@pytest.fixture
def app(qapp, excluded, tmp_path):
    made = OvermarkApp(qapp, Settings(), tmp_path / "config.json")
    made.tray.showMessage = lambda _title, _text: None
    made.register_startup_hotkeys()
    made.toolbar.refresh()  # as ``start`` does
    yield made
    qapp.removeEventFilter(made.capture_guard)
    qapp.removeNativeEventFilter(made.hotkey_filter)


def menu_keys(bar: Toolbar, group: str) -> list[str]:
    bar.open_group(group)
    keys = [action.data() for action in bar.menu.actions()]
    bar.menu.close()
    return keys


def test_every_command_with_a_key_is_in_exactly_one_group(app) -> None:
    in_groups = Counter(action.hotkey_id for action in ACTIONS if action.hotkey_id)
    assert in_groups == Counter(list(app.actions))  # the hotkey table and the registry agree
    assert len({action.key for action in ACTIONS}) == len(ACTIONS)
    assert {action.draw_key for action in ACTIONS if action.draw_key} == set(DEFAULT_KEYS)
    for action in ACTIONS:
        if not action.hotkey_id and action.key != "laser":
            assert action.key in app._draw_key_actions()


def test_the_toolbar_and_the_settings_page_list_the_same_actions(app, tmp_path) -> None:
    scene = Scene("Opening talk", "", [Step("unpin_all")])
    assert app.apply_layouts(Layouts(scenes=[scene])) is None

    class Backend:
        action_groups = staticmethod(app.action_groups)

    web = create_app(Backend(), git_sha="x", built_at="x", pid=1, restart_dir=tmp_path)
    client = TestClient(web, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    listed = client.get("/api/actions").json()["groups"]
    assert [group["id"] for group in listed] == ["drawing", "recording", "screen"]
    for group in listed:
        assert menu_keys(app.toolbar, group["id"]) == [item["key"] for item in group["items"]]
    every = [item["key"] for group in listed for item in group["items"]]
    assert "scene_1" in every and "scene_2" not in every


def test_the_choice_of_actions_and_their_order_survives_a_restart(app, tmp_path) -> None:
    raw = settings_to_dict(app.controller.settings)
    raw["menus"]["recording"] = {"order": ["record_pause"], "hidden": ["record_toggle"]}
    assert app.apply_settings(settings_from_dict(raw)) is None
    assert menu_keys(app.toolbar, "recording") == ["record_pause"]

    saved = config.load(tmp_path / "config.json", tmp_path / "no-sample.json")
    assert saved.menus["recording"].arrange(["record_toggle", "record_pause"])[0] == "record_pause"
    assert saved.menus["recording"].hidden == ["record_toggle"]


def test_tooltips_follow_a_rebound_key_and_say_when_there_is_none(app) -> None:
    bar = app.toolbar
    assert bar.draw_button.toolTip() == "Toggle drawing (Ctrl+Alt+D, Esc while drawing)"
    assert bar.group_buttons["screen"].toolTip() == "Screen actions (not bound)"
    assert bar.swatches[0].toolTip() == "1: yellow (1 while drawing)"

    raw = settings_to_dict(app.controller.settings)
    raw["hotkey"] |= {"toggle_draw": "ctrl+alt+j", "preset_1": "ctrl+alt+1", "palette": ""}
    assert app.apply_settings(settings_from_dict(raw)) is None

    assert bar.draw_button.toolTip() == "Toggle drawing (Ctrl+Alt+J, Esc while drawing)"
    assert bar.swatches[0].toolTip() == "1: yellow (Ctrl+Alt+1, 1 while drawing)"
    bar.open_group("screen")
    tips = {action.data(): action.toolTip() for action in bar.menu.actions()}
    bar.menu.close()
    assert tips["palette"] == "Action palette (not bound)"
    assert tips["window_left"] == "Snap left (Ctrl+Alt+Left)"


def test_the_mouse_starts_and_stops_a_recording(app, monkeypatch) -> None:
    ran: list[str] = []
    focused: list[int] = []
    monkeypatch.setattr(win32, "foreground_window", lambda: 4242)  # the window in front
    monkeypatch.setattr(win32, "set_foreground", lambda hwnd: focused.append(hwnd) or True)
    app.actions[RECORD_HOTKEY_ID] = lambda: ran.append("toggle")
    for _press in ("start", "stop"):
        app.toolbar.open_group("recording")
        app.toolbar.menu.actions()[0].trigger()
        app.toolbar.menu.close()
        QTest.qWait(100)
    assert ran == ["toggle", "toggle"]
    assert focused == [4242, 4242]  # the focus goes back before each action runs
    assert app.run_action(f"scene_{len(SCENE_HOTKEY_IDS)}") == "That action is gone."


def test_menus_and_tooltips_are_kept_out_of_captures(app, excluded: list[int]) -> None:
    excluded.clear()
    app.toolbar.open_group("drawing")
    assert int(app.toolbar.menu.winId()) in excluded
    app.toolbar.menu.close()

    excluded.clear()
    over = QWidget()
    QToolTip.showText(over.pos(), "Pen (P while drawing)", over)
    assert excluded
    QToolTip.hideText()
