"""The one menu style: the design system's ``row-menu`` for every Qt menu.

A menu is a ``RowMenu``; it draws itself from the tokens, so a new menu gets the style for free.
A style sheet cannot colour one item or the shortcut hint, so a proxy style draws the rows and
``QMenu`` keeps its own highlight, keyboard activation and scrolling. A row's glyph and danger
colour are set with ``decorate``; text after a tab is the right-aligned shortcut hint.
"""

from __future__ import annotations

from functools import cache

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QMenu,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QStyleOption,
    QStyleOptionMenuItem,
    QWidget,
)

from overmark.theme import icons, theme

MIN_WIDTH = 200
ROW_HEIGHT = theme.HIT_TARGET  # rows.sm
ROW_GAP = 2
PADDING = theme.SPACE_XS
ROW_PADDING = 12
GLYPH_GAP = 10
HINT_GAP = theme.SPACE_MD
BORDER = 1
SEPARATOR_HEIGHT = 2 * theme.SPACE_XS + 1


def font(size: int = theme.TEXT_BODY, weight: QFont.Weight = QFont.Weight.Medium) -> QFont:
    result = QFont("Segoe UI")
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


def paint_surface(painter: QPainter, rect: QRect) -> None:
    """The raised menu surface: fill, hairline and ``rounded.md`` corners."""
    t = theme.tokens()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(t["border"]), BORDER))
    painter.setBrush(QColor(t["menu_surface"]))
    painter.drawRoundedRect(
        QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), theme.RADIUS_MD, theme.RADIUS_MD
    )
    painter.restore()


def decorate(action: QAction, glyph: str, *, danger: bool = False) -> None:
    """Give a row its line icon and, for a destructive item, the danger colour."""
    action.setProperty("glyph", glyph)
    action.setProperty("danger", danger)


class RowMenuStyle(QProxyStyle):
    def __init__(self) -> None:
        super().__init__(QStyleFactory.create("Fusion"))

    def pixelMetric(self, metric, option=None, widget=None) -> int:  # noqa: N802 (Qt override)
        metrics = QStyle.PixelMetric
        if metric == metrics.PM_MenuPanelWidth:
            return BORDER
        if metric in (metrics.PM_MenuHMargin, metrics.PM_MenuVMargin):
            return PADDING
        if metric == metrics.PM_SmallIconSize:
            return theme.ICON_INLINE
        return super().pixelMetric(metric, option, widget)

    def styleHint(self, hint, option=None, widget=None, data=None) -> int:  # noqa: N802
        if hint == QStyle.StyleHint.SH_Menu_Scrollable:
            return 1  # a long list scrolls rather than wrapping into columns
        return super().styleHint(hint, option, widget, data)

    def sizeFromContents(self, kind, option, size, widget=None) -> QSize:  # noqa: N802
        if kind != QStyle.ContentsType.CT_MenuItem or not isinstance(option, QStyleOptionMenuItem):
            return super().sizeFromContents(kind, option, size, widget)
        if option.menuItemType == QStyleOptionMenuItem.MenuItemType.Separator:
            return QSize(size.width(), SEPARATOR_HEIGHT)
        label, _, hint = option.text.partition("\t")
        width = QFontMetrics(font()).horizontalAdvance(label.replace("&&", "&"))
        width += 2 * ROW_PADDING + theme.ICON_INLINE + GLYPH_GAP
        if option.menuItemType == QStyleOptionMenuItem.MenuItemType.SubMenu:
            width += HINT_GAP + theme.ICON_INLINE
        if hint:
            width += HINT_GAP  # Qt adds the widest hint's own width
        return QSize(max(width, MIN_WIDTH - 2 * (PADDING + BORDER)), ROW_HEIGHT + ROW_GAP)

    def drawPrimitive(self, element, option, painter, widget=None) -> None:  # noqa: N802
        if element == QStyle.PrimitiveElement.PE_PanelMenu:
            paint_surface(painter, option.rect)
        elif element != QStyle.PrimitiveElement.PE_FrameMenu:  # the panel draws the hairline
            super().drawPrimitive(element, option, painter, widget)

    def drawControl(  # noqa: N802 (Qt override)
        self, element, option: QStyleOption, painter: QPainter, widget: QWidget | None = None
    ) -> None:
        if element == QStyle.ControlElement.CE_MenuEmptyArea:
            return
        if element == QStyle.ControlElement.CE_MenuItem and isinstance(widget, QMenu):
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            _paint_row(painter, option, widget.actionAt(option.rect.center()))
            painter.restore()
            return
        super().drawControl(element, option, painter, widget)


def _paint_row(painter: QPainter, option: QStyleOptionMenuItem, action: QAction | None) -> None:
    t = theme.tokens()
    rect = option.rect
    if option.menuItemType == QStyleOptionMenuItem.MenuItemType.Separator:
        y = rect.center().y()
        painter.fillRect(
            QRect(rect.x() + theme.SPACE_SM, y, rect.width() - 2 * theme.SPACE_SM, 1),
            QColor(t["border"]),
        )
        return
    row = rect.adjusted(0, ROW_GAP // 2, 0, -ROW_GAP // 2)
    enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
    if enabled and option.state & QStyle.StateFlag.State_Selected:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color(t["accent_soft"]))
        painter.drawRoundedRect(QRectF(row), theme.RADIUS_SM, theme.RADIUS_SM)

    danger = bool(action and action.property("danger"))
    color = t["fg_muted"] if not enabled else t["danger_text"] if danger else t["fg"]
    size = theme.ICON_INLINE
    top = row.y() + (row.height() - size) // 2
    x = row.x() + ROW_PADDING
    glyph = action.property("glyph") if action else None
    if glyph:
        painter.drawPixmap(x, top, icons.pixmap(glyph, color, size))
    text = row.adjusted(ROW_PADDING + size + GLYPH_GAP, 0, -ROW_PADDING, 0)
    label, _, hint = option.text.partition("\t")
    left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    painter.setPen(QColor(color))
    painter.setFont(font())
    painter.drawText(text, left | int(Qt.TextFlag.TextShowMnemonic), label)

    # The right edge holds a submenu's chevron or the mark of a switched-on item, then the hint.
    mark = None
    if option.menuItemType == QStyleOptionMenuItem.MenuItemType.SubMenu:
        mark = "chevron-right"
    elif action and action.isCheckable() and action.isChecked():
        mark = "circle-check"
    if mark:
        painter.drawPixmap(text.right() - size + 1, top, icons.pixmap(mark, color, size))
        text.setRight(text.right() - size - theme.SPACE_SM)
    if hint:
        painter.setPen(QColor(t["menu_hint"] if enabled else t["fg_muted"]))
        painter.setFont(font(theme.TEXT_SM, QFont.Weight.Normal))
        painter.drawText(text, right, hint)


@cache
def _style() -> RowMenuStyle:
    """One instance, made once a QApplication exists; widgets do not own their style."""
    return RowMenuStyle()


class RowMenu(QMenu):
    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        # Rounded corners need a frameless, translucent window without the native shadow.
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyle(_style())
        self.setFont(font())
        self.setToolTipsVisible(True)
