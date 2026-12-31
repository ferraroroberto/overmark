"""``python -m overmark`` starts the tray app."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from importlib import import_module

_ERROR_ICON = 0x10  # MB_ICONERROR
FIX = (
    "Its packages do not match its code. Run `python -m pip install -r requirements.txt` in its "
    "folder with its .venv Python, then start it again."
)


def _show(message: str) -> None:
    """Say it where it is seen: the tray runs under pythonw, which has no console."""
    if sys.stderr:
        sys.stderr.write(message + "\n")
    elif sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, message, "Overmark", _ERROR_ICON)


def start(show: Callable[[str], None] = _show) -> int:
    """Run the app; new code on old packages ends here with the reason and the fix."""
    try:
        import_module("src")  # puts the shared helpers on the path the next line reads through
        import_module("fleet_helpers.web_components").static_root()
    except (ImportError, RuntimeError) as exc:
        show(f"Overmark cannot start: {exc}\n\n{FIX}")
        return 1
    return import_module("overmark.app").main()


if __name__ == "__main__":
    raise SystemExit(start())
