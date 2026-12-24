"""A throwaway settings server for the design review's fleet inventory sweep.

``design_review measure --e2e`` and ``--synthetic`` run the command declared under
``[design.review.synthetic]`` in ``.fleet.toml``: it prints ``URL=<base>`` once the page answers and
exits when its stdin closes. This instance serves the real settings page and API over invented,
in-memory state: no ``config.json`` is read or written, no tray or Qt runs, the update check reads
an empty folder, a password set on the page goes to a temporary file and a restart request launches
nothing. It binds a free loopback port, never 8467,
so the live tray is neither probed nor disturbed.
"""

from __future__ import annotations

import copy
import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from overmark.actions.groups import Group, build_groups  # noqa: E402
from overmark.altgr.collision import AltGrTable  # noqa: E402
from overmark.displays.profiles import Layouts, Profile, Screen  # noqa: E402
from overmark.scenes.model import Scene, Step, find  # noqa: E402
from overmark.scenes.outcome import DONE, SKIPPED  # noqa: E402
from overmark.scenes.runner import SceneRunner, report  # noqa: E402
from overmark.settings.config import Settings  # noqa: E402
from overmark.settings.settings_bundle import bundle_to_dict  # noqa: E402
from overmark.sweep.model import RuleOutcome, rule_label  # noqa: E402
from overmark.system.buildprobe import VERSION_PATH  # noqa: E402
from overmark.web.server import WebServer, create_app  # noqa: E402
from overmark.workspaces.model import Spot, Workspace  # noqa: E402

BUILD = "synthetic"
SCREEN = Screen("ABC1234-0001", "Desk Screen", 0, 0, 1920, 1080, 60, 0, True)
SPOTS = [
    Spot(r"Apps\Notes\notes.exe", "NotesWindow", "*", 1, 0, 0, 960, 1040),
    Spot(r"Apps\Sheets\sheets.exe", "SheetsFrame", "*", 1, 960, 0, 960, 1040, True),
]
SCENE = Scene(
    "Presenting",
    "",
    [
        Step("display_profile", {"profile": "Desk"}),
        Step("workspace", {"workspace": "Writing"}),
        Step("keep_awake", {"on": True}),
        Step("preset", {"preset": 2, "draw": False}),
    ],
)
READY_TIMEOUT_S = 15


class SyntheticBackend:
    """The settings page's backend over a copy of the default settings and invented devices."""

    def __init__(self) -> None:
        self.current = Settings()
        self.backup: dict[str, Any] | None = None
        self.current_layouts = Layouts(
            [Profile("Desk", "ctrl+alt+1", [SCREEN])],
            [Workspace("Writing", spots=list(SPOTS))],
            [copy.deepcopy(SCENE)],
        )
        # The real runner over steps that all succeed at once: nothing on this PC changes.
        self.scenes = SceneRunner(
            lambda _step, done: done(DONE, ""),
            lambda _ms, _work: lambda: None,
            lambda: time.strftime("%Y-%m-%dT%H:%M:%S"),
        )

    def action_groups(self) -> list[Group]:
        return build_groups(self.current, self.current_layouts)

    def run_action(self, key: str) -> str | None:
        return None  # nothing on this PC runs

    def settings(self) -> Settings:
        return copy.deepcopy(self.current)

    def apply(self, settings: Settings) -> str | None:
        self.current = settings
        return None

    def microphones(self, ffmpeg_path: str) -> list[str]:
        return ["Desk Mic"]

    def system_audio(self) -> list[str]:
        return ["Desk Speakers"]

    def screens(self) -> list[str]:
        return ["Screen 1: 1920×1080 at 0, 0"]

    def pick_folder(self, start: str) -> str | None:
        return None

    def altgr_table(self) -> AltGrTable:
        return {}

    def layouts(self) -> Layouts:
        return copy.deepcopy(self.current_layouts)

    def apply_layouts(self, layouts: Layouts) -> str | None:
        self.current_layouts = layouts
        return None

    def apply_bundle(self, settings: Settings, layouts: Layouts, *, undo: bool) -> str | None:
        self.backup = (
            None
            if undo
            else bundle_to_dict(self.current, self.current_layouts, "2026-01-01T09:00:00+00:00")
        )
        self.current, self.current_layouts = settings, layouts
        return None

    def backup_bundle(self) -> dict[str, Any] | None:
        return copy.deepcopy(self.backup)

    def capture_screens(self) -> list[Screen]:
        return [SCREEN]

    def apply_display_profile(self, index: int) -> str | None:
        return None

    def capture_windows(self) -> tuple[list[Spot], list[str]]:
        return list(SPOTS), []

    def apply_workspace(self, index: int) -> str | None:
        return None

    def scene_report(self) -> dict[str, Any]:
        return report(self.current_layouts.scenes, self.scenes)

    def run_scene(self, name: str) -> str | None:
        scene = find(self.current_layouts.scenes, name)
        return self.scenes.run(scene) if scene else f'There is no scene named "{name}".'

    def run_sweep(self) -> list[RuleOutcome]:
        # Every rule reads as skipped: nothing on this PC is minimised or hidden.
        return [RuleOutcome(rule_label(rule), SKIPPED, "") for rule in self.current.sweep.rules]

    def undo_sweep(self) -> str:
        return "Share-safe sweep: nothing to bring back."


def _no_restart(_spec_path: Path, _root: Path) -> None:
    """A restart on this instance would stop the live tray's build, so it launches nothing."""


def _answers(base: str) -> bool:
    """Whether the server answers within the timeout: its socket is bound before it listens."""
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            # security-exempt: base is the loopback URL of the throwaway server this script started
            with urllib.request.urlopen(base + VERSION_PATH, timeout=1):  # noqa: S310 (loopback)
                return True
        except OSError:
            time.sleep(0.05)
    return False


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    # Not a git checkout, so the update check reads it as unknown instead of fetching.
    with (
        tempfile.TemporaryDirectory(prefix="overmark-synthetic-restart-") as restart_dir,
        tempfile.TemporaryDirectory(prefix="overmark-synthetic-checkout-") as checkout,
    ):
        # The Set password sheet writes here, never to this checkout's password file.
        os.environ["APP_PASSWORD_FILE"] = str(Path(restart_dir) / "app_password.json")
        app = create_app(
            SyntheticBackend(),
            git_sha=BUILD,
            built_at="2026-01-01T09:00:00+00:00",
            pid=0,
            restart_dir=Path(restart_dir),
            restart_root=Path(checkout),
            restart_spawn=_no_restart,
        )
        server = WebServer(app, port=0)
        if not server.start():
            return 1
        try:
            base = server.url.rstrip("/")
            if not _answers(base):
                print(f"the server did not answer on {base}", file=sys.stderr)
                return 1
            print(f"URL={base}", flush=True)
            sys.stdin.read()  # blocks until the sweep closes stdin
        finally:
            server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
