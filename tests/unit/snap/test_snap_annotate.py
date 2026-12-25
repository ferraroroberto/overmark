"""Annotating and window pick on the frozen frame: what ends up in the saved file."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.recording.monitors import Monitor  # noqa: E402
from overmark.snap import capture, overlay, targets  # noqa: E402
from overmark.snap.geometry import Rect  # noqa: E402
from overmark.snap.options import SnapOptions  # noqa: E402
from overmark.system import win32  # noqa: E402
from overmark.windows.layout import Rect as FrameRect  # noqa: E402

AREA = Rect(0, 0, 400, 300)
GREY = QColor(128, 128, 128)


class _Window:
    def __init__(self, tool, screen, monitor: Rect, picture) -> None:
        self.monitor = monitor

    def show(self) -> None: ...
    def hide(self) -> None: ...
    def update(self) -> None: ...
    def winId(self) -> int:  # noqa: N802 (Qt API)
        return 0

    def activateWindow(self) -> None: ...  # noqa: N802 (Qt API)
    def setFocus(self) -> None: ...  # noqa: N802 (Qt API)
    def deleteLater(self) -> None: ...  # noqa: N802 (Qt API)


class _Screen:
    def nativeInterface(self):  # noqa: N802 (Qt API)
        return None

    def name(self) -> str:
        return "one"


class _Screens:
    @staticmethod
    def screens():
        return [_Screen()]


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path):
    QApplication.instance() or QApplication([])
    pointer = [(0, 0)]
    monkeypatch.setattr(overlay, "QGuiApplication", _Screens())
    monkeypatch.setattr(overlay, "SnapWindow", _Window)
    monitor = Monitor(name="one", x=0, y=0, width=400, height=300, dda_index=0)
    monkeypatch.setattr(win32, "display_outputs", lambda: [monitor])
    monkeypatch.setattr(win32, "monitor_device_name", lambda _h: "", raising=False)
    monkeypatch.setattr(capture, "virtual_screen", lambda: AREA)
    monkeypatch.setattr(capture, "grab", lambda a: bytearray(b"\x80" * a.width * a.height * 4))
    monkeypatch.setattr(win32, "cursor_position", lambda: pointer[0])
    monkeypatch.setattr(win32, "foreground_window", lambda: 0)
    monkeypatch.setattr(win32, "set_foreground", lambda hwnd: False)
    monkeypatch.setattr(win32, "bring_to_top", lambda hwnd: None)
    options = SnapOptions(folder=str(tmp_path), copy_to_clipboard=False, file_format="png")
    tool = overlay.SnapTool(lambda: options, lambda on: None, lambda: tmp_path)

    def click(x: int, y: int) -> None:
        pointer[0] = (x, y)
        tool.press()
        tool.release()

    def drag(start: tuple[int, int], end: tuple[int, int]) -> None:
        pointer[0] = start
        tool.press()
        pointer[0] = end
        tool.pointer_moved()
        tool.release()

    return tool, click, drag, lambda: sorted(tmp_path.glob("*.png"))


def saved_colour(path, x: int, y: int) -> QColor:
    return QImage(str(path)).pixelColor(x, y)


def test_the_plain_capture_saves_on_the_second_click(desk) -> None:
    tool, click, _drag, files = desk
    tool.begin()
    click(100, 100)
    click(300, 200)
    assert not tool.in_use
    assert len(files()) == 1


def test_annotation_keeps_the_region_up_until_enter_and_saves_the_ink(desk) -> None:
    tool, click, drag, files = desk
    tool.begin(annotate=True)
    click(100, 100)
    click(300, 200)
    assert tool.in_use and files() == []

    drag((120, 150), (280, 150))  # a pen line in the default preset
    drag((120, 180), (280, 180))
    tool.annotation_key("ctrl+z", "", False)  # takes the second line back
    tool.annotation_key("enter", "\r", False)

    assert not tool.in_use
    [path] = files()
    assert saved_colour(path, 100, 50) == QColor("#FFE600")  # (200, 150) on the desktop
    assert saved_colour(path, 100, 80) == GREY  # the undone line
    assert QImage(str(path)).size().toTuple() == (200, 100)


def test_escape_while_annotating_saves_nothing(desk) -> None:
    tool, click, drag, files = desk
    tool.begin(annotate=True)
    click(100, 100)
    click(300, 200)
    drag((120, 150), (280, 150))
    tool.annotation_key("esc", "", False)
    assert not tool.in_use and files() == []


def test_one_click_takes_the_window_under_the_pointer(desk, monkeypatch) -> None:
    tool, click, _drag, files = desk
    front = targets.Target(Rect(10, 10, 110, 60), "front.exe")
    hidden = targets.Target(Rect(200, 10, 300, 60), "private.exe", hidden=True)
    back = targets.Target(Rect(0, 0, 400, 300), "back.exe")
    monkeypatch.setattr(targets, "list_targets", lambda area: [front, hidden, back])
    notes: list[str] = []
    tool.notify.connect(notes.append)

    tool.begin()
    tool.toggle_window_mode()
    click(250, 30)
    assert tool.in_use and notes == [
        "private.exe not captured: it hides itself from screen capture."
    ]
    click(50, 30)
    assert not tool.in_use
    [path] = files()
    assert QImage(str(path)).size().toTuple() == (100, 50)


def test_a_window_of_an_unreadable_program_is_named(desk) -> None:
    class Api:
        visible_windows = staticmethod(lambda: [1, 2])
        frame_rect = staticmethod(lambda h: FrameRect(-50, 0, 100, 100) if h == 1 else None)
        process_name = staticmethod(lambda h: "")
        title = staticmethod(lambda h: "Untitled")
        capture_hidden = staticmethod(lambda h: False)

    [target] = targets.list_targets(AREA, Api)
    assert target.name == '"Untitled" (program not readable)'
    assert target.rect == Rect(0, 0, 100, 100)  # clipped to the captured area
