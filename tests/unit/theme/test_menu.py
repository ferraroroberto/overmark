"""The shared row-menu style: the tints parse, rows say "unavailable" by being disabled, and
the cheat-sheet keeps three columns until they no longer fit."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication, QBoxLayout, QWidget  # noqa: E402

from overmark.actions.groups import Group, Item  # noqa: E402
from overmark.canvas.action_menu import ActionMenu  # noqa: E402
from overmark.canvas.cheat_sheet import HEADERS, CheatSheet  # noqa: E402
from overmark.canvas.controller import Controller  # noqa: E402
from overmark.settings.config import Settings  # noqa: E402
from overmark.theme import theme  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_a_tint_token_is_read_with_its_alpha() -> None:
    assert theme.color(theme.LIGHT["accent_soft"]).getRgb() == (9, 105, 218, 41)


def test_an_unavailable_action_is_disabled_not_worded(qapp) -> None:
    items = (
        Item("a", "Snap left", "arrow-left", "Ctrl+Alt+Left", "Window tools are off"),
        Item("b", "Undo", "rotate-ccw", "not bound"),
    )
    parent = QWidget()  # held: Qt deletes the menu with it
    menu = ActionMenu(Group("screen", "Screen", "monitor", items), lambda _k: None, parent)
    off, unbound = menu.actions()
    assert not off.isEnabled() and off.text() == "Snap left\tCtrl+Alt+Left"
    assert unbound.isEnabled() and unbound.text() == "Undo\t"


def test_the_cheat_sheet_has_three_columns_and_stacks_when_narrow(qapp, tmp_path) -> None:
    sheet = CheatSheet(Controller(Settings(), tmp_path / "config.json"))
    for width, direction in (
        (2000, QBoxLayout.Direction.LeftToRight),
        (500, QBoxLayout.Direction.TopToBottom),
    ):
        sheet.rebuild(QSize(width, 1000))
        across = sheet.scroll.widget().layout().itemAt(0).layout()
        assert across.count() == len(HEADERS) == 3 and across.direction() == direction
