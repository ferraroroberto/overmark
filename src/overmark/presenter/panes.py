"""The presenter-only panes: a countdown timer and a cue card, visible on this PC's screen and
absent from every screenshot, recording and screen share.

Both are capture-excluded through ``SetWindowDisplayAffinity``, like the toolbar. A pane is
shown only after Windows confirms the exclusion: if it does not, the pane stays hidden and a
notice says why, because notes the audience was never meant to see must not leak by default.
Both sit in the top-left corner of the screen under the pointer (the toolbar holds the top
centre and the recording chip the top right) and let clicks through to what is below.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QScreen

from overmark.canvas.overlay import screen_under_cursor
from overmark.canvas.toolbar import TOP_MARGIN, CaptureHidden
from overmark.presenter.options import ENDING, OVER, PresenterOptions, countdown
from overmark.system import win32
from overmark.theme import theme

log = logging.getLogger(__name__)

TICK_MS = 250  # a second boundary is shown within a quarter of a second
CUE_WIDTH = 360
CUE_MAX_SCREEN_SHARE = 0.6  # a long card stops at this much of the screen's height
PHASE_COLOURS = {ENDING: "attention_text", OVER: "danger_text"}


class PresenterPane(CaptureHidden):
    """A click-through pane that is only ever shown hidden from capture."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def show_out_of_capture(self) -> bool:
        """Exclude the pane from capture, then show it; False (and hidden) when Windows does
        not confirm the exclusion."""
        if not win32.exclude_from_capture(int(self.winId())):
            log.warning("⚠️ %s not shown: capture exclusion not confirmed", self.windowTitle())
            return False
        self.show()
        return True

    def paint_card(self, painter: QPainter, radius: float) -> None:
        t = theme.tokens()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(t["border"]), 1))
        painter.setBrush(QColor(t["card"]))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


class TimerPane(PresenterPane):
    def __init__(self) -> None:
        super().__init__("Overmark presenter timer")
        self._font = QFont("Segoe UI")
        self._font.setPixelSize(theme.TEXT_HEADING_LG)
        self._font.setWeight(QFont.Weight.DemiBold)
        self._font.setStyleHint(QFont.StyleHint.Monospace)
        self._text = ""
        self._phase = ""
        # Wide enough for the longest reading, so the pane never jumps as the digits change.
        width = QFontMetrics(self._font).horizontalAdvance("+0:00:00") + 2 * theme.SPACE_MD
        self.setFixedSize(width, theme.HIT_TARGET)

    def show_time(self, text: str, phase: str) -> None:
        if (text, phase) != (self._text, self._phase):
            self._text, self._phase = text, phase
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        self.paint_card(painter, self.height() / 2)
        painter.setPen(QColor(theme.tokens()[PHASE_COLOURS.get(self._phase, "fg")]))
        painter.setFont(self._font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
        painter.end()


class CueCard(PresenterPane):
    def __init__(self) -> None:
        super().__init__("Overmark cue card")
        self._font = QFont("Segoe UI")
        self._font.setPixelSize(theme.TEXT_BODY)
        self._text = ""

    def set_text(self, text: str, screen: QScreen) -> None:
        self._text = text
        inner = CUE_WIDTH - 2 * theme.SPACE_MD
        flags = int(Qt.TextFlag.TextWordWrap)
        needed = QFontMetrics(self._font).boundingRect(QRect(0, 0, inner, 100_000), flags, text)
        tallest = int(screen.availableGeometry().height() * CUE_MAX_SCREEN_SHARE)
        self.setFixedSize(CUE_WIDTH, min(needed.height() + 2 * theme.SPACE_MD, tallest))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        self.paint_card(painter, theme.RADIUS_MD)
        painter.setPen(QColor(theme.tokens()["fg"]))
        painter.setFont(self._font)
        pad = theme.SPACE_MD
        area = self.rect().adjusted(pad, pad, -pad, -pad)
        painter.drawText(area, int(Qt.TextFlag.TextWordWrap), self._text)
        painter.end()


class PresenterPanes(QObject):
    """Shows, hides and places the two panes; ``notify`` carries a notice for the tray."""

    notify = Signal(str)
    changed = Signal()

    def __init__(
        self,
        options: Callable[[], PresenterOptions],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__()
        self._options = options
        self._clock = clock
        self.timer = TimerPane()
        self.cues = CueCard()
        self._started = 0.0
        self._seconds = 0
        self._screen: QScreen | None = None
        self._tick = QTimer(self)
        self._tick.setInterval(TICK_MS)
        self._tick.timeout.connect(self._show_time)

    @property
    def timer_shown(self) -> bool:
        return self.timer.isVisible()

    @property
    def cues_shown(self) -> bool:
        return self.cues.isVisible()

    def toggle_timer(self) -> None:
        """Show the timer counting down from the set length, or hide it."""
        if self.timer_shown:
            self._tick.stop()
            self.timer.hide()
        else:
            self._screen = self._screen if self.cues_shown else screen_under_cursor()
            self._seconds = self._options().timer_minutes * 60
            self._started = self._clock()
            self._show_time()
            self._place(timer=True, cues=self.cues_shown)
            if not self.timer.show_out_of_capture():
                self.notify.emit(
                    "Presenter timer not shown: Windows did not confirm it is hidden from capture."
                )
            else:
                self._tick.start()
                log.info("ℹ️ presenter timer started: %d min", self._seconds // 60)
        self._place(timer=self.timer_shown, cues=self.cues_shown)
        self.changed.emit()

    def toggle_cues(self) -> None:
        """Show the cue card with the cues from Settings, or hide it."""
        if self.cues_shown:
            self.cues.hide()
        else:
            text = self._options().cues
            if not text:
                self.notify.emit("The cue card is empty: write your cues in Settings.")
                return
            self._screen = self._screen if self.timer_shown else screen_under_cursor()
            self.cues.set_text(text, self._screen)
            self._place(timer=self.timer_shown, cues=True)
            if not self.cues.show_out_of_capture():
                self.notify.emit(
                    "Cue card not shown: Windows did not confirm it is hidden from capture."
                )
        self.changed.emit()

    def refresh(self) -> None:
        """Follow a settings change: new cues show at once; a new length applies next time."""
        text = self._options().cues
        if self.cues_shown and self._screen is not None:
            if text:
                self.cues.set_text(text, self._screen)
            else:
                self.cues.hide()
                self.changed.emit()

    def raise_above_overlays(self) -> None:
        self.timer.raise_above_overlays()
        self.cues.raise_above_overlays()

    def repaint(self) -> None:
        self.timer.update()
        self.cues.update()

    def hide_all(self) -> None:
        self._tick.stop()
        self.timer.hide()
        self.cues.hide()

    def _show_time(self) -> None:
        self.timer.show_time(*countdown(self._seconds, self._clock() - self._started))

    def _place(self, *, timer: bool, cues: bool) -> None:
        """Stack the panes that are (or are about to be) shown in the screen's top-left corner,
        the timer first."""
        if self._screen is None:
            return
        area = self._screen.availableGeometry()
        left, top = area.left() + TOP_MARGIN, area.top() + TOP_MARGIN
        if timer:
            self.timer.move(QPoint(left, top))
            top += self.timer.height() + theme.SPACE_SM
        if cues:
            self.cues.move(QPoint(left, top))
