"""Window-tool settings: the ``windows`` block of ``config.json``, validated key by key."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

# The grid hotkey steps a window through the cells of a columns x rows grid.
GRID_COLUMN_CHOICES = (2, 3, 4)
GRID_ROW_CHOICES = (1, 2, 3)


@dataclass
class WindowOptions:
    enabled: bool = True
    # A coloured ring around each pinned window, hidden from screen capture.
    pin_border: bool = True
    grid_columns: int = 2
    grid_rows: int = 2


def parse_grid_columns(value: Any) -> int:
    if isinstance(value, bool) or value not in GRID_COLUMN_CHOICES:
        raise ValueError(f"grid columns must be one of {GRID_COLUMN_CHOICES}, got {value!r}")
    return int(value)


def parse_grid_rows(value: Any) -> int:
    if isinstance(value, bool) or value not in GRID_ROW_CHOICES:
        raise ValueError(f"grid rows must be one of {GRID_ROW_CHOICES}, got {value!r}")
    return int(value)


def options_from_dict(raw: Any) -> WindowOptions:
    """Build options from the parsed ``windows`` block; a bad value is logged and takes its
    default."""
    base = WindowOptions()
    if not isinstance(raw, dict):
        return base

    def checked(parse, key: str, default):
        if key not in raw:
            return default
        try:
            return parse(raw[key])
        except ValueError as exc:
            log.warning(
                "⚠️ config: windows.%s=%r invalid (%s); using %r", key, raw[key], exc, default
            )
            return default

    def flag(key: str) -> bool:
        value = raw.get(key, getattr(base, key))
        if isinstance(value, bool):
            return value
        log.warning("⚠️ config: windows.%s=%r is not true or false; using the default", key, value)
        return getattr(base, key)

    return WindowOptions(
        enabled=flag("enabled"),
        pin_border=flag("pin_border"),
        grid_columns=checked(parse_grid_columns, "grid_columns", base.grid_columns),
        grid_rows=checked(parse_grid_rows, "grid_rows", base.grid_rows),
    )


def options_to_dict(options: WindowOptions) -> dict[str, Any]:
    return {
        "enabled": options.enabled,
        "pin_border": options.pin_border,
        "grid_columns": options.grid_columns,
        "grid_rows": options.grid_rows,
    }
