"""Key combos: normalising, the in-draw key map, and parsing the global hotkey.

Combos are lowercase strings such as ``"ctrl+z"`` or ``"e"``, modifiers in a fixed
order, so a binding written by hand in ``config.json`` compares equal to one built
from a key event.
"""

from __future__ import annotations

import logging

from overmark.system import win32

log = logging.getLogger(__name__)

MODIFIER_ORDER = ("ctrl", "alt", "shift", "win")
_ALIASES = {
    "control": "ctrl",
    "escape": "esc",
    "meta": "win",
    "super": "win",
    "cmd": "win",
    "return": "enter",
}

# Keys used only while drawing, when the overlay has keyboard focus. Letters avoid
# the slideshow keys (arrows, space, page up/down, b/w) so muscle memory is safe.
DEFAULT_KEYS: dict[str, str] = {
    "pen": "p",
    "highlighter": "h",
    "eraser": "r",
    "arrow": "a",
    "text": "t",
    "laser": "l",
    "undo": "ctrl+z",
    "clear": "e",
    "pin": "f",
    "hide": "v",
    "cheat_sheet": "?",
    "exit": "esc",
    **{f"preset_{n}": str(n) for n in range(1, 8)},
}

ACTION_LABELS: dict[str, str] = {
    "pen": "Pen",
    "highlighter": "Highlighter",
    "eraser": "Eraser (drag over ink)",
    "arrow": "Arrow",
    "text": "Text label (click, type, Enter)",
    "laser": "Laser (hold)",
    "undo": "Undo",
    "clear": "Clear all ink",
    "pin": "Pin ink (stop fading)",
    "hide": "Hide / show ink (keeps it)",
    "cheat_sheet": "This cheat-sheet",
    "exit": "Stop drawing (again: clear)",
    **{f"preset_{n}": f"Preset {n}" for n in range(1, 8)},
}

# RegisterHotKey modifier flags.
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
_MOD_FLAGS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}


def combo_label(combo: str) -> str:
    """A combo as a person reads it: ``"ctrl+shift+a"`` is ``"Ctrl+Shift+A"``."""
    return "+".join(part.capitalize() for part in combo.split("+"))


def normalize_combo(text: str) -> str:
    """Return ``text`` as a canonical combo; raise ``ValueError`` if it is not one key."""
    parts = [p.strip().lower() for p in text.replace(" ", "").split("+")]
    # "ctrl++" means ctrl and the plus key: an empty part after a separator is "+".
    if text.endswith("++"):
        parts = parts[:-2] + ["+"]
    parts = [_ALIASES.get(p, p) for p in parts if p]
    mods = sorted({p for p in parts if p in MODIFIER_ORDER}, key=MODIFIER_ORDER.index)
    keys = [p for p in parts if p not in MODIFIER_ORDER]
    if len(keys) != 1:
        raise ValueError(f"expected exactly one non-modifier key in {text!r}")
    return "+".join([*mods, keys[0]])


class KeyMap:
    """Reverse lookup from a combo to the action bound to it."""

    def __init__(self, bindings: dict[str, str]) -> None:
        self.bindings = dict(bindings)
        self._by_combo: dict[str, str] = {}
        for action, combo in bindings.items():
            key = normalize_combo(combo)
            if key in self._by_combo:
                log.warning(
                    "⚠️ key %r bound to both %s and %s; keeping %s",
                    key,
                    self._by_combo[key],
                    action,
                    self._by_combo[key],
                )
                continue
            self._by_combo[key] = action

    def action_for(self, combo: str) -> str | None:
        try:
            return self._by_combo.get(normalize_combo(combo))
        except ValueError:
            return None


def hotkey_clashes(hotkeys: dict[str, str], draw_keys: dict[str, str]) -> list[str]:
    """Messages for global hotkeys that share a combo, or that take a key used while drawing.

    ``hotkeys`` maps a label (``"Draw"``) to its combo; ``draw_keys`` is the in-draw key
    map. A global hotkey wins over the overlay, so a shared combo silently disables one.
    """
    problems = []
    # Keyed by the registered key where the combo parses, so two names the active layout puts on
    # one key (AZERTY's M sits where ``semicolon`` is) clash the way RegisterHotKey sees them.
    seen: dict[tuple[int, int] | str, str] = {}
    in_draw = {}
    for action, combo in draw_keys.items():
        try:
            in_draw[normalize_combo(combo)] = action
        except ValueError:
            continue
    for label, combo in hotkeys.items():
        try:
            key = normalize_combo(combo)
        except ValueError:
            continue  # validity is reported by parse_hotkey, not here
        try:
            registered: tuple[int, int] | str = parse_hotkey(key)
        except ValueError:
            registered = key
        if registered in seen:
            problems.append(f"{seen[registered]} and {label} both use {key.upper()}")
        else:
            seen[registered] = label
        if key in in_draw:
            action = ACTION_LABELS.get(in_draw[key], in_draw[key])
            problems.append(f"{label} uses {key.upper()}, the in-draw key for {action}")
    return problems


# Every key a global hotkey can sit on besides letters, digits and F1 to F24, by the name a combo
# spells it with, to its virtual key. The punctuation keys are named after the physical key (the
# browser's ``KeyboardEvent.code`` in lower case), so a combo means the same key on every keyboard
# layout: ``backquote`` is the key left of 1, which types ``º`` on a Spanish keyboard. Their values
# here are the US layout's; ``_virtual_key`` asks the active layout first (``PHYSICAL_SCAN_CODES``).
NAMED_KEYS: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "contextmenu": 0x5D,
    "numpadmultiply": 0x6A,
    "numpadadd": 0x6B,
    "numpadsubtract": 0x6D,
    "numpaddecimal": 0x6E,
    "numpaddivide": 0x6F,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "semicolon": 0xBA,
    "equal": 0xBB,
    "comma": 0xBC,
    "minus": 0xBD,
    "period": 0xBE,
    "slash": 0xBF,
    "backquote": 0xC0,
    "bracketleft": 0xDB,
    "backslash": 0xDC,
    "bracketright": 0xDD,
    "quote": 0xDE,
    "intlbackslash": 0xE2,  # the extra key beside the left Shift on a 102-key keyboard
    **{f"numpad{n}": 0x60 + n for n in range(10)},
}


# The punctuation keys' scan codes, which name the physical key on every layout. Windows gives a
# punctuation key a different virtual key per layout (the key left of 1 is VK_OEM_3 on US and
# VK_OEM_5 on Spanish), so these are resolved through the active layout when a hotkey is parsed.
PHYSICAL_SCAN_CODES: dict[str, int] = {
    "backquote": 0x29,
    "minus": 0x0C,
    "equal": 0x0D,
    "bracketleft": 0x1A,
    "bracketright": 0x1B,
    "backslash": 0x2B,
    "semicolon": 0x27,
    "quote": 0x28,
    "comma": 0x33,
    "period": 0x34,
    "slash": 0x35,
    "intlbackslash": 0x56,
}


def _virtual_key(key: str) -> int | None:
    scan = PHYSICAL_SCAN_CODES.get(key)
    if scan is not None:
        # No active layout, or one with no key there: fall back to the US virtual key.
        return win32.layout_virtual_key(scan) or NAMED_KEYS[key]
    if len(key) == 1 and key.isascii() and key.isalnum():
        return ord(key.upper())
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return 0x70 + int(key[1:]) - 1  # VK_F1 .. VK_F24 are contiguous
    return NAMED_KEYS.get(key)


def parse_hotkey(text: str) -> tuple[int, int]:
    """Parse a global hotkey into ``(modifier_flags, virtual_key)`` for RegisterHotKey.

    A punctuation key's virtual key is the one the calling thread's keyboard layout gives it.

    A global hotkey needs ctrl, alt or win: a bare letter would swallow typing in
    every other application.
    """
    combo = normalize_combo(text)
    *mods, key = combo.split("+")
    if not {"ctrl", "alt", "win"} & set(mods):
        raise ValueError("a global hotkey needs ctrl, alt or win")
    vk = _virtual_key(key)
    if vk is None:
        raise ValueError(f"unsupported key {key!r} for a global hotkey")
    flags = 0
    for mod in mods:
        flags |= _MOD_FLAGS[mod]
    return flags, vk
