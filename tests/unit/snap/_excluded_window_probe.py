"""Show a magenta window on the real desktop, grab it, exclude it from capture, grab again.

Run by ``test_snap_capture.py`` in its own process, because the other tests run Qt offscreen.
Prints the magenta pixel counts as ``visible excluded``; exit 3 means the desktop could not
be observed (no interactive session), so the test skips rather than passes.
"""

import ctypes
import sys
import time
from ctypes import wintypes

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from overmark.snap import capture
from overmark.snap.geometry import Rect
from overmark.system import win32

MAGENTA = (255, 0, 255)


def magenta_pixels(app: QApplication, window: QWidget) -> int:
    for _ in range(15):  # let the compositor present the change
        app.processEvents()
        time.sleep(0.02)
    frame = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(int(window.winId()), ctypes.byref(frame))
    bits = capture.grab(Rect(frame.left + 10, frame.top + 10, frame.left + 20, frame.top + 20))
    return sum(1 for i in range(0, len(bits), 4) if (bits[i + 2], bits[i + 1], bits[i]) == MAGENTA)


def main() -> int:
    app = QApplication([])
    window = QWidget(
        None,
        Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool,
    )
    palette = window.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(*MAGENTA))
    window.setPalette(palette)
    window.setAutoFillBackground(True)
    window.setGeometry(40, 40, 60, 60)
    window.show()
    try:
        visible = magenta_pixels(app, window)
    except OSError as error:
        if "(error 5)" not in str(error):
            raise
        return 3  # access denied: the desktop is locked or not shown, so nothing can be observed
    if visible == 0 or not win32.exclude_from_capture(int(window.winId())):
        return 3
    print(visible, magenta_pixels(app, window))
    return 0


if __name__ == "__main__":
    sys.exit(main())
