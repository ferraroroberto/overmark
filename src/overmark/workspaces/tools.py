"""Save the open windows as a workspace, and put a workspace back: move, start, place.

Applying moves each open window a spot matches (when the workspace moves open windows), starts
the program of every spot left over, and places each new window as it appears. A spot that
gets no window in time, or a window Windows will not move, is named in one notice at the end;
nothing is ever placed on a guess.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from PySide6.QtCore import QObject, QTimer, Signal

from overmark.displays.profiles import Layouts
from overmark.windows import native
from overmark.windows.layout import Rect, screen_index
from overmark.windows.tools import describe, place
from overmark.workspaces.model import (
    ANY_TITLE,
    STORE_APP_HOST,
    OpenWindow,
    Spot,
    WorkspaceError,
    absolute,
    assign,
    fits,
    relative,
    screen_by_number,
    screen_numbers,
    title_patterns,
)

log = logging.getLogger(__name__)

POLL_MS = 250  # how often a started program's new window is looked for
# Many programs size their first window themselves just after showing it; a second placement
# this much later lands it where the workspace wants it.
SETTLE_MS = 750


def launch(exe: str, args: str) -> None:
    """Start ``exe`` with ``args`` as a person would (the shell's open), in its own folder."""
    program = Path(exe)
    if not program.is_file():
        raise FileNotFoundError(f"{program.name} is no longer installed there")
    # Absolute, because the shell resolves a relative path against cwd, not this process's folder.
    program = program.resolve()
    os.startfile(str(program), arguments=args, cwd=str(program.parent))  # type: ignore[attr-defined]


def label(spot: Spot) -> str:
    """A spot as a notice names it: its program, and its title when it keeps one."""
    if spot.title == ANY_TITLE:
        return spot.program
    return f'{spot.program} ("{spot.title}")'


@dataclass
class _Waiting:
    spot: Spot
    deadline: float


@dataclass
class _Run:
    name: str
    total: int
    timeout_s: int
    areas: list[Rect]
    before: set[int]
    waiting: list[_Waiting] = field(default_factory=list)
    claimed: set[int] = field(default_factory=set)
    placed: int = 0
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    on_done: Callable[[bool, str], None] | None = None  # (every window placed, the notice)


class Workspaces(QObject):
    notify = Signal(str)

    def __init__(
        self,
        layouts: Callable[[], Layouts],
        api: ModuleType = native,
        start: Callable[[str, str], None] = launch,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__()
        self._layouts = layouts
        self._api = api
        self._start = start
        self._clock = clock
        self._run: _Run | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._tick)

    @property
    def busy(self) -> bool:
        return self._run is not None

    def _open_windows(self, include_minimized: bool) -> list[OpenWindow]:
        """The arrangeable windows whose program can be read, front to back."""
        api = self._api
        found = []
        for hwnd in api.application_windows(include_minimized):
            exe = api.process_path(hwnd)
            if exe:
                found.append(OpenWindow(hwnd, exe, api.class_name(hwnd), api.title(hwnd)))
        return found

    def _areas(self) -> list[Rect]:
        return [screen.area for screen in self._api.screens()]

    # ----- capturing -----------------------------------------------------------------

    def capture(self) -> tuple[list[Spot], list[str]]:
        """The open windows as a workspace keeps them, and the windows it had to leave out
        (a program Overmark may not read, such as one running as administrator)."""
        api = self._api
        areas = self._areas()
        if not areas:
            raise WorkspaceError("Could not read the screens")
        numbers = screen_numbers(areas)
        left_out = [
            describe(api, hwnd)
            for hwnd in api.application_windows(False)
            if not api.process_path(hwnd)
        ]
        windows = self._open_windows(False)
        spots = []
        for window, pattern in zip(windows, title_patterns(windows), strict=True):
            frame = api.frame_rect(window.hwnd)
            if frame is None:
                left_out.append(describe(api, window.hwnd))
                continue
            index = screen_index(areas, frame)
            x, y, width, height = relative(frame, areas[index])
            spots.append(
                Spot(
                    exe=window.exe,
                    window_class=window.window_class,
                    title=pattern,
                    monitor=numbers[index],
                    x=x,
                    y=y,
                    width=width,
                    height=height,
                    maximized=api.is_maximized(window.hwnd),
                )
            )
        if not spots:
            raise WorkspaceError("No open window to save")
        log.info("ℹ️ captured %d window(s), left out %d", len(spots), len(left_out))
        return spots, left_out

    # ----- applying ------------------------------------------------------------------

    def apply(self, index: int, on_done: Callable[[bool, str], None] | None = None) -> str | None:
        """Start putting workspace ``index`` back; the reason when it cannot start. ``on_done``
        hears whether every window went into place, and the notice, once the run ends."""
        workspaces = self._layouts().workspaces
        if not 0 <= index < len(workspaces):
            return "There is no such workspace."
        workspace = workspaces[index]
        if self._run is not None:
            problem = f'Workspace "{self._run.name}" is still opening; wait for it to finish.'
            self.notify.emit(problem)
            return problem
        areas = self._areas()
        if not areas:
            problem = "Could not read the screens."
            self.notify.emit(problem)
            return problem
        windows = self._open_windows(True)
        spots = workspace.spots
        chosen = assign(spots, windows) if workspace.move_existing else [None] * len(spots)
        run = _Run(
            workspace.name, len(spots), workspace.timeout_s, areas, {w.hwnd for w in windows}
        )
        run.on_done = on_done
        self._run = run
        log.info("ℹ️ applying workspace %r (%d window(s))", workspace.name, len(spots))
        deadline = self._clock() + workspace.timeout_s
        for spot, hwnd in zip(spots, chosen, strict=True):
            if hwnd is not None:
                self._settle(run, spot, hwnd)
            elif spot.program.casefold() == STORE_APP_HOST:
                run.problems.append(
                    f"Could not start {label(spot)}: a Store app cannot be started from its "
                    "window; open it first and apply again."
                )
            else:
                self._launch(run, spot, deadline)
        if run.waiting:
            self._timer.start()
        else:
            self._finish()
        return None

    def _launch(self, run: _Run, spot: Spot, deadline: float) -> None:
        try:
            self._start(spot.exe, spot.args)
        except OSError as exc:
            log.warning("⚠️ could not start %s: %s", spot.program, exc)
            run.problems.append(f"Could not start {label(spot)}: {exc.strerror or exc}.")
            return
        run.waiting.append(_Waiting(spot, deadline))

    def _put(self, run: _Run, spot: Spot, hwnd: int) -> str | None:
        """Place ``hwnd`` where ``spot`` says; the reason when it would not go."""
        area = screen_by_number(run.areas, spot.monitor)
        if area is None:
            # The spot's screen is gone: the same spot on screen 1, never off-screen.
            area = screen_by_number(run.areas, 1) or run.areas[0]
        reason = place(self._api, hwnd, absolute(spot, area))
        if reason is None and spot.maximized:
            self._api.maximize(hwnd)
        return reason

    def _settle(self, run: _Run, spot: Spot, hwnd: int) -> None:
        if screen_by_number(run.areas, spot.monitor) is None:
            run.notes.append(
                f"{label(spot)} went to screen 1: screen {spot.monitor} is not connected."
            )
        reason = self._put(run, spot, hwnd)
        if reason:
            run.problems.append(reason)
            return
        run.placed += 1
        # The second placement is silent: the first already said whether the window moves.
        QTimer.singleShot(SETTLE_MS, lambda: self._settle_again(run, spot, hwnd))

    def _settle_again(self, run: _Run, spot: Spot, hwnd: int) -> None:
        if self._api.is_window(hwnd):
            self._put(run, spot, hwnd)

    def _tick(self) -> None:
        run = self._run
        if run is None:
            self._timer.stop()
            return
        fresh = [
            w
            for w in self._open_windows(True)
            if w.hwnd not in run.before and w.hwnd not in run.claimed
        ]
        now = self._clock()
        still = []
        for item in run.waiting:
            match = next(
                (w for w in fresh if w.hwnd not in run.claimed and fits(item.spot, w)), None
            )
            if match is not None:
                run.claimed.add(match.hwnd)
                self._settle(run, item.spot, match.hwnd)
            elif now >= item.deadline:
                run.problems.append(
                    f"Could not place {label(item.spot)}: no new window within {run.timeout_s} s."
                )
            else:
                still.append(item)
        run.waiting = still
        if not still:
            self._timer.stop()
            self._finish()

    def _finish(self) -> None:
        run = self._run
        self._run = None
        if run is None:
            return
        head = f'Workspace "{run.name}": {run.placed} of {run.total} windows in place.'
        text = " ".join([head, *run.problems, *run.notes])
        if run.problems:
            log.warning("⚠️ %s", text)
        else:
            log.info("✅ %s", text)
        self.notify.emit(text)
        if run.on_done is not None:
            run.on_done(not run.problems, text)
