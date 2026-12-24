"""The running tray as the settings server's ``Backend``: every Qt call goes through the bridge."""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QDir
from PySide6.QtWidgets import QFileDialog

from overmark.actions.groups import Group
from overmark.altgr.collision import AltGrTable
from overmark.altgr.native import altgr_table
from overmark.displays.profiles import Layouts, Screen
from overmark.displays.tools import DisplayProfiles
from overmark.recording.controls import list_microphones
from overmark.recording.loopback import list_loopback_devices
from overmark.recording.monitors import describe
from overmark.scenes.runner import SceneRunner, report
from overmark.settings.config import Settings
from overmark.sweep.model import RuleOutcome
from overmark.system import win32
from overmark.web.bridge import QtBridge
from overmark.workspaces.model import Spot
from overmark.workspaces.tools import Workspaces

log = logging.getLogger(__name__)

PICK_TIMEOUT_S = 600.0  # the folder dialog waits on a person, not on the app


class QtBackend:
    """``read`` returns the live settings; ``apply`` and ``apply_layouts`` are the tray's own."""

    def __init__(
        self,
        bridge: QtBridge,
        read: Callable[[], Settings],
        apply: Callable[[Settings], str | None],
        displays: DisplayProfiles,
        workspaces: Workspaces,
        apply_layouts: Callable[[Layouts], str | None],
        scenes: SceneRunner,
        run_scene: Callable[[str], str | None],
        run_sweep: Callable[[], list[RuleOutcome]],
        undo_sweep: Callable[[], str],
        action_groups: Callable[[], list[Group]],
        run_action: Callable[[str], str | None],
        apply_bundle: Callable[[Settings, Layouts, bool], str | None],
        backup_bundle: Callable[[], dict[str, Any] | None],
    ) -> None:
        self._bridge = bridge
        self._read = read
        self._apply = apply
        self._displays = displays
        self._workspaces = workspaces
        self._apply_layouts = apply_layouts
        self._scenes = scenes
        self._run_scene = run_scene
        self._run_sweep = run_sweep
        self._undo_sweep = undo_sweep
        self._action_groups = action_groups
        self._run_action = run_action
        self._apply_bundle = apply_bundle
        self._backup_bundle = backup_bundle

    def action_groups(self) -> list[Group]:
        return self._bridge.call(self._action_groups)

    def run_action(self, key: str) -> str | None:
        return self._bridge.call(lambda: self._run_action(key))

    def settings(self) -> Settings:
        return self._bridge.call(lambda: copy.deepcopy(self._read()))

    def apply(self, settings: Settings) -> str | None:
        return self._bridge.call(lambda: self._apply(settings))

    def microphones(self, ffmpeg_path: str) -> list[str]:
        # ffmpeg runs as a subprocess: no Qt, so the request thread waits on it, not the UI.
        return list_microphones(ffmpeg_path)

    def system_audio(self) -> list[str]:
        return self._bridge.call(list_loopback_devices)

    def screens(self) -> list[str]:
        return self._bridge.call(lambda: describe(win32.display_outputs()))

    def pick_folder(self, start: str) -> str | None:
        def choose() -> str | None:
            chosen = QFileDialog.getExistingDirectory(None, "Recording folder", start)
            return QDir.toNativeSeparators(chosen) if chosen else None

        folder = self._bridge.call(choose, timeout=PICK_TIMEOUT_S)
        log.info("ℹ️ recording folder dialog %s", "chose a folder" if folder else "cancelled")
        return folder

    def altgr_table(self) -> AltGrTable:
        # Win32 only: no Qt, so the request thread reads the layouts itself.
        return altgr_table()

    def layouts(self) -> Layouts:
        return self._bridge.call(lambda: copy.deepcopy(self._displays.layouts))

    def apply_layouts(self, layouts: Layouts) -> str | None:
        return self._bridge.call(lambda: self._apply_layouts(layouts))

    def apply_bundle(self, settings: Settings, layouts: Layouts, *, undo: bool) -> str | None:
        return self._bridge.call(lambda: self._apply_bundle(settings, layouts, undo))

    def backup_bundle(self) -> dict[str, Any] | None:
        return self._bridge.call(self._backup_bundle)

    def capture_screens(self) -> list[Screen]:
        return self._bridge.call(self._displays.capture)

    def apply_display_profile(self, index: int) -> str | None:
        return self._bridge.call(lambda: self._displays.apply(index))

    def capture_windows(self) -> tuple[list[Spot], list[str]]:
        return self._bridge.call(self._workspaces.capture)

    def apply_workspace(self, index: int) -> str | None:
        return self._bridge.call(lambda: self._workspaces.apply(index))

    def scene_report(self) -> dict[str, Any]:
        return self._bridge.call(lambda: report(self._displays.layouts.scenes, self._scenes))

    def run_scene(self, name: str) -> str | None:
        return self._bridge.call(lambda: self._run_scene(name))

    def run_sweep(self) -> list[RuleOutcome]:
        return self._bridge.call(self._run_sweep)

    def undo_sweep(self) -> str:
        return self._bridge.call(self._undo_sweep)
