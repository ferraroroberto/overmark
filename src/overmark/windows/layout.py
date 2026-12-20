"""Where a snapped window goes: pure rectangle maths, in physical desktop pixels.

Every target is a *visible frame*: the window as the eye sees it. Windows draws an invisible
resize border around most windows, so ``outer_rect`` turns a visible target into the rectangle
``SetWindowPos`` needs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Two frames this close on every edge count as the same place, so a repeated hotkey steps on.
SAME_PLACE_PX = 8


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def centre(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


def _part(area: Rect, x0: float, x1: float, y0: float = 0.0, y1: float = 1.0) -> Rect:
    """The fraction ``x0..x1`` by ``y0..y1`` of ``area``, rounded so neighbours share an edge."""
    return Rect(
        area.left + round(area.width * x0),
        area.top + round(area.height * y0),
        area.left + round(area.width * x1),
        area.top + round(area.height * y1),
    )


def snap_places(action: str, area: Rect) -> list[Rect]:
    """The places ``action`` cycles through on a screen whose work area is ``area``."""
    third = 1 / 3
    places = {
        "left": [_part(area, 0, 0.5), _part(area, 0, third), _part(area, 0, 2 * third)],
        "right": [_part(area, 0.5, 1), _part(area, 2 * third, 1), _part(area, third, 1)],
        "up": [_part(area, 0, 1, 0, 0.5), area],
        "down": [_part(area, 0, 1, 0.5, 1)],
        "centre": [_part(area, third, 2 * third), _part(area, 1 / 6, 5 / 6)],
    }
    try:
        return places[action]
    except KeyError:
        raise ValueError(f"unknown snap action {action!r}") from None


def grid_places(area: Rect, columns: int, rows: int) -> list[Rect]:
    """The cells of a ``columns`` by ``rows`` grid over ``area``, in reading order."""
    return [
        _part(area, c / columns, (c + 1) / columns, r / rows, (r + 1) / rows)
        for r in range(rows)
        for c in range(columns)
    ]


def same_place(a: Rect, b: Rect) -> bool:
    return all(
        abs(p - q) <= SAME_PLACE_PX
        for p, q in ((a.left, b.left), (a.top, b.top), (a.right, b.right), (a.bottom, b.bottom))
    )


def next_place(places: list[Rect], current: Rect) -> Rect:
    """The place after the one ``current`` sits in, or the first when it sits in none."""
    for index, place in enumerate(places):
        if same_place(place, current):
            return places[(index + 1) % len(places)]
    return places[0]


def outer_rect(target: Rect, window: Rect, frame: Rect) -> Rect:
    """The window rectangle that puts the visible ``frame`` of a window at ``target``.

    ``window`` is what ``GetWindowRect`` reports and ``frame`` what DWM draws; the difference
    on each side is the invisible border.
    """
    return Rect(
        target.left - (frame.left - window.left),
        target.top - (frame.top - window.top),
        target.right + (window.right - frame.right),
        target.bottom + (window.bottom - frame.bottom),
    )


def screen_index(areas: list[Rect], rect: Rect) -> int:
    """The screen holding the centre of ``rect``, else the one it overlaps most, else 0."""
    x, y = rect.centre
    for index, area in enumerate(areas):
        if area.contains(x, y):
            return index

    def overlap(area: Rect) -> int:
        width = min(area.right, rect.right) - max(area.left, rect.left)
        height = min(area.bottom, rect.bottom) - max(area.top, rect.top)
        return max(width, 0) * max(height, 0)

    return max(range(len(areas)), key=lambda i: overlap(areas[i]), default=0)


def screen_order(areas: list[Rect]) -> list[int]:
    """Screen indexes left to right, then top to bottom; previous screen runs it backwards."""
    return sorted(range(len(areas)), key=lambda i: (areas[i].left, areas[i].top))


def next_screen(areas: list[Rect], current: int) -> int:
    order = screen_order(areas)
    return order[(order.index(current) + 1) % len(order)]


def previous_screen(areas: list[Rect], current: int) -> int:
    """The screen before ``current`` in ``screen_order`` (right to left), wrapping round."""
    order = screen_order(areas)
    return order[(order.index(current) - 1) % len(order)]


def move_between(rect: Rect, source: Rect, target: Rect) -> Rect:
    """``rect`` moved from the ``source`` work area to the same relative spot in ``target``.

    Position and size scale with the two areas, so a left half stays a left half on a screen
    of another size; the result never spills out of ``target``.
    """
    sx = target.width / source.width if source.width else 1.0
    sy = target.height / source.height if source.height else 1.0
    width = min(round(rect.width * sx), target.width)
    height = min(round(rect.height * sy), target.height)
    left = target.left + round((rect.left - source.left) * sx)
    top = target.top + round((rect.top - source.top) * sy)
    left = min(max(left, target.left), target.right - width)
    top = min(max(top, target.top), target.bottom - height)
    return Rect(left, top, left + width, top + height)


def distribute(count: int, area: Rect) -> list[Rect]:
    """``count`` places tiling ``area`` in a near-square grid, in reading order.

    The last row, when it holds fewer windows, shares the full width among them.
    """
    if count <= 0:
        return []
    columns = math.ceil(math.sqrt(count))
    rows = math.ceil(count / columns)
    places = []
    for r in range(rows):
        in_row = min(columns, count - r * columns)
        places += [
            _part(area, c / in_row, (c + 1) / in_row, r / rows, (r + 1) / rows)
            for c in range(in_row)
        ]
    return places
