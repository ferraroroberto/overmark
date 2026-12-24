"""The menu a toolbar group button opens: one entry per action, its key beside it.

Qt gives an open menu the focus, so the window in front is remembered and handed it back before
an action runs: a window tool then acts on the window the person was using, as its hotkey would.
The toolbar itself never has the focus, so Qt may not see a click in another application; while
the menu is open a short poll closes it on a mouse press outside it or on Esc.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor, QIcon, QMouseEvent
from PySide6.QtWidgets import QMenu, QWidget

from overmark.actions.groups import Group
from overmark.system import win32
from overmark.theme import icons, theme

POLL_MS = 50
# Long enough for the window behind to take the focus back before the action looks for it.
RUN_DELAY_MS = 60


class ActionMenu(QMenu):
    def __init__(self, group: Group, run: Callable[[str], None], parent: QWidget) -> None:
        super().__init__(parent)
        t = theme.tokens()
        # Scrolls rather than wrapping into columns when the list is taller than the screen.
        self.setStyleSheet(theme.stylesheet(t) + "QMenu { menu-scrollable: 1; }")
        self.setToolTipsVisible(True)
        self.setAccessibleName(f"{group.label} actions")
        for item in group.menu:
            icon = QIcon(icons.pixmap(item.icon, t["fg"], theme.ICON_INLINE))
            keys = "unavailable" if item.unavailable else item.keys
            # Text after a tab is the menu's right-hand column.
            action = self.addAction(icon, f"{item.name.replace('&', '&&')}\t{keys}")
            action.setData(item.key)
            action.setToolTip(item.tooltip)
            action.triggered.connect(partial(self._chosen, run, item.key))
        if not group.menu:
            self.addAction("No actions chosen for this group").setEnabled(False)
        self._held = False
        self._previous = 0
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._dismiss_outside)
        self.aboutToShow.connect(self._watch)
        self.aboutToHide.connect(self._poll.stop)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        # A press outside only closes: replayed on the group button, it would open it again.
        outside = not self.rect().contains(event.position().toPoint())
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, outside)
        super().mousePressEvent(event)

    def _chosen(self, run: Callable[[str], None], key: str, _checked: bool = False) -> None:
        win32.set_foreground(self._previous)
        QTimer.singleShot(RUN_DELAY_MS, partial(run, key))

    def _watch(self) -> None:
        self._previous = win32.foreground_window()
        self._held = win32.pointer_pressed()  # the press that opened the menu is not outside it
        self._poll.start()

    def _dismiss_outside(self) -> None:
        held, pressed = self._held, win32.pointer_pressed()
        self._held = pressed
        outside = not self.geometry().contains(QCursor.pos())
        if win32.escape_pressed() or (pressed and not held and outside):
            self.close()
