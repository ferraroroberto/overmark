"""The screenshot's pure rules: file naming, crop maths, loupe placement and arrow nudging.

Points and rectangles are physical desktop pixels unless a name says image pixels; the
captured image's top-left sits at the virtual screen's origin, which is negative when a
monitor lies left of or above the primary.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from overmark.snap.options import DEFAULT_PREFIX

Point = tuple[int, int]

# Smaller selections are accidental clicks, not captures.
MIN_SELECTION_SIDE = 3

# Loupe: a square of source pixels around the cursor, magnified by a whole factor so each
# pixel stays a crisp block.
LOUPE_RADIUS = 12
LOUPE_ZOOM = 8
LOUPE_CELLS = 2 * LOUPE_RADIUS + 1
LOUPE_IMAGE_SIDE = LOUPE_CELLS * LOUPE_ZOOM
LOUPE_TEXT_HEIGHT = 22
# Space between the cursor and the loupe box, so the box never covers the pixel being placed.
LOUPE_CURSOR_GAP = 24

ARROW_KEYS = ("left", "right", "up", "down")
_ARROW_DIRECTIONS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
NUDGE_STEP = 1
NUDGE_STEP_FAST = 10


class Rect(NamedTuple):
    """A pixel rectangle; ``right`` and ``bottom`` are exclusive."""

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

    def translated(self, dx: int, dy: int) -> Rect:
        return Rect(self.left + dx, self.top + dy, self.right + dx, self.bottom + dy)

    def intersected(self, other: Rect) -> Rect | None:
        rect = Rect(
            max(self.left, other.left),
            max(self.top, other.top),
            min(self.right, other.right),
            min(self.bottom, other.bottom),
        )
        return rect if rect.width > 0 and rect.height > 0 else None


def unique_path(
    folder: Path, moment: datetime, prefix: str = DEFAULT_PREFIX, extension: str = "jpg"
) -> Path:
    """``<prefix>_YYYY-MM-DD_HH-MM-SS-mmm.<extension>``; a taken name gets ``_2``, ``_3``."""
    stem = f"{prefix}_{moment:%Y-%m-%d_%H-%M-%S}-{moment.microsecond // 1000:03d}"
    candidate = folder / f"{stem}.{extension}"
    counter = 2
    while candidate.exists():
        candidate = folder / f"{stem}_{counter}.{extension}"
        counter += 1
    return candidate


def _clamped_rect(start: Point, end: Point, bounds: Rect) -> Rect:
    return Rect(
        max(bounds.left, min(start[0], end[0])),
        max(bounds.top, min(start[1], end[1])),
        min(bounds.right, max(start[0], end[0])),
        min(bounds.bottom, max(start[1], end[1])),
    )


def selection_rect(start: Point, end: Point, bounds: Rect) -> Rect | None:
    """The selected rectangle: ordered, clamped to ``bounds``, ``None`` when too small to keep."""
    rect = _clamped_rect(start, end, bounds)
    if rect.width < MIN_SELECTION_SIDE or rect.height < MIN_SELECTION_SIDE:
        return None
    return rect


def selection_size(start: Point, end: Point, bounds: Rect) -> tuple[int, int]:
    """Width and height the selection would crop to, small or not, for the loupe's label."""
    rect = _clamped_rect(start, end, bounds)
    return max(rect.width, 0), max(rect.height, 0)


def loupe_source_box(center: Point) -> Rect:
    """The pixels the loupe magnifies: a square on ``center``; past the image edge it is black."""
    return Rect(
        center[0] - LOUPE_RADIUS,
        center[1] - LOUPE_RADIUS,
        center[0] + LOUPE_RADIUS + 1,
        center[1] + LOUPE_RADIUS + 1,
    )


def monitor_for(point: Point, monitors: list[Rect]) -> Rect:
    """The monitor holding ``point``, else the nearest one, so the loupe lands on a real screen."""

    def distance(rect: Rect) -> int:
        dx = max(rect.left - point[0], 0, point[0] - (rect.right - 1))
        dy = max(rect.top - point[1], 0, point[1] - (rect.bottom - 1))
        return dx * dx + dy * dy

    return min(monitors, key=distance)


def place_loupe(
    cursor: Point, box_size: tuple[int, int], bounds: Rect, gap: int = LOUPE_CURSOR_GAP
) -> Point:
    """The loupe's top-left: below-right of the cursor, flipped near the edges, kept inside."""
    width, height = box_size
    x = cursor[0] + gap
    y = cursor[1] + gap
    if x + width > bounds.right:
        x = cursor[0] - gap - width
    if y + height > bounds.bottom:
        y = cursor[1] - gap - height
    x = max(bounds.left, min(x, bounds.right - width))
    y = max(bounds.top, min(y, bounds.bottom - height))
    return x, y


def place_hint(rect: Rect, size: tuple[int, int], monitor: Rect, gap: int = 8) -> Point:
    """The annotation hint's top-left: under ``rect``, else over it, else along the monitor's
    bottom edge; always inside ``monitor``."""
    width, height = size
    x = max(monitor.left, min(rect.left, monitor.right - width))
    for y in (rect.bottom + gap, rect.top - gap - height):
        if monitor.top <= y and y + height <= monitor.bottom:
            return x, y
    return x, monitor.bottom - height - gap


def loupe_label(cursor: Point, selection: tuple[int, int] | None) -> str:
    """``x,y`` under the cursor, plus ``(w×h)`` once a corner is anchored."""
    text = f"{cursor[0]},{cursor[1]}"
    if selection is not None:
        text += f" ({selection[0]}×{selection[1]})"
    return text


def nudge_point(point: Point, key: str, fast: bool, bounds: Rect) -> Point:
    """``point`` moved one pixel (ten when ``fast``) towards ``key``, kept in ``bounds``."""
    dx, dy = _ARROW_DIRECTIONS[key]
    step = NUDGE_STEP_FAST if fast else NUDGE_STEP
    return (
        max(bounds.left, min(point[0] + dx * step, bounds.right - 1)),
        max(bounds.top, min(point[1] + dy * step, bounds.bottom - 1)),
    )


def bounding_rect(monitors: list[Rect]) -> Rect:
    return Rect(
        min(m.left for m in monitors),
        min(m.top for m in monitors),
        max(m.right for m in monitors),
        max(m.bottom for m in monitors),
    )


def is_black(bgrx: bytes) -> bool:
    """True when every pixel of a 32-bit BGRX buffer is pure black, the fourth byte ignored.

    A lit desktop always has some non-zero pixel, so an all-black monitor is a capture
    Windows refused (a protected window, a locked session), not a dark screen.
    """
    return not any(bgrx[channel::4].strip(b"\0") for channel in range(3))
