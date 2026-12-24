"""The floating toolbar pill and the cheat-sheet, both hidden from screen capture."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from overmark.actions.groups import NOT_BOUND, Group, Item, build_groups
from overmark.actions.registry import GROUPS
from overmark.canvas import placement
from overmark.canvas.action_menu import ActionMenu
from overmark.canvas.controller import Controller
from overmark.canvas.strokes import Tool
from overmark.settings.keymap import ACTION_LABELS
from overmark.system import win32
from overmark.theme import icons, theme

log = logging.getLogger(__name__)

COLLAPSE_DELAY_MS = 700  # long enough to cross a gap between pill and pointer
TOP_MARGIN = 12
_FLAGS = (
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.Tool
    | Qt.WindowType.WindowDoesNotAcceptFocus
    | Qt.WindowType.NoDropShadowWindowHint
)


def _area(rect: QRect) -> placement.Area:
    return placement.Area(rect.x(), rect.y(), rect.width(), rect.height())


def _available_areas() -> list[placement.Area]:
    return [_area(screen.availableGeometry()) for screen in QGuiApplication.screens()]


def _label(button: QAbstractButton, text: str) -> None:
    """Set the tooltip and the accessible name together.

    Qt does not name a button after its tooltip, so an icon button would reach screen readers
    and UI Automation unnamed.
    """
    button.setToolTip(text)
    button.setAccessibleName(text)


def _layout_key() -> str:
    # Full geometry, not the available part: moving the taskbar is not a new layout.
    return placement.layout_key([_area(s.geometry()) for s in QGuiApplication.screens()])


class CaptureHidden(QWidget):
    """A top-most window that never takes focus and never appears in a capture."""

    def __init__(self) -> None:
        super().__init__(None, _FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # These windows never take focus, and Qt shows tooltips only in the active window.
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().showEvent(event)
        hwnd = int(self.winId())
        win32.set_no_activate(hwnd)
        if not win32.exclude_from_capture(hwnd):
            log.warning("⚠️ %s could not be excluded from capture", type(self).__name__)
        win32.bring_to_top(hwnd)

    def raise_above_overlays(self) -> None:
        if self.isVisible():
            win32.bring_to_top(int(self.winId()))


class _Swatch(QToolButton):
    def __init__(self, index: int) -> None:
        super().__init__()
        self.index = index
        self.color = QColor()  # the preset's ink colour, set by Toolbar.refresh
        self.selected = False
        self.setFixedSize(QSize(theme.HIT_TARGET, theme.HIT_TARGET))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = theme.tokens()
        r = 9 if self.selected else 7
        centre = QRectF(self.rect()).center()
        if self.selected:
            painter.setPen(QPen(QColor(t["accent"]), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(centre, r + 4, r + 4)
        painter.setPen(QPen(QColor(t["control_border"]), 1))
        painter.setBrush(self.color)
        painter.drawEllipse(centre, r, r)


class Toolbar(CaptureHidden):
    settings_requested = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.expanded = False
        # Folded on purpose (fold button or hide key): hover no longer expands it, a click does.
        self.folded = False
        self.setWindowTitle("Overmark toolbar")
        self.dragging = False
        self._press: QPoint | None = None  # pointer at a left press that may become a drag
        self._grab = QPoint()  # that pointer relative to the window

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(COLLAPSE_DELAY_MS)
        self._collapse_timer.timeout.connect(self.collapse)
        # What the group menus list and what runs an entry; the app gives its own, with the
        # saved names and the keys Windows holds.
        self._groups: Callable[[], list[Group]] = lambda: build_groups(controller.settings)
        self._run: Callable[[str], None] = lambda _key: None
        self.menu: ActionMenu | None = None

        row = QHBoxLayout(self)
        row.setContentsMargins(theme.SPACE_SM, theme.SPACE_XS, theme.SPACE_SM, theme.SPACE_XS)
        row.setSpacing(0)

        self._glyphs: dict[QToolButton, str] = {}
        # Buttons that run one action: the tooltip's text and the action whose keys it names.
        self._keyed: dict[QAbstractButton, tuple[str, str]] = {}
        self.handle = self._button(
            theme.BRAND_GLYPH, "Overmark: hover or click to expand", self.unfold
        )
        row.addWidget(self.handle)

        self.panel = QWidget()
        panel_row = QHBoxLayout(self.panel)
        panel_row.setContentsMargins(0, 0, 0, 0)
        panel_row.setSpacing(0)
        self.draw_button = QToolButton()
        self.draw_button.setText("Draw")
        self._keyed[self.draw_button] = ("Toggle drawing", "draw")
        self.draw_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.draw_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.draw_button.clicked.connect(controller.toggle_draw)
        self.draw_button.setObjectName("drawToggle")
        self.draw_button.setCheckable(True)
        panel_row.addWidget(self.draw_button)

        self._add_ink_choices(panel_row)

        for glyph, tip, action, slot in (
            ("rotate-ccw", "Undo", "undo", controller.undo),
            ("trash-2", "Clear", "clear", controller.clear),
            ("pin", "Pin ink so it stops fading", "pin", controller.pin),
        ):
            button = self._button(glyph, tip, slot)
            self._keyed[button] = (tip, action)
            panel_row.addWidget(button)
        self.ink_button = self._button("eye-off", "", controller.toggle_ink_hidden)
        panel_row.addWidget(self.ink_button)
        self.awake_button = self._button("sun", "", controller.toggle_keep_awake)
        self.awake_button.setCheckable(True)
        panel_row.addWidget(self.awake_button)
        self._add_group_buttons(panel_row)
        cheat = self._button("keyboard", "Cheat-sheet", controller.cheat_sheet_requested.emit)
        self._keyed[cheat] = ("Cheat-sheet", "cheat_sheet")
        panel_row.addWidget(cheat)
        panel_row.addWidget(
            self._button("settings", f"Settings ({NOT_BOUND})", self.settings_requested.emit)
        )
        self.fold_button = self._button("chevron-left", f"Fold toolbar ({NOT_BOUND})", self.fold)
        panel_row.addWidget(self.fold_button)
        row.addWidget(self.panel)
        self.panel.hide()
        # The buttons cover nearly all of the pill, so a drag may start on any of them.
        for button in self.findChildren(QAbstractButton):
            button.installEventFilter(self)

        controller.mode_changed.connect(lambda _on: self.refresh())
        controller.tool_changed.connect(self.refresh)
        controller.settings_changed.connect(self.refresh)
        controller.ink_hidden_changed.connect(self._follow_ink)
        self.apply_theme()
        self.refresh()

    def _add_ink_choices(self, row: QHBoxLayout) -> None:
        """The tool buttons, then one swatch per preset."""
        controller = self.controller
        self.tool_buttons: dict[Tool, QToolButton] = {}
        for tool, glyph, name, action in (
            (Tool.PEN, "pencil", "Pen", "pen"),
            (Tool.HIGHLIGHTER, "highlighter", "Highlighter", "highlighter"),
            (Tool.ERASER, "eraser", "Eraser", "eraser"),
            (Tool.ARROW, "arrow-up-right", "Arrow", "arrow"),
            (Tool.TEXT, "type", "Text label", "text"),
        ):
            button = self._button(glyph, name, lambda _=False, t=tool: controller.set_tool(t))
            button.setCheckable(True)
            self._keyed[button] = (name, action)
            self.tool_buttons[tool] = button
            row.addWidget(button)

        self.swatches: list[_Swatch] = []
        for i in range(len(controller.settings.presets)):
            swatch = _Swatch(i)
            swatch.clicked.connect(lambda _=False, n=i: controller.select_preset(n))
            self.swatches.append(swatch)
            row.addWidget(swatch)

    def _add_group_buttons(self, row: QHBoxLayout) -> None:
        """One button per action group, opening its menu."""
        self.group_buttons: dict[str, QToolButton] = {}
        for group_id, label, glyph in GROUPS:
            button = self._button(
                glyph,
                f"{label} actions ({NOT_BOUND})",
                lambda _=False, g=group_id: self.open_group(g),
            )
            self.group_buttons[group_id] = button
            row.addWidget(button)

    def _button(self, glyph: str, tip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setAutoRaise(True)  # hover tints the glyph through the icon's Active mode
        button.setIconSize(QSize(theme.ICON_TOOLBAR, theme.ICON_TOOLBAR))
        _label(button, tip)
        self._glyphs[button] = glyph
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    # ----- action groups -----------------------------------------------------------

    def set_actions(
        self, groups: Callable[[], list[Group]], run: Callable[[str], None]
    ) -> None:
        self._groups = groups
        self._run = run
        self.refresh()

    def open_group(self, group_id: str) -> None:
        """Open the group's menu under its button, listing what can run now."""
        group = next(group for group in self._groups() if group.id == group_id)
        if self.menu is not None:
            self.menu.close()
            self.menu.deleteLater()
        self.expand()
        self.menu = ActionMenu(group, self._run, self)
        self.menu.aboutToHide.connect(self._menu_closed)
        button = self.group_buttons[group_id]
        self.menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def _menu_closed(self) -> None:
        if not self.geometry().contains(QCursor.pos()):
            self._collapse_timer.start()

    def _items(self) -> dict[str, Item]:
        return {item.key: item for group in self._groups() for item in group.items}

    def apply_theme(self) -> None:
        t = theme.tokens()
        self.setStyleSheet(theme.stylesheet(t))
        for button, glyph in self._glyphs.items():
            button.setIcon(icons.icon(glyph, t))
        self.update()

    def refresh(self) -> None:
        c = self.controller
        items = self._items()
        self.draw_button.setChecked(c.drawing)
        for tool, button in self.tool_buttons.items():
            button.setChecked(tool is c.tool)
        for swatch in self.swatches:
            preset = c.settings.presets[swatch.index]
            swatch.color = QColor(preset.color)
            swatch.selected = swatch.index == c.cycler.index
            keys = items[f"preset_{swatch.index + 1}"].keys
            _label(swatch, f"{swatch.index + 1}: {preset.name} ({keys})")
            swatch.update()
        armed = c.settings.keep_awake.enabled
        self.awake_button.setChecked(armed)
        state = "on" if armed else "off"
        _label(self.awake_button, f"Keep display awake: {state} ({NOT_BOUND})")
        hidden = c.ink_hidden
        self._set_glyph(self.ink_button, "eye" if hidden else "eye-off")
        # The chevron points to where the handle will be: the right end when it opens leftwards.
        towards_right = c.settings.toolbar_fold == "left"
        self._set_glyph(self.fold_button, "chevron-right" if towards_right else "chevron-left")
        for button, (name, action) in self._keyed.items():
            _label(button, f"{name} ({items[action].keys})")
        ink = "Show ink" if hidden else "Hide ink"
        _label(self.ink_button, f"{ink} ({items['hide'].keys})")
        self._set_glyph(self.handle, "eye-off" if hidden else theme.BRAND_GLYPH)
        _label(
            self.handle,
            f"Overmark: drawing is {items['draw'].keys}; "
            + ("click to unfold" if self.folded else "hover to expand")
            + ("; ink hidden" if hidden else "")
            + ("; keep-awake on" if armed else "")
        )
        self.place()

    def _set_glyph(self, button: QToolButton, glyph: str) -> None:
        if self._glyphs[button] != glyph:
            self._glyphs[button] = glyph
            button.setIcon(icons.icon(glyph, theme.tokens()))

    # ----- position and drag -----------------------------------------------------

    def place(self) -> None:
        """Size to the content, then sit at this screen layout's saved spot or the default."""
        self.adjustSize()
        if self.dragging:
            return  # the pointer owns the position until the drop
        saved = self.controller.settings.toolbar_positions.get(_layout_key())
        primary = _area(QGuiApplication.primaryScreen().availableGeometry())
        anchor, area = placement.resolve_anchor(saved, _available_areas(), primary, TOP_MARGIN)
        spot = placement.top_left(
            anchor,
            self.width(),
            self.height(),
            area,
            self.controller.settings.toolbar_fold,
            self._handle_width(),
        )
        self.move(QPoint(*spot))

    def _handle_width(self) -> int:
        """The collapsed toolbar's width, known while the pill is expanded too."""
        margins = self.layout().contentsMargins()
        return margins.left() + self.handle.sizeHint().width() + margins.right()

    def _drag(self, event: QMouseEvent) -> bool:
        """Feed one mouse event to the drag; True once the event belongs to a drag.

        A press that stays within the system drag distance is left alone, so it still clicks.
        """
        kind = event.type()
        left = Qt.MouseButton.LeftButton
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            if event.button() == left:
                self._press = event.globalPosition().toPoint()
                self._grab = self._press - self.pos()
                self.dragging = False
            return False
        if self._press is None:
            return False
        pointer = event.globalPosition().toPoint()
        if kind == QEvent.Type.MouseMove and event.buttons() & left:
            if not self.dragging:
                if (pointer - self._press).manhattanLength() < QApplication.startDragDistance():
                    return False
                self.dragging = True
                self._collapse_timer.stop()
            self.move(pointer - self._grab)
            return True
        if kind == QEvent.Type.MouseButtonRelease and event.button() == left:
            self._press = None
            if self.dragging:
                self.dragging = False
                self._drop(pointer)
                return True
        return False

    def _drop(self, pointer: QPoint) -> None:
        """Keep the spot where the pill was let go, on the screen under the pointer."""
        area = placement.nearest(_available_areas(), (pointer.x(), pointer.y()))
        fold = self.controller.settings.toolbar_fold
        x = placement.anchor_x(self.x(), self.width(), fold, self._handle_width())
        dropped = (x, self.y())
        anchor = placement.clamp_anchor(dropped, area, self.height())
        self.controller.set_toolbar_position(_layout_key(), anchor)
        self.place()
        self.raise_above_overlays()
        if not self.geometry().contains(QCursor.pos()):
            self._collapse_timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if isinstance(event, QMouseEvent) and self._drag(event):
            watched.setDown(False)  # a drag is not a click
            return True
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        self._drag(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        self._drag(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        self._drag(event)

    # ----- collapse / expand -----------------------------------------------------

    def expand(self) -> None:
        self._collapse_timer.stop()
        if not self.expanded:
            self.expanded = True
            self.handle.hide()
            self.panel.show()
            self.place()

    def collapse(self) -> None:
        in_menu = self.menu is not None and self.menu.isVisible()
        if self.expanded and not self.dragging and not in_menu:
            self.expanded = False
            self.panel.hide()
            self.handle.show()
            self.place()

    def fold(self) -> None:
        """A deliberate fold: it stays folded until clicked, and may hide the ink."""
        self.folded = True
        self.collapse()
        if self.controller.settings.fold_hides_ink:
            self.controller.hide_ink()
        self.refresh()

    def unfold(self) -> None:
        """The handle's click: expand, and bring back ink a deliberate fold hid."""
        was_folded, self.folded = self.folded, False
        self.expand()
        if was_folded and self.controller.settings.fold_hides_ink:
            self.controller.show_ink()
        self.refresh()

    def _follow_ink(self, hidden: bool) -> None:
        """Hiding or showing ink elsewhere (key, button, a new stroke) moves the fold with it.

        Only the folded flag follows when ink comes back: the pointer may be far away, so the
        pill is not expanded under it.
        """
        if self.controller.settings.fold_hides_ink:
            if hidden and not self.folded:
                self.folded = True
                self.collapse()
            elif not hidden:
                self.folded = False
        self.refresh()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if not self.folded:  # the hover-out auto-collapse and this re-expand never touch ink
            self.expand()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._collapse_timer.start()
        super().leaveEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt override)
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta:
            self.controller.step_preset(-1 if delta > 0 else 1)
        event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        t = theme.tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(t["border"]), 1))
        painter.setBrush(QColor(t["card"]))
        radius = rect.height() / 2  # pill
        painter.drawRoundedRect(rect, radius, radius)


class CheatSheet(CaptureHidden):
    """The key list, opened from the toolbar or with ``?``; any click closes it."""

    def __init__(self, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.setObjectName("cheatSheet")
        self.setWindowTitle("Overmark keys")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(
            theme.SPACE_LG, theme.SPACE_MD, theme.SPACE_LG, theme.SPACE_MD
        )
        self._grid_host = QWidget()
        self._layout.addWidget(self._grid_host)
        controller.settings_changed.connect(self.rebuild)
        self.rebuild()

    def rebuild(self) -> None:
        self.setStyleSheet(theme.stylesheet(theme.tokens()))
        old = self._grid_host
        self._grid_host = QWidget()
        grid = QGridLayout(self._grid_host)
        grid.setHorizontalSpacing(theme.SPACE_LG)
        grid.setVerticalSpacing(theme.SPACE_SM)
        heading = QLabel("Overmark keys")
        heading.setObjectName("heading")
        grid.addWidget(heading, 0, 0, 1, 2)
        settings = self.controller.settings
        rows = [
            (settings.toggle_hotkey.upper(), "Toggle drawing (anywhere)"),
            (settings.record_hotkey.upper(), "Start / stop recording (anywhere)"),
            (settings.pause_hotkey.upper(), "Pause / resume recording (anywhere)"),
        ]
        if settings.snap.enabled:
            rows.append((settings.screenshot_hotkey.upper(), "Screenshot (anywhere)"))
            if settings.annotate_hotkey:
                rows.append((settings.annotate_hotkey.upper(), "Annotate screenshot (anywhere)"))
        rows += [
            (combo.upper(), f"Draw with preset {n} (anywhere)")
            for n, combo in enumerate(settings.preset_hotkeys, 1)
            if combo
        ]
        rows += [
            (combo.upper(), ACTION_LABELS[a])
            for a, combo in self.controller.keymap.bindings.items()
        ]
        rows += [
            ("Wheel on toolbar", "Next / previous preset"),
            ("Pen eraser end", "Erase strokes"),
        ]
        for i, (key, label) in enumerate(rows, start=1):
            key_label = QLabel(key)
            key_label.setObjectName("key")
            text = QLabel(label)
            text.setObjectName("muted")
            grid.addWidget(key_label, i, 0)
            grid.addWidget(text, i, 1)
        note = QLabel("Keys work while drawing. Click to close.")
        note.setObjectName("note")
        grid.addWidget(note, len(rows) + 1, 0, 1, 2)
        self._layout.replaceWidget(old, self._grid_host)
        old.deleteLater()
        self.adjustSize()

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self.rebuild()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.center() - self.rect().center())
        self.show()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        t = theme.tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(t["border"]), 1))
        painter.setBrush(QColor(t["card"]))
        painter.drawRoundedRect(rect, theme.RADIUS_LG, theme.RADIUS_LG)
