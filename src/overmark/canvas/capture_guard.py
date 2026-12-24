"""Keeps Qt's own pop-up windows (tooltips and menus) out of screen captures.

Each is a separate top-level window that the toolbar's capture exclusion does not cover, so an
application-wide event filter excludes every one as it shows.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QWidget

from overmark.system import win32

log = logging.getLogger(__name__)

_POPUPS = (Qt.WindowType.ToolTip, Qt.WindowType.Popup)


class CaptureGuard(QObject):
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if (
            event.type() == QEvent.Type.Show
            and isinstance(watched, QWidget)
            and watched.isWindow()
            and watched.windowType() in _POPUPS
        ):
            hwnd = int(watched.winId())
            if not win32.exclude_from_capture(hwnd):
                log.warning("⚠️ %s could not be excluded from capture", type(watched).__name__)
            win32.bring_to_top(hwnd)
        return False
