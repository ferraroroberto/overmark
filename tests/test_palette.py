"""The action palette: the match, and the window wired to the tray's actions, offscreen."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.app import (  # noqa: E402
    DRAW_HOTKEY_ID,
    PALETTE_HOTKEY_ID,
    PAUSE_HOTKEY_ID,
    SCENE_HOTKEY_IDS,
    OvermarkApp,
)
from overmark.displays.profiles import Layouts  # noqa: E402
from overmark.palette.model import Entry, search  # noqa: E402
from overmark.palette.window import NOT_HIDDEN  # noqa: E402
from overmark.scenes.model import Scene, Step  # noqa: E402
from overmark.settings.config import Settings, settings_from_dict, settings_to_dict  # noqa: E402
from overmark.system import win32  # noqa: E402

BEHIND = 4242  # the window in front when the palette opens


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def focused(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Fakes Windows: hotkeys register, captures exclude, and the focus calls are recorded."""
    calls: list[int] = []
    monkeypatch.setattr("overmark.app.altgr_table", dict)
    monkeypatch.setattr(win32, "register_hotkey", lambda *_args: True)
    monkeypatch.setattr(win32, "unregister_hotkey", lambda _i: None)
    monkeypatch.setattr(win32, "exclude_from_capture", lambda _hwnd: True)
    monkeypatch.setattr(win32, "foreground_window", lambda: BEHIND)
    monkeypatch.setattr(win32, "set_foreground", lambda hwnd: calls.append(hwnd) or True)
    return calls


@pytest.fixture
def app(qapp, focused, tmp_path):
    made = OvermarkApp(qapp, Settings(), tmp_path / "config.json")
    made.notices = []
    made.tray.showMessage = lambda _title, text: made.notices.append(text)
    made.register_startup_hotkeys()
    made.palette._schedule = lambda _ms, work: work()
    yield made
    made.palette.hide()
    qapp.removeNativeEventFilter(made.hotkey_filter)


def entry_named(app: OvermarkApp, name: str) -> Entry:
    return next(e for e in app.palette.shown() if e.name == name)


def test_a_few_letters_find_the_action_and_word_starts_come_first() -> None:
    entries = [Entry(n, name) for n, name in enumerate(["Snap left", "Pin on top", "Sweep all"])]
    assert [e.name for e in search(entries, "sl")] == ["Snap left", "Sweep all"]
    assert [e.name for e in search(entries, "pin")] == ["Pin on top"]
    assert search(entries, "zz") == []
    assert search(entries, "") == entries


def test_it_lists_every_action_and_runs_one_with_no_hotkey(app, focused: list[int]) -> None:
    scenes = Layouts(scenes=[Scene("Opening talk", "", [Step("unpin_all")])])
    assert app.apply_layouts(scenes) is None

    app.actions[PALETTE_HOTKEY_ID]()
    names = [e.name for e in app.palette.shown()]
    assert "Action palette" not in names
    assert "Scene 2" not in names  # an empty slot is not an action
    assert entry_named(app, "Draw").key_text == "Ctrl+Alt+D"
    assert entry_named(app, "Scene: Opening talk").key_text == "not bound"

    QTest.keyClicks(app.palette.query, "opening")
    assert app.palette.current().hotkey_id == SCENE_HOTKEY_IDS[0]
    focused.clear()
    QTest.keyClick(app.palette.query, Qt.Key.Key_Return)

    assert not app.palette.isVisible()
    assert focused == [BEHIND]  # focus goes back before the action runs
    assert app.notices == ['Scene "Opening talk": 1 skipped.']


def test_the_key_toggles_it_and_escape_closes_it(app, focused: list[int]) -> None:
    app.actions[PALETTE_HOTKEY_ID]()
    assert app.palette.isVisible()
    app.actions[PALETTE_HOTKEY_ID]()
    assert not app.palette.isVisible()

    app.actions[PALETTE_HOTKEY_ID]()
    QTest.keyClick(app.palette.query, Qt.Key.Key_Escape)
    assert not app.palette.isVisible()
    assert focused[-1] == BEHIND


def test_an_unavailable_action_says_why_and_does_not_run(app) -> None:
    ran: list[int] = []
    app.actions[PAUSE_HOTKEY_ID] = lambda: ran.append(PAUSE_HOTKEY_ID)
    app.actions[DRAW_HOTKEY_ID] = lambda: ran.append(DRAW_HOTKEY_ID)
    app.palette.open()
    QTest.keyClicks(app.palette.query, "pause")
    QTest.keyClick(app.palette.query, Qt.Key.Key_Return)

    assert app.palette.isVisible()
    assert app.palette.footer.text() == "Nothing is recording."
    assert ran == []


def test_it_is_not_shown_unless_windows_confirms_it_is_hidden(app, monkeypatch) -> None:
    monkeypatch.setattr(win32, "exclude_from_capture", lambda _hwnd: False)
    app.palette.open()
    assert not app.palette.isVisible()
    assert app.notices == [NOT_HIDDEN]


def test_the_hotkey_can_be_cleared_and_is_saved(app) -> None:
    cleared = settings_from_dict(settings_to_dict(Settings()) | {"hotkey": {"palette": ""}})
    assert cleared.palette_hotkey == ""
    assert PALETTE_HOTKEY_ID not in app.wanted_hotkeys(cleared)
    assert settings_to_dict(cleared)["hotkey"]["palette"] == ""
