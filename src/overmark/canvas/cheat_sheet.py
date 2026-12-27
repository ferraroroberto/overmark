"""The cheat-sheet: the keys in three columns on the menu surface (``row-menu``, multi-column).

It only informs, so rows have no hover tint, and any click closes it.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from overmark.actions.registry import ACTIONS
from overmark.canvas.controller import Controller
from overmark.canvas.toolbar import CaptureHidden
from overmark.settings.keymap import ACTION_LABELS, combo_label
from overmark.theme import icons, theme
from overmark.theme import menu as row_menu

HEADERS = ("Anywhere", "Tools while drawing", "Ink while drawing")
_TOOLS = ("pen", "highlighter", "eraser", "arrow", "text", "laser")
_GLYPHS = {a.draw_key: a.icon for a in ACTIONS if a.draw_key} | {"exit": "x"}
HEADER_HEIGHT = 32

Row = tuple[str, str, str]  # glyph, label, key


def _columns(controller: Controller) -> list[list[Row]]:
    settings = controller.settings
    anywhere = [
        ("pencil", "Toggle drawing", settings.toggle_hotkey),
        ("circle", "Start / stop recording", settings.record_hotkey),
        ("pause", "Pause / resume recording", settings.pause_hotkey),
    ]
    if settings.snap.enabled:
        anywhere.append(("camera", "Screenshot", settings.screenshot_hotkey))
        anywhere.append(("image", "Annotate screenshot", settings.annotate_hotkey))
    anywhere += [
        ("circle", f"Draw with preset {n}", combo)
        for n, combo in enumerate(settings.preset_hotkeys, 1)
    ]
    tools: list[Row] = []
    ink: list[Row] = []
    for action, combo in controller.keymap.bindings.items():
        column = tools if action in _TOOLS or action.startswith("preset_") else ink
        column.append((_GLYPHS[action], ACTION_LABELS[action], combo))
    ink += [
        ("arrow-down-up", "Next / previous preset", "Wheel on toolbar"),
        ("eraser", "Erase strokes", "Pen eraser end"),
    ]
    # An action with no key is not listed; the mouse rows are already worded.
    return [
        [(g, label, k if " " in k else combo_label(k)) for g, label, k in column if k]
        for column in (anywhere, tools, ink)
    ]


def _sheet_label(name: str, text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


def _row(glyph: str, label: str, key: str) -> QWidget:
    row = QWidget()
    row.setFixedHeight(row_menu.ROW_HEIGHT)
    box = QHBoxLayout(row)
    box.setContentsMargins(row_menu.ROW_PADDING, 0, row_menu.ROW_PADDING, 0)
    box.setSpacing(0)
    mark = QLabel()
    mark.setPixmap(icons.pixmap(glyph, theme.tokens()["fg"], theme.ICON_INLINE))
    mark.setFixedWidth(theme.ICON_INLINE)
    box.addWidget(mark)
    box.addSpacing(row_menu.GLYPH_GAP)
    box.addWidget(_sheet_label("sheetLabel", label))
    box.addStretch()
    box.addSpacing(row_menu.HINT_GAP)
    box.addWidget(_sheet_label("sheetKey", key))
    return row


def _column(header: str, rows: list[Row]) -> QWidget:
    column = QWidget()
    box = QVBoxLayout(column)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(row_menu.ROW_GAP)
    title = _sheet_label("sheetHeader", header)
    title.setFixedHeight(HEADER_HEIGHT)
    title.setContentsMargins(row_menu.ROW_PADDING, 0, row_menu.ROW_PADDING, 0)
    box.addWidget(title)
    rule = QFrame()
    rule.setObjectName("sheetRule")
    rule.setFixedHeight(1)
    box.addWidget(rule)
    for row in rows:
        box.addWidget(_row(*row))
    box.addStretch()
    return column


class CheatSheet(CaptureHidden):
    """The key list, opened from the toolbar or with ``?``; any click closes it."""

    def __init__(self, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.setObjectName("cheatSheet")
        self.setWindowTitle("Overmark keys")
        inset = row_menu.PADDING + row_menu.BORDER
        layout = QVBoxLayout(self)
        layout.setContentsMargins(inset, inset, inset, inset)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.viewport().setAutoFillBackground(False)
        layout.addWidget(self.scroll)
        controller.settings_changed.connect(self.rebuild)
        self.rebuild()

    def rebuild(self, available: QSize | None = None) -> None:
        """Build the columns and size the sheet to ``available`` (default: the primary screen),
        stacking them into one scrolling column when three do not fit."""
        if not isinstance(available, QSize):
            available = QGuiApplication.primaryScreen().availableGeometry().size()
        self.setStyleSheet(theme.stylesheet(theme.tokens()))
        host = QWidget()
        host.setObjectName("cheatColumns")
        body = QVBoxLayout(host)
        body.setContentsMargins(0, 0, 0, 0)
        across = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        across.setSpacing(theme.SPACE_MD)
        body.addLayout(across)
        note = _sheet_label("sheetNote", "Click to close.")
        note.setContentsMargins(row_menu.ROW_PADDING, theme.SPACE_XS, 0, theme.SPACE_XS)
        body.addWidget(note)
        self.scroll.setWidget(host)  # deletes the columns it replaces

        columns = []
        for header, rows in zip(HEADERS, _columns(self.controller), strict=True):
            columns.append(_column(header, rows))
            across.addWidget(columns[-1])
        for child in host.findChildren(QWidget):
            child.ensurePolished()  # measure with the style sheet's fonts
        width = max(row_menu.MIN_WIDTH, *(c.sizeHint().width() for c in columns))
        frame = 2 * (row_menu.PADDING + row_menu.BORDER)
        room = available - QSize(2 * theme.SPACE_SM + frame, 2 * theme.SPACE_SM + frame)
        for column in columns:
            column.setFixedWidth(width)
        if len(columns) * width + (len(columns) - 1) * theme.SPACE_MD > room.width():
            across.setDirection(QBoxLayout.Direction.TopToBottom)

        size = host.sizeHint()
        bar = self.scroll.verticalScrollBar().sizeHint().width()
        tall = size.height() > room.height()
        self.scroll.setFixedSize(
            size.width() + (bar if tall else 0), min(size.height(), room.height())
        )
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
        row_menu.paint_surface(QPainter(self), self.rect())
