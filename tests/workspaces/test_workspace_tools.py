"""Capturing and applying a workspace on an invented desk: moves, starts, timeouts, notices."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import dataclass, replace  # noqa: E402
from pathlib import PureWindowsPath  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.displays.profiles import Layouts  # noqa: E402
from overmark.windows.layout import Rect  # noqa: E402
from overmark.workspaces.model import Workspace  # noqa: E402
from overmark.workspaces.tools import Workspaces  # noqa: E402

NOTES = r"C:\Apps\Notes\notes.exe"
SHEETS = r"C:\Apps\Sheets\sheets.exe"
STORE = r"C:\Windows\System32\ApplicationFrameHost.exe"
ELEVATED = 5  # ERROR_ACCESS_DENIED, what SetWindowPos answers for an administrator's window


@dataclass
class Win:
    exe: str
    cls: str
    title: str
    frame: Rect
    maximized: bool = False
    minimized: bool = False


class Desk:
    """Two screens, the right one numbered 2, and windows that move where they are sent."""

    def __init__(self) -> None:
        self.areas = [Rect(1920, 0, 3840, 1080), Rect(0, 0, 1920, 1080)]
        self.windows: dict[int, Win] = {}
        self.unreadable: set[int] = set()
        self.elevated: set[int] = set()
        self.started: list[tuple[str, str]] = []
        self.on_start: dict[str, Win] = {}  # program to the window it opens when started
        self.refuse_start = ""
        self.now = 0.0
        self.next_hwnd = 100

    def open(self, win: Win) -> int:
        self.next_hwnd += 1
        self.windows[self.next_hwnd] = win
        return self.next_hwnd

    def start(self, exe: str, args: str) -> None:
        if self.refuse_start:
            raise FileNotFoundError(2, self.refuse_start)
        self.started.append((PureWindowsPath(exe).name, args))
        if exe in self.on_start:
            self.open(replace(self.on_start[exe]))

    def set_rect(self, hwnd: int, rect: Rect) -> int:
        if hwnd in self.elevated:
            return ELEVATED
        self.windows[hwnd].frame = rect
        return 0

    def api(self) -> SimpleNamespace:
        w = self.windows

        def listed(include_minimized: bool) -> list[int]:
            return [h for h, win in w.items() if include_minimized or not win.minimized]

        return SimpleNamespace(
            application_windows=listed,
            process_path=lambda h: "" if h in self.unreadable else w[h].exe,
            process_name=lambda h: "" if h in self.unreadable else PureWindowsPath(w[h].exe).name,
            class_name=lambda h: w[h].cls,
            title=lambda h: w[h].title,
            screens=lambda: [SimpleNamespace(area=a, work=a, primary=False) for a in self.areas],
            frame_rect=lambda h: w[h].frame,
            window_rect=lambda h: w[h].frame,
            set_window_rect=self.set_rect,
            is_maximized=lambda h: w[h].maximized,
            is_minimized=lambda h: w[h].minimized,
            restore=lambda h: (
                setattr(w[h], "maximized", False) or setattr(w[h], "minimized", False)
            ),
            maximize=lambda h: setattr(w[h], "maximized", True),
            is_window=lambda h: h in w,
        )


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def desk() -> Desk:
    return Desk()


@pytest.fixture
def tools(qapp, desk: Desk):
    holder = SimpleNamespace(layouts=Layouts())
    tools = Workspaces(lambda: holder.layouts, desk.api(), desk.start, lambda: desk.now)
    tools.holder = holder
    tools.notices = []
    tools.notify.connect(tools.notices.append)
    return tools


def save(tools: Workspaces, name: str = "Writing", **options) -> None:
    spots, _left_out = tools.capture()
    tools.holder.layouts.workspaces = [Workspace(name, spots=spots, **options)]


def test_capture_and_apply_put_ordinary_apps_back_where_they_were(tools, desk: Desk) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(100, 100, 900, 700)))
    sheets = desk.open(Win(SHEETS, "SheetsFrame", "Budget", Rect(1920, 0, 3840, 1080), True))
    save(tools)
    spots = tools.holder.layouts.workspaces[0].spots
    assert [(s.monitor, s.x, s.y, s.maximized) for s in spots] == [
        (1, 100, 100, False),
        (2, 0, 0, True),
    ]

    desk.windows[notes].frame = Rect(2000, 500, 2400, 800)
    desk.windows[sheets].maximized = False
    desk.windows[sheets].frame = Rect(10, 10, 500, 500)
    assert tools.apply(0) is None
    assert desk.windows[notes].frame == Rect(100, 100, 900, 700)
    assert desk.windows[sheets].frame == Rect(1920, 0, 3840, 1080)
    assert desk.windows[sheets].maximized
    assert desk.started == []
    assert tools.notices == ['Workspace "Writing": 2 of 2 windows in place.']
    assert not tools.busy


def test_a_window_whose_program_cannot_be_read_is_left_out_by_name(tools, desk: Desk) -> None:
    desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(0, 0, 800, 600)))
    console = desk.open(Win(r"C:\Tools\console.exe", "Console", "Admin Console", Rect(0, 0, 9, 9)))
    desk.unreadable.add(console)
    spots, left_out = tools.capture()
    assert [s.program for s in spots] == ["notes.exe"]
    assert left_out == ['"Admin Console"']


def test_a_closed_app_is_started_and_its_new_window_placed(tools, desk: Desk) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(100, 100, 900, 700)))
    save(tools)
    del desk.windows[notes]
    desk.on_start[NOTES] = Win(NOTES, "NotesWindow", "Untitled", Rect(5, 5, 200, 200))
    tools.holder.layouts.workspaces[0].spots[0] = replace(
        tools.holder.layouts.workspaces[0].spots[0], args="--new"
    )
    assert tools.apply(0) is None
    assert desk.started == [("notes.exe", "--new")]
    assert tools.busy
    tools._tick()
    (fresh,) = desk.windows.values()
    assert fresh.frame == Rect(100, 100, 900, 700)
    assert tools.notices == ['Workspace "Writing": 1 of 1 windows in place.']


def test_an_app_that_shows_no_new_window_in_time_is_named(tools, desk: Desk) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(100, 100, 900, 700)))
    save(tools)
    del desk.windows[notes]
    tools.apply(0)  # started, but it opens nothing new (a tab in a running window, say)
    tools._tick()
    assert tools.busy
    desk.now = 15.0
    tools._tick()
    assert not tools.busy
    assert tools.notices == [
        'Workspace "Writing": 0 of 1 windows in place. '
        "Could not place notes.exe: no new window within 15 s."
    ]


def test_with_move_off_an_open_app_is_started_again_and_left_alone(tools, desk: Desk) -> None:
    old = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(100, 100, 900, 700)))
    save(tools, move_existing=False)
    desk.windows[old].frame = Rect(0, 0, 50, 50)
    desk.on_start[NOTES] = Win(NOTES, "NotesWindow", "Untitled", Rect(5, 5, 200, 200))
    tools.apply(0)
    tools._tick()
    assert desk.started == [("notes.exe", "")]
    assert desk.windows[old].frame == Rect(0, 0, 50, 50)
    new = max(desk.windows)
    assert desk.windows[new].frame == Rect(100, 100, 900, 700)


def test_a_start_failure_a_store_app_and_an_administrator_window_are_each_named(
    tools, desk: Desk
) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(0, 0, 800, 600)))
    store = desk.open(Win(STORE, "ApplicationFrameWindow", "Calendar", Rect(0, 0, 800, 600)))
    admin = desk.open(Win(SHEETS, "SheetsFrame", "Budget", Rect(0, 0, 800, 600)))
    save(tools)
    del desk.windows[notes], desk.windows[store]
    desk.elevated.add(admin)
    desk.refuse_start = "notes.exe is no longer installed there"
    tools.apply(0)
    (notice,) = tools.notices
    assert notice.startswith('Workspace "Writing": 0 of 3 windows in place.')
    assert "Could not start notes.exe: notes.exe is no longer installed there." in notice
    assert "Could not start ApplicationFrameHost.exe" in notice
    assert "Windows refused to move" in notice and "(sheets.exe)" in notice


def test_a_missing_screen_sends_the_window_to_screen_1_and_says_so(tools, desk: Desk) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(2020, 100, 2820, 700)))
    save(tools)
    desk.areas = [Rect(0, 0, 1920, 1080)]
    tools.apply(0)
    assert desk.windows[notes].frame == Rect(100, 100, 900, 700)
    assert "notes.exe went to screen 1: screen 2 is not connected." in tools.notices[0]


def test_a_second_apply_waits_for_the_first(tools, desk: Desk) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(0, 0, 800, 600)))
    save(tools)
    del desk.windows[notes]
    tools.apply(0)
    assert tools.apply(0) == 'Workspace "Writing" is still opening; wait for it to finish.'
    assert tools.apply(5) == "There is no such workspace."


def test_a_scene_hears_how_the_workspace_went(tools, desk: Desk) -> None:
    notes = desk.open(Win(NOTES, "NotesWindow", "a.txt", Rect(100, 100, 900, 700)))
    save(tools)
    heard = []
    tools.apply(0, lambda placed, text: heard.append((placed, text)))
    del desk.windows[notes]
    tools.apply(0, lambda placed, text: heard.append((placed, text)))
    desk.now = 15.0
    tools._tick()
    assert heard == [
        (True, 'Workspace "Writing": 1 of 1 windows in place.'),
        (
            False,
            'Workspace "Writing": 0 of 1 windows in place. '
            "Could not place notes.exe: no new window within 15 s.",
        ),
    ]
