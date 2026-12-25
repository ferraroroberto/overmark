"""Each Qt screen gets its monitor's overlay, matched by the native monitor handle.

Qt 6 names a screen after the monitor model (``Display A (1)``), while the physical
rectangles come keyed by the device name (``\\\\.\\DISPLAY1``), so the name alone never matches.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.recording.monitors import Monitor  # noqa: E402
from overmark.snap import capture, overlay  # noqa: E402
from overmark.snap.geometry import Rect  # noqa: E402
from overmark.snap.options import SnapOptions  # noqa: E402
from overmark.system import win32  # noqa: E402

# Two monitors of the same model, the second left of and above the primary, mixed size.
OUTPUTS = [
    Monitor(name="\\\\.\\DISPLAY1", x=0, y=0, width=2560, height=1440, dda_index=0),
    Monitor(name="\\\\.\\DISPLAY2", x=-1920, y=-200, width=1920, height=1080, dda_index=1),
]
AREA = Rect(-1920, -200, 2560, 1440)
HANDLES = {101: "\\\\.\\DISPLAY1", 202: "\\\\.\\DISPLAY2"}


class _Native:
    def __init__(self, hmonitor: int) -> None:
        self._hmonitor = hmonitor

    def handle(self) -> int:
        return self._hmonitor


class _Screen:
    """A stand-in for a Windows QScreen: friendly name plus native monitor handle."""

    def __init__(self, name: str, hmonitor: int) -> None:
        self._name = name
        self._native = _Native(hmonitor)

    def name(self) -> str:
        return self._name

    def nativeInterface(self) -> _Native:  # noqa: N802 (Qt API)
        return self._native


class _Window:
    def __init__(self, tool, screen, monitor: Rect, picture) -> None:
        self.screen, self.monitor = screen, monitor

    def show(self) -> None: ...
    def winId(self) -> int:  # noqa: N802 (Qt API)
        return 0

    def activateWindow(self) -> None: ...  # noqa: N802 (Qt API)
    def setFocus(self) -> None: ...  # noqa: N802 (Qt API)
    def hide(self) -> None: ...
    def deleteLater(self) -> None: ...  # noqa: N802 (Qt API)


class _Screens:
    def __init__(self, screens: list[_Screen]) -> None:
        self._screens = screens

    def screens(self) -> list[_Screen]:
        return self._screens


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch):
    QApplication.instance() or QApplication([])
    screens = [_Screen("Display A (1)", 101), _Screen("Display A (2)", 202)]
    monkeypatch.setattr(overlay, "QGuiApplication", _Screens(screens))
    monkeypatch.setattr(overlay, "SnapWindow", _Window)
    monkeypatch.setattr(win32, "display_outputs", lambda: OUTPUTS)
    monkeypatch.setattr(
        win32, "monitor_device_name", lambda hmonitor: HANDLES.get(hmonitor, ""), raising=False
    )
    monkeypatch.setattr(capture, "virtual_screen", lambda: AREA)
    # Mid-grey, so the black-grab check passes.
    monkeypatch.setattr(
        capture, "grab", lambda area: bytearray(b"\x80" * area.width * area.height * 4)
    )
    monkeypatch.setattr(win32, "cursor_position", lambda: (10, 10))
    monkeypatch.setattr(win32, "foreground_window", lambda: 0)
    monkeypatch.setattr(win32, "set_foreground", lambda hwnd: False)
    monkeypatch.setattr(win32, "bring_to_top", lambda hwnd: None)
    tool = overlay.SnapTool(lambda: SnapOptions(), lambda on: None, lambda: None)
    notes: list[str] = []
    tool.notify.connect(notes.append)
    return tool, screens, notes


def test_every_screen_is_matched_to_its_monitor(desk, caplog) -> None:
    tool, screens, notes = desk
    tool.begin()
    assert [(w.screen, w.monitor) for w in tool.windows] == [
        (screens[0], Rect(0, 0, 2560, 1440)),
        (screens[1], Rect(-1920, -200, 0, 880)),
    ]
    assert "left out" not in caplog.text
    assert notes == []
    tool.cancel("test")


def test_no_matched_screen_ends_the_capture_cleanly(desk, monkeypatch, caplog) -> None:
    tool, _, notes = desk
    monkeypatch.setattr(win32, "monitor_device_name", lambda hmonitor: "", raising=False)
    tool.begin()  # must not raise IndexError
    assert tool.windows == []
    assert tool.frame.isNull()
    assert tool._bits == bytearray()
    assert len(notes) == 1 and "no monitor overlay" in notes[0]
    assert "no monitor overlay could be opened" in caplog.text
