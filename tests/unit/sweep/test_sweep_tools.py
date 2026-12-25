"""The sweep against a fake desktop: what goes down, what is named, what Undo brings back."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.scenes.outcome import DONE, FAILED, SKIPPED  # noqa: E402
from overmark.sweep.model import HIDE_DESKTOP_ICONS, MINIMIZE, Rule, SweepOptions  # noqa: E402
from overmark.sweep.tools import ShareSweep  # noqa: E402
from overmark.windows.options import WindowOptions  # noqa: E402
from overmark.windows.tools import WindowTools  # noqa: E402

ICONS = 900


class Desktop:
    """Open windows by handle (title, program), which are minimised, elevated or hung."""

    def __init__(self) -> None:
        self.windows = {
            1: ("Inbox", "Mail.exe"),
            2: ("Calendar", "mail.exe"),
            3: ("Team chat", "chat.exe"),
            4: ("Slides", "slides.exe"),
        }
        self.minimised: set[int] = set()
        self.elevated: set[int] = set()
        self.hung: set[int] = set()
        self.icons_shown = True
        self.has_desktop = True

    def api(self) -> SimpleNamespace:
        desk = self

        def minimize(hwnd: int) -> bool:
            desk.minimised.add(hwnd)
            return True

        def set_visible(hwnd: int, visible: bool) -> bool:
            desk.icons_shown = visible
            return True

        return SimpleNamespace(
            application_windows=lambda: [h for h in desk.windows if h not in desk.minimised],
            title=lambda h: desk.windows[h][0],
            process_name=lambda h: desk.windows[h][1],
            self_elevated=lambda: False,
            window_elevated=lambda h: h in desk.elevated,
            is_hung=lambda h: h in desk.hung,
            minimize=minimize,
            is_window=lambda h: h in desk.windows or h == ICONS,
            is_minimized=lambda h: h in desk.minimised,
            show_no_activate=lambda h: desk.minimised.discard(h),
            desktop_icons=lambda: ICONS if desk.has_desktop else 0,
            is_visible=lambda h: desk.icons_shown,
            set_visible=set_visible,
        )


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def desk() -> Desktop:
    return Desktop()


def sweep_with(qapp, desk: Desktop, *rules: Rule) -> ShareSweep:
    api = desk.api()
    windows = WindowTools(lambda: WindowOptions(), api, lambda: 0, lambda _h: None)
    return ShareSweep(lambda: SweepOptions(rules=list(rules)), windows, api)


def test_each_rule_reports_and_a_failure_does_not_stop_the_rest(qapp, desk: Desktop) -> None:
    desk.hung.add(3)
    sweep = sweep_with(
        qapp,
        desk,
        Rule(MINIMIZE, "mail.exe"),
        Rule(MINIMIZE, "chat.exe"),
        Rule(MINIMIZE, "music.exe"),
        Rule(HIDE_DESKTOP_ICONS),
    )
    outcomes = sweep.run()
    assert [(o.status, o.reason) for o in outcomes] == [
        (DONE, "minimised 2 windows"),
        (FAILED, '"Team chat" (chat.exe) is not responding'),
        (SKIPPED, "no open window of music.exe"),
        (DONE, ""),
    ]
    assert desk.minimised == {1, 2}
    assert not desk.icons_shown


def test_a_pattern_and_a_title_narrow_the_windows(qapp, desk: Desktop) -> None:
    sweep_with(qapp, desk, Rule(MINIMIZE, "m*.exe", "inbox")).run()
    assert desk.minimised == {1}


def test_an_elevated_window_is_named_not_skipped(qapp, desk: Desktop) -> None:
    desk.elevated.add(4)
    (outcome,) = sweep_with(qapp, desk, Rule(MINIMIZE, "slides.exe")).run()
    assert outcome.status == FAILED
    assert "runs as administrator" in outcome.reason
    assert 4 not in desk.minimised


def test_hidden_icons_and_a_missing_desktop_are_reported(qapp, desk: Desktop) -> None:
    desk.icons_shown = False
    (outcome,) = sweep_with(qapp, desk, Rule(HIDE_DESKTOP_ICONS)).run()
    assert (outcome.status, outcome.reason) == (SKIPPED, "the desktop icons were already hidden")
    desk.has_desktop = False
    (outcome,) = sweep_with(qapp, desk, Rule(HIDE_DESKTOP_ICONS)).run()
    assert (outcome.status, outcome.reason) == (FAILED, "the desktop was not found")


def test_undo_brings_back_only_what_the_sweep_put_away(qapp, desk: Desktop) -> None:
    desk.minimised.add(4)  # minimised by the person, before the sweep
    sweep = sweep_with(qapp, desk, Rule(MINIMIZE, "mail.exe"), Rule(HIDE_DESKTOP_ICONS))
    sweep.run()
    desk.minimised.discard(2)  # the person opened one again by hand
    assert sweep.undo() == (
        "Share-safe sweep undone: brought back 1 window and the desktop icons."
    )
    assert desk.minimised == {4}
    assert desk.icons_shown
    assert sweep.undo() == "Share-safe sweep: nothing to bring back."


def test_quitting_shows_the_icons_the_sweep_hid(qapp, desk: Desktop) -> None:
    sweep = sweep_with(qapp, desk, Rule(HIDE_DESKTOP_ICONS))
    assert not sweep.release()
    sweep.run()
    assert sweep.release()
    assert desk.icons_shown
