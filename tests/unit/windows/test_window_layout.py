"""Where snapped, stepped, moved and tiled windows go."""

import pytest

from overmark.windows.layout import (
    Rect,
    distribute,
    grid_places,
    move_between,
    next_place,
    next_screen,
    outer_rect,
    previous_screen,
    screen_index,
    snap_places,
)

AREA = Rect(0, 0, 1800, 1000)  # a work area, taskbar already left out


def test_snap_left_steps_half_third_two_thirds_then_back() -> None:
    places = snap_places("left", AREA)
    assert places == [Rect(0, 0, 900, 1000), Rect(0, 0, 600, 1000), Rect(0, 0, 1200, 1000)]
    assert next_place(places, Rect(30, 40, 500, 700)) == places[0]  # elsewhere: the first place
    assert next_place(places, places[0]) == places[1]
    assert next_place(places, places[2]) == places[0]


def test_a_frame_a_few_pixels_off_still_counts_as_in_place() -> None:
    places = snap_places("right", AREA)
    assert next_place(places, Rect(903, 0, 1800, 997)) == places[1]


def test_thirds_share_their_edges() -> None:
    left, centre, right = (
        snap_places("left", AREA)[1],
        snap_places("centre", AREA)[0],
        snap_places("right", AREA)[1],
    )
    assert (left.right, centre.right) == (centre.left, right.left)


def test_up_reaches_the_full_work_area() -> None:
    assert snap_places("up", AREA) == [Rect(0, 0, 1800, 500), AREA]


def test_an_unknown_action_is_refused() -> None:
    with pytest.raises(ValueError, match="sideways"):
        snap_places("sideways", AREA)


def test_the_grid_runs_in_reading_order() -> None:
    cells = grid_places(Rect(100, 0, 700, 400), 3, 2)
    assert cells[0] == Rect(100, 0, 300, 200)
    assert cells[2] == Rect(500, 0, 700, 200)
    assert cells[3] == Rect(100, 200, 300, 400)
    assert len(cells) == 6


def test_the_invisible_border_is_added_back_around_the_target() -> None:
    window = Rect(93, 100, 1007, 607)  # GetWindowRect: 7 px invisible border, none on top
    frame = Rect(100, 100, 1000, 600)
    assert outer_rect(Rect(0, 0, 900, 1000), window, frame) == Rect(-7, 0, 907, 1007)


SCREENS = [Rect(0, 0, 1920, 1040), Rect(-1280, 0, 0, 1000), Rect(1920, -200, 4480, 1200)]


def test_the_screen_holding_the_centre_wins() -> None:
    assert screen_index(SCREENS, Rect(1800, 100, 2200, 300)) == 2
    assert screen_index(SCREENS, Rect(-900, 100, -100, 600)) == 1


def test_a_window_off_every_screen_belongs_to_the_one_it_overlaps_most() -> None:
    assert screen_index(SCREENS, Rect(-100, 1030, 400, 1300)) == 0


def test_next_screen_runs_left_to_right_and_wraps() -> None:
    assert next_screen(SCREENS, 1) == 0
    assert next_screen(SCREENS, 0) == 2
    assert next_screen(SCREENS, 2) == 1


def test_previous_screen_runs_right_to_left_and_wraps() -> None:
    assert previous_screen(SCREENS, 0) == 1
    assert previous_screen(SCREENS, 1) == 2
    assert previous_screen(SCREENS, 2) == 0


def test_a_left_half_stays_a_left_half_on_a_screen_of_another_size() -> None:
    moved = move_between(Rect(0, 0, 960, 1040), SCREENS[0], SCREENS[2])
    assert moved == Rect(1920, -200, 3200, 1200)


def test_a_moved_window_never_spills_off_its_new_screen() -> None:
    moved = move_between(Rect(1500, 900, 1920, 1040), SCREENS[0], Rect(0, 0, 800, 600))
    assert moved.right <= 800 and moved.bottom <= 600


@pytest.mark.parametrize(
    ("count", "rows"),
    [(1, 1), (2, 1), (3, 2), (4, 2), (5, 2), (7, 3)],
)
def test_distribute_tiles_every_window_without_overlap(count: int, rows: int) -> None:
    places = distribute(count, AREA)
    assert len(places) == count
    assert len({p.top for p in places}) == rows
    assert sum(p.width * p.height for p in places) == AREA.width * AREA.height


def test_distribute_with_nothing_places_nothing() -> None:
    assert distribute(0, AREA) == []
