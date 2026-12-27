"""Hide and show ink through the controller and the toolbar fold, offscreen."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from overmark.canvas import fade  # noqa: E402
from overmark.canvas.cheat_sheet import CheatSheet  # noqa: E402
from overmark.canvas.controller import Controller  # noqa: E402
from overmark.canvas.toolbar import Toolbar  # noqa: E402
from overmark.settings.config import Settings  # noqa: E402
from overmark.settings.keymap import ACTION_LABELS, DEFAULT_KEYS  # noqa: E402
from overmark.web.settings_api import CHOICES  # noqa: E402


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def drawing(tmp_path, *, fold_hides_ink: bool = True) -> Controller:
    controller = Controller(Settings(fold_hides_ink=fold_hides_ink), tmp_path / "config.json")
    controller.set_drawing(True, hold_focus=True)
    return controller


def stroke(controller: Controller, x: float) -> None:
    controller.pointer_down(x, 10)
    controller.pointer_move(x + 40, 10)
    controller.pointer_up()


def test_hide_then_show_keeps_every_stroke_at_its_opacity(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    c.pin()
    stroke(c, 100)
    cfg = c.settings.fade
    c.board.strokes[1].finished_at -= cfg.delay_seconds + 0.2  # partly faded

    def opacities() -> list[float]:
        now = time.monotonic()
        return [
            fade.opacity(
                now, s.finished_at, enabled=cfg.enabled, delay=cfg.delay_seconds, pinned=s.pinned
            )
            for s in c.board.strokes
        ]

    before = opacities()
    assert 0 < before[1] < 1 and before[0] == 1.0
    c.handle_key("v", "v", pressed=True, repeat=False)
    assert c.ink_hidden and len(c.board.strokes) == 2
    assert not c._ticker.isActive()  # fading pauses while hidden
    # Half a minute passes while hidden: shift every clock reading back by 30 s.
    c.board._hidden_at -= 30
    for s in c.board.strokes:
        s.finished_at -= 30
    c.handle_key("v", "v", pressed=True, repeat=False)
    assert not c.ink_hidden
    assert opacities() == pytest.approx(before, abs=0.02)
    assert c.board.strokes[0].pinned


def test_drawing_while_hidden_shows_the_ink_first(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    c.hide_ink()
    stroke(c, 100)
    assert not c.ink_hidden and len(c.board.strokes) == 2


def test_clear_deletes_for_good_shown_or_hidden(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    c.clear()
    assert c.board.strokes == []
    stroke(c, 0)
    c.hide_ink()
    c.clear()
    assert c.board.strokes == [] and not c.ink_hidden


def test_undo_works_across_a_hide_and_a_show(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    stroke(c, 100)
    c.hide_ink()
    c.show_ink()
    c.undo()
    assert len(c.board.strokes) == 1
    c.hide_ink()
    c.undo()  # undo while hidden shows what it changes
    assert c.board.strokes == [] and not c.ink_hidden


def test_a_deliberate_fold_hides_ink_and_unfolding_shows_it(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    bar = Toolbar(c)
    bar.expand()
    bar.fold()
    assert bar.folded and not bar.expanded and c.ink_hidden
    bar.enterEvent(None)  # hovering a folded pill does not unfold it
    assert not bar.expanded and c.ink_hidden
    bar.unfold()
    assert bar.expanded and not c.ink_hidden and len(c.board.strokes) == 1


def test_the_hover_out_collapse_never_hides_ink(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    bar = Toolbar(c)
    bar.expand()
    bar.collapse()  # what the hover-out timer calls
    assert not bar.expanded and not bar.folded and not c.ink_hidden


def test_the_hide_key_folds_and_shows_with_the_link_on(app, tmp_path) -> None:
    c = drawing(tmp_path)
    stroke(c, 0)
    bar = Toolbar(c)
    bar.expand()
    c.handle_key("v", "v", pressed=True, repeat=False)
    assert bar.folded and not bar.expanded
    c.handle_key("v", "v", pressed=True, repeat=False)
    assert not bar.folded and not c.ink_hidden


def test_with_the_link_off_folding_keeps_the_ink(app, tmp_path) -> None:
    c = drawing(tmp_path, fold_hides_ink=False)
    stroke(c, 0)
    bar = Toolbar(c)
    bar.expand()
    bar.fold()
    assert bar.folded and not c.ink_hidden
    c.hide_ink()
    bar.unfold()
    assert c.ink_hidden  # the button or key hid it, so only they show it


def test_the_cheat_sheet_and_page_list_the_hide_key(app, tmp_path) -> None:
    assert DEFAULT_KEYS["hide"] == "v"
    sheet = CheatSheet(Controller(Settings(), tmp_path / "config.json"))
    texts = {label.text() for label in sheet.findChildren(QLabel)}
    assert {"V", ACTION_LABELS["hide"]} <= texts
    assert CHOICES["key_labels"]["hide"] == ACTION_LABELS["hide"]  # the settings page list
