"""Workspaces: the data ``layouts.json`` keeps, its checks, and matching saved spots to windows.

Pure Python, no Qt and no Win32, so all of it is unit-tested. A spot is one window a workspace
puts back: its program, window class, a title pattern, its screen and its visible frame on that
screen. Matching is best-effort and never guesses: a spot takes only a window of the same
program and class whose title fits the pattern.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import PureWindowsPath
from typing import Any

from overmark.settings.keymap import normalize_combo, parse_hotkey
from overmark.windows.layout import Rect

# One hotkey id is reserved per workspace.
MAX_WORKSPACES = 9
MAX_SPOTS = 40
MAX_NAME_CHARS = 40
MAX_TEXT_CHARS = 1000
DEFAULT_TIMEOUT_S = 15
MIN_TIMEOUT_S, MAX_TIMEOUT_S = 1, 120
ANY_TITLE = "*"
# Store apps run inside this host; their windows can be moved but not started from it.
STORE_APP_HOST = "applicationframehost.exe"


class WorkspaceError(ValueError):
    """A workspace that is refused; the message is shown as it is."""


@dataclass(frozen=True)
class Spot:
    """One window a workspace puts back. ``x``, ``y``, ``width`` and ``height`` are the visible
    frame, relative to the top-left corner of screen ``monitor`` (numbered from 1, left to
    right, then top to bottom)."""

    exe: str
    window_class: str
    title: str
    monitor: int
    x: int
    y: int
    width: int
    height: int
    maximized: bool = False
    args: str = ""

    @property
    def program(self) -> str:
        """The program's file name, as a notice names it and matching compares it."""
        return PureWindowsPath(self.exe).name


@dataclass
class Workspace:
    name: str
    hotkey: str = ""
    move_existing: bool = True  # move a matching open window rather than start another
    timeout_s: int = DEFAULT_TIMEOUT_S  # how long each started app has to show its window
    spots: list[Spot] = field(default_factory=list)


@dataclass(frozen=True)
class OpenWindow:
    """A window open now, as matching sees it."""

    hwnd: int
    exe: str
    window_class: str
    title: str

    @property
    def program(self) -> str:
        return PureWindowsPath(self.exe).name


# ----- checks ------------------------------------------------------------------------------


def _text(raw: dict[str, Any], key: str, what: str, default: str | None = None) -> str:
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise WorkspaceError(f"{what}: {key} must be text")
    if len(value) > MAX_TEXT_CHARS:
        raise WorkspaceError(f"{what}: {key} has at most {MAX_TEXT_CHARS} characters")
    return value.strip()


def _int(
    raw: dict[str, Any], key: str, what: str, low: int, high: int, default: int | None = None
) -> int:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise WorkspaceError(f"{what}: {key} must be a whole number from {low} to {high}")
    return value


def _bool(raw: dict[str, Any], key: str, what: str, default: bool) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise WorkspaceError(f"{what}: {key} must be true or false")
    return value


def _spot_from(raw: Any, what: str) -> Spot:
    if not isinstance(raw, dict):
        raise WorkspaceError(f"{what}: a window is not an object")
    exe = _text(raw, "exe", what, "")
    if not exe:
        raise WorkspaceError(f"{what}: a window has no program")
    return Spot(
        exe=exe,
        window_class=_text(raw, "window_class", what, ""),
        title=_text(raw, "title", what, ANY_TITLE) or ANY_TITLE,
        monitor=_int(raw, "monitor", what, 1, 16),
        x=_int(raw, "x", what, -100_000, 100_000),
        y=_int(raw, "y", what, -100_000, 100_000),
        width=_int(raw, "width", what, 1, 100_000),
        height=_int(raw, "height", what, 1, 100_000),
        maximized=_bool(raw, "maximized", what, False),
        args=_text(raw, "args", what, ""),
    )


def workspace_from(raw: Any, number: int) -> Workspace:
    what = f"Workspace {number}"
    if not isinstance(raw, dict):
        raise WorkspaceError(f"{what} is not an object")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise WorkspaceError(f"{what} needs a name")
    if len(name.strip()) > MAX_NAME_CHARS:
        raise WorkspaceError(f"{what}: a name has at most {MAX_NAME_CHARS} characters")
    hotkey = raw.get("hotkey", "")
    if not isinstance(hotkey, str):
        raise WorkspaceError(f"{what}: the hotkey must be text")
    if hotkey:
        try:
            parse_hotkey(hotkey)
        except ValueError as exc:
            raise WorkspaceError(f"{what} hotkey: {exc}") from None
        hotkey = normalize_combo(hotkey)
    spots = raw.get("windows")
    if not isinstance(spots, list) or not spots:
        raise WorkspaceError(f"{what} holds no windows")
    if len(spots) > MAX_SPOTS:
        raise WorkspaceError(f"{what}: at most {MAX_SPOTS} windows")
    return Workspace(
        name=name.strip(),
        hotkey=hotkey,
        move_existing=_bool(raw, "move_existing", what, True),
        timeout_s=_int(raw, "timeout_s", what, MIN_TIMEOUT_S, MAX_TIMEOUT_S, DEFAULT_TIMEOUT_S),
        spots=[_spot_from(spot, what) for spot in spots],
    )


def workspaces_from(raw: Any) -> list[Workspace]:
    """The workspaces ``raw`` (the file's ``workspaces`` list) holds, or ``WorkspaceError``."""
    if not isinstance(raw, list):
        raise WorkspaceError("workspaces must be a list")
    if len(raw) > MAX_WORKSPACES:
        raise WorkspaceError(f"At most {MAX_WORKSPACES} workspaces")
    parsed = [workspace_from(item, n) for n, item in enumerate(raw, 1)]
    names = [workspace.name.casefold() for workspace in parsed]
    for workspace in parsed:
        if names.count(workspace.name.casefold()) > 1:
            raise WorkspaceError(f'Two workspaces are named "{workspace.name}"')
    return parsed


def workspace_to_dict(workspace: Workspace) -> dict[str, Any]:
    return {
        "name": workspace.name,
        "hotkey": workspace.hotkey,
        "move_existing": workspace.move_existing,
        "timeout_s": workspace.timeout_s,
        "windows": [spot.__dict__.copy() for spot in workspace.spots],
    }


def summary(workspace: Workspace) -> str:
    """A workspace as one line: its programs, in the order it saved them."""
    programs: list[str] = []
    for spot in workspace.spots:
        if spot.program not in programs:
            programs.append(spot.program)
    count = len(workspace.spots)
    return f"{count} window{'s' if count != 1 else ''}: " + ", ".join(programs)


# ----- capturing ---------------------------------------------------------------------------


def _literal(title: str) -> str:
    """``title`` as a pattern that matches only itself."""
    return "".join(f"[{c}]" if c in "*?[" else c for c in title)


def title_patterns(windows: list[OpenWindow]) -> list[str]:
    """The title pattern each captured window gets: any title when it is its program's only
    window of that class, else its own title, so two such windows stay apart."""
    keys = [(w.program.casefold(), w.window_class) for w in windows]
    return [
        ANY_TITLE if keys.count(key) == 1 else _literal(w.title)
        for w, key in zip(windows, keys, strict=True)
    ]


def screen_numbers(areas: list[Rect]) -> list[int]:
    """Each screen's number (from 1): left to right, then top to bottom."""
    order = sorted(range(len(areas)), key=lambda i: (areas[i].left, areas[i].top))
    numbers = [0] * len(areas)
    for number, index in enumerate(order, 1):
        numbers[index] = number
    return numbers


def screen_by_number(areas: list[Rect], number: int) -> Rect | None:
    numbers = screen_numbers(areas)
    return next((area for area, n in zip(areas, numbers, strict=True) if n == number), None)


def relative(frame: Rect, area: Rect) -> tuple[int, int, int, int]:
    return frame.left - area.left, frame.top - area.top, frame.width, frame.height


def absolute(spot: Spot, area: Rect) -> Rect:
    left, top = area.left + spot.x, area.top + spot.y
    return Rect(left, top, left + spot.width, top + spot.height)


# ----- matching ----------------------------------------------------------------------------


def fits(spot: Spot, window: OpenWindow) -> bool:
    """Same program (by file name, so an updated install still matches), same window class,
    and a title the spot's pattern accepts (case ignored)."""
    return (
        spot.program.casefold() == window.program.casefold()
        and spot.window_class == window.window_class
        and fnmatchcase(window.title.casefold(), spot.title.casefold())
    )


def assign(spots: list[Spot], windows: list[OpenWindow]) -> list[int | None]:
    """The window each spot takes (its hwnd), or None; a window goes to one spot at most.

    Spots with a title of their own choose first, so a spot that accepts any title never takes
    the window a more exact one names. Windows are tried front to back.
    """
    taken: set[int] = set()
    chosen: list[int | None] = [None] * len(spots)
    order = sorted(range(len(spots)), key=lambda i: spots[i].title == ANY_TITLE)
    for index in order:
        match = next(
            (w.hwnd for w in windows if w.hwnd not in taken and fits(spots[index], w)), None
        )
        if match is not None:
            taken.add(match)
            chosen[index] = match
    return chosen
