"""Entry point: tray icon, global hotkey, one overlay per monitor, toolbar, panes, palette."""

from __future__ import annotations

import argparse
import copy
import logging
import os
import sys
import time
import webbrowser
from collections.abc import Callable
from datetime import datetime
from functools import partial
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QPointF, QRectF, QStandardPaths, QTimer
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap, QScreen
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
from src import password
from src.remote_bind import hint, resolve_bind

from overmark._vendored.single_instance import SingleInstance
from overmark.altgr.collision import AltGrTable, altgr_message
from overmark.altgr.native import altgr_table
from overmark.canvas.controller import Controller
from overmark.canvas.overlay import OverlayWindow, screen_under_cursor
from overmark.canvas.toolbar import CheatSheet, Toolbar
from overmark.displays.profiles import LAYOUTS_NAME, MAX_PROFILES, Layouts
from overmark.displays.tools import DisplayProfiles
from overmark.palette.model import Entry, build_entries
from overmark.palette.window import ActionPalette
from overmark.presenter.panes import PresenterPanes
from overmark.recording.controls import RecordingControls
from overmark.recording.segments import State
from overmark.scenes.actions import SceneActions
from overmark.scenes.model import MAX_SCENES, find
from overmark.scenes.outcome import FAILED
from overmark.scenes.runner import SceneRun, SceneRunner
from overmark.settings import config as config_mod
from overmark.settings import settings_bundle
from overmark.settings.config import PRESENTER_HOTKEYS, PRESET_COUNT, WINDOW_HOTKEYS, Settings
from overmark.settings.keymap import combo_label, parse_hotkey
from overmark.snap.overlay import SnapTool
from overmark.sweep.model import RuleOutcome, headline
from overmark.sweep.tools import ShareSweep
from overmark.system import win32
from overmark.system.buildprobe import VERSION_PORT, read_git_sha, started_at
from overmark.system.keepawake import POLL_MS, KeepAwakeEngine
from overmark.theme import icons, theme
from overmark.web.bridge import QtBridge
from overmark.web.qt_backend import QtBackend
from overmark.web.server import WebServer, create_app
from overmark.windows.tools import WindowTools
from overmark.workspaces.model import MAX_WORKSPACES
from overmark.workspaces.tools import Workspaces

log = logging.getLogger(__name__)

# The checkout root (src/overmark/app.py is two levels below it); the build probe reads its HEAD.
REPO_ROOT = Path(__file__).resolve().parents[2]
# Session-wide named mutex behind the single-instance guard.
INSTANCE_MUTEX = "Global\\overmark-tray"

# Any ids unique within this process.
DRAW_HOTKEY_ID = 0x4F4D
RECORD_HOTKEY_ID = 0x4F4E
PAUSE_HOTKEY_ID = 0x4F4F
PRESET_HOTKEY_IDS = tuple(range(0x4F50, 0x4F50 + PRESET_COUNT))
SNAP_HOTKEY_ID = 0x4F50 + PRESET_COUNT
ANNOTATE_HOTKEY_ID = SNAP_HOTKEY_ID + 1
# Key under ``hotkey`` to id, for each window tool.
WINDOW_HOTKEY_IDS = {key: 0x4F60 + n for n, (key, _default, _label) in enumerate(WINDOW_HOTKEYS)}
# One id per display profile, in profile order.
PROFILE_HOTKEY_IDS = tuple(range(0x4F80, 0x4F80 + MAX_PROFILES))
# One id per workspace, in workspace order.
WORKSPACE_HOTKEY_IDS = tuple(range(0x4F90, 0x4F90 + MAX_WORKSPACES))
# One id per scene, in scene order.
SCENE_HOTKEY_IDS = tuple(range(0x4FA0, 0x4FA0 + MAX_SCENES))
# Key under ``hotkey`` to id, for the presenter panes and the sweep.
PRESENTER_HOTKEY_IDS = {key: 0x4FB0 + n for n, (key, _d, _label) in enumerate(PRESENTER_HOTKEYS)}
PALETTE_HOTKEY_ID = 0x4FC0
HOTKEY_LABELS = {
    DRAW_HOTKEY_ID: "Draw",
    RECORD_HOTKEY_ID: "Start/stop recording",
    PAUSE_HOTKEY_ID: "Pause recording",
    SNAP_HOTKEY_ID: "Screenshot",
    ANNOTATE_HOTKEY_ID: "Annotate screenshot",
    **{hotkey_id: f"Preset {n}" for n, hotkey_id in enumerate(PRESET_HOTKEY_IDS, 1)},
    **{WINDOW_HOTKEY_IDS[key]: label for key, _default, label in WINDOW_HOTKEYS},
    **{hotkey_id: f"Display profile {n}" for n, hotkey_id in enumerate(PROFILE_HOTKEY_IDS, 1)},
    **{hotkey_id: f"Workspace {n}" for n, hotkey_id in enumerate(WORKSPACE_HOTKEY_IDS, 1)},
    **{hotkey_id: f"Scene {n}" for n, hotkey_id in enumerate(SCENE_HOTKEY_IDS, 1)},
    **{PRESENTER_HOTKEY_IDS[key]: label for key, _default, label in PRESENTER_HOTKEYS},
    PALETTE_HOTKEY_ID: "Action palette",
}
TRAY_SIZES = (16, 20, 24, 32, 40, 48, 64)  # Windows picks per DPI; small sizes stay crisp
# Long enough for the tray menu to close, so it is not in the frozen frame.
MENU_CLOSE_MS = 300


def qt_schedule(ms: int, work: Callable[[], None]) -> Callable[[], None]:
    """Run ``work`` once after ``ms`` on the Qt thread; the returned call cancels it."""
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(work)
    timer.start(ms)
    return timer.stop


def local_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class HotkeyFilter(QAbstractNativeEventFilter):
    """Delivers WM_HOTKEY for each of our ids to its callback."""

    def __init__(self, callbacks: dict[int, Callable[[], None]]) -> None:
        super().__init__()
        self._callbacks = callbacks

    def nativeEventFilter(self, event_type, message):  # noqa: N802 (Qt override)
        if event_type == b"windows_generic_MSG":
            callback = self._callbacks.get(win32.hotkey_id_from_msg(int(message)))
            if callback is not None:
                callback()
                return True, 0
        return False, 0


def tray_icon(armed: bool = False) -> QIcon:
    """The fleet brand tile (Lucide master, light on dark); a badge shows keep-awake is armed."""
    result = QIcon()
    for size in TRAY_SIZES:
        pixmap = QPixmap(size, size)
        pixmap.fill(QColor(theme.BRAND_TILE))
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad = size * theme.BRAND_PAD
        box = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
        icons.paint(painter, theme.BRAND_GLYPH, theme.BRAND_STROKE, box, theme.BRAND_STROKE_WIDTH)
        if armed:
            # Bottom-right, a corner the diagonal pencil leaves empty, ringed in the tile colour.
            radius = size * 0.2
            centre = size - radius - size * 0.03
            painter.setPen(QPen(QColor(theme.BRAND_TILE), size * 0.06))
            painter.setBrush(QColor(theme.BRAND_BADGE_ON))
            painter.drawEllipse(QPointF(centre, centre), radius, radius)
        painter.end()
        result.addPixmap(pixmap)
    return result


def menu_icon(name: str) -> QIcon:
    """A tray-menu glyph at the inline size, in the theme's text colour."""
    return QIcon(icons.pixmap(name, theme.tokens()["fg"], theme.ICON_INLINE))


class OvermarkApp:
    def __init__(self, qapp: QApplication, settings: Settings, config_path: Path) -> None:
        self.qapp = qapp
        self.controller = Controller(settings, config_path)
        self.overlays: list[OverlayWindow] = []
        self.toolbar = Toolbar(self.controller)
        self.cheat_sheet = CheatSheet(self.controller)
        self.settings_url: str | None = None  # set once the settings server is serving
        self._previous_foreground = 0
        self._hotkeys: dict[int, str] = {}  # id to the combo registered for it

        self.recording = RecordingControls(
            lambda: self.controller.settings, self.hide_ink, self._sweep_before_recording
        )
        self.recording.notify.connect(lambda text: self.tray.showMessage("Overmark", text))
        self.recording.state_changed.connect(self._update_menu)

        self.snap = SnapTool(
            lambda: self.controller.settings.snap,
            self._save_show_loupe,
            pictures_folder,
            lambda: (self.controller.settings, self.controller.cycler.index),
        )
        self.snap.notify.connect(lambda text: self.tray.showMessage("Overmark", text))

        self.windows = WindowTools(lambda: self.controller.settings.windows)
        self.windows.notify.connect(lambda text: self.tray.showMessage("Overmark", text))
        self.windows.pins_changed.connect(self._update_menu)
        self.sweep = ShareSweep(lambda: self.controller.settings.sweep, self.windows)

        self.presenter = PresenterPanes(lambda: self.controller.settings.presenter)
        self.presenter.notify.connect(lambda text: self.tray.showMessage("Overmark", text))
        self.presenter.changed.connect(self._update_menu)

        self.displays = DisplayProfiles(config_path.with_name(LAYOUTS_NAME))
        self.displays.notify.connect(lambda text: self.tray.showMessage("Overmark", text))
        self.workspaces = Workspaces(lambda: self.displays.layouts)
        self.workspaces.notify.connect(lambda text: self.tray.showMessage("Overmark", text))
        actions = SceneActions(
            lambda: self.controller.settings,
            lambda: self.displays.layouts,
            self.controller,
            self.displays,
            self.workspaces,
            self.windows,
            self.recording,
            self.sweep,
        )
        self.scenes = SceneRunner(actions.perform, qt_schedule, local_now, self._scene_finished)

        self.palette = ActionPalette(
            self.palette_entries,
            lambda hotkey_id: self.actions[hotkey_id](),
            lambda text: self.tray.showMessage("Overmark", text),
        )
        # One table for the hotkeys and the palette, so both run the same code.
        self.actions = self._hotkey_actions()
        self.hotkey_filter = HotkeyFilter(self.actions)
        qapp.installNativeEventFilter(self.hotkey_filter)

        self.keep_awake = KeepAwakeEngine(
            hold_display=win32.hold_display_on,
            nudge=win32.nudge_pointer,
            idle=win32.idle_milliseconds,
            busy=lambda: self.controller.input_in_progress,
        )
        self._awake_timer = QTimer()
        self._awake_timer.setInterval(POLL_MS)
        self._awake_timer.timeout.connect(self.keep_awake.poll)

        c = self.controller
        c.settings_changed.connect(self.apply_keep_awake)
        c.mode_changed.connect(self.on_mode_changed)
        c.restore_focus_requested.connect(self.restore_focus)
        c.cheat_sheet_requested.connect(self.cheat_sheet.toggle)
        self.toolbar.settings_requested.connect(self.open_settings)
        qapp.screenAdded.connect(self._on_screen_added)
        qapp.screenRemoved.connect(lambda _s: self.rebuild_overlays())
        qapp.screenAdded.connect(lambda _s: self.displays.screens_changed())
        qapp.screenRemoved.connect(lambda _s: self.displays.screens_changed())
        for screen in QGuiApplication.screens():
            self._follow_screen(screen)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _s: self.apply_theme())

        self.tray = QSystemTrayIcon(tray_icon())
        self.tray.setToolTip("Overmark")
        self.tray.setContextMenu(self._build_menu())
        self.tray.activated.connect(self._on_tray_activated)

    def _hotkey_actions(self) -> dict[int, Callable[[], None]]:
        """What each hotkey id does."""
        window_actions = {
            "window_pin": self.windows.toggle_pin,
            "window_left": partial(self.windows.snap, "left"),
            "window_right": partial(self.windows.snap, "right"),
            "window_up": partial(self.windows.snap, "up"),
            "window_down": partial(self.windows.snap, "down"),
            "window_centre": partial(self.windows.snap, "centre"),
            "window_grid": self.windows.grid,
            "window_next_screen": self.windows.next_screen,
            "window_previous_screen": self.windows.previous_screen,
            "window_distribute": self.windows.distribute,
        }
        presenter_actions = {
            "presenter_timer": self.presenter.toggle_timer,
            "presenter_cues": self.presenter.toggle_cues,
            "share_sweep": self.run_sweep,
        }
        return {
            PALETTE_HOTKEY_ID: self.palette.toggle,
            DRAW_HOTKEY_ID: self.controller.toggle_draw,
            RECORD_HOTKEY_ID: self.recording.toggle,
            PAUSE_HOTKEY_ID: self.recording.toggle_pause,
            SNAP_HOTKEY_ID: lambda: self.snap.begin(time.perf_counter()),
            ANNOTATE_HOTKEY_ID: lambda: self.snap.begin(time.perf_counter(), annotate=True),
            **{
                hotkey_id: partial(self.controller.draw_with_preset, index)
                for index, hotkey_id in enumerate(PRESET_HOTKEY_IDS)
            },
            **{WINDOW_HOTKEY_IDS[key]: action for key, action in window_actions.items()},
            **{PRESENTER_HOTKEY_IDS[key]: action for key, action in presenter_actions.items()},
            **{
                hotkey_id: partial(self.displays.apply, index)
                for index, hotkey_id in enumerate(PROFILE_HOTKEY_IDS)
            },
            **{
                hotkey_id: partial(self.workspaces.apply, index)
                for index, hotkey_id in enumerate(WORKSPACE_HOTKEY_IDS)
            },
            **{
                hotkey_id: partial(self._scene_hotkey, index)
                for index, hotkey_id in enumerate(SCENE_HOTKEY_IDS)
            },
        }

    def palette_entries(self) -> list[Entry]:
        """What the palette lists now: every hotkey action, saved items by their names."""
        settings, layouts = self.controller.settings, self.displays.layouts
        names = {i: label for i, label in HOTKEY_LABELS.items() if i != PALETTE_HOTKEY_ID}
        for n, (hotkey_id, preset) in enumerate(
            zip(PRESET_HOTKEY_IDS, settings.presets, strict=True), 1
        ):
            names[hotkey_id] = f"Preset {n}: {preset.name}"
        for ids, kind, saved in (
            (PROFILE_HOTKEY_IDS, "Display profile", layouts.profiles),
            (WORKSPACE_HOTKEY_IDS, "Workspace", layouts.workspaces),
            (SCENE_HOTKEY_IDS, "Scene", layouts.scenes),
        ):
            for index, hotkey_id in enumerate(ids):
                if index < len(saved):
                    names[hotkey_id] = f"{kind}: {saved[index].name}"
                else:
                    del names[hotkey_id]
        if not settings.annotate_hotkey:
            del names[ANNOTATE_HOTKEY_ID]  # no hotkey, no feature
        return build_entries(
            names, self.wanted_hotkeys(settings, layouts), self._hotkeys, self._unavailable()
        )

    def _unavailable(self) -> dict[int, str]:
        """Why an action cannot run now, for those that would otherwise do nothing or are
        switched off."""
        settings = self.controller.settings
        reasons: dict[int, str] = {}
        snaps = (SNAP_HOTKEY_ID, ANNOTATE_HOTKEY_ID)
        if not settings.snap.enabled:
            reasons.update(dict.fromkeys(snaps, "Screenshot is switched off in Settings."))
        elif self.snap.in_use:
            reasons.update(dict.fromkeys(snaps, "A screenshot is already being taken."))
        if not settings.windows.enabled:
            off = "Window tools are switched off in Settings."
            reasons.update(dict.fromkeys(WINDOW_HOTKEY_IDS.values(), off))
        if self.recording.busy:
            busy = "Recording is still starting or stopping."
            reasons.update({RECORD_HOTKEY_ID: busy, PAUSE_HOTKEY_ID: busy})
        elif self.recording.state is State.IDLE:
            reasons[PAUSE_HOTKEY_ID] = "Nothing is recording."
        return reasons

    def start(self) -> bool:
        self.apply_keep_awake()
        self.rebuild_overlays()
        self.toolbar.show()
        self.tray.show()
        self.register_startup_hotkeys()
        log.info("✅ Overmark running on %d screen(s)", len(self.overlays))
        return True

    # ----- overlays ---------------------------------------------------------------

    def screens(self) -> list[QScreen]:
        if self.controller.settings.cover_all_screens:
            return list(QGuiApplication.screens())
        return [QGuiApplication.primaryScreen()]

    def _follow_screen(self, screen: QScreen) -> None:
        # A resolution or arrangement change can leave the toolbar's spot off screen.
        screen.geometryChanged.connect(lambda _g: self.toolbar.place())

    def _on_screen_added(self, screen: QScreen) -> None:
        self._follow_screen(screen)
        self.rebuild_overlays()

    def rebuild_overlays(self) -> None:
        for overlay in self.overlays:
            overlay.close()
            overlay.deleteLater()
        self.overlays = [OverlayWindow(self.controller, s) for s in self.screens()]
        for overlay in self.overlays:
            overlay.show()
            if self.recording.ink_hidden:
                win32.set_capture_excluded(overlay.hwnd(), True)
        self.toolbar.place()
        self.toolbar.raise_above_overlays()
        self.presenter.raise_above_overlays()
        self.palette.raise_above_overlays()
        log.info(
            "ℹ️ overlays on %s",
            ", ".join(f"{s.geometry().width()}x{s.geometry().height()}" for s in self.screens()),
        )

    def on_mode_changed(self, drawing: bool) -> None:
        self._update_menu()
        if drawing:
            self._previous_foreground = win32.foreground_window()
            target = next(
                (o for o in self.overlays if o.target_screen is screen_under_cursor()),
                self.overlays[0] if self.overlays else None,
            )
            if target is not None:
                target.raise_()
                target.activateWindow()
                target.setFocus()
            self.toolbar.raise_above_overlays()
            self.cheat_sheet.raise_above_overlays()
            self.presenter.raise_above_overlays()

    def hide_ink(self, hidden: bool) -> None:
        """Take the ink out of the capture (or back in) for the length of a recording."""
        for overlay in self.overlays:
            if not win32.set_capture_excluded(overlay.hwnd(), hidden):
                log.warning("⚠️ ink capture exclusion not confirmed on one screen")
        log.info("ℹ️ ink %s the recording", "hidden from" if hidden else "back in")

    def restore_focus(self) -> None:
        if self._previous_foreground:
            win32.set_foreground(self._previous_foreground)

    # ----- hotkey -------------------------------------------------------------------

    @staticmethod
    def wanted_hotkeys(settings: Settings, layouts: Layouts | None = None) -> dict[int, str]:
        """Id to combo for every hotkey the settings, display profiles, workspaces and scenes
        define; an unset preset, window tool, presenter pane, profile, workspace or scene, or the
        screenshot or window tools while switched off, has none."""
        presets = zip(PRESET_HOTKEY_IDS, settings.preset_hotkeys, strict=True)
        snaps = {
            SNAP_HOTKEY_ID: settings.screenshot_hotkey,
            ANNOTATE_HOTKEY_ID: settings.annotate_hotkey,
        }
        profiles = zip(PROFILE_HOTKEY_IDS, layouts.profiles if layouts else [], strict=False)
        workspaces = zip(WORKSPACE_HOTKEY_IDS, layouts.workspaces if layouts else [], strict=False)
        scenes = zip(SCENE_HOTKEY_IDS, layouts.scenes if layouts else [], strict=False)
        windows = settings.window_hotkeys if settings.windows.enabled else {}
        return {
            DRAW_HOTKEY_ID: settings.toggle_hotkey,
            RECORD_HOTKEY_ID: settings.record_hotkey,
            PAUSE_HOTKEY_ID: settings.pause_hotkey,
            **{hotkey_id: combo for hotkey_id, combo in presets if combo},
            **{i: combo for i, combo in snaps.items() if combo and settings.snap.enabled},
            **{WINDOW_HOTKEY_IDS[key]: combo for key, combo in windows.items() if combo},
            **{
                PRESENTER_HOTKEY_IDS[key]: combo
                for key, combo in settings.presenter_hotkeys.items()
                if combo
            },
            **{hotkey_id: profile.hotkey for hotkey_id, profile in profiles if profile.hotkey},
            **{hotkey_id: space.hotkey for hotkey_id, space in workspaces if space.hotkey},
            **{hotkey_id: scene.hotkey for hotkey_id, scene in scenes if scene.hotkey},
            **({PALETTE_HOTKEY_ID: settings.palette_hotkey} if settings.palette_hotkey else {}),
        }

    def register_startup_hotkeys(self) -> None:
        """Register every hotkey; one notice names all the refused ones, so none hides another."""
        table = altgr_table()
        refused = [
            f"{HOTKEY_LABELS[hotkey_id]} ({combo.upper()})"
            for hotkey_id, combo in self.wanted_hotkeys(
                self.controller.settings, self.displays.layouts
            ).items()
            if not self.register_hotkey(hotkey_id, combo, table)
        ]
        if refused:
            self.tray.showMessage(
                "Overmark",
                f"Hotkey not registered: {', '.join(refused)}. Pick another in Settings.",
            )

    def register_hotkey(self, hotkey_id: int, combo: str, table: AltGrTable | None = None) -> bool:
        """Register ``combo``; false when it is invalid, a character AltGr types on an installed
        keyboard layout (the saved key stays, Settings names it) or one Windows refuses."""
        label = HOTKEY_LABELS[hotkey_id]
        message = altgr_message(combo, altgr_table() if table is None else table)
        if message:
            self.unregister_hotkey(hotkey_id)
            log.warning("⚠️ %s hotkey not registered: %s", label, message)
            return False
        try:
            modifiers, vk = parse_hotkey(combo)
        except ValueError as exc:
            log.error("❌ %s hotkey %r invalid: %s", label, combo, exc)
            return False
        self.unregister_hotkey(hotkey_id)
        if not win32.register_hotkey(hotkey_id, modifiers, vk):
            log.warning("⚠️ %s hotkey %s not registered: Windows refused it", label, combo)
            return False
        self._hotkeys[hotkey_id] = combo
        log.info("✅ %s hotkey %s registered", label, combo)
        return True

    def unregister_hotkey(self, hotkey_id: int) -> None:
        if self._hotkeys.pop(hotkey_id, None) is not None:
            win32.unregister_hotkey(hotkey_id)

    # ----- settings -------------------------------------------------------------------

    def open_settings(self) -> None:
        """Open the settings page in the browser; drawing stops so the browser takes input."""
        self.controller.set_drawing(False)
        if self.settings_url is None:
            self.tray.showMessage(
                "Overmark", "Settings are unavailable: the settings server did not start."
            )
            return
        if not webbrowser.open(self.settings_url):
            log.warning("⚠️ no browser opened %s", self.settings_url)
            self.tray.showMessage("Overmark", f"Open {self.settings_url} in a browser.")

    def _switch_hotkeys(self, before: dict[int, str], after: dict[int, str]) -> str | None:
        """Register ``after`` in place of ``before``; on a refusal put ``before`` back and say
        why."""
        # Not registered as the save wants it: edited, cleared, or refused earlier.
        changed = [i for i in HOTKEY_LABELS if self._hotkeys.get(i) != after.get(i)]
        table = altgr_table()
        # Release every changed combo first, so two of our hotkeys can swap keys.
        for hotkey_id in changed:
            self.unregister_hotkey(hotkey_id)
        for hotkey_id in changed:
            combo = after.get(hotkey_id)
            if combo is None or self.register_hotkey(hotkey_id, combo, table):
                continue
            if combo == before.get(hotkey_id):
                continue  # refused before this save too: it must not block an unrelated one
            for undo_id in changed:
                self.unregister_hotkey(undo_id)
            for undo_id in changed:
                if undo_id in before:
                    self.register_hotkey(undo_id, before[undo_id], table)
            return altgr_message(combo, table) or f"Used by another app: {combo_label(combo)}"
        return None

    def apply_settings(self, new: Settings) -> str | None:
        """Apply and persist; return an error message (and change nothing) on failure."""
        old = self.controller.settings
        layouts = self.displays.layouts
        problem = self._switch_hotkeys(
            self.wanted_hotkeys(old, layouts), self.wanted_hotkeys(new, layouts)
        )
        if problem:
            return problem
        self._take_settings(new)
        return None

    def _take_settings(self, new: Settings) -> None:
        """Make ``new`` the live settings: keys, windows, overlays, presenter panes and menu."""
        screens_changed = new.cover_all_screens != self.controller.settings.cover_all_screens
        self.controller.apply_settings(new)
        self.windows.apply_options()
        if screens_changed:
            self.rebuild_overlays()
        self.presenter.refresh()
        self._update_menu()

    def apply_layouts(self, new: Layouts) -> str | None:
        """Register the display profiles' and workspaces' hotkeys and save them; a message (and
        no change) on failure."""
        settings = self.controller.settings
        before = self.wanted_hotkeys(settings, self.displays.layouts)
        after = self.wanted_hotkeys(settings, new)
        problem = self._switch_hotkeys(before, after)
        if problem:
            return problem
        try:
            self.displays.replace(new)
        except OSError as exc:
            log.error("❌ could not save layouts.json: %s", exc)
            self._switch_hotkeys(after, before)
            return f"Could not save layouts.json: {exc}"
        return None

    # ----- settings file -------------------------------------------------------------

    def _backup_path(self) -> Path:
        return data_dir() / settings_bundle.BACKUP_NAME

    def backup_bundle(self) -> dict[str, object] | None:
        """The undo copy of the last import, or none."""
        return settings_bundle.read_backup(self._backup_path())

    def apply_bundle(self, new: Settings, layouts: Layouts, undo: bool) -> str | None:
        """Replace the settings and the layouts from a settings file, live. Both files are
        written or neither; an import keeps what it replaces as the one undo copy. A message
        (and no change) on failure."""
        old = self.controller.settings
        before = self.wanted_hotkeys(old, self.displays.layouts)
        after = self.wanted_hotkeys(new, layouts)
        problem = self._switch_hotkeys(before, after)
        if problem:
            return problem
        backup = self._backup_path()
        try:
            if not undo:
                stamp = datetime.now().astimezone().isoformat(timespec="seconds")
                settings_bundle.write_backup(
                    backup, settings_bundle.bundle_to_dict(old, self.displays.layouts, stamp)
                )
            settings_bundle.write_files(
                self.controller.config_path, self.displays.path, new, layouts
            )
        except (OSError, settings_bundle.BundleError) as exc:
            log.error("❌ settings file not applied: %s", exc)
            self._switch_hotkeys(after, before)
            return f"Nothing was changed. {exc}"
        if undo:
            settings_bundle.clear_backup(backup)
        self.displays.replace(layouts)
        # The toolbar spots are part of the file; the page's own saves keep the live ones.
        old.toolbar_positions = dict(new.toolbar_positions)
        self._take_settings(new)
        self.toolbar.place()
        log.info("ℹ️ settings %s from a settings file", "restored" if undo else "imported")
        return None

    # ----- scenes --------------------------------------------------------------------

    def run_scene(self, name: str) -> str | None:
        """Start the scene called ``name``; the reason when it cannot start."""
        scene = find(self.displays.layouts.scenes, name)
        if scene is None:
            return f'There is no scene named "{name}".'
        return self.scenes.run(scene)

    def _scene_hotkey(self, index: int) -> None:
        scenes = self.displays.layouts.scenes
        if index < len(scenes):
            problem = self.scenes.run(scenes[index])
            if problem:
                self.tray.showMessage("Overmark", problem)

    def _scene_finished(self, run: SceneRun) -> None:
        self.tray.showMessage("Overmark", run.headline())

    # ----- share-safe sweep ------------------------------------------------------------

    def run_sweep(self) -> list[RuleOutcome]:
        """Run the sweep now and say how each rule ended."""
        outcomes = self.sweep.run()
        self.tray.showMessage("Overmark", headline(outcomes))
        return outcomes

    def undo_sweep(self) -> str:
        """Bring back what the sweep put away; the notice it showed."""
        message = self.sweep.undo()
        self.tray.showMessage("Overmark", message)
        return message

    def _sweep_before_recording(self) -> None:
        """Sweep before a recording starts, when Settings ask; only a failure is worth a
        notice, since the recording's own notice follows."""
        if not self.controller.settings.sweep.before_recording:
            return
        outcomes = self.sweep.run()
        if any(outcome.status == FAILED for outcome in outcomes):
            self.tray.showMessage("Overmark", headline(outcomes))

    def _save_show_loupe(self, shown: bool) -> None:
        """F6 on the screenshot overlay: keep the loupe choice for the next capture."""
        new = copy.deepcopy(self.controller.settings)
        new.snap.show_loupe = shown
        self.apply_settings(new)

    def apply_keep_awake(self) -> None:
        """Push the keep-awake setting to the engine, the poll timer, the tray and its menu."""
        self.keep_awake.configure(self.controller.settings.keep_awake)
        if self.keep_awake.needs_polling:
            self._awake_timer.start()
        else:
            self._awake_timer.stop()
        armed = self.keep_awake.armed
        self.tray.setIcon(tray_icon(armed))
        self.tray.setToolTip("Overmark (keep-awake on)" if armed else "Overmark")
        self._update_menu()

    def apply_theme(self) -> None:
        self.toolbar.apply_theme()
        self.cheat_sheet.rebuild()
        self.windows.repaint_borders()
        self.presenter.repaint()
        self.palette.apply_theme()
        self._theme_menu()

    # ----- tray ----------------------------------------------------------------------

    def _build_menu(self) -> QMenu:
        menu = QMenu()
        self.draw_action = QAction("Draw", menu, checkable=True)
        self.draw_action.triggered.connect(lambda _c: self.controller.toggle_draw())
        menu.addAction(self.draw_action)
        clear_action = menu.addAction("Clear ink", self.controller.clear)
        self.awake_action = QAction("Keep display awake", menu, checkable=True)
        self.awake_action.triggered.connect(lambda _c: self.controller.toggle_keep_awake())
        menu.addAction(self.awake_action)
        self.record_action = QAction("Start recording", menu)
        self.record_action.triggered.connect(lambda _c: self.recording.toggle())
        menu.addAction(self.record_action)
        self.pause_action = QAction("Pause recording", menu)
        self.pause_action.triggered.connect(lambda _c: self.recording.toggle_pause())
        menu.addAction(self.pause_action)
        self.snap_action = QAction("Screenshot", menu)
        self.snap_action.triggered.connect(
            lambda _c: QTimer.singleShot(MENU_CLOSE_MS, self.snap.begin)
        )
        menu.addAction(self.snap_action)
        self.pins_menu = QMenu("Pinned windows", menu)
        self.pins_menu.aboutToShow.connect(self._fill_pins_menu)
        self.pins_action = menu.addMenu(self.pins_menu)
        self.timer_action = QAction("Presenter timer", menu, checkable=True)
        self.timer_action.triggered.connect(lambda _c: self.presenter.toggle_timer())
        menu.addAction(self.timer_action)
        self.cues_action = QAction("Cue card", menu, checkable=True)
        self.cues_action.triggered.connect(lambda _c: self.presenter.toggle_cues())
        menu.addAction(self.cues_action)
        self.sweep_action = menu.addAction("Share-safe sweep", self.run_sweep)
        undo_sweep_action = menu.addAction("Undo sweep", self.undo_sweep)
        keys_action = menu.addAction("Cheat-sheet", self.cheat_sheet.toggle)
        settings_action = menu.addAction("Settings…", self.open_settings)
        menu.addSeparator()
        quit_action = menu.addAction("Quit", self.quit)
        # Fixed glyphs; the record and pause glyphs follow the recording state.
        self._menu_glyphs = {
            self.draw_action: theme.BRAND_GLYPH,
            clear_action: "trash-2",
            self.awake_action: "sun",
            self.snap_action: "camera",
            self.pins_action: "pin",
            self.timer_action: "timer",
            self.cues_action: "notebook-text",
            self.sweep_action: "eye-off",
            undo_sweep_action: "rotate-ccw",
            keys_action: "keyboard",
            settings_action: "settings",
            quit_action: "power",
        }
        self._menu = menu
        self._theme_menu()
        return menu

    def _theme_menu(self) -> None:
        self._menu.setStyleSheet(theme.stylesheet(theme.tokens()))
        self.pins_menu.setStyleSheet(theme.stylesheet(theme.tokens()))
        for action, glyph in self._menu_glyphs.items():
            action.setIcon(menu_icon(glyph))
        self._update_menu()

    def _update_menu(self) -> None:
        if hasattr(self, "draw_action"):
            self.draw_action.setChecked(self.controller.drawing)
            self.draw_action.setText(f"Draw ({self.controller.settings.toggle_hotkey.upper()})")
            self.awake_action.setChecked(self.controller.settings.keep_awake.enabled)
            settings = self.controller.settings
            state = self.recording.state
            idle = state is State.IDLE
            self.record_action.setText(
                f"{'Start' if idle else 'Stop'} recording ({settings.record_hotkey.upper()})"
            )
            self.record_action.setEnabled(not self.recording.busy)
            self.record_action.setIcon(menu_icon("circle" if idle else "square"))
            self.pause_action.setIcon(menu_icon("play" if state is State.PAUSED else "pause"))
            self.pause_action.setText(
                f"{'Resume' if state is State.PAUSED else 'Pause'} recording "
                f"({settings.pause_hotkey.upper()})"
            )
            self.pause_action.setEnabled(not idle and not self.recording.busy)
            self.snap_action.setText(f"Screenshot ({settings.screenshot_hotkey.upper()})")
            self.snap_action.setVisible(settings.snap.enabled)
            pinned = len(self.windows.pinned())
            self.pins_action.setText(f"Pinned windows ({pinned})" if pinned else "Pinned windows")
            self.pins_action.setEnabled(bool(pinned))
            self.pins_action.setVisible(settings.windows.enabled)
            hotkeys = settings.presenter_hotkeys
            for action, label, key in (
                (self.timer_action, "Presenter timer", "presenter_timer"),
                (self.cues_action, "Cue card", "presenter_cues"),
                (self.sweep_action, "Share-safe sweep", "share_sweep"),
            ):
                action.setText(f"{label} ({hotkeys[key].upper()})" if hotkeys[key] else label)
            self.timer_action.setChecked(self.presenter.timer_shown)
            self.cues_action.setChecked(self.presenter.cues_shown)

    def _fill_pins_menu(self) -> None:
        """One entry per pinned window (choosing it unpins it), then Unpin all."""
        self.pins_menu.clear()
        for hwnd, name in self.windows.pinned():
            action = self.pins_menu.addAction(f"Unpin {name}")
            action.triggered.connect(lambda _c=False, h=hwnd: self.windows.unpin(h))
        self.pins_menu.addSeparator()
        self.pins_menu.addAction("Unpin all", self.windows.unpin_all)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.controller.toggle_draw()

    def quit(self) -> None:
        self._awake_timer.stop()
        self.keep_awake.release()
        self.recording.shutdown()
        self.windows.unpin_all()  # nothing stays on top once Overmark is gone
        self.sweep.release()  # nor are the desktop icons left hidden
        self.presenter.hide_all()
        self.palette.hide()
        for hotkey_id in list(self._hotkeys):
            self.unregister_hotkey(hotkey_id)
        self.tray.hide()
        self.qapp.quit()


def data_dir() -> Path:
    """This user's app-data folder: the log and the restart record, never the checkout."""
    folder = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def pictures_folder() -> Path:
    """This user's Pictures folder, under which screenshots go by default."""
    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return Path(pictures) if pictures else Path.home() / "Pictures"


def setup_logging() -> Path:
    log_file = data_dir() / "overmark.log"
    handlers: list[logging.Handler] = [
        RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    ]
    if sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    return log_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="overmark", description="Screen annotation overlay.")
    parser.add_argument("--config", type=Path, default=config_mod.CONFIG_PATH, help="settings file")
    args = parser.parse_args(argv)

    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName("Overmark")
    qapp.setOrganizationName("Overmark")
    qapp.setQuitOnLastWindowClosed(False)
    log_file = setup_logging()
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8")
    log.info("ℹ️ logging to %s", log_file.name)

    # Held for the life of the process: the OS drops the name when the process ends.
    guard = SingleInstance(INSTANCE_MUTEX)
    if not guard.acquired:
        log.warning("⚠️ Overmark is already running; this second start stands down")
        return 0

    settings = config_mod.load(args.config)
    app = OvermarkApp(qapp, settings, args.config)
    app.start()
    server = start_settings_server(app)
    qapp.aboutToQuit.connect(server.stop)
    return qapp.exec()


def start_settings_server(app: OvermarkApp) -> WebServer:
    """Serve the settings page, ``/api/version`` and the restart on port 8467.

    Loopback HTTP, or HTTPS on every interface once an app password is set and remote access
    is on (``src/remote_bind.py`` decides).
    """
    bind = resolve_bind(
        VERSION_PORT,
        remote_access=app.controller.settings.remote_access,
        password_set=password.is_configured(),
    )
    log.info("ℹ️ remote access: %s (%s)", bind.state, hint(bind.state))
    bridge = QtBridge()  # created here, on the Qt thread, which runs its calls
    backend = QtBackend(
        bridge,
        lambda: app.controller.settings,
        app.apply_settings,
        app.displays,
        app.workspaces,
        app.apply_layouts,
        app.scenes,
        app.run_scene,
        app.run_sweep,
        app.undo_sweep,
        app.apply_bundle,
        app.backup_bundle,
    )
    web_app = create_app(
        backend,
        git_sha=read_git_sha(REPO_ROOT),
        built_at=started_at(),
        pid=os.getpid(),
        restart_dir=data_dir() / "restart",
        bind=bind,
    )
    server = WebServer(web_app, bind=bind)
    if server.start():
        app.settings_url = server.url
    return server
