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
from overmark.displays.profiles import (
    Choice,
    Connected,
    Layouts,
    LayoutsError,
    Profile,
    Screen,
    choose,
    plan,
)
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
        present = self._api.present()
        choice = choose(profile, present)
        if not choice.on:
            return f'None of the screens in "{profile.name}" is connected.'
        if not any(screen.primary for _item, screen in choice.on):
            return f'The primary screen of "{profile.name}" is not connected.'
        log.info(
            "ℹ️ applying display profile %r: %d screen(s) on, %d off, %d not connected",
            profile.name,
            len(choice.on),
            len(choice.off),
            len(choice.missing),
        )
        keys_before = [item.key for item in present if item.active]
        problem = self._show(profile, choice, {item.key for item in present if item.active})
        if problem:
            # A refused step can leave earlier ones staged; the old screens put back clear them.
            restore = self._put_back(keys_before, before)
            if restore:
                log.error("❌ display profile %r: old screens not back: %s", profile.name, restore)
            return f'Could not apply "{profile.name}": {problem}'
        prompt = self._make_prompt(profile.name)
        prompt.kept.connect(lambda: on_done(True, self._kept(profile.name, choice)))
        prompt.reverted.connect(
            lambda: on_done(False, self._revert(profile.name, keys_before, before))
        )
        self._prompt = prompt
        log.info("ℹ️ display profile %r applied; waiting for keep or revert", profile.name)
        prompt.start()
        return None

    def _show(self, profile: Profile, choice: Choice, active: set[str]) -> str | None:
        """Switch the profile's screens on and the others off, then give each its mode."""
        keys = [item.key for item, _screen in choice.on]
        if set(keys) != active:
            problem = self._api.set_topology(keys)
            if problem:
                return problem
        return self._api.apply(plan(profile, self._api.connected()).changes)

    def _put_back(self, keys: list[str], before: list[Connected]) -> str | None:
        """Switch the screens that were on back on and give each its old mode; the reason when
        Windows refuses."""
        if {item.key for item in self._api.present() if item.active} != set(keys):
            problem = self._api.set_topology(keys)
            if problem:
                return problem
        old = Profile("", "", [item.screen for item in before])
        return self._api.apply(plan(old, self._api.connected()).changes)

    def _kept(self, name: str, choice: Choice) -> str:
        """Say what the kept profile could not place; the text, or "kept" when it placed all."""
        self._prompt = None
        log.info("✅ display profile %r kept", name)
        if not choice.missing:
            return "kept"
        text = f'"{name}" applied; not connected: ' + ", ".join(choice.missing) + "."
        self.notify.emit(text)
        return text

    def _revert(self, name: str, keys: list[str], before: list[Connected]) -> str:
        self._prompt = None
        problem = self._put_back(keys, before)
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
