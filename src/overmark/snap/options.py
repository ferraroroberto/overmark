"""Screenshot settings: the ``snap`` block of ``config.json``, validated key by key."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_PREFIX = "snap"
# The page's quality menu offers these; config.json accepts any whole number from 1 to 100.
QUALITY_CHOICES = (70, 80, 90, 95, 100)
MAX_PREFIX_LENGTH = 40
# The saved file's formats, also its extension; the clipboard is PNG and DIB either way.
FILE_FORMATS = ("jpg", "png")
_INVALID_FILENAME_CHARS = frozenset('<>:"/\\|?*')


@dataclass
class SnapOptions:
    enabled: bool = True
    folder: str = ""  # empty means the user's Pictures folder plus "Overmark"
    file_format: str = "jpg"
    jpeg_quality: int = 90  # read for jpg only
    copy_to_clipboard: bool = True
    # With copy_to_clipboard, the saved file goes on the clipboard too, so it pastes into a folder.
    copy_as_file: bool = True
    file_prefix: str = DEFAULT_PREFIX
    show_loupe: bool = True
    # False: click a corner, move, click again; True: press, drag, release.
    hold_to_capture: bool = False


def validate_prefix(value: Any) -> str:
    """The prefix stripped; ``ValueError`` names why it cannot start a Windows file name."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("File prefix must not be empty")
    prefix = value.strip()
    if len(prefix) > MAX_PREFIX_LENGTH:
        raise ValueError(f"File prefix is limited to {MAX_PREFIX_LENGTH} characters")
    bad = sorted({ch for ch in prefix if ch in _INVALID_FILENAME_CHARS or ord(ch) < 32})
    if bad:
        shown = " ".join(repr(ch) if ord(ch) < 32 else ch for ch in bad)
        raise ValueError(f"File prefix cannot contain {shown}")
    return prefix


def parse_quality(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise ValueError(f"JPEG quality must be a whole number from 1 to 100, got {value!r}")
    return value


def parse_format(value: Any) -> str:
    if value not in FILE_FORMATS:
        raise ValueError(f"File format must be one of {', '.join(FILE_FORMATS)}, got {value!r}")
    return value


def resolve_folder(folder: str, pictures: Path) -> Path:
    """Where captures go: ``folder`` with ``~`` and ``%VARS%`` expanded, or the default."""
    if folder:
        return Path(os.path.expandvars(folder)).expanduser()
    return pictures / "Overmark"


def options_from_dict(raw: Any) -> SnapOptions:
    """Build options from the parsed ``snap`` block; a bad value is logged and takes its default."""
    base = SnapOptions()
    if not isinstance(raw, dict):
        return base

    def checked(parse, key: str, default):
        if key not in raw:
            return default
        try:
            return parse(raw[key])
        except ValueError as exc:
            log.warning("⚠️ config: snap.%s=%r invalid (%s); using %r", key, raw[key], exc, default)
            return default

    def flag(key: str) -> bool:
        value = raw.get(key, getattr(base, key))
        if isinstance(value, bool):
            return value
        log.warning("⚠️ config: snap.%s=%r is not true or false; using the default", key, value)
        return getattr(base, key)

    folder = raw.get("folder", "")
    if not isinstance(folder, str):
        log.warning("⚠️ config: snap.folder=%r is not text; using the default", folder)
        folder = ""
    return SnapOptions(
        enabled=flag("enabled"),
        folder=folder.strip(),
        file_format=checked(parse_format, "file_format", base.file_format),
        jpeg_quality=checked(parse_quality, "jpeg_quality", base.jpeg_quality),
        copy_to_clipboard=flag("copy_to_clipboard"),
        copy_as_file=flag("copy_as_file"),
        file_prefix=checked(validate_prefix, "file_prefix", base.file_prefix),
        show_loupe=flag("show_loupe"),
        hold_to_capture=flag("hold_to_capture"),
    )


def options_to_dict(options: SnapOptions) -> dict[str, Any]:
    return {
        "enabled": options.enabled,
        "folder": options.folder,
        "file_format": options.file_format,
        "jpeg_quality": options.jpeg_quality,
        "copy_to_clipboard": options.copy_to_clipboard,
        "copy_as_file": options.copy_as_file,
        "file_prefix": options.file_prefix,
        "show_loupe": options.show_loupe,
        "hold_to_capture": options.hold_to_capture,
    }
