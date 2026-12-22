"""The window target: which window is under a point, and what it is called.

A window picked on the frozen frame is only a region: whatever lay over it when the screen was
frozen is in the picture.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType

from overmark.snap.geometry import MIN_SELECTION_SIDE, Point, Rect
from overmark.windows import native


@dataclass(frozen=True)
class Target:
    rect: Rect  # physical desktop pixels, clipped to the captured area
    name: str
    hidden: bool = False  # keeps itself out of captures, so the frame shows what is behind it


def target_name(program: str, title: str) -> str:
    """The program's file name; for one that cannot be read, the title, and that it cannot."""
    if program:
        return program
    if title:
        return f'"{title}" (program not readable)'
    return "A window whose program is not readable"


def window_under(point: Point, targets: list[Target]) -> Target | None:
    """The front-most target holding ``point``; ``targets`` are front to back."""
    x, y = point
    return next(
        (
            t
            for t in targets
            if t.rect.left <= x < t.rect.right and t.rect.top <= y < t.rect.bottom
        ),
        None,
    )


def list_targets(area: Rect, api: ModuleType = native) -> list[Target]:
    """Every window a capture of ``area`` can take, front to back."""
    found = []
    for hwnd in api.visible_windows():
        frame = api.frame_rect(hwnd)
        if frame is None:
            continue  # no rectangle: it cannot be under the pointer either
        rect = Rect(frame.left, frame.top, frame.right, frame.bottom).intersected(area)
        if rect is None or min(rect.width, rect.height) < MIN_SELECTION_SIDE:
            continue
        name = target_name(api.process_name(hwnd), api.title(hwnd))
        found.append(Target(rect, name, api.capture_hidden(hwnd)))
    return found
