"""The keep-or-revert prompt shown after a display profile is applied.

It counts down and reverts on its own, so a profile that leaves a screen dark never strands
anyone: doing nothing puts the old settings back. Enter keeps, Esc reverts.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from overmark.theme import theme

CONFIRM_SECONDS = 15
TICK_MS = 1000


def _stylesheet() -> str:
    t = theme.tokens()
    return (
        theme.stylesheet(t)
        + f"""
    QWidget#displayPrompt {{
        background: {t["card"]}; border: 1px solid {t["border"]};
        border-radius: {theme.RADIUS_MD}px;
    }}
    QPushButton {{
        min-height: {theme.CONTROL_HEIGHT}px; padding: 0 {theme.SPACE_MD}px;
        border-radius: {theme.RADIUS_SM}px; font-weight: 600;
        background: {t["control_fill"]}; border: 1px solid {t["control_border"]}; color: {t["fg"]};
    }}
    QPushButton#keep {{
        background: {t["accent_fill"]}; border: 1px solid {t["accent_fill"]};
        color: {t["accent_fg"]};
    }}
    """
    )


class ConfirmPrompt(QWidget):
    """Top-most and focused, centred on the primary screen; emits exactly one of its signals."""

    kept = Signal()
    reverted = Signal()

    def __init__(self, name: str) -> None:
        flags = (
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        super().__init__(None, flags)
        self.setObjectName("displayPrompt")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle("Keep these display settings?")
        self.setStyleSheet(_stylesheet())
        self._left = CONFIRM_SECONDS
        self._done = False

        heading = QLabel(f'Keep the display profile "{name}"?')
        heading.setObjectName("heading")
        self._count = QLabel()
        self._count.setObjectName("muted")
        revert = QPushButton("Revert")
        revert.clicked.connect(self.revert)
        keep = QPushButton("Keep")
        keep.setObjectName("keep")
        keep.setDefault(True)
        keep.clicked.connect(self.keep)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(revert)
        buttons.addWidget(keep)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.SPACE_LG, theme.SPACE_LG, theme.SPACE_LG, theme.SPACE_LG)
        layout.setSpacing(theme.SPACE_MD)
        layout.addWidget(heading)
        layout.addWidget(self._count)
        layout.addLayout(buttons)

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._show_count()

    def start(self) -> None:
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.center() - self.rect().center())
        self.show()
        self.raise_()
        self.activateWindow()
        self._timer.start()

    def _show_count(self) -> None:
        self._count.setText(f"Going back to the previous settings in {self._left} s.")

    def _tick(self) -> None:
        self._left -= 1
        if self._left <= 0:
            self.revert()
        else:
            self._show_count()

    def _finish(self, emit: Callable[[], object]) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        self.close()
        self.deleteLater()
        emit()

    def keep(self) -> None:
        self._finish(self.kept.emit)

    def revert(self) -> None:
        self._finish(self.reverted.emit)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt override)
        # Closed any other way (Alt+F4) counts as not confirmed.
        super().closeEvent(event)
        self.revert()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt override)
        if event.key() == Qt.Key.Key_Escape:
            self.revert()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.keep()
        else:
            super().keyPressEvent(event)
