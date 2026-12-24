"""Every command a person can run by key, each in one group. Pure Python, no Qt.

The one list behind the hotkey table, the action palette, the toolbar's group menus and the
settings page: a command added here shows in all of them.
"""

from __future__ import annotations

from dataclasses import dataclass

from overmark.displays.profiles import MAX_PROFILES, Layouts
from overmark.scenes.model import MAX_SCENES
from overmark.settings.config import PRESENTER_HOTKEYS, PRESET_COUNT, WINDOW_HOTKEYS, Settings
from overmark.workspaces.model import MAX_WORKSPACES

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

# Group id, its label and its toolbar glyph.
GROUPS = (
    ("drawing", "Drawing", "palette"),
    ("recording", "Recording", "video"),
    ("screen", "Screen", "monitor"),
)

_WINDOW_ICONS = {
    "window_pin": "pin",
    "window_left": "arrow-left",
    "window_right": "arrow-right",
    "window_up": "arrow-up",
    "window_down": "arrow-down",
    "window_centre": "square",
    "window_grid": "layout-grid",
    "window_next_screen": "corner-down-right",
    "window_previous_screen": "corner-down-left",
    "window_distribute": "square-kanban",
}
_PRESENTER_ICONS = {
    "presenter_timer": "timer",
    "presenter_cues": "notebook-text",
    "share_sweep": "shield-check",
}


@dataclass(frozen=True)
class Action:
    """One command: its stable ``key`` (what ``config.json`` names), its group, name and glyph,
    the global hotkey id when it has one and the in-draw key action when it has one."""

    key: str
    group: str
    label: str
    icon: str
    hotkey_id: int = 0
    draw_key: str = ""


def _drawing() -> list[Action]:
    def draw(key: str, label: str, icon: str) -> Action:
        return Action(key, "drawing", label, icon, draw_key=key)

    return [
        # Esc is the in-draw way out of drawing.
        Action("draw", "drawing", "Draw", "pencil", DRAW_HOTKEY_ID, "exit"),
        *(
            Action(f"preset_{n}", "drawing", f"Preset {n}", "circle", hotkey_id, f"preset_{n}")
            for n, hotkey_id in enumerate(PRESET_HOTKEY_IDS, 1)
        ),
        draw("pen", "Pen", "pencil"),
        draw("highlighter", "Highlighter", "highlighter"),
        draw("eraser", "Eraser", "eraser"),
        draw("arrow", "Arrow", "arrow-up-right"),
        draw("text", "Text label", "type"),
        draw("laser", "Laser", "zap"),
        draw("undo", "Undo", "rotate-ccw"),
        draw("clear", "Clear all ink", "trash-2"),
        draw("pin", "Pin ink so it stops fading", "pin"),
        draw("hide", "Hide or show ink", "eye-off"),
        draw("cheat_sheet", "Cheat-sheet", "keyboard"),
    ]


def _screen() -> list[Action]:
    def saved(kind: str, label: str, icon: str, ids: tuple[int, ...]) -> list[Action]:
        return [
            Action(f"{kind}_{n}", "screen", f"{label} {n}", icon, hotkey_id)
            for n, hotkey_id in enumerate(ids, 1)
        ]

    return [
        Action("screenshot", "screen", "Screenshot", "camera", SNAP_HOTKEY_ID),
        Action(
            "screenshot_annotate", "screen", "Annotate screenshot", "image", ANNOTATE_HOTKEY_ID
        ),
        *(
            Action(key, "screen", label, _WINDOW_ICONS[key], WINDOW_HOTKEY_IDS[key])
            for key, _default, label in WINDOW_HOTKEYS
        ),
        *saved("profile", "Display profile", "monitor", PROFILE_HOTKEY_IDS),
        *saved("workspace", "Workspace", "folder", WORKSPACE_HOTKEY_IDS),
        *saved("scene", "Scene", "play", SCENE_HOTKEY_IDS),
        *(
            Action(key, "screen", label, _PRESENTER_ICONS[key], PRESENTER_HOTKEY_IDS[key])
            for key, _default, label in PRESENTER_HOTKEYS
        ),
        Action("palette", "screen", "Action palette", "search", PALETTE_HOTKEY_ID),
    ]


ACTIONS: tuple[Action, ...] = (
    *_drawing(),
    Action("record_toggle", "recording", "Start/stop recording", "circle", RECORD_HOTKEY_ID),
    Action("record_pause", "recording", "Pause recording", "pause", PAUSE_HOTKEY_ID),
    *_screen(),
)

HOTKEY_LABELS = {action.hotkey_id: action.label for action in ACTIONS if action.hotkey_id}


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
