"""Which Ctrl+Alt hotkeys are characters on a keyboard layout.

Windows reports AltGr as Ctrl+Alt, so a global Ctrl+Alt+2 on a layout where AltGr+2 types ``@``
takes that character from every application. The layouts come in as a table (``native.py`` reads
the installed ones), so every rule here is unit-tested with an invented one.
"""

from __future__ import annotations

from collections.abc import Iterable

from overmark.settings.keymap import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    combo_label,
    normalize_combo,
    parse_hotkey,
)

# Layout id to the character AltGr types on each key: (virtual key, Shift held) to the character.
# A key that types nothing under AltGr is absent.
AltGrTable = dict[str, dict[tuple[int, bool], str]]


def altgr_character(combo: str, table: AltGrTable) -> str | None:
    """The character ``combo`` types on one of the table's layouts, or none.

    Only Ctrl+Alt, with or without Shift, is AltGr; any other modifier set is never a character.
    """
    try:
        flags, vk = parse_hotkey(combo)
    except ValueError:
        return None
    if flags & ~MOD_SHIFT != MOD_CONTROL | MOD_ALT:
        return None
    shift = bool(flags & MOD_SHIFT)
    for keys in table.values():
        character = keys.get((vk, shift))
        if character:
            return character
    return None


def altgr_message(combo: str, table: AltGrTable) -> str | None:
    """Why ``combo`` cannot be a global hotkey on this keyboard, or none when it can."""
    character = altgr_character(combo, table)
    if character is None:
        return None
    return f"{combo_label(normalize_combo(combo))} types {character} on this keyboard; pick another"


def blocked_combos(combos: Iterable[str], table: AltGrTable) -> dict[str, str]:
    """Normalised combo to its message, for each of ``combos`` that is an AltGr character."""
    blocked = {}
    for combo in combos:
        message = altgr_message(combo, table) if combo else None
        if message:
            blocked[normalize_combo(combo)] = message
    return blocked
