"""The selectable Eraser, driven offscreen through the overlay's own mouse events."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QGuiApplication,
    QInputDevice,
    QMouseEvent,
    QPointingDevice,
    QTabletEvent,
)
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from overmark.canvas.cheat_sheet import CheatSheet  # noqa: E402
from overmark.canvas.controller import Controller  # noqa: E402
from overmark.canvas.overlay import OverlayWindow  # noqa: E402
from overmark.canvas.strokes import Tool  # noqa: E402
from overmark.canvas.toolbar import Toolbar  # noqa: E402
from overmark.settings.config import Settings  # noqa: E402

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def drawing(tmp_path) -> Controller:
    controller = Controller(Settings(), tmp_path / "config.json")
    controller.set_drawing(True, hold_focus=True)
    return controller


def key(controller: Controller, combo: str) -> None:
    controller.handle_key(combo, combo, pressed=True, repeat=False)


def drag(window: OverlayWindow, button: Qt.MouseButton, *points: tuple[float, float]) -> None:
    def send(kind: QEvent.Type, at: tuple[float, float]) -> None:
        pressed = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else button
        held = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
        QApplication.sendEvent(
            window,
            QMouseEvent(
                kind,
                QPointF(*at),
                QPointF(*at),
                pressed,
                held,
                Qt.KeyboardModifier.NoModifier,
            ),
        )

    send(QEvent.Type.MouseButtonPress, points[0])
    for point in points[1:]:
        send(QEvent.Type.MouseMove, point)
    send(QEvent.Type.MouseButtonRelease, points[-1])


def line(window: OverlayWindow, y: float) -> None:
    drag(window, LEFT, (100, y), (200, y))


def test_a_left_drag_erases_fading_and_pinned_ink_and_undo_restores_it(app, tmp_path) -> None:
    c = drawing(tmp_path)
    window = OverlayWindow(c, QGuiApplication.primaryScreen())
    line(window, 100)
    c.pin()
    line(window, 200)
    pinned, fading = c.board.strokes
    fading.finished_at = time.monotonic() - c.settings.fade.delay_seconds - 0.2  # partly faded

    key(c, "r")
    assert c.tool is Tool.ERASER
    drag(window, LEFT, (150, 50), (150, 100), (150, 150), (150, 200))
    assert c.board.strokes == []  # erased, and the drag itself drew nothing

    c.undo()
    c.undo()
    assert c.board.strokes == [pinned, fading]


@pytest.mark.parametrize(
    ("pointer", "button"),
    [
        (QPointingDevice.PointerType.Eraser, LEFT),  # the pen turned over
        (QPointingDevice.PointerType.Pen, RIGHT),  # its barrel buttons
        (QPointingDevice.PointerType.Pen, Qt.MouseButton.MiddleButton),
    ],
)
def test_the_pens_own_eraser_still_works_with_another_tool(app, tmp_path, pointer, button) -> None:
    c = drawing(tmp_path)
    window = OverlayWindow(c, QGuiApplication.primaryScreen())
    line(window, 100)
    device = QPointingDevice(
        "test pen",
        1,
        QInputDevice.DeviceType.Stylus,
        pointer,
        QInputDevice.Capability.Position,
        1,
        3,
    )
    press = QTabletEvent(
        QEvent.Type.TabletPress,
        device,
        QPointF(150, 100),
        QPointF(150, 100),
        0.5,
        0,
        0,
        0,
        0,
        0,
        Qt.KeyboardModifier.NoModifier,
        button,
        button,
    )
    window.tabletEvent(press)
    assert c.board.strokes == [] and c.tool is Tool.PEN


def test_picking_the_eraser_mid_stroke_does_not_cut_that_stroke(app, tmp_path) -> None:
    c = drawing(tmp_path)
    c.pointer_down(0, 0)
    key(c, "r")
    c.pointer_move(50, 0)
    c.pointer_up()
    assert [s.points[-1].x for s in c.board.strokes] == [50]


def test_a_preset_hotkey_leaves_the_eraser_for_the_pen(app, tmp_path) -> None:
    c = drawing(tmp_path)
    c.set_tool(Tool.ERASER)
    c.draw_with_preset(1)
    assert c.tool is Tool.PEN
    c.set_tool(Tool.ARROW)
    c.draw_with_preset(2)
    assert c.tool is Tool.ARROW


def test_the_toolbar_button_and_cheat_sheet_offer_the_eraser(app, tmp_path) -> None:
    c = drawing(tmp_path)
    bar = Toolbar(c)
    button = bar.tool_buttons[Tool.ERASER]
    button.click()
    assert c.tool is Tool.ERASER and button.isChecked()
    assert not button.icon().isNull() and not button.text()
    assert button.toolTip() == button.accessibleName() == "Eraser (R while drawing)"
    sheet = CheatSheet(c)
    texts = {label.text() for label in sheet.findChildren(QLabel)}
    assert {"R", "Eraser (drag over ink)"} <= texts
