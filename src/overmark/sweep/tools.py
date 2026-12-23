"""Run the share-safe sweep on this PC, and undo it.

No Qt: the window calls are ``windows/native.py``'s and the minimising is ``WindowTools``',
which names a window running as administrator rather than skip it. The sweep remembers what it
did, so Undo brings back the windows it minimised (those still minimised) and the desktop icons,
and quitting Overmark never leaves the icons hidden.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from types import ModuleType

from overmark.scenes.outcome import DONE, FAILED, SKIPPED
from overmark.sweep.model import (
    HIDE_DESKTOP_ICONS,
    Rule,
    RuleOutcome,
    SweepOptions,
    minimize_outcome,
    rule_label,
)
from overmark.windows import native
from overmark.windows.tools import WindowTools

log = logging.getLogger(__name__)


class ShareSweep:
    def __init__(
        self, options: Callable[[], SweepOptions], windows: WindowTools, api: ModuleType = native
    ) -> None:
        self._options = options
        self._windows = windows
        self._api = api
        self._minimised: list[int] = []  # by the runs since the last undo
        self._icons: int = 0  # the desktop icons' window, while the sweep keeps it hidden

    def run(self) -> list[RuleOutcome]:
        """Run every rule in order; each one's outcome."""
        outcomes = [self._run_rule(rule) for rule in self._options().rules]
        for outcome in outcomes:
            log.info("ℹ️ sweep: %s %s %s", outcome.label, outcome.status, outcome.reason)
        return outcomes

    def _run_rule(self, rule: Rule) -> RuleOutcome:
        if rule.action == HIDE_DESKTOP_ICONS:
            return self._hide_icons(rule)
        minimised, problems = self._windows.minimize_matching(rule.program, rule.title)
        self._minimised += [hwnd for hwnd in minimised if hwnd not in self._minimised]
        return minimize_outcome(rule, len(minimised), problems)

    def _hide_icons(self, rule: Rule) -> RuleOutcome:
        label = rule_label(rule)
        icons = self._api.desktop_icons()
        if not icons:
            return RuleOutcome(label, FAILED, "the desktop was not found")
        if not self._api.is_visible(icons):
            return RuleOutcome(label, SKIPPED, "the desktop icons were already hidden")
        if not self._api.set_visible(icons, False):
            return RuleOutcome(label, FAILED, "the desktop icons stayed visible")
        self._icons = icons
        return RuleOutcome(label, DONE, "")

    def undo(self) -> str:
        """Bring back what the sweep put away; what came back, as a notice says it."""
        back = 0
        for hwnd in self._minimised:
            if self._api.is_window(hwnd) and self._api.is_minimized(hwnd):
                self._api.show_no_activate(hwnd)
                back += 1
        self._minimised = []
        icons = self.release()
        parts = [f"{back} window{'s' if back != 1 else ''}"] if back else []
        if icons:
            parts.append("the desktop icons")
        if not parts:
            return "Share-safe sweep: nothing to bring back."
        return "Share-safe sweep undone: brought back " + " and ".join(parts) + "."

    def release(self) -> bool:
        """Show the desktop icons again if the sweep hid them; whether it did."""
        icons, self._icons = self._icons, 0
        if not icons or not self._api.is_window(icons):
            return False
        if not self._api.set_visible(icons, True):
            log.warning("⚠️ the desktop icons did not come back")
            return False
        return True
