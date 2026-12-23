"""Pin the focused window on top, and snap, step, move and tile windows from hotkeys.

Each action works on the foreground window; a scene pins a window found by its program. A
window that cannot be moved or pinned (a program running as administrator, while Overmark does
not) is named in a notice, never skipped in silence.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PureWindowsPath
from types import ModuleType

from PySide6.QtCore import QObject, QTimer, Signal

from overmark.system import win32
from overmark.windows import native
from overmark.windows.border import PinBorder
from overmark.windows.layout import (
    Rect,
    distribute,
    grid_places,
    move_between,
    next_place,
    next_screen,
    outer_rect,
    previous_screen,
    same_place,
    screen_index,
    snap_places,
)
from overmark.windows.options import WindowOptions

log = logging.getLogger(__name__)

TITLE_CHARS = 48  # a notice names a window by this much of its title
# A window in another process may answer its first move by rescaling for the new screen's DPI;
# the second placement lands it where it was sent.
PLACE_ATTEMPTS = 2


def describe(api: ModuleType, hwnd: int) -> str:
    """A window as a notice names it: its title, shortened, and its program."""
    text = api.title(hwnd).strip()
    if len(text) > TITLE_CHARS:
        text = text[: TITLE_CHARS - 1] + "…"
    program = api.process_name(hwnd)
    if text and program:
        return f'"{text}" ({program})'
    return f'"{text}"' if text else (program or "the window")


def refusal(api: ModuleType, hwnd: int, verb: str, error: int) -> str:
    """The notice for a window Windows refused: access denied is User Interface Privilege
    Isolation, a normal process acting on an administrator's window, so it names that."""
    if error == native.ERROR_ACCESS_DENIED:
        return (
            f"Cannot {verb} {describe(api, hwnd)}: it runs as administrator and Overmark does not."
        )
    shown = f" (error {error})" if error else ""
    return f"Windows refused to {verb} {describe(api, hwnd)}{shown}; it may run as administrator."


def place(api: ModuleType, hwnd: int, target: Rect) -> str | None:
    """Put the visible frame of ``hwnd`` at ``target``; a message when it would not go."""
    if api.is_maximized(hwnd) or api.is_minimized(hwnd):
        api.restore(hwnd)
    start = api.frame_rect(hwnd)
    after = start
    for _ in range(PLACE_ATTEMPTS):
        window, frame = api.window_rect(hwnd), api.frame_rect(hwnd)
        if window is None or frame is None:
            return f"Could not read where {describe(api, hwnd)} is."
        error = api.set_window_rect(hwnd, outer_rect(target, window, frame))
        if error:
            log.warning("⚠️ SetWindowPos refused (error %d)", error)
            return refusal(api, hwnd, "move", error)
        after = api.frame_rect(hwnd)
        if after is not None and same_place(after, target):
            return None
    if after == start and not same_place(start, target):
        return f"{describe(api, hwnd)} did not move; it may run as administrator."
    log.info("ℹ️ a window took %s for %s (it keeps a size of its own)", after, target)
    return None


@dataclass
class _Pin:
    hwnd: int
    name: str
    was_topmost: bool  # it was on top before Overmark pinned it, so unpinning leaves it there
    watch: native.WindowWatch | None
    border: PinBorder | None


class WindowTools(QObject):
    notify = Signal(str)
    pins_changed = Signal()

    def __init__(
        self,
        options: Callable[[], WindowOptions],
        api: ModuleType = native,
        foreground: Callable[[], int] = win32.foreground_window,
        make_border: Callable[[int], PinBorder] = PinBorder,
    ) -> None:
        super().__init__()
        self._options = options
        self._api = api
        self._foreground = foreground
        self._make_border = make_border
        self._pins: dict[int, _Pin] = {}
        self._self_elevated: bool | None = None

    # ----- shared ---------------------------------------------------------------------

    def _target(self, what: str) -> int | None:
        hwnd = self._foreground()
        if hwnd and self._api.is_arrangeable(hwnd):
            return hwnd
        self.notify.emit(f"No window to {what}: click the window first.")
        return None

    def _out_of_reach(self, hwnd: int, verb: str) -> str | None:
        """Why ``hwnd`` cannot be reached, or None when it can (or it is not known yet)."""
        if self._self_elevated is None:
            self._self_elevated = self._api.self_elevated()
        if self._self_elevated or not self._api.window_elevated(hwnd):
            return None
        return refusal(self._api, hwnd, verb, native.ERROR_ACCESS_DENIED)

    def _works(self) -> list[Rect]:
        return [screen.work for screen in self._api.screens()]

    def _place(self, hwnd: int, target: Rect) -> str | None:
        return place(self._api, hwnd, target)

    def _move(self, hwnd: int, pick: Callable[[Rect, Rect], Rect]) -> None:
        """Place ``hwnd`` where ``pick(work_area, frame)`` says, or name why it cannot go."""
        reason = self._out_of_reach(hwnd, "move")
        frame = self._api.frame_rect(hwnd)
        works = self._works()
        if reason is None and (frame is None or not works):
            reason = f"Could not read where {describe(self._api, hwnd)} is."
        if reason is None:
            reason = self._place(hwnd, pick(works[screen_index(works, frame)], frame))
        if reason:
            self.notify.emit(reason)

    # ----- snapping -------------------------------------------------------------------

    def snap(self, action: str) -> None:
        """Step the focused window through ``action``'s places (halves, thirds, full)."""
        hwnd = self._target("move")
        if hwnd:
            self._move(hwnd, lambda area, frame: next_place(snap_places(action, area), frame))

    def grid(self) -> None:
        """Step the focused window through the cells of the grid, in reading order."""
        hwnd = self._target("move")
        if hwnd:
            options = self._options()
            self._move(
                hwnd,
                lambda area, frame: next_place(
                    grid_places(area, options.grid_columns, options.grid_rows), frame
                ),
            )

    def next_screen(self) -> None:
        """Move the focused window to the same spot on the next screen, left to right."""
        self._to_screen(next_screen)

    def previous_screen(self) -> None:
        """Move the focused window to the same spot on the previous screen, right to left."""
        self._to_screen(previous_screen)

    def _to_screen(self, step: Callable[[list[Rect], int], int]) -> None:
        """Move the focused window to the same spot on the screen ``step`` picks."""
        hwnd = self._target("move")
        if not hwnd:
            return
        works = self._works()
        if len(works) < 2:
            self.notify.emit("Only one screen is connected.")
            return
        reason = self._out_of_reach(hwnd, "move")
        if reason:
            self.notify.emit(reason)
            return
        api = self._api
        frame = api.frame_rect(hwnd)
        if frame is None:
            self.notify.emit(f"Could not read where {describe(api, hwnd)} is.")
            return
        destination = step(works, screen_index(works, frame))
        maximized = api.is_maximized(hwnd)
        if maximized:
            api.restore(hwnd)
            frame = api.frame_rect(hwnd) or frame
        source = works[screen_index(works, frame)]
        reason = self._place(hwnd, move_between(frame, source, works[destination]))
        if maximized:
            api.maximize(hwnd)
        if reason:
            self.notify.emit(reason)

    def distribute(self) -> None:
        """Tile every open window on the focused window's screen (else the primary screen)."""
        api = self._api
        screens = api.screens()
        if not screens:
            self.notify.emit("Could not read the screens.")
            return
        works = [screen.work for screen in screens]
        focused = self._foreground()
        frame = api.frame_rect(focused) if focused and api.is_arrangeable(focused) else None
        if frame is not None:
            index = screen_index(works, frame)
        else:
            index = next((i for i, s in enumerate(screens) if s.primary), 0)
        windows = []
        for hwnd in api.application_windows():
            rect = api.frame_rect(hwnd)
            if rect is not None and screen_index(works, rect) == index:
                windows.append(hwnd)
        if not windows:
            self.notify.emit("No open windows on this screen to distribute.")
            return
        reasons = {hwnd: self._out_of_reach(hwnd, "move") for hwnd in windows}
        problems = [reason for reason in reasons.values() if reason]
        reachable = [hwnd for hwnd, reason in reasons.items() if not reason]
        for hwnd, place in zip(reachable, distribute(len(reachable), works[index]), strict=True):
            reason = self._place(hwnd, place)
            if reason:
                problems.append(reason)
        log.info("ℹ️ distributed %d window(s), %d not moved", len(reachable), len(problems))
        if problems:
            self.notify.emit(" ".join(problems))

    # ----- pinning --------------------------------------------------------------------

    def toggle_pin(self) -> None:
        """Pin the focused window on top, or unpin it if it is pinned."""
        hwnd = self._target("pin")
        if not hwnd:
            return
        if hwnd in self._pins:
            self.unpin(hwnd)
            return
        reason = self._pin(hwnd)
        if reason:
            self.notify.emit(reason)

    def pin_matching(self, program: str, title: str) -> tuple[bool, str]:
        """Pin the frontmost window of ``program`` (its file name) whose title fits the pattern
        ``title`` (case ignored): whether a window is pinned now, and what happened."""
        api = self._api
        wanted = PureWindowsPath(program).name.casefold()
        for hwnd in api.application_windows():
            if api.process_name(hwnd).casefold() != wanted:
                continue
            if not fnmatchcase(api.title(hwnd).casefold(), title.casefold()):
                continue
            if hwnd in self._pins:
                return True, f"{describe(api, hwnd)} is already pinned"
            reason = self._pin(hwnd)
            return (False, reason) if reason else (True, f"pinned {describe(api, hwnd)}")
        return False, f"no open window of {program} has a title like {title}"

    def minimize_matching(self, program: str, title: str) -> tuple[list[int], list[str]]:
        """Minimise every open window whose program's file name fits the pattern ``program``
        and whose title fits ``title`` (case ignored): the windows minimised, and why each
        other match was not."""
        api = self._api
        minimised: list[int] = []
        problems: list[str] = []
        for hwnd in api.application_windows():
            name = api.process_name(hwnd).casefold()
            if not name or not fnmatchcase(name, program.casefold()):
                continue
            if not fnmatchcase(api.title(hwnd).casefold(), title.casefold()):
                continue
            reason = self._out_of_reach(hwnd, "minimise")
            if reason is None and api.is_hung(hwnd):
                reason = f"{describe(api, hwnd)} is not responding"
            if reason is None and not api.minimize(hwnd):
                reason = f"{describe(api, hwnd)} did not minimise"
            if reason:
                problems.append(reason)
            else:
                minimised.append(hwnd)
        return minimised, problems

    def _pin(self, hwnd: int) -> str | None:
        """Pin ``hwnd`` on top; the reason when it cannot be."""
        api = self._api
        reason = self._out_of_reach(hwnd, "pin")
        if reason:
            return reason
        was_topmost = api.is_topmost(hwnd)
        error = api.set_topmost(hwnd, True)
        if error or not api.is_topmost(hwnd):
            log.warning("⚠️ pin refused (error %d)", error)
            return refusal(api, hwnd, "pin", error)
        pin = _Pin(hwnd, describe(api, hwnd), was_topmost, None, None)
        pin.watch = api.WindowWatch(hwnd, lambda h, event, own=hwnd: self._on_event(own, h, event))
        self._pins[hwnd] = pin
        self._sync_border(pin)
        log.info("✅ pinned a window on top (%d pinned)", len(self._pins))
        if pin.border is None:
            self.notify.emit(f"Pinned {pin.name} on top.")
        self.pins_changed.emit()
        return None

    def _sync_border(self, pin: _Pin) -> None:
        wanted = self._options().pin_border
        if wanted and pin.border is None:
            pin.border = self._make_border(pin.hwnd)
            pin.border.follow()
        elif not wanted and pin.border is not None:
            pin.border.close()
            pin.border = None

    def _on_event(self, own: int, hwnd: int, event: int) -> None:
        """A WinEvent from the pinned window's thread; only ``own``'s matter."""
        pin = self._pins.get(own)
        if hwnd != own or pin is None:
            return
        if event == native.EVENT_OBJECT_DESTROY:
            # Unhooking inside the hook's own callback is unsafe: drop it once the call returns.
            QTimer.singleShot(0, lambda: self._drop(own))
        elif pin.border is not None:
            if event == native.EVENT_OBJECT_HIDE:
                pin.border.hide()
            else:
                pin.border.follow()

    def _drop(self, hwnd: int) -> None:
        pin = self._pins.pop(hwnd, None)
        if pin is None:
            return
        if pin.watch is not None:
            pin.watch.close()
        if pin.border is not None:
            pin.border.close()
        log.info("ℹ️ a pinned window closed or was unpinned (%d pinned)", len(self._pins))
        self.pins_changed.emit()

    def unpin(self, hwnd: int) -> None:
        pin = self._pins.get(hwnd)
        if pin is None:
            return
        if not pin.was_topmost and self._api.is_window(hwnd):
            self._api.set_topmost(hwnd, False)
        self._drop(hwnd)

    def unpin_all(self) -> None:
        for hwnd in list(self._pins):
            self.unpin(hwnd)

    def pinned(self) -> list[tuple[int, str]]:
        """Each pinned window and the name the tray menu shows for it, oldest first."""
        return [(hwnd, pin.name) for hwnd, pin in self._pins.items()]

    def apply_options(self) -> None:
        """Follow a settings change: the window tools switched off unpin everything."""
        if not self._options().enabled:
            self.unpin_all()
            return
        for pin in self._pins.values():
            self._sync_border(pin)

    def repaint_borders(self) -> None:
        for pin in self._pins.values():
            if pin.border is not None:
                pin.border.repaint()
