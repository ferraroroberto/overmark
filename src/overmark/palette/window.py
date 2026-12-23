"""The palette window: a search box and the list of actions, absent from every capture.

It takes keyboard focus, unlike the toolbar and the panes, so it remembers the window in front
and hands focus back before running an action: a window tool then acts on the window the person
was using, as its hotkey would. It is shown only once Windows confirms the capture exclusion,
and holds no menu or tooltip, which would be separate windows the exclusion does not cover.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from overmark.canvas.overlay import screen_under_cursor
from overmark.palette.model import Entry, search
from overmark.system import win32
from overmark.theme import theme

log = logging.getLogger(__name__)

WIDTH = 560
VISIBLE_ROWS = 10
TOP_SHARE = 0.16  # how far down the screen the box sits
# Long enough for the window behind to take the focus back before the action looks for it.
RUN_DELAY_MS = 60
HINT = "Enter runs · Esc closes"
NOT_HIDDEN = "Action palette not shown: Windows did not confirm it is hidden from capture."


def _later(ms: int, work: Callable[[], None]) -> None:
    QTimer.singleShot(ms, work)


class ActionPalette(QWidget):
    """``entries`` lists the actions as they are now; ``run`` does the one with a hotkey id."""

    def __init__(
        self,
        entries: Callable[[], list[Entry]],
        run: Callable[[int], None],
        notify: Callable[[str], None],
        schedule: Callable[[int, Callable[[], None]], None] = _later,
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Overmark action palette")
        self._entries = entries
        self._run = run
        self._notify = notify
        self._schedule = schedule
        self._previous = 0
        self._listed: list[Entry] = []
        self._shown: list[Entry] = []

        self.query = QLineEdit()
        self.query.setPlaceholderText("Type an action")
        self.query.setAccessibleName("Search actions")
        self.query.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.query.textChanged.connect(lambda _text: self._fill())
        self.query.installEventFilter(self)

        self.list = QTreeWidget()
        self.list.setColumnCount(2)
        self.list.setHeaderHidden(True)
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setAccessibleName("Actions")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.list.verticalScrollBar().setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.list.currentItemChanged.connect(lambda _now, _before: self._describe())
        self.list.itemClicked.connect(lambda _item, _column: self.run_current())

        self.footer = QLabel(HINT)
        self.footer.setObjectName("muted")
        self.footer.setWordWrap(True)

        column = QVBoxLayout(self)
        column.setContentsMargins(*[theme.SPACE_SM] * 4)
        column.setSpacing(theme.SPACE_SM)
        column.addWidget(self.query)
        column.addWidget(self.list)
        column.addWidget(self.footer)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(theme.stylesheet(theme.tokens()) + theme.palette_stylesheet())
        if self.isVisible():
            self._fill()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        t = theme.tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(t["border"]), 1))
        painter.setBrush(QColor(t["card"]))
        area = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(area, theme.RADIUS_MD, theme.RADIUS_MD)
        painter.end()

    # ----- open and close ---------------------------------------------------------

    def toggle(self) -> None:
        if self.isVisible():
            self.dismiss()
        else:
            self.open()

    def open(self) -> None:
        """Show the palette over the screen under the pointer, unless it cannot be hidden."""
        hwnd = int(self.winId())
        if not win32.exclude_from_capture(hwnd):
            log.warning("⚠️ action palette not shown: capture exclusion not confirmed")
            self._notify(NOT_HIDDEN)
            return
        self._previous = win32.foreground_window()
        self._listed = self._entries()
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        self._place()
        self._fill()
        self.show()
        win32.bring_to_top(hwnd)
        self.activateWindow()
        win32.set_foreground(hwnd)
        self.query.setFocus()

    def dismiss(self) -> None:
        """Close and give the focus back to the window that had it."""
        self.hide()
        if self._previous:
            win32.set_foreground(self._previous)

    def raise_above_overlays(self) -> None:
        if self.isVisible():
            win32.bring_to_top(int(self.winId()))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt override)
        super().changeEvent(event)
        # A click elsewhere took the focus: close, and leave the focus where it went.
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self.hide()

    # ----- the list ---------------------------------------------------------------

    def shown(self) -> list[Entry]:
        """The entries listed now, in the order shown."""
        return self._shown

    def current(self) -> Entry | None:
        row = self.list.indexOfTopLevelItem(self.list.currentItem())
        return self._shown[row] if 0 <= row < len(self._shown) else None

    def _fill(self) -> None:
        self._shown = search(self._listed, self.query.text())
        muted = QColor(theme.tokens()["fg_muted"])
        self.list.clear()
        for entry in self._shown:
            item = QTreeWidgetItem([entry.name, entry.key_text])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setForeground(1, muted)
            if entry.unavailable:
                item.setForeground(0, muted)
            self.list.addTopLevelItem(item)
        if self._shown:
            self.list.setCurrentItem(self.list.topLevelItem(0))
        self._describe()

    def _describe(self) -> None:
        entry = self.current()
        if not self._shown:
            self.footer.setText("No action matches.")
        else:
            self.footer.setText(entry.unavailable if entry and entry.unavailable else HINT)

    def _place(self) -> None:
        area = screen_under_cursor().availableGeometry()
        self.list.setFixedHeight(VISIBLE_ROWS * theme.CONTROL_HEIGHT)
        self.setFixedWidth(min(WIDTH, area.width() - 2 * theme.SPACE_MD))
        self.adjustSize()
        top = area.top() + int(area.height() * TOP_SHARE)
        self.move(area.left() + (area.width() - self.width()) // 2, top)

    def _step(self, delta: int) -> None:
        if self._shown:
            row = self.list.indexOfTopLevelItem(self.list.currentItem())
            item = self.list.topLevelItem((row + delta) % len(self._shown))
            self.list.setCurrentItem(item)
            self.list.scrollToItem(item)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if watched is self.query and event.type() == QEvent.Type.KeyPress:
            return self._key(event)
        return super().eventFilter(watched, event)

    def _key(self, event: QKeyEvent) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.dismiss()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.run_current()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._step(1 if key == Qt.Key.Key_Down else -1)
        else:
            return False
        return True

    def run_current(self) -> None:
        """Run the selected action, or keep the palette open and say why it cannot run."""
        chosen = self.current()
        if chosen is None:
            return
        # Read again: what was possible when the palette opened may not be now.
        fresh = next((e for e in self._entries() if e.hotkey_id == chosen.hotkey_id), None)
        if fresh is None or fresh.unavailable:
            self.footer.setText(fresh.unavailable if fresh else "That action is gone.")
            return
        self.dismiss()
        log.info("ℹ️ action palette runs %s", fresh.name)
        self._schedule(RUN_DELAY_MS, partial(self._run, fresh.hotkey_id))
