"""The fake tray behind the settings server tests: settings and layouts held in memory."""

import copy

from overmark.actions.groups import Group, build_groups
from overmark.altgr.collision import AltGrTable
from overmark.displays.profiles import Layouts, LayoutsError, Screen
from overmark.scenes.model import Step, find
from overmark.scenes.outcome import DONE
from overmark.scenes.runner import SceneRunner, report
from overmark.settings.config import Settings
from overmark.settings.settings_bundle import bundle_to_dict
from overmark.sweep.model import RuleOutcome
from overmark.workspaces.model import Spot, WorkspaceError

NOTES = Spot(r"C:\Apps\Notes\notes.exe", "NotesWindow", "*", 1, 0, 0, 960, 1040)


class FakeApp:
    """Stands in for the tray: holds settings and refuses one hotkey as taken."""

    def __init__(self) -> None:
        self.current = Settings()
        self.applied: list[Settings] = []
        self.taken = "ctrl+alt+y"
        self.current_layouts = Layouts()
        self.altgr: AltGrTable = {}
        self.screens_now = [Screen("ABC1234-0001", "Desk Screen", 0, 0, 1920, 1080, 60, 0, True)]
        self.applied_profiles: list[int] = []
        self.windows_now = [NOTES]
        self.left_out = ["\"Admin Console\" (console.exe)"]
        self.applied_workspaces: list[int] = []
        self.waiting: list = []  # a workspace step's answer, held until the test gives it
        self.scenes = SceneRunner(self._perform, lambda _ms, _work: lambda: None, lambda: "t")
        self.sweeps = 0
        self.backup: dict | None = None
        self.bundle_applied: list[tuple[Settings, Layouts, bool]] = []

    def _perform(self, step: Step, done) -> None:
        if step.kind == "workspace":
            self.waiting.append(done)
        else:
            done(DONE, "")

    def action_groups(self) -> list[Group]:
        return build_groups(self.current, self.current_layouts)

    def run_action(self, key: str) -> str | None:
        return None

    def settings(self) -> Settings:
        return copy.deepcopy(self.current)

    def apply(self, settings: Settings) -> str | None:
        if settings.toggle_hotkey == self.taken:
            return f"Used by another app: {self.taken.upper()}"
        self.applied.append(settings)
        self.current = settings
        return None

    def microphones(self, ffmpeg_path: str) -> list[str]:
        return ["Desk Mic"] if not ffmpeg_path else []

    def system_audio(self) -> list[str]:
        return ["Desk Speakers"]

    def screens(self) -> list[str]:
        return ["Screen 1: 1920×1080 at 0, 0"]

    def pick_folder(self, start: str) -> str | None:
        return start + "\\picked"

    def altgr_table(self) -> AltGrTable:
        return self.altgr

    def layouts(self) -> Layouts:
        return copy.deepcopy(self.current_layouts)

    def apply_layouts(self, layouts: Layouts) -> str | None:
        if any(profile.hotkey == self.taken for profile in layouts.profiles):
            return f"Used by another app: {self.taken.upper()}"
        self.current_layouts = layouts
        return None

    def apply_bundle(self, settings: Settings, layouts: Layouts, *, undo: bool) -> str | None:
        if settings.toggle_hotkey == self.taken:
            return f"Used by another app: {self.taken.upper()}"
        self.backup = (
            None if undo else bundle_to_dict(self.current, self.current_layouts, "2026-01-01")
        )
        self.bundle_applied.append((settings, layouts, undo))
        self.current, self.current_layouts = settings, layouts
        return None

    def backup_bundle(self) -> dict | None:
        return copy.deepcopy(self.backup)

    def capture_screens(self) -> list[Screen]:
        if not self.screens_now:
            raise LayoutsError("Could not read the connected screens")
        return list(self.screens_now)

    def apply_display_profile(self, index: int) -> str | None:
        if index >= len(self.current_layouts.profiles):
            return "There is no such display profile."
        self.applied_profiles.append(index)
        return None

    def capture_windows(self) -> tuple[list[Spot], list[str]]:
        if not self.windows_now:
            raise WorkspaceError("No open window to save")
        return list(self.windows_now), list(self.left_out)

    def apply_workspace(self, index: int) -> str | None:
        if index >= len(self.current_layouts.workspaces):
            return "There is no such workspace."
        self.applied_workspaces.append(index)
        return None

    def scene_report(self) -> dict:
        return report(self.current_layouts.scenes, self.scenes)

    def run_scene(self, name: str) -> str | None:
        return self.scenes.run(find(self.current_layouts.scenes, name))

    def run_sweep(self) -> list[RuleOutcome]:
        self.sweeps += 1
        return [
            RuleOutcome("Minimise mail.exe", "done", "minimised 1 window"),
            RuleOutcome("Minimise chat.exe", "failed", '"Admin Chat" is not responding'),
        ]

    def undo_sweep(self) -> str:
        return "Share-safe sweep undone: brought back 1 window."
