"""The ring around a pinned window: four thin strips, hidden from capture, never clickable.

Four solid strips rather than one window with a transparent middle, so a move repaints a few
thousand pixels and the pinned window's own area is never covered.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter

from overmark.canvas.toolbar import CaptureHidden
from overmark.system import win32
from overmark.theme import theme
from overmark.windows import native
from overmark.windows.layout import Rect

# Ring thickness at 100% scale, in physical pixels; it grows with the pinned window's DPI.
THICKNESS_PX = 3
# Qt answers a DPI change on its own by resizing a strip; this long after a placement the strip
# is put back where it belongs.
SETTLE_MS = 60


class _Strip(CaptureHidden):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Overmark pin border")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.target: Rect | None = None

    def showEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().showEvent(event)
        win32.set_click_through(int(self.winId()), True)

    def place(self, rect: Rect) -> None:
        self.target = rect
        if not self.isVisible():
            self.show()
        native.set_window_rect(int(self.winId()), rect)
        win32.bring_to_top(int(self.winId()))

    def settle(self) -> None:
        if self.target is not None and self.isVisible():
            if native.window_rect(int(self.winId())) != self.target:
                native.set_window_rect(int(self.winId()), self.target)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        QPainter(self).fillRect(self.rect(), QColor(theme.tokens()["accent"]))


def ring(frame: Rect, thickness: int) -> list[Rect]:
    """The four strips just outside ``frame``: top and bottom span the corners."""
    t = thickness
    return [
        Rect(frame.left - t, frame.top - t, frame.right + t, frame.top),
        Rect(frame.left - t, frame.bottom, frame.right + t, frame.bottom + t),
        Rect(frame.left - t, frame.top, frame.left, frame.bottom),
        Rect(frame.right, frame.top, frame.right + t, frame.bottom),
    ]


class PinBorder:
    """Keeps a ring around one window's visible frame."""

    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd
        self._strips = [_Strip() for _ in range(4)]
        self._settle = QTimer()
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(lambda: [s.settle() for s in self._strips])

    def follow(self) -> None:
        """Move the ring to the window, or hide it while the window is minimised or hidden."""
        frame = native.frame_rect(self.hwnd)
        if frame is None or native.is_minimized(self.hwnd) or not native.is_window(self.hwnd):
            self.hide()
            return
        thickness = max(1, round(THICKNESS_PX * native.dpi_scale(self.hwnd)))
        for strip, rect in zip(self._strips, ring(frame, thickness), strict=True):
            strip.place(rect)
        self._settle.start()

    def hide(self) -> None:
        for strip in self._strips:
            strip.hide()

    def repaint(self) -> None:
        for strip in self._strips:
            strip.update()

    def close(self) -> None:
        self._settle.stop()
        for strip in self._strips:
            strip.close()
            strip.deleteLater()
