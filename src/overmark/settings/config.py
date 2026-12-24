"""Settings: load ``config.json`` (created from ``config.sample.json``), validate, save.

Pure Python, no Qt, so the defaults and validation are unit-testable.
"""

from __future__ import annotations

import json
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.remote_bind import remote_access_enabled

from overmark.actions.options import MenuChoice, default_menus, menus_from_dict, menus_to_dict
from overmark.canvas.placement import DEFAULT_FOLD, parse_fold
from overmark.presenter.options import PresenterOptions
from overmark.presenter.options import options_from_dict as presenter_from_dict
from overmark.presenter.options import options_to_dict as presenter_to_dict
from overmark.recording.options import RecordingOptions, options_from_dict, options_to_dict
from overmark.settings.keymap import DEFAULT_KEYS, normalize_combo, parse_hotkey
from overmark.snap.options import SnapOptions
from overmark.snap.options import options_from_dict as snap_from_dict
from overmark.snap.options import options_to_dict as snap_to_dict
from overmark.sweep.model import SweepOptions
from overmark.sweep.model import options_from_dict as sweep_from_dict
from overmark.sweep.model import options_to_dict as sweep_to_dict
from overmark.system.keepawake import (
    KeepAwake,
    parse_distance,
    parse_interval,
    parse_mode,
)
from overmark.windows.options import WindowOptions
from overmark.windows.options import options_from_dict as windows_from_dict
from overmark.windows.options import options_to_dict as windows_to_dict

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = REPO_ROOT / "config.json"
SAMPLE_PATH = REPO_ROOT / "config.sample.json"

PRESET_COUNT = 7
# The keys under ``hotkey`` for the presets' global hotkeys, in preset order.
PRESET_HOTKEY_KEYS = tuple(f"preset_{n}" for n in range(1, PRESET_COUNT + 1))
DEFAULT_HOTKEY = "ctrl+alt+d"
DEFAULT_RECORD_HOTKEY = "ctrl+alt+f9"
DEFAULT_PAUSE_HOTKEY = "ctrl+alt+f10"
DEFAULT_SCREENSHOT_HOTKEY = "ctrl+alt+s"
# The screenshot that stops to be marked up, under ``hotkey.screenshot_annotate``. It may be
# cleared, which leaves annotation unavailable.
DEFAULT_ANNOTATE_HOTKEY = "ctrl+alt+shift+s"
# The window tools' hotkeys: key under ``hotkey``, default combo, label. Each may be cleared.
WINDOW_HOTKEYS = (
    ("window_pin", "ctrl+alt+p", "Pin on top"),
    ("window_left", "ctrl+alt+left", "Snap left"),
    ("window_right", "ctrl+alt+right", "Snap right"),
    ("window_up", "ctrl+alt+up", "Snap up"),
    ("window_down", "ctrl+alt+down", "Snap down"),
    ("window_centre", "ctrl+alt+c", "Snap centre"),
    ("window_grid", "ctrl+alt+g", "Snap to grid"),
    ("window_next_screen", "ctrl+alt+n", "Next screen"),
    ("window_previous_screen", "ctrl+alt+shift+n", "Previous screen"),
    ("window_distribute", "ctrl+alt+w", "Distribute"),
)
# The presenter panes' and the sweep's hotkeys, in the same shape. Each may be cleared.
PRESENTER_HOTKEYS = (
    ("presenter_timer", "ctrl+alt+t", "Presenter timer"),
    ("presenter_cues", "ctrl+alt+k", "Cue card"),
    ("share_sweep", "ctrl+alt+h", "Share-safe sweep"),
)
# The action palette's hotkey, under ``hotkey.palette``. It may be cleared.
DEFAULT_PALETTE_HOTKEY = "ctrl+alt+f"
MAX_TRANSPARENCY_PERCENT = 95  # fully transparent ink would be invisible, not a useful preset


@dataclass
class Transparency:
    enabled: bool = False
    percent: int = 0


@dataclass
class Outline:
    enabled: bool = True
    thickness_px: float = 2.0


@dataclass
class Preset:
    name: str
    color: str
    thickness_px: float = 6.0
    transparency: Transparency = field(default_factory=Transparency)
    outline: Outline = field(default_factory=Outline)


@dataclass
class Fade:
    enabled: bool = True
    delay_seconds: float = 8.0


@dataclass
class Sizes:
    """Tool sizes in capture pixels, chosen to survive video-call compression."""

    highlighter_px: float = 28.0
    text_px: float = 32.0
    laser_dot_px: float = 18.0
    laser_halo_px: float = 6.0


def default_presets() -> list[Preset]:
    def solid(name: str, color: str) -> Preset:
        return Preset(name, color, 6.0, Transparency(False, 0), Outline(True, 2.0))

    return [
        solid("yellow", "#FFE600"),
        solid("magenta", "#FF2BD6"),
        solid("cyan", "#19E3FF"),
        solid("mint", "#4DFFA6"),
        solid("white", "#FFFFFF"),
        solid("ink", "#111111"),
        Preset("marker", "#FFE600", 28.0, Transparency(True, 55), Outline(False, 0.0)),
    ]


@dataclass
class Settings:
    toggle_hotkey: str = DEFAULT_HOTKEY
    record_hotkey: str = DEFAULT_RECORD_HOTKEY
    pause_hotkey: str = DEFAULT_PAUSE_HOTKEY
    screenshot_hotkey: str = DEFAULT_SCREENSHOT_HOTKEY
    # Screenshot, then mark it up; empty means none.
    annotate_hotkey: str = DEFAULT_ANNOTATE_HOTKEY
    # One global hotkey per preset, in preset order; empty means none.
    preset_hotkeys: list[str] = field(default_factory=lambda: [""] * PRESET_COUNT)
    # Key under ``hotkey`` to combo for each window tool; empty means none.
    window_hotkeys: dict[str, str] = field(
        default_factory=lambda: {key: combo for key, combo, _label in WINDOW_HOTKEYS}
    )
    # Key under ``hotkey`` to combo for each presenter pane and the sweep; empty means none.
    presenter_hotkeys: dict[str, str] = field(
        default_factory=lambda: {key: combo for key, combo, _label in PRESENTER_HOTKEYS}
    )
    # The action palette's hotkey; empty means none.
    palette_hotkey: str = DEFAULT_PALETTE_HOTKEY
    cover_all_screens: bool = True
    fade: Fade = field(default_factory=Fade)
    presets: list[Preset] = field(default_factory=default_presets)
    sizes: Sizes = field(default_factory=Sizes)
    keys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_KEYS))
    keep_awake: KeepAwake = field(default_factory=KeepAwake)
    recording: RecordingOptions = field(default_factory=RecordingOptions)
    snap: SnapOptions = field(default_factory=SnapOptions)
    windows: WindowOptions = field(default_factory=WindowOptions)
    presenter: PresenterOptions = field(default_factory=PresenterOptions)
    sweep: SweepOptions = field(default_factory=SweepOptions)
    # Screen-layout key to the toolbar handle's top-centre point, written when it is dragged.
    toolbar_positions: dict[str, tuple[int, int]] = field(default_factory=dict)
    # A deliberate fold of the toolbar hides the ink and unfolding shows it again.
    fold_hides_ink: bool = True
    # The side the toolbar unfolds to from its handle: left, centre or right.
    toolbar_fold: str = DEFAULT_FOLD
    # Whether the settings page opens from other devices once an app password is set; read when
    # the tray starts, so a change takes effect on the next start.
    remote_access: bool = True
    # Which actions each toolbar group shows, and in what order.
    menus: dict[str, MenuChoice] = field(default_factory=default_menus)


def _is_hex_color(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        return False
    try:
        int(value[1:], 16)
    except ValueError:
        return False
    return True


def _number(value: Any, default: float, low: float, high: float, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        if value is not None:
            log.warning("⚠️ config: %s=%r is not a number; using %s", what, value, default)
        return default
    if not low <= value <= high:
        clamped = min(max(float(value), low), high)
        log.warning("⚠️ config: %s=%r out of range; using %s", what, value, clamped)
        return clamped
    return float(value)


def _flag(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _preset_from(raw: Any, fallback: Preset, index: int) -> Preset:
    if not isinstance(raw, dict):
        return fallback
    where = f"presets[{index}]"
    color = raw.get("color")
    if not _is_hex_color(color):
        log.warning("⚠️ config: %s.color=%r is not #RRGGBB; using default", where, color)
        color = fallback.color
    trans = raw.get("transparency") if isinstance(raw.get("transparency"), dict) else {}
    outline = raw.get("outline") if isinstance(raw.get("outline"), dict) else {}
    name = raw.get("name")
    return Preset(
        name=name if isinstance(name, str) and name.strip() else fallback.name,
        color=str(color).upper(),
        thickness_px=_number(
            raw.get("thickness_px"), fallback.thickness_px, 1, 120, f"{where}.thickness_px"
        ),
        transparency=Transparency(
            enabled=_flag(trans.get("enabled"), fallback.transparency.enabled),
            percent=int(
                _number(
                    trans.get("percent"),
                    fallback.transparency.percent,
                    0,
                    MAX_TRANSPARENCY_PERCENT,
                    f"{where}.transparency.percent",
                )
            ),
        ),
        outline=Outline(
            enabled=_flag(outline.get("enabled"), fallback.outline.enabled),
            thickness_px=_number(
                outline.get("thickness_px"),
                fallback.outline.thickness_px,
                0,
                12,
                f"{where}.outline.thickness_px",
            ),
        ),
    )


def _keys_from(raw: Any) -> dict[str, str]:
    keys = dict(DEFAULT_KEYS)
    if not isinstance(raw, dict):
        return keys
    for action, combo in raw.items():
        if action not in DEFAULT_KEYS:
            log.warning("⚠️ config: keys.%s is not a known action; ignored", action)
            continue
        try:
            keys[action] = normalize_combo(str(combo))
        except ValueError as exc:
            log.warning("⚠️ config: keys.%s=%r invalid (%s); using default", action, combo, exc)
    return keys


def _keep_awake_from(raw: Any) -> KeepAwake:
    base = KeepAwake()
    if not isinstance(raw, dict):
        return base

    def checked(parse, key: str, default):
        if key not in raw:
            return default
        try:
            return parse(raw[key])
        except ValueError as exc:
            log.warning(
                "⚠️ config: keep_awake.%s=%r invalid (%s); using %s", key, raw[key], exc, default
            )
            return default

    return KeepAwake(
        enabled=_flag(raw.get("enabled"), base.enabled),
        mode=checked(parse_mode, "mode", base.mode),
        interval_seconds=checked(parse_interval, "interval_seconds", base.interval_seconds),
        distance_px=checked(parse_distance, "distance_px", base.distance_px),
    )


def _toolbar_positions_from(raw: Any) -> dict[str, tuple[int, int]]:
    entries = raw.get("positions") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return {}
    positions = {}
    for layout, point in entries.items():
        if isinstance(point, list) and len(point) == 2 and all(type(v) is int for v in point):
            positions[layout] = (point[0], point[1])
        else:
            log.warning("⚠️ config: toolbar.positions[%s]=%r is not [x, y]; ignored", layout, point)
    return positions


def _toolbar_fold_from(value: Any) -> str:
    if value is None:
        return DEFAULT_FOLD
    try:
        return parse_fold(value)
    except ValueError as exc:
        log.warning("⚠️ config: toolbar.fold=%r invalid (%s); using %s", value, exc, DEFAULT_FOLD)
        return DEFAULT_FOLD


def _hotkey(raw: dict[str, Any], key: str, default: str, optional: bool = False) -> str:
    """The combo under ``key``; an ``optional`` hotkey, or one with an empty ``default``, may
    be cleared."""
    combo = raw.get(key, default)
    if (optional or not default) and combo in ("", None):
        return ""
    try:
        parse_hotkey(str(combo))
        return normalize_combo(str(combo))
    except ValueError as exc:
        fallback = default or "no hotkey"
        log.warning("⚠️ config: hotkey.%s=%r invalid (%s); using %s", key, combo, exc, fallback)
        return default


def settings_from_dict(raw: dict[str, Any]) -> Settings:
    """Build settings from parsed JSON, falling back to defaults key by key."""
    base = Settings()
    hotkeys = raw.get("hotkey") if isinstance(raw.get("hotkey"), dict) else {}

    fade_raw = raw.get("fade") if isinstance(raw.get("fade"), dict) else {}
    sizes_raw = raw.get("sizes") if isinstance(raw.get("sizes"), dict) else {}
    toolbar_raw = raw.get("toolbar") if isinstance(raw.get("toolbar"), dict) else {}
    screens_raw = raw.get("screens") if isinstance(raw.get("screens"), dict) else {}

    presets_raw = raw.get("presets") if isinstance(raw.get("presets"), list) else []
    if presets_raw and len(presets_raw) != PRESET_COUNT:
        log.warning(
            "⚠️ config: %d presets found, %d expected; missing ones use defaults",
            len(presets_raw),
            PRESET_COUNT,
        )
    presets = [
        _preset_from(presets_raw[i] if i < len(presets_raw) else None, fallback, i)
        for i, fallback in enumerate(base.presets)
    ]

    return Settings(
        toggle_hotkey=_hotkey(hotkeys, "toggle_draw", DEFAULT_HOTKEY),
        record_hotkey=_hotkey(hotkeys, "record_toggle", DEFAULT_RECORD_HOTKEY),
        pause_hotkey=_hotkey(hotkeys, "record_pause", DEFAULT_PAUSE_HOTKEY),
        screenshot_hotkey=_hotkey(hotkeys, "screenshot", DEFAULT_SCREENSHOT_HOTKEY),
        annotate_hotkey=_hotkey(
            hotkeys, "screenshot_annotate", DEFAULT_ANNOTATE_HOTKEY, optional=True
        ),
        preset_hotkeys=[_hotkey(hotkeys, key, "") for key in PRESET_HOTKEY_KEYS],
        window_hotkeys={
            key: _hotkey(hotkeys, key, default, optional=True)
            for key, default, _label in WINDOW_HOTKEYS
        },
        presenter_hotkeys={
            key: _hotkey(hotkeys, key, default, optional=True)
            for key, default, _label in PRESENTER_HOTKEYS
        },
        palette_hotkey=_hotkey(hotkeys, "palette", DEFAULT_PALETTE_HOTKEY, optional=True),
        cover_all_screens=_flag(screens_raw.get("cover_all"), base.cover_all_screens),
        fade=Fade(
            enabled=_flag(fade_raw.get("enabled"), base.fade.enabled),
            delay_seconds=_number(
                fade_raw.get("delay_seconds"), base.fade.delay_seconds, 0.5, 3600, "fade.delay"
            ),
        ),
        presets=presets,
        sizes=Sizes(
            highlighter_px=_number(sizes_raw.get("highlighter_px"), 28.0, 4, 120, "highlighter"),
            text_px=_number(sizes_raw.get("text_px"), 32.0, 8, 200, "sizes.text_px"),
            laser_dot_px=_number(sizes_raw.get("laser_dot_px"), 18.0, 4, 80, "laser_dot_px"),
            laser_halo_px=_number(sizes_raw.get("laser_halo_px"), 6.0, 0, 40, "laser_halo_px"),
        ),
        keys=_keys_from(raw.get("keys")),
        keep_awake=_keep_awake_from(raw.get("keep_awake")),
        recording=options_from_dict(raw.get("recording")),
        snap=snap_from_dict(raw.get("snap")),
        windows=windows_from_dict(raw.get("windows")),
        presenter=presenter_from_dict(raw.get("presenter")),
        sweep=sweep_from_dict(raw.get("sweep")),
        toolbar_positions=_toolbar_positions_from(raw.get("toolbar")),
        fold_hides_ink=_flag(toolbar_raw.get("fold_hides_ink"), True),
        toolbar_fold=_toolbar_fold_from(toolbar_raw.get("fold")),
        remote_access=remote_access_enabled(raw),
        menus=menus_from_dict(raw.get("menus")),
    )


def settings_to_dict(settings: Settings) -> dict[str, Any]:
    """Serialise in the same shape as ``config.sample.json``."""
    return {
        "hotkey": {
            "toggle_draw": settings.toggle_hotkey,
            "record_toggle": settings.record_hotkey,
            "record_pause": settings.pause_hotkey,
            "screenshot": settings.screenshot_hotkey,
            "screenshot_annotate": settings.annotate_hotkey,
            **dict(zip(PRESET_HOTKEY_KEYS, settings.preset_hotkeys, strict=True)),
            **settings.window_hotkeys,
            **settings.presenter_hotkeys,
            "palette": settings.palette_hotkey,
        },
        "screens": {"cover_all": settings.cover_all_screens},
        "fade": {
            "enabled": settings.fade.enabled,
            "delay_seconds": settings.fade.delay_seconds,
        },
        "presets": [
            {
                "name": p.name,
                "color": p.color,
                "thickness_px": p.thickness_px,
                "transparency": {
                    "enabled": p.transparency.enabled,
                    "percent": p.transparency.percent,
                },
                "outline": {"enabled": p.outline.enabled, "thickness_px": p.outline.thickness_px},
            }
            for p in settings.presets
        ],
        "sizes": {
            "highlighter_px": settings.sizes.highlighter_px,
            "text_px": settings.sizes.text_px,
            "laser_dot_px": settings.sizes.laser_dot_px,
            "laser_halo_px": settings.sizes.laser_halo_px,
        },
        "keys": dict(settings.keys),
        "keep_awake": {
            "enabled": settings.keep_awake.enabled,
            "mode": settings.keep_awake.mode,
            "interval_seconds": settings.keep_awake.interval_seconds,
            "distance_px": settings.keep_awake.distance_px,
        },
        "recording": options_to_dict(settings.recording),
        "snap": snap_to_dict(settings.snap),
        "windows": windows_to_dict(settings.windows),
        "presenter": presenter_to_dict(settings.presenter),
        "sweep": sweep_to_dict(settings.sweep),
        "toolbar": {
            "fold_hides_ink": settings.fold_hides_ink,
            "fold": settings.toolbar_fold,
            "positions": {k: list(v) for k, v in settings.toolbar_positions.items()},
        },
        "remote_access": settings.remote_access,
        "menus": menus_to_dict(settings.menus),
    }


def load(path: Path = CONFIG_PATH, sample: Path = SAMPLE_PATH) -> Settings:
    """Load settings, first creating ``path`` from ``sample`` when it is missing.

    A malformed file is left untouched (it is the user's) and defaults are used.
    """
    if not path.exists() and sample.exists():
        # runtime-write-exempt: the user's hand-edited settings file, named by --config
        shutil.copyfile(sample, path)
        log.info("ℹ️ created %s from the sample", path.name)
    if not path.exists():
        log.warning("⚠️ no %s and no sample; using built-in defaults", path.name)
        return Settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.error("❌ could not read %s (%s); using built-in defaults", path.name, exc)
        return Settings()
    if not isinstance(raw, dict):
        log.error("❌ %s is not a JSON object; using built-in defaults", path.name)
        return Settings()
    return settings_from_dict(raw)


def save(settings: Settings, path: Path = CONFIG_PATH) -> None:
    """Write atomically through a temp file so a crash never leaves half a config."""
    tmp = path.with_name(path.name + ".tmp")
    # runtime-write-exempt: the temp file beside the user's settings file, renamed over it
    tmp.write_text(json.dumps(settings_to_dict(settings), indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    log.info("✅ saved settings to %s", path.name)
