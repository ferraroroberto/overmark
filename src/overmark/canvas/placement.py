"""Where the toolbar sits: the screen-layout key, the default spot, keeping it on screen.

The point that is saved is the handle's top centre (the anchor). The unfold side says which
part of the expanded pill is pinned to the handle: its left edge (it opens to the right), its
centre, or its right edge (it opens to the left). Pure Python, no Qt.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

Point = tuple[int, int]

# The side the expanded pill opens to, seen from the handle.
FOLDS = ("left", "centre", "right")
DEFAULT_FOLD = "centre"


def parse_fold(value: object) -> str:
    if not isinstance(value, str) or value not in FOLDS:
        raise ValueError(f"Unfold side must be one of {', '.join(FOLDS)}")
    return value


class Area(NamedTuple):
    """A screen rectangle in logical desktop coordinates."""

    x: int
    y: int
    width: int
    height: int

    def contains(self, point: Point) -> bool:
        px, py = point
        return self.x <= px < self.x + self.width and self.y <= py < self.y + self.height

    def distance(self, point: Point) -> int:
        """Zero inside; otherwise how far outside, summed over both axes."""
        px, py = point
        dx = max(self.x - px, 0, px - (self.x + self.width - 1))
        dy = max(self.y - py, 0, py - (self.y + self.height - 1))
        return dx + dy


def _within(value: int, low: int, high: int) -> int:
    return max(low, min(value, high))  # ``low`` wins when the window is wider than the area


def layout_key(screens: Sequence[Area]) -> str:
    """Name a monitor arrangement by its geometry only, in an order-independent way."""
    return ";".join(f"{a.x},{a.y},{a.width}x{a.height}" for a in sorted(screens))


def nearest(areas: Sequence[Area], point: Point) -> Area:
    return min(areas, key=lambda area: area.distance(point))


def resolve_anchor(
    saved: Point | None, areas: Sequence[Area], primary: Area, top_margin: int
) -> tuple[Point, Area]:
    """The saved anchor and its screen, or top centre of the primary if it is off screen."""
    if saved is not None:
        for area in areas:
            if area.contains(saved):
                return saved, area
    return (primary.x + (primary.width - 1) // 2, primary.y + top_margin), primary


def clamp_anchor(anchor: Point, area: Area, height: int) -> Point:
    """Pull a dropped anchor back so the pill's row stays on the screen."""
    return (
        _within(anchor[0], area.x, area.x + area.width - 1),
        _within(anchor[1], area.y, area.y + area.height - height),
    )


def top_left(
    anchor: Point, width: int, height: int, area: Area, fold: str, handle_width: int
) -> Point:
    """The window position for a pill of this size, opening to ``fold``, kept on screen.

    A side is measured from where the handle really sits, which near a screen edge is pushed
    in from the anchor. A window as wide as the handle lands on the same spot for every side.
    """
    x = anchor[0] - width // 2
    if fold != "centre":
        handle_x = _within(
            anchor[0] - handle_width // 2, area.x, area.x + area.width - handle_width
        )
        x = handle_x if fold == "right" else handle_x + handle_width - width
    return (
        _within(x, area.x, area.x + area.width - width),
        _within(anchor[1], area.y, area.y + area.height - height),
    )


def anchor_x(x: int, width: int, fold: str, handle_width: int) -> int:
    """The anchor of a pill left with its left edge at ``x``: the inverse of ``top_left``."""
    if fold == "right":
        return x + handle_width // 2
    if fold == "left":
        return x + width - handle_width + handle_width // 2
    return x + width // 2
