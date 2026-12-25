"""The screenshot's selection: click-move-click by default, press-drag-release on request."""

from overmark.snap.geometry import Rect
from overmark.snap.selection import Outcome, Selection

DESKTOP = Rect(0, 0, 1920, 1080)


def test_click_mode_saves_on_the_second_click() -> None:
    selection = Selection(hold_to_capture=False)
    selection.press((10, 10))
    assert selection.release((10, 10), DESKTOP) == (Outcome.NOTHING, None)
    selection.press((200, 100))
    assert selection.release((200, 100), DESKTOP) == (Outcome.SAVE, Rect(10, 10, 200, 100))


def test_a_too_small_second_click_keeps_the_anchor() -> None:
    selection = Selection(hold_to_capture=False)
    selection.press((10, 10))
    selection.release((10, 10), DESKTOP)
    selection.press((11, 11))
    assert selection.release((11, 11), DESKTOP) == (Outcome.NOTHING, None)
    assert selection.anchor == (10, 10)
    selection.press((50, 60))
    assert selection.release((50, 60), DESKTOP)[0] is Outcome.SAVE


def test_hold_mode_saves_on_release_and_cancels_a_tiny_drag() -> None:
    selection = Selection(hold_to_capture=True)
    selection.press((10, 10))
    assert selection.release((40, 50), DESKTOP) == (Outcome.SAVE, Rect(10, 10, 40, 50))
    tiny = Selection(hold_to_capture=True)
    tiny.press((10, 10))
    assert tiny.release((11, 11), DESKTOP) == (Outcome.TOO_SMALL, None)


def test_a_release_without_a_press_does_nothing() -> None:
    assert Selection(hold_to_capture=True).release((5, 5), DESKTOP) == (Outcome.NOTHING, None)
