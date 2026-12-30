"""The window tools' actions against a fake desktop: what moves, what is pinned, what is named."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.windows import native  # noqa: E402
from overmark.windows.layout import Rect  # noqa: E402
from overmark.windows.native import Screen  # noqa: E402
from overmark.windows.options import WindowOptions  # noqa: E402
from overmark.windows.tools import WindowTools  # noqa: E402

LEFT_SCREEN = Rect(0, 0, 1000, 800)
RIGHT_SCREEN = Rect(1000, 0, 3000, 1600)  # a second screen twice the size
BORDER = 7  # the invisible resize border on the sides and bottom


class Desktop:
    """Windows by handle: each has a visible frame, a title, a program and an elevation."""

    def __init__(self) -> None:
        self.frames: dict[int, Rect] = {}
        self.names: dict[int, tuple[str, str]] = {}
        self.elevated: set[int] = set()
        self.unreadable: set[int] = set()  # elevated, and its elevation cannot be read either
        self.frozen: set[int] = set()  # refuses to move but reports success
        self.topmost: set[int] = set()
        self.maximized: set[int] = set()
        self.watches: list[tuple[int, object]] = []
        self.focused = 0

    def add(self, hwnd: int, frame: Rect, name: str = "Notes", program: str = "notes.exe") -> int:
        self.frames[hwnd] = frame
        self.names[hwnd] = (name, program)
        return hwnd

    def api(self) -> SimpleNamespace:
        desk = self

        def window_rect(hwnd):
            f = desk.frames[hwnd]
            return Rect(f.left - BORDER, f.top, f.right + BORDER, f.bottom + BORDER)

        def set_window_rect(hwnd, rect):
            if hwnd in desk.elevated:
                return native.ERROR_ACCESS_DENIED
            if hwnd not in desk.frozen:
                desk.frames[hwnd] = Rect(
                    rect.left + BORDER, rect.top, rect.right - BORDER, rect.bottom - BORDER
                )
            return 0

        def set_topmost(hwnd, on):
            if hwnd in desk.elevated:
                return native.ERROR_ACCESS_DENIED
            (desk.topmost.add if on else desk.topmost.discard)(hwnd)
            return 0

        class Watch:
            def __init__(self, hwnd, on_event):
                desk.watches.append((hwnd, on_event))
                self.closed = False

            def close(self):
                self.closed = True

        return SimpleNamespace(
            screens=lambda: [
                Screen(LEFT_SCREEN, LEFT_SCREEN, True),
                Screen(RIGHT_SCREEN, RIGHT_SCREEN, False),
            ],
            is_arrangeable=lambda h: h in desk.frames,
            application_windows=lambda: list(desk.frames),
            frame_rect=lambda h: desk.frames.get(h),
            window_rect=window_rect,
            set_window_rect=set_window_rect,
            is_maximized=lambda h: h in desk.maximized,
            is_minimized=lambda h: False,
            restore=lambda h: desk.maximized.discard(h),
            maximize=lambda h: desk.maximized.add(h),
            title=lambda h: desk.names[h][0],
            process_name=lambda h: desk.names[h][1],
            self_elevated=lambda: False,
            window_elevated=lambda h: None if h in desk.unreadable else h in desk.elevated,
            is_topmost=lambda h: h in desk.topmost,
            set_topmost=set_topmost,
            is_window=lambda h: h in desk.frames,
            WindowWatch=Watch,
        )


class FakeBorder:
    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd
        self.follows = 0
        self.closed = False

    def follow(self) -> None:
        self.follows += 1

    def hide(self) -> None:
        pass

    def repaint(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def desk() -> Desktop:
    return Desktop()


@pytest.fixture
def options() -> WindowOptions:
    return WindowOptions()


@pytest.fixture
def tools(qapp, desk: Desktop, options: WindowOptions):
    made = WindowTools(lambda: options, desk.api(), lambda: desk.focused, FakeBorder)
    made.notices = []
    made.notify.connect(made.notices.append)
    return made


def test_snap_left_puts_the_visible_frame_on_the_left_half(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    tools.snap("left")
    assert desk.frames[1] == Rect(0, 0, 500, 800)
    tools.snap("left")
    assert desk.frames[1] == Rect(0, 0, 333, 800)
    assert tools.notices == []


def test_the_grid_steps_through_its_cells(desk, tools, options) -> None:
    options.grid_columns, options.grid_rows = 2, 2
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    tools.grid()
    tools.grid()
    assert desk.frames[1] == Rect(500, 0, 1000, 400)


def test_next_screen_keeps_the_spot_and_scales_it(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(0, 0, 500, 800))
    tools.next_screen()
    assert desk.frames[1] == Rect(1000, 0, 2000, 1600)


def test_previous_screen_goes_back_the_way_next_screen_came(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(1000, 0, 2000, 1600))
    tools.previous_screen()
    assert desk.frames[1] == Rect(0, 0, 500, 800)
    assert tools.notices == []


def test_a_maximised_window_stays_maximised_on_the_previous_screen(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(1100, 100, 1500, 400))
    desk.maximized.add(1)
    tools.previous_screen()
    assert 1 in desk.maximized
    assert desk.frames[1].right <= LEFT_SCREEN.right


def test_a_maximised_window_stays_maximised_on_the_next_screen(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    desk.maximized.add(1)
    tools.next_screen()
    assert 1 in desk.maximized
    assert desk.frames[1].left >= RIGHT_SCREEN.left


def test_an_elevated_window_is_named_and_left_alone(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400), "Admin console", "console.exe")
    desk.elevated.add(1)
    tools.snap("left")
    tools.toggle_pin()
    assert desk.frames[1] == Rect(100, 100, 500, 400)
    assert len(tools.notices) == 2
    assert all('"Admin console" (console.exe)' in n for n in tools.notices)
    assert "runs as administrator" in tools.notices[1]


def test_a_window_whose_elevation_is_unreadable_is_still_named_by_the_denial(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400), "Admin console", "console.exe")
    desk.elevated.add(1)
    desk.unreadable.add(1)
    tools.snap("left")
    tools.toggle_pin()
    assert desk.frames[1] == Rect(100, 100, 500, 400)
    assert len(tools.notices) == 2
    assert all("runs as administrator and Overmark does not" in n for n in tools.notices)


@pytest.mark.windows_only
def test_a_denied_token_marks_a_window_as_elevated(monkeypatch) -> None:
    advapi = SimpleNamespace(OpenProcessToken=lambda *_: 0)
    monkeypatch.setattr(native, "_advapi32", advapi, raising=False)
    monkeypatch.setattr(native.ctypes, "get_last_error", lambda: native.ERROR_ACCESS_DENIED)
    assert native._token_elevated(1, denied=True) is True
    assert native._token_elevated(1) is None
    monkeypatch.setattr(native.ctypes, "get_last_error", lambda: 87)
    assert native._token_elevated(1, denied=True) is None


def test_a_window_that_silently_ignores_the_move_is_named(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400), "Stuck", "stuck.exe")
    desk.frozen.add(1)
    tools.snap("right")
    assert tools.notices == ['"Stuck" (stuck.exe) did not move; it may run as administrator.']


def test_no_focused_window_says_so(desk, tools) -> None:
    tools.snap("up")
    assert tools.notices == ["No window to move: click the window first."]


def test_distribute_tiles_the_screen_and_names_who_it_left_out(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(10, 10, 200, 200))
    desk.add(2, Rect(300, 300, 600, 600))
    desk.add(3, Rect(400, 100, 700, 300), "Admin", "admin.exe")
    desk.add(4, Rect(1500, 100, 1900, 500))  # on the other screen: untouched
    desk.elevated.add(3)
    tools.distribute()
    assert desk.frames[1] == Rect(0, 0, 500, 800)
    assert desk.frames[2] == Rect(500, 0, 1000, 800)
    assert desk.frames[4] == Rect(1500, 100, 1900, 500)
    assert len(tools.notices) == 1 and '"Admin" (admin.exe)' in tools.notices[0]


def test_pin_toggles_on_top_with_a_border_and_unpin_restores(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    tools.toggle_pin()
    assert 1 in desk.topmost
    assert tools.pinned() == [(1, '"Notes" (notes.exe)')]
    tools.toggle_pin()
    assert 1 not in desk.topmost
    assert tools.pinned() == []


def test_unpinning_a_window_that_was_already_on_top_leaves_it_on_top(desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    desk.topmost.add(1)
    tools.toggle_pin()
    tools.unpin_all()
    assert 1 in desk.topmost


def test_the_border_follows_moves_and_a_closed_window_is_dropped(qapp, desk, tools) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    tools.toggle_pin()
    border = tools._pins[1].border
    hwnd, on_event = desk.watches[0]
    on_event(hwnd, native.EVENT_OBJECT_LOCATIONCHANGE)
    on_event(99, native.EVENT_OBJECT_LOCATIONCHANGE)  # another window of the same thread
    assert border.follows == 2  # placed once on pinning, once for its own move
    on_event(hwnd, native.EVENT_OBJECT_DESTROY)
    qapp.processEvents()
    assert tools.pinned() == [] and border.closed


def test_switching_the_border_off_removes_it_and_the_tools_off_unpins(desk, tools, options) -> None:
    desk.focused = desk.add(1, Rect(100, 100, 500, 400))
    tools.toggle_pin()
    options.pin_border = False
    tools.apply_options()
    assert tools._pins[1].border is None
    options.enabled = False
    tools.apply_options()
    assert tools.pinned() == [] and 1 not in desk.topmost


def test_a_scene_pins_a_window_by_its_program_and_title(desk, tools) -> None:
    desk.add(1, Rect(100, 100, 500, 400), "Budget", "sheets.exe")
    desk.add(2, Rect(100, 100, 500, 400), "Agenda", "notes.exe")
    assert tools.pin_matching("Notes.exe", "agenda*") == (True, 'pinned "Agenda" (notes.exe)')
    assert 2 in desk.topmost
    assert tools.pin_matching("notes.exe", "*") == (True, '"Agenda" (notes.exe) is already pinned')
    assert tools.pin_matching("notes.exe", "Minutes") == (
        False,
        "no open window of notes.exe has a title like Minutes",
    )
    desk.elevated.add(1)
    pinned, reason = tools.pin_matching("sheets.exe", "*")
    assert not pinned
    assert "runs as administrator" in reason
