"""Display profiles and ``layouts.json``: the data, its checks, and matching a profile to screens.

``layouts.json`` also keeps the workspaces and the scenes, whose data and checks are in
``workspaces/model.py`` and ``scenes/model.py``.

Pure Python, no Qt and no Win32, so all of it is unit-tested. A screen is known by its EDID
fingerprint (maker, model and serial number), so a profile follows the physical monitors
whichever port or dock they come back on.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from overmark.altgr.collision import AltGrTable, altgr_character
from overmark.scenes.model import Scene, SceneError, scene_to_dict, scenes_from
from overmark.settings.keymap import hotkey_clashes, normalize_combo, parse_hotkey
from overmark.workspaces.model import (
    Workspace,
    WorkspaceError,
    workspace_to_dict,
    workspaces_from,
)

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
LAYOUTS_NAME = "layouts.json"  # beside config.json, and like it never committed
LAYOUTS_PATH = REPO_ROOT / LAYOUTS_NAME
VERSION = 1
# One hotkey id is reserved per profile, and the default hotkeys run Ctrl+Alt+1 to 9.
MAX_PROFILES = 9
MAX_NAME_CHARS = 40
ORIENTATIONS = (0, 90, 180, 270)
DEFAULT_HOTKEYS = tuple(f"ctrl+alt+{n}" for n in range(1, MAX_PROFILES + 1))
# Where a digit is an AltGr character (Ctrl+Alt+2 types @ on a Spanish keyboard) the suggestion
# moves to these.
FALLBACK_HOTKEYS = tuple(f"ctrl+alt+shift+{n}" for n in range(1, MAX_PROFILES + 1))
# EDID: maker and model at bytes 8 to 11, the serial number at 12 to 15, four 18-byte
# descriptors from byte 54; descriptor tag 0xFF holds the serial as text, 0xFC the model name.
EDID_HEADER = bytes.fromhex("00ffffffffffff00")
EDID_MIN_BYTES = 128
DESCRIPTOR_STARTS = (54, 72, 90, 108)
TAG_SERIAL, TAG_NAME = 0xFF, 0xFC


class LayoutsError(ValueError):
    """A ``layouts.json`` or a change to it that is refused; the message is shown as it is."""


@dataclass(frozen=True)
class Screen:
    """One monitor as a profile keeps it: who it is, and where and how it shows the desktop."""

    fingerprint: str
    name: str
    x: int
    y: int
    width: int
    height: int
    refresh_hz: int
    orientation: int = 0  # degrees clockwise
    primary: bool = False


@dataclass(frozen=True)
class Connected:
    """A monitor connected now, and the Windows display device that drives it."""

    device: str  # the GDI name, \\.\DISPLAYn
    screen: Screen


@dataclass(frozen=True)
class Present:
    """A monitor Windows can drive now, switched on or off."""

    key: str  # the graphics adapter and output, stable while the monitor stays on that port
    fingerprint: str
    name: str
    active: Connected | None = None  # its device and mode while it is switched on


@dataclass
class Profile:
    name: str
    hotkey: str = ""
    screens: list[Screen] = field(default_factory=list)


@dataclass
class Layouts:
    profiles: list[Profile] = field(default_factory=list)
    workspaces: list[Workspace] = field(default_factory=list)
    scenes: list[Scene] = field(default_factory=list)


@dataclass
class Plan:
    """What applying a profile changes, and the screens it cannot place."""

    changes: list[Connected]  # each device with the mode the profile gives it
    missing: list[str]  # the profile's screens that are not connected
    untouched: list[str]  # connected screens the profile does not hold


@dataclass
class Choice:
    """Which monitors a profile switches on, and which it cannot place or switches off."""

    on: list[tuple[Present, Screen]]  # each monitor to light, with the screen the profile gives it
    missing: list[str]  # the profile's screens that are not connected
    off: list[str]  # connected monitors the profile does not hold


# ----- EDID --------------------------------------------------------------------------------


def _descriptor_text(block: bytes) -> str:
    return block[5:18].split(b"\n")[0].decode("ascii", "replace").strip()


def parse_edid(data: bytes) -> tuple[str, str] | None:
    """The fingerprint and model name an EDID block gives, or None when it is not one."""
    if len(data) < EDID_MIN_BYTES or not data.startswith(EDID_HEADER):
        return None
    packed = int.from_bytes(data[8:10], "big")
    maker = "".join(chr(((packed >> shift) & 0x1F) + ord("A") - 1) for shift in (10, 5, 0))
    product = int.from_bytes(data[10:12], "little")
    number = int.from_bytes(data[12:16], "little")
    serial, model = "", ""
    for start in DESCRIPTOR_STARTS:
        block = data[start : start + 18]
        if block[0:3] != b"\x00\x00\x00":
            continue  # a timing, not a text descriptor
        if block[3] == TAG_SERIAL:
            serial = _descriptor_text(block)
        elif block[3] == TAG_NAME:
            model = _descriptor_text(block)
    fingerprint = f"{maker}{product:04X}"
    if serial:
        fingerprint += f"-{serial}"
    elif number:
        fingerprint += f"-{number:08X}"
    return fingerprint, model


def device_path_parts(path: str) -> tuple[str, str] | None:
    r"""The hardware id and instance in a monitor device path, or None.

    ``\\?\DISPLAY#ABC1234#5&1a2b3c&0&UID256#{guid}`` gives ``("ABC1234", "5&1a2b3c&0&UID256")``.
    """
    parts = path.split("#")
    if len(parts) < 3 or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


# ----- layouts.json ------------------------------------------------------------------------


def _int(raw: dict[str, Any], key: str, what: str, low: int, high: int) -> int:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise LayoutsError(f"{what}: {key} must be a whole number from {low} to {high}")
    return value


def _screen_from(raw: Any, what: str) -> Screen:
    if not isinstance(raw, dict):
        raise LayoutsError(f"{what}: a screen is not an object")
    fingerprint, name = raw.get("fingerprint"), raw.get("name", "")
    if not isinstance(fingerprint, str) or not fingerprint.strip():
        raise LayoutsError(f"{what}: a screen has no fingerprint")
    if not isinstance(name, str):
        raise LayoutsError(f"{what}: a screen name must be text")
    orientation = raw.get("orientation", 0)
    if orientation not in ORIENTATIONS or isinstance(orientation, bool):
        raise LayoutsError(f"{what}: orientation must be one of {ORIENTATIONS}")
    primary = raw.get("primary", False)
    if not isinstance(primary, bool):
        raise LayoutsError(f"{what}: primary must be true or false")
    return Screen(
        fingerprint=fingerprint.strip(),
        name=name.strip(),
        x=_int(raw, "x", what, -100_000, 100_000),
        y=_int(raw, "y", what, -100_000, 100_000),
        width=_int(raw, "width", what, 1, 100_000),
        height=_int(raw, "height", what, 1, 100_000),
        refresh_hz=_int(raw, "refresh_hz", what, 0, 1000),
        orientation=orientation,
        primary=primary,
    )


def _profile_from(raw: Any, number: int) -> Profile:
    what = f"Profile {number}"
    if not isinstance(raw, dict):
        raise LayoutsError(f"{what} is not an object")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise LayoutsError(f"{what} needs a name")
    if len(name.strip()) > MAX_NAME_CHARS:
        raise LayoutsError(f"{what}: a name has at most {MAX_NAME_CHARS} characters")
    hotkey = raw.get("hotkey", "")
    if not isinstance(hotkey, str):
        raise LayoutsError(f"{what}: the hotkey must be text")
    if hotkey:
        try:
            parse_hotkey(hotkey)
        except ValueError as exc:
            raise LayoutsError(f"{what} hotkey: {exc}") from None
        hotkey = normalize_combo(hotkey)
    screens = raw.get("screens")
    if not isinstance(screens, list) or not screens:
        raise LayoutsError(f"{what} holds no screens")
    parsed = [_screen_from(screen, what) for screen in screens]
    if sum(screen.primary for screen in parsed) != 1:
        raise LayoutsError(f"{what} needs exactly one primary screen")
    return Profile(name=name.strip(), hotkey=hotkey, screens=parsed)


def layouts_from_dict(raw: Any) -> Layouts:
    """The layouts ``raw`` holds, or ``LayoutsError`` naming the first problem."""
    if not isinstance(raw, dict):
        raise LayoutsError("A layouts file is a JSON object")
    version = raw.get("version", VERSION)
    if version != VERSION:
        raise LayoutsError(f"This layouts file is version {version!r}; Overmark reads {VERSION}")
    profiles = raw.get("display_profiles", [])
    if not isinstance(profiles, list):
        raise LayoutsError("display_profiles must be a list")
    if len(profiles) > MAX_PROFILES:
        raise LayoutsError(f"At most {MAX_PROFILES} display profiles")
    parsed = [_profile_from(profile, n) for n, profile in enumerate(profiles, 1)]
    names = [profile.name.casefold() for profile in parsed]
    for profile in parsed:
        if names.count(profile.name.casefold()) > 1:
            raise LayoutsError(f'Two profiles are named "{profile.name}"')
    try:
        workspaces = workspaces_from(raw.get("workspaces", []))
        scenes = scenes_from(raw.get("scenes", []))
    except (WorkspaceError, SceneError) as exc:
        raise LayoutsError(str(exc)) from None
    return Layouts(parsed, workspaces, scenes)


def layouts_to_dict(layouts: Layouts) -> dict[str, Any]:
    return {
        "version": VERSION,
        "display_profiles": [
            {
                "name": profile.name,
                "hotkey": profile.hotkey,
                "screens": [screen.__dict__.copy() for screen in profile.screens],
            }
            for profile in layouts.profiles
        ],
        "workspaces": [workspace_to_dict(workspace) for workspace in layouts.workspaces],
        "scenes": [scene_to_dict(scene) for scene in layouts.scenes],
    }


def layout_hotkeys(layouts: Layouts) -> dict[str, str]:
    """Label to combo for every hotkey a display profile, workspace or scene holds."""
    return {
        **{f'Profile "{p.name}"': p.hotkey for p in layouts.profiles if p.hotkey},
        **{f'Workspace "{w.name}"': w.hotkey for w in layouts.workspaces if w.hotkey},
        **{f'Scene "{s.name}"': s.hotkey for s in layouts.scenes if s.hotkey},
    }


def hotkey_problems(
    layouts: Layouts, taken: dict[str, str], draw_keys: dict[str, str]
) -> list[str]:
    """Clashes between profile, workspace and scene hotkeys, the app's other hotkeys (label to
    combo) and the in-draw keys."""
    own_keys = layout_hotkeys(layouts)
    # Clashes among the app's other hotkeys alone are the settings checks' to report.
    already = set(hotkey_clashes(taken, draw_keys))
    return [p for p in hotkey_clashes({**taken, **own_keys}, draw_keys) if p not in already]


def load(path: Path = LAYOUTS_PATH) -> Layouts:
    """The saved layouts; none when the file is missing. An unreadable file is moved aside, so
    the next save never overwrites what it held."""
    if not path.exists():
        return Layouts()
    try:
        return layouts_from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        aside = path.with_name(f"{path.name}.unreadable-{time.strftime('%Y%m%d-%H%M%S')}")
        log.error("❌ could not read %s (%s); moved it to %s", path.name, exc, aside.name)
        try:
            path.replace(aside)
        except OSError as move_error:
            log.error("❌ could not move %s aside: %s", path.name, move_error)
        return Layouts()


def save(layouts: Layouts, path: Path = LAYOUTS_PATH) -> None:
    tmp = path.with_name(path.name + ".tmp")
    # runtime-write-exempt: layouts.json sits beside config.json at the checkout root, a file
    # the user exports, imports and may edit by hand
    tmp.write_text(json.dumps(layouts_to_dict(layouts), indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    log.info(
        "✅ saved %d display profile(s), %d workspace(s) and %d scene(s) to %s",
        len(layouts.profiles),
        len(layouts.workspaces),
        len(layouts.scenes),
        path.name,
    )


# ----- profiles and screens ----------------------------------------------------------------


def free_hotkey(layouts: Layouts, taken: list[str], altgr: AltGrTable | None = None) -> str:
    """The first suggested profile hotkey nothing else uses and no keyboard layout types as a
    character (``altgr``), or none."""
    used = {normalize_combo(combo) for combo in taken if combo}
    saved = (*layouts.profiles, *layouts.workspaces, *layouts.scenes)
    used |= {item.hotkey for item in saved if item.hotkey}
    return next(
        (
            combo
            for combo in (*DEFAULT_HOTKEYS, *FALLBACK_HOTKEYS)
            if combo not in used and not altgr_character(combo, altgr or {})
        ),
        "",
    )


def summary(screens: list[Screen]) -> str:
    """A profile as one line: each screen's mode, primary first."""
    ordered = sorted(screens, key=lambda s: (not s.primary, s.x, s.y))
    return ", ".join(f"{s.width}×{s.height} {s.refresh_hz} Hz" for s in ordered)


def plan(profile: Profile, connected: list[Connected]) -> Plan:
    """Pair each of the profile's screens with a connected monitor of the same fingerprint.

    Two identical monitors without a serial number share a fingerprint; those pair up left to
    right, then top to bottom, on both sides.
    """
    pending: dict[str, list[Connected]] = {}
    for item in sorted(connected, key=lambda c: (c.screen.x, c.screen.y)):
        pending.setdefault(item.screen.fingerprint, []).append(item)
    changes, missing = [], []
    for wanted in sorted(profile.screens, key=lambda s: (s.x, s.y)):
        match = pending.get(wanted.fingerprint)
        if not match:
            missing.append(wanted.name or wanted.fingerprint)
            continue
        changes.append(Connected(match.pop(0).device, wanted))
    untouched = [c.screen.name or c.device for group in pending.values() for c in group]
    return Plan(changes, missing, untouched)


def choose(profile: Profile, present: list[Present]) -> Choice:
    """Pair each of the profile's screens with a monitor of the same fingerprint, on or off now.

    Monitors that are on pair first, left to right then top to bottom, so two identical
    monitors without a serial number keep their sides. Whatever is left over is switched off.
    """

    def order(item: Present) -> tuple[int, int, int, str]:
        shown = item.active
        return (0, shown.screen.x, shown.screen.y, item.key) if shown else (1, 0, 0, item.key)

    pending: dict[str, list[Present]] = {}
    for item in sorted(present, key=order):
        pending.setdefault(item.fingerprint, []).append(item)
    on, missing = [], []
    for wanted in sorted(profile.screens, key=lambda s: (s.x, s.y)):
        match = pending.get(wanted.fingerprint)
        if not match:
            missing.append(wanted.name or wanted.fingerprint)
            continue
        on.append((match.pop(0), wanted))
    off = [item.name or item.key for group in pending.values() for item in group]
    return Choice(on, missing, off)


def assign_sources(
    wanted: list[tuple[str, int | None]], allowed: dict[str, set[int]]
) -> dict[str, int] | None:
    """A video source for each monitor key to switch on, or None when there are too few.

    A monitor already on keeps its source while nothing else wants it; the others take the
    lowest source they can use that is still free.
    """
    taken: set[int] = set()
    given: dict[str, int] = {}
    for key, current in wanted:
        if current is not None and current in allowed.get(key, set()) and current not in taken:
            given[key] = current
            taken.add(current)
    for key, _current in wanted:
        if key in given:
            continue
        free = sorted(allowed.get(key, set()) - taken)
        if not free:
            return None
        given[key] = free[0]
        taken.add(free[0])
    return given
