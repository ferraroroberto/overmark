"""The screenshot overlay: a frozen copy of every monitor, the selection, the loupe and the save.

``SnapTool.begin`` grabs the virtual screen once and shows one frameless top-most window per
monitor painting its part of that frame. ``W`` picks the window under the pointer instead of
two corners, and a capture started for annotation keeps the frame up to be drawn on
(``annotate.py``) before it is saved. Positions are physical desktop pixels read from the
real cursor, so a selection can cross monitors of different scaling. The loupe is drawn from
the frame already grabbed, so showing it never grabs the screen again.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QObject, QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from overmark.canvas.overlay import key_combo
from overmark.settings.config import Settings
from overmark.snap import capture, clipboard, targets
from overmark.snap.annotate import Annotation
from overmark.snap.geometry import (
    LOUPE_CELLS,
    LOUPE_CURSOR_GAP,
    LOUPE_IMAGE_SIDE,
    LOUPE_TEXT_HEIGHT,
    LOUPE_ZOOM,
    Point,
    Rect,
    is_black,
    loupe_label,
    loupe_source_box,
    nudge_point,
    place_loupe,
    selection_size,
    unique_path,
)
from overmark.snap.options import SnapOptions, resolve_folder
from overmark.snap.selection import Outcome, Selection
from overmark.snap.targets import Target
from overmark.system import win32

log = logging.getLogger(__name__)

# Fast PNG compression: the encode sits between the release and the clipboard.
PNG_QUALITY = 80
LOUPE_PANEL = QColor("#111827")
LOUPE_MARK = QColor("#FF3B30")
_ARROWS = {
    Qt.Key.Key_Left: "left",
    Qt.Key.Key_Right: "right",
    Qt.Key.Key_Up: "up",
    Qt.Key.Key_Down: "down",
}


def _qrect(rect: Rect) -> QRect:
    return QRect(rect.left, rect.top, rect.width, rect.height)


def encode(image: QImage, fmt: str, quality: int = -1) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, fmt, quality):
        raise OSError(f"could not encode the capture as {fmt}")
    return bytes(buffer.data())


def save_new(folder: Path, data: bytes, prefix: str, extension: str = "jpg") -> Path:
    """Write ``data`` under a new name in ``folder``; an existing file is never opened."""
    # runtime-write-exempt: the user's screenshot folder, Pictures\Overmark unless set
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        path = unique_path(folder, datetime.now(), prefix, extension)
        try:
            # runtime-write-exempt: a new screenshot in the user's screenshot folder
            with path.open("xb") as handle:
                handle.write(data)
            return path
        except FileExistsError:
            continue  # taken between the check and the open: pick the next name


def _monitor_rects(area: Rect) -> dict[str, Rect]:
    """Device name to physical rectangle for every monitor Windows reports."""
    outputs = win32.display_outputs()
    return {m.name: Rect(m.x, m.y, m.x + m.width, m.y + m.height) for m in outputs} or {"": area}


def _device_name(screen: QScreen) -> str:
    """The screen's GDI device name, read through its native monitor handle.

    ``QScreen.name()`` is the monitor's friendly name on Qt 6, never the device name
    the outputs are keyed by; a screen without a Windows handle falls back to it.
    """
    native = screen.nativeInterface()
    handle = getattr(native, "handle", None)
    hmonitor = int(handle() or 0) if handle is not None else 0
    return win32.monitor_device_name(hmonitor) or screen.name()


class SnapWindow(QWidget):
    """One monitor's part of the frozen frame; it forwards input to the tool."""

    def __init__(self, tool: SnapTool, screen: QScreen, monitor: Rect, picture: QImage) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.tool = tool
        self.monitor = monitor
        self.picture = picture
        self.setWindowTitle("Overmark screenshot")
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())

    def _local(self, point: Point) -> Point:
        return point[0] - self.monitor.left, point[1] - self.monitor.top

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        dpr = self.picture.width() / max(self.width(), 1)
        painter.scale(1 / dpr, 1 / dpr)  # from here on, this monitor's physical pixels
        painter.drawImage(0, 0, self.picture)
        tool = self.tool
        if tool.annotation is not None:
            tool.annotation.paint(painter, self.monitor, dpr, tool.hint_window() is self)
            painter.end()
            return
        if tool.targets is not None:
            self._paint_target(painter, dpr)
        if tool.anchor is not None and tool.pointer is not None:
            box = Rect(*tool.anchor, *tool.pointer)
            box = Rect(
                min(box.left, box.right),
                min(box.top, box.bottom),
                max(box.left, box.right),
                max(box.top, box.bottom),
            )
            local = box.translated(-self.monitor.left, -self.monitor.top)
            painter.setPen(QPen(QColor("white"), 1))
            painter.drawRect(_qrect(local))
            painter.setPen(QPen(QColor("black"), 1, Qt.PenStyle.DashLine))
            painter.drawRect(_qrect(local))
        if tool.loupe_on and tool.pointer is not None and tool.monitor_at(tool.pointer) is self:
            self._paint_loupe(painter, dpr)
        painter.end()

    def _paint_target(self, painter: QPainter, dpr: float) -> None:
        """Window mode: ring the window under the pointer and name it."""
        target = self.tool.target()
        if target is None:
            return
        local = target.rect.translated(-self.monitor.left, -self.monitor.top)
        painter.setPen(QPen(LOUPE_MARK, 3))
        painter.drawRect(_qrect(local))
        font = QFont("Segoe UI")
        font.setPixelSize(round(14 * dpr))
        painter.setFont(font)
        box = painter.fontMetrics().boundingRect(target.name).adjusted(0, 0, 16, 8)
        box.moveTopLeft(QPoint(max(local.left, 0) + 4, max(local.top, 0) + 4))
        painter.fillRect(box, LOUPE_PANEL)
        painter.setPen(QColor("white"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, target.name)

    def _paint_loupe(self, painter: QPainter, dpr: float) -> None:
        tool = self.tool
        cursor = self._local(tool.pointer)
        side = LOUPE_IMAGE_SIDE
        bounds = Rect(0, 0, self.picture.width(), self.picture.height())
        left, top = place_loupe(cursor, (side, side + LOUPE_TEXT_HEIGHT), bounds, LOUPE_CURSOR_GAP)
        source = tool.image_rect(loupe_source_box(tool.pointer))
        # QImage.copy fills the part past the frame's edge with black.
        tile = tool.frame.copy(_qrect(source)).scaled(
            side,
            side,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        painter.fillRect(left, top, side, side + LOUPE_TEXT_HEIGHT, LOUPE_PANEL)
        painter.drawImage(left, top, tile)
        middle = (LOUPE_CELLS // 2) * LOUPE_ZOOM
        centre = middle + LOUPE_ZOOM // 2
        painter.setPen(QPen(LOUPE_MARK, 1))
        painter.drawLine(left, top + centre, left + side, top + centre)
        painter.drawLine(left + centre, top, left + centre, top + side)
        painter.setPen(QPen(LOUPE_MARK, 2))
        painter.drawRect(left + middle, top + middle, LOUPE_ZOOM, LOUPE_ZOOM)
        painter.setPen(QPen(QColor("white"), 1))
        painter.drawRect(left, top, side, side + LOUPE_TEXT_HEIGHT)
        font = QFont("Consolas")
        font.setPixelSize(max(11, round(10 * dpr)))
        painter.setFont(font)
        size = selection_size(tool.anchor, tool.pointer, tool.area) if tool.anchor else None
        painter.drawText(
            QRect(left + 6, top + side, side - 6, LOUPE_TEXT_HEIGHT),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            loupe_label(tool.pointer, size),
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        if event.button() == Qt.MouseButton.LeftButton:
            self.tool.press()
        elif event.button() == Qt.MouseButton.RightButton and self.tool.annotation is None:
            self.tool.cancel("right-click")

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        self.tool.pointer_moved()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        if event.button() == Qt.MouseButton.LeftButton:
            self.tool.release()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt override)
        key = Qt.Key(event.key())
        if self.tool.annotation is not None:
            self.tool.annotation_key(key_combo(event), event.text(), event.isAutoRepeat())
        elif key == Qt.Key.Key_W:
            self.tool.toggle_window_mode()
        elif key == Qt.Key.Key_Escape:
            self.tool.cancel("Esc")
        elif key == Qt.Key.Key_F6:
            self.tool.toggle_loupe()
        elif key in _ARROWS:
            fast = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.tool.nudge(_ARROWS[key], fast)
        else:
            super().keyPressEvent(event)


class SnapTool(QObject):
    """One capture at a time: ``begin`` freezes the screen, a click pair (or a drag) saves,
    Esc or a right-click cancels. ``notify`` carries a line for the tray balloon."""

    notify = Signal(str)

    def __init__(
        self,
        options: Callable[[], SnapOptions],
        set_show_loupe: Callable[[bool], None],
        pictures: Callable[[], Path],
        drawing: Callable[[], tuple[Settings, int]] = lambda: (Settings(), 0),
    ) -> None:
        super().__init__()
        self._options = options
        self._set_show_loupe = set_show_loupe
        self._pictures = pictures
        self._drawing = drawing  # the settings and the preset annotation starts with
        self._annotate = False
        self.annotation: Annotation | None = None
        self.targets: list[Target] | None = None  # listed while picking a window
        self.windows: list[SnapWindow] = []
        self.frame = QImage()
        self._bits = bytearray()  # the frame's pixels; QImage only borrows them
        self.area = Rect(0, 0, 0, 0)
        self.selection: Selection | None = None
        self.pointer: Point | None = None
        self.loupe_on = True
        self._previous_foreground = 0
        self._t0 = 0.0

    @property
    def in_use(self) -> bool:
        return bool(self.windows)

    @property
    def anchor(self) -> Point | None:
        return self.selection.anchor if self.selection is not None else None

    def image_rect(self, rect: Rect) -> Rect:
        return rect.translated(-self.area.left, -self.area.top)

    def monitor_at(self, point: Point) -> SnapWindow | None:
        for window in self.windows:
            m = window.monitor
            if m.left <= point[0] < m.right and m.top <= point[1] < m.bottom:
                return window
        return None

    # ----- start --------------------------------------------------------------------

    def begin(self, t0: float = 0.0, *, annotate: bool = False) -> None:
        """Freeze the screen and show the overlay; ``t0`` is the hotkey press, for the log, and
        ``annotate`` keeps the selection up to be drawn on before it is saved."""
        if self.in_use:
            return
        self._annotate = annotate
        self._t0 = t0 or time.perf_counter()
        self._previous_foreground = win32.foreground_window()
        try:
            area = capture.virtual_screen()
            bits = capture.grab(area)
        except OSError as exc:
            log.error("❌ snap: capture failed: %s", exc)
            self.notify.emit(f"Screenshot failed: {exc}.")
            return
        t_grab = time.perf_counter()
        self.area, self._bits = area, bits
        self.frame = QImage(
            bits, area.width, area.height, area.width * 4, QImage.Format.Format_RGB32
        )
        monitors = _monitor_rects(area)
        if not self._usable(monitors):
            self._finish()
            return
        options = self._options()
        self.loupe_on = options.show_loupe
        self.selection = Selection(options.hold_to_capture)
        self.windows = self._windows(monitors)
        if not self.windows:
            log.error("❌ snap: no monitor overlay could be opened; nothing captured")
            self.notify.emit("Screenshot not taken: no monitor overlay could be opened.")
            self._finish()
            return
        for window in self.windows:
            window.show()
            win32.bring_to_top(int(window.winId()))
        self.pointer = win32.cursor_position()
        target = (self.monitor_at(self.pointer) if self.pointer else None) or self.windows[0]
        target.activateWindow()
        target.setFocus()
        t_overlay = time.perf_counter()
        log.info(
            "ℹ️ snap: overlay up: %dx%d at %+d%+d on %d screen(s), grab %.0f ms, "
            "hotkey-to-overlay %.0f ms",
            area.width, area.height, area.left, area.top, len(self.windows),
            (t_grab - self._t0) * 1000, (t_overlay - self._t0) * 1000,
        )  # fmt: skip

    def _windows(self, monitors: dict[str, Rect]) -> list[SnapWindow]:
        windows = []
        screens = QGuiApplication.screens()
        for screen in screens:
            monitor = monitors.get(_device_name(screen))
            if monitor is None and len(monitors) == 1 and len(screens) == 1:
                monitor = next(iter(monitors.values()))
            visible = monitor.intersected(self.area) if monitor else None
            if visible is None:
                log.warning("⚠️ snap: no physical position for screen %s; left out", screen.name())
                continue
            picture = self.frame.copy(_qrect(self.image_rect(visible)))
            windows.append(SnapWindow(self, screen, visible, picture))
        return windows

    def _usable(self, monitors: dict[str, Rect]) -> bool:
        """False when every monitor came back black; a single black monitor is only logged."""
        blank = []
        for name, rect in monitors.items():
            visible = rect.intersected(self.area)
            part = self.frame.copy(_qrect(self.image_rect(visible))) if visible else QImage()
            if part.isNull() or is_black(bytes(part.constBits())):
                blank.append(name or "the screen")
        if not blank:
            return True
        if len(blank) == len(monitors):
            log.warning("⚠️ snap: the grab came back black on every monitor; overlay not shown")
            self.notify.emit(
                "Screenshot not taken: Windows returned a black screen. Try again; "
                "a protected window or a locked session can cause this."
            )
            return False
        log.warning("⚠️ snap: the grab came back black on %s", ", ".join(blank))
        return True

    # ----- input --------------------------------------------------------------------

    def _refresh(self) -> None:
        for window in self.windows:
            window.update()

    def target(self) -> Target | None:
        if self.targets is None or self.pointer is None:
            return None
        return targets.window_under(self.pointer, self.targets)

    def hint_window(self) -> SnapWindow | None:
        """The one monitor that shows the annotation hint: where the region's bottom left is."""
        if self.annotation is None:
            return None
        rect = self.annotation.rect
        return self.monitor_at((rect.left, rect.bottom - 1)) or self.windows[0]

    def toggle_window_mode(self) -> None:
        """Between two corners and picking the window under the pointer. The windows are listed
        only now, so a region capture never pays for it."""
        if self.selection is None:
            return
        self.targets = None if self.targets is not None else targets.list_targets(self.area)
        self.selection = Selection(self.selection.hold_to_capture)
        self._refresh()

    def pointer_moved(self) -> None:
        point = win32.cursor_position()
        if point is not None and point != self.pointer:
            self.pointer = point
            if self.annotation is not None:
                self.annotation.move(point)
            else:
                self._refresh()

    def press(self) -> None:
        self.pointer_moved()
        if self.annotation is not None:
            if self.pointer is not None:
                self.annotation.press(self.pointer)
            return
        if self.targets is None and self.selection is not None and self.pointer is not None:
            self.selection.press(self.pointer)
            self._refresh()

    def nudge(self, key: str, fast: bool) -> None:
        """Move the real cursor one pixel (ten with Shift), so an edge lands exactly."""
        if self.pointer is None:
            return
        target = nudge_point(self.pointer, key, fast, self.area)
        win32.set_cursor_position(*target)
        self.pointer = target
        self._refresh()

    def toggle_loupe(self) -> None:
        self.loupe_on = not self.loupe_on
        self._set_show_loupe(self.loupe_on)
        self._refresh()

    def cancel(self, reason: str) -> None:
        if self.in_use:
            log.info("ℹ️ snap: cancelled (%s); nothing saved", reason)
            self._finish()

    def release(self) -> None:
        self.pointer_moved()
        if self.annotation is not None:
            self.annotation.release()
            return
        if self.selection is None or self.pointer is None:
            return
        if self.targets is not None:
            self._pick_window()
            return
        outcome, rect = self.selection.release(self.pointer, self.area)
        if outcome is Outcome.TOO_SMALL:
            self.cancel("selection too small")
        elif outcome is Outcome.SAVE and rect is not None:
            self._take(rect)

    def _pick_window(self) -> None:
        target = self.target()
        if target is None:
            return
        refusal = None
        if target.hidden:
            refusal = "it hides itself from screen capture"
        elif is_black(bytes(self.frame.copy(_qrect(self.image_rect(target.rect))).constBits())):
            refusal = "Windows returned a black picture of it"
        if refusal is None:
            self._take(target.rect)
            return
        log.warning("⚠️ snap: window not captured: %s", refusal)
        self.notify.emit(f"{target.name} not captured: {refusal}.")

    def _take(self, rect: Rect) -> None:
        """A region has been chosen: save it now, or keep it up to be annotated."""
        if self._annotate:
            settings, preset = self._drawing()
            self.annotation = Annotation(settings, preset, rect, self._refresh)
            self.targets = None
            log.info("ℹ️ snap: annotating a %dx%d region", rect.width, rect.height)
            self._refresh()
            return
        crop = self.frame.copy(_qrect(self.image_rect(rect)))
        self._close_windows()
        self._save(crop, time.perf_counter())
        self._finish()

    def annotation_key(self, combo: str, text: str, repeat: bool) -> None:
        annotation = self.annotation
        if annotation is None:
            return
        verdict = annotation.key(combo, text, repeat)
        if verdict == "cancel":
            self.cancel("Esc while annotating")
        elif verdict == "save":
            t_save = time.perf_counter()
            crop = self.frame.copy(_qrect(self.image_rect(annotation.rect)))
            annotation.render(crop)
            self._close_windows()
            self._save(crop, t_save)
            self._finish()

    # ----- save ---------------------------------------------------------------------

    def _save(self, crop: QImage, t_release: float) -> None:
        options = self._options()
        try:
            folder = resolve_folder(options.folder, self._pictures())
            if options.file_format == "png":
                data = encode(crop, "PNG")
            else:
                data = encode(crop, "JPG", options.jpeg_quality)
            path: Path | None = save_new(folder, data, options.file_prefix, options.file_format)
        except OSError as exc:
            log.error("❌ snap: saving the capture failed: %s", exc)
            self.notify.emit(f"Screenshot not saved: {exc}.")
            path = None
        copied = None
        if options.copy_to_clipboard:
            png = encode(crop, "PNG", PNG_QUALITY)
            dib = clipboard.dib_from_bmp(
                encode(crop.convertToFormat(QImage.Format.Format_RGB888), "BMP")
            )
            as_file = path if options.copy_as_file else None
            copied = clipboard.copy_image(png, dib, as_file)
            if not copied:
                log.warning("⚠️ snap: the clipboard stayed locked by another app; not copied")
        if path is not None:
            log.info(
                "✅ snap: saved %s (%dx%d, %d bytes), clipboard=%s, as_file=%s, "
                "release-to-file %.0f ms, hotkey-to-file %.0f ms",
                path.name, crop.width(), crop.height(), path.stat().st_size, copied,
                bool(copied and options.copy_as_file),
                (time.perf_counter() - t_release) * 1000, (time.perf_counter() - self._t0) * 1000,
            )  # fmt: skip
        elif copied:
            log.warning("⚠️ snap: no file was saved, so only the image went on the clipboard")

    def _close_windows(self) -> None:
        for window in self.windows:
            window.hide()
            window.deleteLater()
        self.windows = []

    def _finish(self) -> None:
        self._close_windows()
        self.selection = None
        self.pointer = None
        self.targets = None
        if self.annotation is not None:
            self.annotation.close()
            self.annotation = None
        self.frame = QImage()
        self._bits = bytearray()
        win32.set_foreground(self._previous_foreground)
