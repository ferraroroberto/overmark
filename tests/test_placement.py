"""The toolbar's saved spot: layout key, default fallback, staying on screen."""

from overmark.canvas.placement import (
    FOLDS,
    Area,
    anchor_x,
    clamp_anchor,
    layout_key,
    nearest,
    resolve_anchor,
    top_left,
)

LEFT = Area(0, 0, 1920, 1040)
RIGHT = Area(1920, 0, 2560, 1400)


def test_layout_key_ignores_order_and_changes_with_the_monitors() -> None:
    assert layout_key([LEFT, RIGHT]) == layout_key([RIGHT, LEFT])
    assert layout_key([LEFT, RIGHT]) != layout_key([LEFT])


def test_saved_spot_is_used_on_the_screen_that_holds_it() -> None:
    assert resolve_anchor((2500, 300), [LEFT, RIGHT], LEFT, 12) == ((2500, 300), RIGHT)


def test_no_spot_or_an_off_screen_spot_falls_back_to_top_centre() -> None:
    default = ((959, 12), LEFT)
    assert resolve_anchor(None, [LEFT], LEFT, 12) == default
    assert resolve_anchor((2500, 300), [LEFT], LEFT, 12) == default  # monitor removed


def test_short_and_long_pill_share_the_anchor_and_stay_on_screen() -> None:
    assert top_left((900, 100), 60, 52, LEFT, "centre", 60) == (870, 100)
    assert top_left((900, 100), 800, 52, LEFT, "centre", 60) == (500, 100)
    # Near an edge the long pill slides in and still covers the short one.
    assert top_left((10, 100), 60, 52, LEFT, "centre", 60) == (0, 100)
    assert top_left((10, 100), 800, 52, LEFT, "centre", 60) == (0, 100)
    assert top_left((1919, 1039), 800, 52, LEFT, "centre", 60) == (1120, 988)


def test_the_unfold_side_pins_one_end_of_the_pill_to_the_handle() -> None:
    assert top_left((900, 100), 800, 52, LEFT, "right", 60) == (870, 100)  # left edges meet
    assert top_left((900, 100), 800, 52, LEFT, "left", 60) == (130, 100)  # right edges meet
    for fold in FOLDS:
        assert top_left((900, 100), 60, 52, LEFT, fold, 60) == (870, 100)  # the handle stays
        x, _y = top_left((900, 100), 800, 52, LEFT, fold, 60)
        assert anchor_x(x, 800, fold, 60) == 900  # dropping an open pill there saves it back
    # A handle in a corner, its saved point off centre by the clamp: the pill opens inwards
    # from the handle where it really sits.
    assert top_left((10, 100), 800, 52, LEFT, "right", 60) == (0, 100)
    assert top_left((1915, 100), 800, 52, LEFT, "left", 60) == (1120, 100)
    assert top_left((10, 100), 800, 52, LEFT, "left", 60) == (0, 100)  # no room: stays on screen


def test_a_drop_outside_is_pulled_back_to_the_nearest_screen() -> None:
    assert nearest([LEFT, RIGHT], (4600, 700)) == RIGHT
    assert clamp_anchor((-200, -5), LEFT, 52) == (0, 0)
    assert clamp_anchor((5000, 1399), RIGHT, 52) == (4479, 1348)
