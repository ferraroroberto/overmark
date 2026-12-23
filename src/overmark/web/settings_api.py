"""What the settings page reads and how a save from it is checked. Pure Python, no Qt.

A save carries the whole ``config.json`` shape; one that also names a ``key_preset`` has that
preset's keys written into it first. It gets the same checks the settings
window ran before the page replaced it: every hotkey must parse (a preset's or a window
tool's, a presenter pane's, the sweep's or the action palette's may be empty), no two hotkeys may
share a combo,
take an in-draw key or a display profile's hotkey, and the toolbar's unfold side, the keep-awake,
recording, screenshot, window-tool and presenter values and the sweep's rules must be valid. A
display profile or workspace change (``checked_layouts``) gets the same hotkey checks. A hotkey
that is a character on an installed keyboard layout (AltGr) is refused when a save sets it; one
already saved is named by ``blocked_hotkeys``, never rebound. A failed check names the problem
and changes nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from overmark.altgr.collision import AltGrTable, altgr_message, blocked_combos
from overmark.canvas.placement import parse_fold
from overmark.displays.profiles import (
    MAX_PROFILES,
    Layouts,
    LayoutsError,
    hotkey_problems,
    layout_hotkeys,
    layouts_from_dict,
)
from overmark.presenter.options import (
    MAX_CUE_CHARS,
    MAX_TIMER_MINUTES,
    MIN_TIMER_MINUTES,
    parse_cues,
    parse_timer_minutes,
)
from overmark.recording.naming import TOKENS, validate_pattern
from overmark.recording.options import (
    FRAME_RATES,
    MAX_BITRATE_KBPS,
    parse_bitrate,
    parse_screen,
)
from overmark.scenes.model import MAX_SCENES, MAX_STEPS
from overmark.settings.config import (
    MAX_TRANSPARENCY_PERCENT,
    PRESENTER_HOTKEYS,
    PRESET_HOTKEY_KEYS,
    WINDOW_HOTKEYS,
    Settings,
    settings_from_dict,
    settings_to_dict,
)
from overmark.settings.key_presets import KEY_PRESETS, PRESET_GLOBALS, apply_preset, preset_state
from overmark.settings.keymap import ACTION_LABELS, hotkey_clashes, normalize_combo, parse_hotkey
from overmark.snap.options import (
    QUALITY_CHOICES,
    parse_format,
    parse_quality,
    validate_prefix,
)
from overmark.sweep.model import MAX_RULES, SweepError, rules_from
from overmark.system.keepawake import (
    MAX_DISTANCE_PX,
    MAX_INTERVAL_S,
    MIN_INTERVAL_S,
    MODE_EXECUTION_STATE,
    MODE_NUDGE,
    parse_distance,
    parse_interval,
    parse_mode,
)
from overmark.windows.options import (
    GRID_COLUMN_CHOICES,
    GRID_ROW_CHOICES,
    parse_grid_columns,
    parse_grid_rows,
)
from overmark.workspaces.model import MAX_TIMEOUT_S, MAX_WORKSPACES, MIN_TIMEOUT_S

# Label shown in errors, then the key under ``hotkey`` in config.json.
HOTKEYS = (
    ("Draw", "toggle_draw"),
    ("Start/stop recording", "record_toggle"),
    ("Pause recording", "record_pause"),
    ("Screenshot", "screenshot"),
)
# The same, for the hotkeys that may be left empty.
OPTIONAL_HOTKEYS = (
    ("Annotate screenshot", "screenshot_annotate"),
    *((f"Preset {n}", key) for n, key in enumerate(PRESET_HOTKEY_KEYS, 1)),
    *((label, key) for key, _default, label in WINDOW_HOTKEYS),
    *((label, key) for key, _default, label in PRESENTER_HOTKEYS),
    ("Action palette", "palette"),
)
_OPTIONAL_KEYS = frozenset(key for _label, key in OPTIONAL_HOTKEYS)

# The page's pickers: value and label pairs, so the page holds no list of its own.
CHOICES: dict[str, Any] = {
    "awake_modes": [
        [MODE_EXECUTION_STATE, "Ask Windows"],
        [MODE_NUDGE, "Nudge the pointer"],
    ],
    "containers": [["mp4", "MP4 (H.264)"], ["mkv", "MKV (H.264)"], ["webm", "WebM (VP9)"]],
    "qualities": [["low", "Low (small files)"], ["medium", "Medium"], ["high", "High"]],
    "backends": [
        ["auto", "Automatic"],
        ["ddagrab", "GPU duplication"],
        ["gdigrab", "GDI (slower)"],
    ],
    "toolbar_folds": [["left", "Left"], ["centre", "Centre"], ["right", "Right"]],
    "frame_rates": list(FRAME_RATES),
    "snap_formats": [["jpg", "JPEG"], ["png", "PNG"]],
    "jpeg_qualities": list(QUALITY_CHOICES),
    "grid_columns": list(GRID_COLUMN_CHOICES),
    "grid_rows": list(GRID_ROW_CHOICES),
    "max_profiles": MAX_PROFILES,
    "max_workspaces": MAX_WORKSPACES,
    "max_scenes": MAX_SCENES,
    "max_scene_steps": MAX_STEPS,
    "min_timeout_s": MIN_TIMEOUT_S,
    "max_timeout_s": MAX_TIMEOUT_S,
    "name_tokens": list(TOKENS),
    "min_interval_s": MIN_INTERVAL_S,
    "max_interval_s": MAX_INTERVAL_S,
    "max_distance_px": MAX_DISTANCE_PX,
    "max_bitrate_kbps": MAX_BITRATE_KBPS,
    "max_transparency": MAX_TRANSPARENCY_PERCENT,
    "min_timer_minutes": MIN_TIMER_MINUTES,
    "max_timer_minutes": MAX_TIMER_MINUTES,
    "max_cue_chars": MAX_CUE_CHARS,
    "max_sweep_rules": MAX_RULES,
    "key_labels": dict(ACTION_LABELS),
    "key_presets": [[preset_id, preset.label] for preset_id, preset in KEY_PRESETS.items()],
}


class SettingsError(ValueError):
    """A save the page must refuse; the message is shown to the user as it is."""


def _block(raw: dict[str, Any], key: str) -> dict[str, Any]:
    value = raw.get(key)
    if not isinstance(value, dict):
        raise SettingsError(f"The save has no {key} block")
    return value


def _check(what: str, check, value: Any) -> None:
    try:
        check(value)
    except ValueError as exc:
        raise SettingsError(f"{what}: {exc}") from None


def labelled_hotkeys(settings: Settings) -> dict[str, str]:
    """Label to combo for every hotkey the settings set, switched on or not."""
    block = settings_to_dict(settings)["hotkey"]
    return {label: block[key] for label, key in (*HOTKEYS, *OPTIONAL_HOTKEYS) if block.get(key)}


def _other_hotkeys(settings: Settings, profiles: Layouts | None) -> dict[str, str]:
    """Label to combo for every global hotkey a key preset does not set."""
    block = settings_to_dict(settings)["hotkey"]
    preset_keys = {key for _what, key, _field in PRESET_GLOBALS}
    own = {
        label: block[key]
        for label, key in (*HOTKEYS, *OPTIONAL_HOTKEYS)
        if key not in preset_keys and block.get(key)
    }
    return {**own, **(layout_hotkeys(profiles) if profiles is not None else {})}


def blocked_hotkeys(settings: Settings, layouts: Layouts, table: AltGrTable) -> dict[str, str]:
    """Combo to its message for every saved hotkey that types a character on this keyboard."""
    combos = [*labelled_hotkeys(settings).values(), *layout_hotkeys(layouts).values()]
    return blocked_combos(combos, table)


def _refuse_altgr(combos: dict[str, str], saved: Iterable[str], table: AltGrTable) -> None:
    """Refuse a hotkey that types a character here, unless it is already saved: a save of
    something else must not be blocked by a key the owner has yet to replace."""
    kept = {normalize_combo(combo) for combo in saved if combo}
    for label, combo in combos.items():
        message = None if normalize_combo(combo) in kept else altgr_message(combo, table)
        if message:
            raise SettingsError(f"{label} hotkey: {message}")


def key_preset_state(settings: Settings, profiles: Layouts) -> dict[str, Any]:
    """The preset the page shows as picked, and the keys it left out."""
    active, left_out = preset_state(settings, _other_hotkeys(settings, profiles))
    return {"active": active, "left_out": left_out}


def _with_key_preset(
    current: Settings, raw: dict[str, Any], profiles: Layouts | None
) -> tuple[dict[str, Any], dict[str, str]]:
    """The save and the in-draw keys with the preset the save names written into them."""
    choice = raw["key_preset"]
    if choice not in KEY_PRESETS:
        raise SettingsError(f"Key preset: there is no preset {choice!r}")
    asked = settings_from_dict(raw)
    asked.keys = dict(current.keys)
    new, _left_out = apply_preset(asked, choice, _other_hotkeys(asked, profiles))
    hotkeys = {
        **_block(raw, "hotkey"),
        "toggle_draw": new.toggle_hotkey,
        "screenshot": new.screenshot_hotkey,
    }
    return {**raw, "hotkey": hotkeys}, new.keys


def checked_layouts(
    settings: Settings,
    raw: Any,
    saved: Layouts | None = None,
    altgr: AltGrTable | None = None,
) -> Layouts:
    """The layouts a save asks for, or ``SettingsError`` saying why it is refused; with the
    keyboard's AltGr characters (``altgr``), a hotkey the ``saved`` layouts do not hold already
    may not type one."""
    try:
        layouts = layouts_from_dict(raw)
    except LayoutsError as exc:
        raise SettingsError(str(exc)) from None
    if altgr:
        own = layout_hotkeys(saved or Layouts()).values()
        kept = [*labelled_hotkeys(settings).values(), *own]
        _refuse_altgr(layout_hotkeys(layouts), kept, altgr)
    clashes = hotkey_problems(layouts, labelled_hotkeys(settings), settings.keys)
    if clashes:
        raise SettingsError("Hotkeys clash: " + "; ".join(clashes))
    return layouts


def checked_update(
    current: Settings,
    raw: Any,
    profiles: Layouts | None = None,
    altgr: AltGrTable | None = None,
) -> Settings:
    """The settings a save asks for, or ``SettingsError`` saying why it is refused; a hotkey
    may not take one of the ``profiles``' hotkeys, nor, when it is not saved already, type a
    character in ``altgr`` (the keyboard's AltGr characters).

    The in-draw keys, tool sizes, toolbar positions and remote access are not edited on the
    page, so they come from ``current``: a toolbar drag made while the page was open survives.
    Only a ``key_preset`` in the save changes the in-draw keys.
    """
    if not isinstance(raw, dict):
        raise SettingsError("The save is not a settings object")
    keys = current.keys
    if raw.get("key_preset") is not None:
        raw, keys = _with_key_preset(current, raw, profiles)
    hotkeys = _block(raw, "hotkey")
    combos = {}
    for label, key in (*HOTKEYS, *OPTIONAL_HOTKEYS):
        optional = key in _OPTIONAL_KEYS
        combo = hotkeys.get(key, "" if optional else None)
        if optional and combo == "":
            continue
        if not isinstance(combo, str) or not combo.strip():
            raise SettingsError(f"{label} hotkey: press a key combination")
        _check(f"{label} hotkey", parse_hotkey, combo)
        combos[label] = combo
    clashes = hotkey_clashes(combos, keys)
    if profiles is not None:
        clashes += hotkey_problems(profiles, combos, keys)
    if clashes:
        raise SettingsError("Hotkeys clash: " + "; ".join(clashes))
    if altgr:
        own = layout_hotkeys(profiles or Layouts()).values()
        kept = [*labelled_hotkeys(current).values(), *own]
        _refuse_altgr(combos, kept, altgr)

    _check("Toolbar", parse_fold, _block(raw, "toolbar").get("fold"))

    awake = _block(raw, "keep_awake")
    _check("Keep-awake", parse_mode, awake.get("mode"))
    _check("Keep-awake", parse_interval, awake.get("interval_seconds"))
    _check("Keep-awake", parse_distance, awake.get("distance_px"))

    recording = _block(raw, "recording")
    _check("Recording", validate_pattern, recording.get("name_pattern"))
    _check("Recording", parse_bitrate, recording.get("bitrate_kbps"))
    _check("Recording", parse_screen, recording.get("screen"))
    microphone = recording.get("microphone")
    if isinstance(microphone, dict) and microphone.get("enabled") is True:
        device = microphone.get("device")
        if not isinstance(device, str) or not device.strip():
            raise SettingsError("Recording: pick a microphone, or switch the microphone off")

    snap = _block(raw, "snap")
    _check("Screenshot", parse_format, snap.get("file_format"))
    _check("Screenshot", parse_quality, snap.get("jpeg_quality"))
    _check("Screenshot", validate_prefix, snap.get("file_prefix"))

    windows = _block(raw, "windows")
    _check("Windows", parse_grid_columns, windows.get("grid_columns"))
    _check("Windows", parse_grid_rows, windows.get("grid_rows"))

    presenter = _block(raw, "presenter")
    _check("Presenter timer", parse_timer_minutes, presenter.get("timer_minutes"))
    _check("Cue card", parse_cues, presenter.get("cues"))

    sweep = _block(raw, "sweep")
    if not isinstance(sweep.get("before_recording"), bool):
        raise SettingsError("Share-safe sweep: before_recording must be true or false")
    try:
        rules_from(sweep.get("rules"))
    except SweepError as exc:
        raise SettingsError(f"Share-safe sweep: {exc}") from None

    updated = settings_from_dict(raw)
    updated.keys = dict(keys)
    updated.sizes = current.sizes
    updated.toolbar_positions = dict(current.toolbar_positions)
    updated.remote_access = current.remote_access
    return updated
