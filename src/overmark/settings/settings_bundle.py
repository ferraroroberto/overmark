"""The settings file: every setting and layout in one JSON file, and the undo copy of an import.

Pure Python, no Qt. The file holds the two machine-local stores side by side, ``config`` (what
``config.json`` holds) and ``layouts`` (what ``layouts.json`` holds), under a format name and a
version. The undo copy is the same file, written before an import replaces anything, so undoing
is importing it.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from overmark.displays.profiles import Layouts, layouts_to_dict
from overmark.settings.config import Settings, settings_to_dict

log = logging.getLogger(__name__)

FORMAT = "overmark-settings"
VERSION = 1
BACKUP_NAME = "settings-before-import.json"
# The page's blocks of settings, by the name a person sees.
SECTIONS = {
    "hotkey": "Hotkeys",
    "screens": "Screens",
    "fade": "Fade",
    "presets": "Presets",
    "sizes": "Sizes",
    "keys": "Keys while drawing",
    "keep_awake": "Keep-awake",
    "recording": "Recording",
    "snap": "Screenshot",
    "windows": "Windows",
    "presenter": "Presenter",
    "sweep": "Share-safe sweep",
    "toolbar": "Toolbar",
    "menus": "Toolbar menus",
}
LAYOUT_PARTS = (
    ("display_profiles", "Display profiles"),
    ("workspaces", "Workspaces"),
    ("scenes", "Scenes"),
)


class BundleError(ValueError):
    """A settings file that is refused, or a write that failed; the message is shown as it is."""


def bundle_to_dict(settings: Settings, layouts: Layouts, exported_at: str) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": exported_at,
        "config": settings_to_dict(settings),
        "layouts": layouts_to_dict(layouts),
    }


def parse_bundle(raw: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The ``config`` and ``layouts`` parts of ``raw``, or ``BundleError`` saying what is wrong.

    Only the shape and the version are checked here; the parts get the checks a save gets."""
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        raise BundleError("This is not an Overmark settings file")
    version = raw.get("version")
    if version != VERSION:
        raise BundleError(f"This settings file is version {version!r}; Overmark reads {VERSION}")
    config, layouts = raw.get("config"), raw.get("layouts")
    if not isinstance(config, dict):
        raise BundleError("This settings file has no settings in it")
    if not isinstance(layouts, dict):
        raise BundleError("This settings file has no layouts in it")
    return config, layouts


def differences(now: Settings, incoming: Settings) -> list[str]:
    """The names of the blocks of settings that ``incoming`` changes."""
    before, after = settings_to_dict(now), settings_to_dict(incoming)
    return [label for key, label in SECTIONS.items() if before.get(key) != after.get(key)]


def layout_counts(now: Layouts, incoming: Layouts) -> list[dict[str, Any]]:
    """For each kind of layout: how many there are now, how many the file brings, and whether
    any of them differs."""
    before, after = layouts_to_dict(now), layouts_to_dict(incoming)
    return [
        {
            "label": label,
            "now": len(before[key]),
            "incoming": len(after[key]),
            "changed": before[key] != after[key],
        }
        for key, label in LAYOUT_PARTS
    ]


def _text(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2) + "\n"


def write_files(
    config_path: Path, layouts_path: Path, settings: Settings, layouts: Layouts
) -> None:
    """Replace both files or neither: both are written beside their targets first, and a
    failure while swapping them in puts the first back. ``BundleError`` on a failure."""
    targets = [
        (config_path, _text(settings_to_dict(settings))),
        (layouts_path, _text(layouts_to_dict(layouts))),
    ]
    staged: list[tuple[Path, Path]] = []
    swapped: list[tuple[Path, bytes | None]] = []
    try:
        for path, text in targets:
            tmp = path.with_name(path.name + ".import.tmp")
            # runtime-write-exempt: config.json and layouts.json sit beside each other at the
            # checkout root, the files the user exports, imports and may edit by hand
            tmp.write_text(text, encoding="utf-8")
            staged.append((path, tmp))
        for path, tmp in staged:
            old = path.read_bytes() if path.exists() else None
            tmp.replace(path)
            swapped.append((path, old))
    except OSError as exc:
        for path, old in swapped:
            try:
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(old)  # runtime-write-exempt: puts the first file back
            except OSError as undo_error:
                log.error("❌ could not put %s back: %s", path.name, undo_error)
        name = Path(str(exc.filename)).name if exc.filename else "the settings"
        raise BundleError(f"Could not write {name}: {exc.strerror}") from exc
    finally:
        for _path, tmp in staged:
            tmp.unlink(missing_ok=True)
    log.info("✅ replaced %s and %s from a settings file", config_path.name, layouts_path.name)


def write_backup(path: Path, bundle: dict[str, Any]) -> None:
    """Keep ``bundle`` as the one undo copy, replacing an older one."""
    # runtime-write-exempt: path is the app-data folder's undo copy, chosen by the caller
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(_text(bundle), encoding="utf-8")  # runtime-write-exempt: same undo copy
    tmp.replace(path)


def read_backup(path: Path) -> dict[str, Any] | None:
    """The undo copy, or none when there is not one or it cannot be read."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("⚠️ could not read the undo copy %s: %s", path.name, exc)
        return None
    return raw if isinstance(raw, dict) else None


def clear_backup(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("⚠️ could not remove the undo copy %s: %s", path.name, exc)
