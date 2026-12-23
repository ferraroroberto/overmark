"""What each kind of scene step does, on the running tray's own tools.

A step answers through ``done(status, reason)``: at once for a pin, a preset or a share-safe
sweep (failed when any of its rules failed), later for a display profile (once kept or reverted
on this PC), a workspace (once its windows are placed or timed out) and a recording (once ffmpeg
has started or saved). Every call here runs on the Qt thread, as the tools require.
"""

from __future__ import annotations

from collections.abc import Callable

from overmark.canvas.controller import Controller
from overmark.displays.profiles import Layouts
from overmark.displays.tools import DisplayProfiles
from overmark.recording.controls import RecordingControls
from overmark.recording.devices import find_ffmpeg
from overmark.recording.segments import State
from overmark.scenes.model import (
    DISPLAY_PROFILE,
    KEEP_AWAKE,
    PIN,
    PRESET,
    RECORDING,
    SHARE_SWEEP,
    UNPIN_ALL,
    WORKSPACE,
    Step,
)
from overmark.scenes.outcome import DONE, FAILED, SKIPPED
from overmark.scenes.runner import Done
from overmark.settings.config import Settings
from overmark.sweep.model import overall
from overmark.sweep.tools import ShareSweep
from overmark.windows.tools import WindowTools
from overmark.workspaces.tools import Workspaces

NOT_SAVED = "Recording not saved"  # how RecordingControls opens a failed stop's notice


def _index(names: list[str], wanted: str) -> int | None:
    folded = wanted.casefold()
    return next((i for i, name in enumerate(names) if name.casefold() == folded), None)


class SceneActions:
    def __init__(
        self,
        settings: Callable[[], Settings],
        layouts: Callable[[], Layouts],
        controller: Controller,
        displays: DisplayProfiles,
        workspaces: Workspaces,
        windows: WindowTools,
        recording: RecordingControls,
        sweep: ShareSweep,
    ) -> None:
        self._settings = settings
        self._layouts = layouts
        self._controller = controller
        self._displays = displays
        self._workspaces = workspaces
        self._windows = windows
        self._recording = recording
        self._sweep = sweep

    def perform(self, step: Step, done: Done) -> None:
        handlers = {
            DISPLAY_PROFILE: self._display_profile,
            WORKSPACE: self._workspace,
            PIN: self._pin,
            UNPIN_ALL: self._unpin_all,
            KEEP_AWAKE: self._keep_awake,
            PRESET: self._preset,
            RECORDING: self._record,
            SHARE_SWEEP: self._share_sweep,
        }
        handlers[step.kind](step, done)

    def _display_profile(self, step: Step, done: Done) -> None:
        name = step.args["profile"]
        index = _index([p.name for p in self._layouts().profiles], name)
        if index is None:
            done(FAILED, f'there is no display profile named "{name}"')
            return
        problem = self._displays.apply(
            index, lambda kept, text: done(DONE if kept else FAILED, text)
        )
        if problem:
            done(FAILED, problem)

    def _workspace(self, step: Step, done: Done) -> None:
        name = step.args["workspace"]
        index = _index([w.name for w in self._layouts().workspaces], name)
        if index is None:
            done(FAILED, f'there is no workspace named "{name}"')
            return
        problem = self._workspaces.apply(
            index, lambda placed, text: done(DONE if placed else FAILED, text)
        )
        if problem:
            done(FAILED, problem)

    def _pin(self, step: Step, done: Done) -> None:
        if not self._settings().windows.enabled:
            done(SKIPPED, "the window tools are switched off in Settings")
            return
        pinned, text = self._windows.pin_matching(step.args["program"], step.args["title"])
        done(DONE if pinned else FAILED, text)

    def _unpin_all(self, _step: Step, done: Done) -> None:
        count = len(self._windows.pinned())
        if not count:
            done(SKIPPED, "no window was pinned")
            return
        self._windows.unpin_all()
        done(DONE, f"unpinned {count} window{'s' if count != 1 else ''}")

    def _keep_awake(self, step: Step, done: Done) -> None:
        on = step.args["on"]
        if self._settings().keep_awake.enabled == on:
            done(SKIPPED, f"keep-awake was already {'on' if on else 'off'}")
            return
        self._controller.toggle_keep_awake()
        done(DONE, "")

    def _preset(self, step: Step, done: Done) -> None:
        self._controller.select_preset(step.args["preset"] - 1)
        if step.args["draw"]:
            self._controller.set_drawing(True)
        done(DONE, "")

    def _share_sweep(self, _step: Step, done: Done) -> None:
        done(*overall(self._sweep.run()))

    def _record(self, step: Step, done: Done) -> None:
        recording = self._recording
        idle = recording.state is State.IDLE and not recording.busy
        start = step.args["action"] == "start"
        if start and not idle:
            done(SKIPPED, "a recording is already running")
            return
        if not start and idle:
            done(SKIPPED, "no recording was running")
            return
        if start and find_ffmpeg(self._settings().recording.ffmpeg_path) is None:
            done(FAILED, "recording is unavailable: ffmpeg was not found")
            return
        told: list[str] = []

        def heard(text: str) -> None:
            told.append(text)

        def settled() -> None:
            if recording.busy:
                return
            recording.state_changed.disconnect(settled)
            recording.notify.disconnect(heard)
            said = told[-1] if told else ""
            if start:
                started = recording.state is not State.IDLE
                done(DONE if started else FAILED, said if not started else "")
            else:
                failed = any(text.startswith(NOT_SAVED) for text in told)
                done(FAILED if failed else DONE, said)

        recording.notify.connect(heard)
        recording.state_changed.connect(settled)
        if start:
            recording.start()
        else:
            recording.stop()
        if not recording.busy:
            settled()  # refused before any ffmpeg work began, so no state change follows
