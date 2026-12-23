"""Marking up a chosen region of the frozen frame before it is saved.

The ink is the draw mode's own: a private ``Controller`` holds the tool, preset, board and undo,
and the renderer paints it. Its coordinates are physical desktop pixels, drawn at a device pixel
ratio of 1, so the screen and the saved file show the same strokes. Ink never fades here.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QRegion

from overmark.canvas import render
from overmark.canvas.controller import TOOL_ACTIONS, Controller
from overmark.settings.config import Settings
from overmark.settings.keymap import combo_label
from overmark.snap.geometry import Point, Rect, place_hint

SHADE = QColor(0, 0, 0, 110)  # over everything outside the region
HINT_PANEL = QColor("#111827")
# In-draw actions that mean nothing on a still picture.
_IGNORED = frozenset({"laser", "pin", "hide", "cheat_sheet"})


class Annotation:
    """One region being drawn on; ``changed`` asks the overlay windows to repaint."""

    def __init__(
        self, settings: Settings, preset: int, rect: Rect, changed: Callable[[], None]
    ) -> None:
        self.rect = rect
        self.controller = Controller(replace(settings, fade=replace(settings.fade, enabled=False)))
        self.controller.select_preset(preset)
        self.controller.set_drawing(True)
        self.controller.changed.connect(lambda _area: changed())
        self.controller.tool_changed.connect(changed)
        self._renderer = render.Renderer()
        self._held = False

    def close(self) -> None:
        self.controller.deleteLater()

    # ----- input ----------------------------------------------------------------------

    def press(self, point: Point) -> None:
        r = self.rect
        if r.left <= point[0] < r.right and r.top <= point[1] < r.bottom:
            self._held = True
            self.controller.pointer_down(*point)

    def move(self, point: Point) -> None:
        if self._held:
            self.controller.pointer_move(*point)

    def release(self) -> None:
        self._held = False
        self.controller.pointer_up()

    def key(self, combo: str, text: str, repeat: bool) -> str | None:
        """Handle one key press; ``"save"`` or ``"cancel"`` when it ends the capture."""
        action = self.controller.keymap.action_for(combo)
        if self.controller.editing is None:  # while a label is typed, every key is the label's
            if combo == "esc" or action == "exit":
                return "cancel"
            if combo == "enter":
                self.release()
                self.controller.finish_input()
                return "save"
            if action in _IGNORED:
                return None
        self.controller.handle_key(combo, text, True, repeat)
        return None

    # ----- pixels ---------------------------------------------------------------------

    def _paint_ink(self, painter: QPainter, origin: QPointF, clip: QRect) -> None:
        self._renderer.paint(
            painter,
            self.controller.board.paint_order(),
            origin=origin,
            dpr=1.0,
            clip=clip,
            now=time.monotonic(),
            fade_cfg=self.controller.settings.fade,
        )

    def render(self, crop: QImage) -> None:
        """Draw the ink into the cropped picture of the region."""
        painter = QPainter(crop)
        self._paint_ink(painter, QPointF(self.rect.left, self.rect.top), crop.rect())
        painter.end()

    def paint(self, painter: QPainter, monitor: Rect, dpr: float, hint: bool) -> None:
        """One monitor's edit state, over its picture, in that monitor's physical pixels."""
        r = self.rect.translated(-monitor.left, -monitor.top)
        local = QRect(r.left, r.top, r.width, r.height)
        whole = QRect(0, 0, monitor.width, monitor.height)
        painter.save()
        painter.setClipRegion(QRegion(whole).subtracted(QRegion(local)))
        painter.fillRect(whole, SHADE)
        painter.setClipRect(local)
        self._paint_ink(painter, QPointF(monitor.left, monitor.top), whole)
        painter.restore()
        painter.setPen(QPen(QColor("white"), 1))
        painter.drawRect(local.adjusted(-1, -1, 0, 0))
        if hint:
            self._paint_hint(painter, monitor, dpr)

    def hint_lines(self) -> tuple[str, str]:
        keys = self.controller.settings.keys
        tools = "  ".join(f"{combo_label(keys[name])} {name}" for name in TOOL_ACTIONS)
        first = (
            f"{self.controller.tool.value.capitalize()}, {self.controller.preset.name}"
            "    Enter save    Esc cancel"
        )
        return first, f"{tools}    1-7 colour    {combo_label(keys['undo'])} undo"

    def _paint_hint(self, painter: QPainter, monitor: Rect, dpr: float) -> None:
        font = QFont("Segoe UI")
        font.setPixelSize(round(13 * dpr))
        painter.setFont(font)
        metrics = painter.fontMetrics()
        first, second = self.hint_lines()
        pad, line = round(8 * dpr), metrics.height()
        swatch = line  # room for the preset's colour, before the first line
        width = max(metrics.horizontalAdvance(first) + swatch, metrics.horizontalAdvance(second))
        size = width + 2 * pad, 2 * line + 2 * pad
        x, y = place_hint(self.rect, size, monitor)
        x, y = x - monitor.left, y - monitor.top
        painter.fillRect(x, y, *size, HINT_PANEL)
        dot = line // 2
        colour = QColor(self.controller.preset.color)
        painter.fillRect(x + pad, y + pad + dot // 2, dot, dot, colour)
        painter.setPen(QColor("white"))
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(QRect(x + pad + swatch, y + pad, width, line), flags, first)
        painter.drawText(QRect(x + pad, y + pad + line, width, line), flags, second)
