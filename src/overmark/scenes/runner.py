"""Run a scene: its steps one after another, each ending done, skipped or failed with a reason.

Pure Python, no Qt, so it is unit-tested with a fake clock and timer. A step reports its outcome
through a callback, now or later (a workspace answers once its windows are placed); a step that
never answers fails after ``STEP_TIMEOUT_MS``, so a scene can never stay running. A failed step
does not stop the scene: each step is tried, and the run says what each one did. One scene runs
at a time; the last run of each scene is kept until the app quits.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from overmark.scenes.model import PENDING, RUNNING, Scene, Step, step_label
from overmark.scenes.outcome import FAILED, FINAL

log = logging.getLogger(__name__)

# The longest a step may take: a workspace waits up to 120 s for each app it starts, then
# places it once more; a display profile's keep-or-revert prompt is 15 s.
STEP_TIMEOUT_MS = 150_000

Done = Callable[[str, str], None]  # (status, reason)
Perform = Callable[[Step, Done], None]
Schedule = Callable[[int, Callable[[], None]], Callable[[], None]]  # returns a cancel


@dataclass
class StepOutcome:
    label: str
    status: str = PENDING
    reason: str = ""


@dataclass
class SceneRun:
    name: str
    started_at: str
    finished_at: str = ""
    steps: list[StepOutcome] = field(default_factory=list)

    @property
    def running(self) -> bool:
        return not self.finished_at

    def counts(self) -> dict[str, int]:
        """How many steps ended done, skipped and failed so far."""
        return {status: sum(step.status == status for step in self.steps) for status in FINAL}

    def to_dict(self) -> dict[str, Any]:
        """The run as the API sends it; the counts and the step under way are derived here, so
        no caller re-reads the statuses to work them out."""
        current = next((i for i, step in enumerate(self.steps) if step.status == RUNNING), None)
        return {
            "started_at": self.started_at,
            "finished_at": self.finished_at or None,
            "running": self.running,
            "current_step": current,
            "counts": self.counts(),
            "steps": [step.__dict__.copy() for step in self.steps],
        }

    def headline(self) -> str:
        """The run as one line: how many steps each outcome got, then each failure's reason."""
        counts = [f"{n} {status}" for status, n in self.counts().items() if n]
        failures = [f"{s.label}: {s.reason}" for s in self.steps if s.status == FAILED]
        return (
            f'Scene "{self.name}": '
            + ", ".join(counts)
            + "."
            + "".join(f" {failure}" for failure in failures)
        )


class SceneRunner:
    def __init__(
        self,
        perform: Perform,
        schedule: Schedule,
        now: Callable[[], str],
        finished: Callable[[SceneRun], None] = lambda _run: None,
        step_timeout_ms: int = STEP_TIMEOUT_MS,
    ) -> None:
        self._perform = perform
        self._schedule = schedule
        self._now = now
        self._finished = finished
        self._step_timeout_ms = step_timeout_ms
        self._runs: dict[str, SceneRun] = {}  # by casefolded scene name
        self._current: tuple[SceneRun, list[Step]] | None = None
        self._token = 0  # which step's answer is awaited; a late or second answer is ignored
        self._cancel: Callable[[], None] = lambda: None  # the awaited step's timeout

    @property
    def running(self) -> str | None:
        """The name of the scene running now, or None."""
        return self._current[0].name if self._current else None

    def last_run(self, name: str) -> SceneRun | None:
        return self._runs.get(name.casefold())

    def run(self, scene: Scene) -> str | None:
        """Start ``scene``; the reason when it cannot start."""
        if self._current is not None:
            return f'Scene "{self._current[0].name}" is still running; wait for it to finish.'
        run = SceneRun(
            scene.name, self._now(), steps=[StepOutcome(step_label(s)) for s in scene.steps]
        )
        self._runs[scene.name.casefold()] = run
        self._current = (run, list(scene.steps))
        log.info("ℹ️ scene %r started (%d steps)", scene.name, len(scene.steps))
        self._next(0)
        return None

    def _next(self, index: int) -> None:
        if self._current is None:
            return
        run, steps = self._current
        if index >= len(steps):
            self._end(run)
            return
        self._token += 1
        token = self._token
        run.steps[index].status = RUNNING
        cancel = self._schedule(
            self._step_timeout_ms,
            lambda: self._answer(
                token,
                index,
                FAILED,
                f"no answer within {self._step_timeout_ms // 1000} s",
                lambda: None,
            ),
        )
        # Held here, so the timer lives while the step waits even if nothing else holds ``done``.
        self._cancel = cancel

        def done(status: str, reason: str = "") -> None:
            self._answer(token, index, status, reason, cancel)

        try:
            self._perform(steps[index], done)
        except Exception as exc:  # noqa: BLE001 (one broken step must not stop the scene)
            log.exception("❌ scene step %r raised", run.steps[index].label)
            done(FAILED, str(exc) or type(exc).__name__)

    def _answer(
        self, token: int, index: int, status: str, reason: str, cancel: Callable[[], None]
    ) -> None:
        if token != self._token or self._current is None:
            return
        self._token += 1  # this step is answered: a second answer finds the token moved on
        cancel()
        run = self._current[0]
        outcome = run.steps[index]
        outcome.status = status if status in FINAL else FAILED
        outcome.reason = reason
        level = logging.WARNING if outcome.status == FAILED else logging.INFO
        log.log(level, "ℹ️ scene %r step %d %s: %s", run.name, index + 1, outcome.status, reason)
        self._next(index + 1)

    def _end(self, run: SceneRun) -> None:
        run.finished_at = self._now()
        self._current = None
        failed = any(step.status == FAILED for step in run.steps)
        log.log(
            logging.WARNING if failed else logging.INFO,
            "%s %s",
            "⚠️" if failed else "✅",
            run.headline(),
        )
        self._finished(run)


def report(scenes: list[Scene], runner: SceneRunner) -> dict[str, Any]:
    """Every scene, its steps and its last run, as ``GET /api/scenes`` answers."""
    entries = []
    for scene in scenes:
        last = runner.last_run(scene.name)
        entries.append(
            {
                "name": scene.name,
                "hotkey": scene.hotkey,
                "steps": [step_label(step) for step in scene.steps],
                "last_run": last.to_dict() if last else None,
            }
        )
    return {"scenes": entries, "running": runner.running}
