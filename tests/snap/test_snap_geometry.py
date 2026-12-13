"""The screenshot's pure rules: naming, crop maths, loupe placement, nudging, black grabs."""

from datetime import datetime
from pathlib import Path

import pytest

from overmark.snap.geometry import (
    LOUPE_RADIUS,
    Rect,
    bounding_rect,
    is_black,
    loupe_label,
    loupe_source_box,
    monitor_for,
    nudge_point,
    place_loupe,
    selection_rect,
    selection_size,
    unique_path,
)

MOMENT = datetime(2026, 3, 4, 5, 6, 7, 89_000)
# Two invented monitors: a 1920x1080 primary and a 1280x1024 one to its left, set lower.
LEFT = Rect(-1280, 200, 0, 1224)
PRIMARY = Rect(0, 0, 1920, 1080)
DESKTOP = bounding_rect([LEFT, PRIMARY])


def test_a_capture_is_named_by_prefix_and_time_and_never_overwrites(tmp_path: Path) -> None:
    first = unique_path(tmp_path, MOMENT, "shot")
    assert first.name == "shot_2026-03-04_05-06-07-089.jpg"
    first.write_bytes(b"taken")
    second = unique_path(tmp_path, MOMENT, "shot")
    assert second.name == "shot_2026-03-04_05-06-07-089_2.jpg"
    second.write_bytes(b"taken")
    assert unique_path(tmp_path, MOMENT, "shot").name.endswith("_3.jpg")


def test_the_desktop_spans_a_monitor_left_of_the_primary() -> None:
    assert DESKTOP == Rect(-1280, 0, 1920, 1224)


def test_a_selection_is_ordered_and_clamped_to_the_desktop() -> None:
    assert selection_rect((100, 90), (-1500, 10), DESKTOP) == Rect(-1280, 10, 100, 90)
    assert selection_rect((5, 5), (7, 50), DESKTOP) is None  # 2 px wide: a click, not a capture
    assert selection_size((0, 0), (-2000, 5), DESKTOP) == (1280, 5)


def test_the_loupe_reads_a_square_around_the_cursor() -> None:
    box = loupe_source_box((50, 60))
    assert box == Rect(50 - LOUPE_RADIUS, 60 - LOUPE_RADIUS, 51 + LOUPE_RADIUS, 61 + LOUPE_RADIUS)
    assert box.width == box.height == 2 * LOUPE_RADIUS + 1


def test_the_loupe_sits_on_the_monitor_under_the_cursor_or_the_nearest() -> None:
    assert monitor_for((-10, 500), [LEFT, PRIMARY]) == LEFT
    assert monitor_for((-10, 100), [LEFT, PRIMARY]) == PRIMARY  # the gap above the left one


@pytest.mark.parametrize(
    ("cursor", "expected"),
    [
        ((100, 100), (124, 124)),  # below right
        ((1900, 100), (1676, 124)),  # flipped left near the right edge
        ((100, 1070), (124, 836)),  # flipped up near the bottom
    ],
)
def test_the_loupe_flips_away_from_the_edges(cursor, expected) -> None:
    assert place_loupe(cursor, (200, 210), PRIMARY, 24) == expected


def test_the_loupe_label_adds_the_size_once_anchored() -> None:
    assert loupe_label((-3, 4), None) == "-3,4"
    assert loupe_label((10, 20), (30, 40)) == "10,20 (30×40)"


def test_arrows_nudge_one_pixel_shift_ten_and_stay_on_the_desktop() -> None:
    assert nudge_point((10, 10), "left", False, PRIMARY) == (9, 10)
    assert nudge_point((10, 10), "down", True, PRIMARY) == (10, 20)
    assert nudge_point((1915, 0), "right", True, PRIMARY) == (1919, 0)
    assert nudge_point((0, 3), "up", True, PRIMARY) == (0, 0)


def test_only_an_all_black_grab_counts_as_black() -> None:
    black = bytes([0, 0, 0, 255]) * 64  # the fourth byte is padding, never looked at
    assert is_black(black)
    assert not is_black(black[:-4] + bytes([0, 1, 0, 255]))
