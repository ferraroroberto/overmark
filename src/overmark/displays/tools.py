"""Save the screens as a display profile, apply one, and put the old settings back unless kept.

Applying asks to keep the change and reverts on its own after 15 s, so a profile that leaves a
screen dark never strands anyone. A docked or undocked screen gets a notice naming it.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

from PySide6.QtCore import QObject, QTimer, Signal

from overmark.displays import native
from overmark.displays import profiles as store
from overmark.displays.profiles import Connected, Layouts, LayoutsError, Screen, plan
from overmark.displays.prompt import ConfirmPrompt

log = logging.getLogger(__name__)

REMOTE_TEXT = "Display profiles cannot change screens inside a Remote Desktop session."
# Windows reports a dock as several screen events in a row; one notice follows the last.
SETTLE_MS = 2000

Finished = Callable[[bool, str], None]  # (kept, what was said)


class DisplayProfiles(QObject):
    notify = Signal(str)

    def __init__(
        self,
        path: Path = store.LAYOUTS_PATH,
        api: ModuleType = native,
        make_prompt: Callable[[str], ConfirmPrompt] = ConfirmPrompt,
    ) -> None:
        super().__init__()
        self._path = path
        self._api = api
        self._make_prompt = make_prompt
        self.layouts = store.load(path)
        self._prompt: ConfirmPrompt | None = None
        self._known = self._names_now()
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self._announce)

    def replace(self, layouts: Layouts) -> None:
        """Keep and save ``layouts`` (already checked)."""
        store.save(layouts, self._path)
        self.layouts = copy.deepcopy(layouts)

    def capture(self) -> list[Screen]:
        """The connected screens as a profile keeps them; ``LayoutsError`` when none can be."""
        if self._api.remote_session():
            raise LayoutsError(REMOTE_TEXT)
        screens = [item.screen for item in self._api.connected()]
        if not screens:
            raise LayoutsError("Could not read the connected screens")
        return screens

    # ----- applying ------------------------------------------------------------------

    def apply(self, index: int, on_done: Finished | None = None) -> str | None:
        """Apply profile ``index``, then ask to keep it; the reason when it cannot start.
        ``on_done`` hears whether it was kept, and what was said, once it is kept or reverted."""
        if not 0 <= index < len(self.layouts.profiles):
            return "There is no such display profile."
        profile = self.layouts.profiles[index]
        problem = self._start(profile, on_done or (lambda _kept, _text: None))
        if problem:
            log.warning("⚠️ display profile %r not applied: %s", profile.name, problem)
            self.notify.emit(problem)
        return problem

    def _start(self, profile: store.Profile, on_done: Finished) -> str | None:
        if self._prompt is not None:
            return "Keep or revert the last display change first."
        if self._api.remote_session():
            return REMOTE_TEXT
        before = self._api.connected()
        steps = plan(profile, before)
        if not steps.changes:
            return f'None of the screens in "{profile.name}" is connected.'
        if not any(change.screen.primary for change in steps.changes):
            return f'The primary screen of "{profile.name}" is not connected.'
        problem = self._api.apply(steps.changes)
        if problem:
            # A refused step can leave earlier ones staged; putting back the old modes clears them.
            self._api.apply(before)
            return f'Could not apply "{profile.name}": {problem}'
        log.info("ℹ️ display profile %r applied; waiting for keep or revert", profile.name)
        prompt = self._make_prompt(profile.name)
        prompt.kept.connect(lambda: on_done(True, self._kept(profile.name, steps)))
        prompt.reverted.connect(lambda: on_done(False, self._revert(profile.name, before)))
        self._prompt = prompt
        prompt.start()
        return None

    def _kept(self, name: str, steps: store.Plan) -> str:
        """Say what the kept profile could not place; the text, or "kept" when it placed all."""
        self._prompt = None
        log.info("✅ display profile %r kept", name)
        notes = []
        if steps.missing:
            notes.append("not connected: " + ", ".join(steps.missing))
        if steps.untouched:
            notes.append("left as they were: " + ", ".join(steps.untouched))
        if not notes:
            return "kept"
        text = f'"{name}" applied; ' + "; ".join(notes) + "."
        self.notify.emit(text)
        return text

    def _revert(self, name: str, before: list[Connected]) -> str:
        self._prompt = None
        problem = self._api.apply(before)
        if problem:
            log.error("❌ display profile %r could not be reverted: %s", name, problem)
            text = f"Could not put the previous display settings back: {problem}"
        else:
            log.info("ℹ️ display profile %r reverted", name)
            text = f'"{name}" was not kept: the previous display settings are back.'
        self.notify.emit(text)
        return text

    # ----- dock and undock -----------------------------------------------------------

    def _names_now(self) -> dict[str, str]:
        # By fingerprint, not device: Windows may renumber the devices on a dock.
        return {item.screen.fingerprint: item.screen.name for item in self._api.connected()}

    def screens_changed(self) -> None:
        """A screen came or went; the notice waits for the change to settle."""
        self._settle.start()

    def _announce(self) -> None:
        now = self._names_now()
        added = [name for key, name in now.items() if key not in self._known]
        removed = [name for key, name in self._known.items() if key not in now]
        self._known = now
        parts = []
        if added:
            parts.append("connected: " + ", ".join(added))
        if removed:
            parts.append("disconnected: " + ", ".join(removed))
        if not parts:
            return
        text = "Screen " + "; ".join(parts) + "."
        if self._api.remote_session():
            text += " " + REMOTE_TEXT
        log.info("ℹ️ %s", text)
        self.notify.emit(text)
