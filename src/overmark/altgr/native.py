"""Reads what AltGr types on every installed keyboard layout (ctypes into user32).

Off Windows the table is empty, so importing this module never fails.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from overmark.altgr.collision import AltGrTable

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

VK_SHIFT, VK_CONTROL, VK_MENU, VK_LCONTROL, VK_RMENU = 0x10, 0x11, 0x12, 0xA2, 0xA5
KEY_DOWN = 0x80
MAPVK_VK_TO_VSC = 0
# ToUnicodeEx leaves the keyboard state (a half-typed accent) as it found it.
KEEP_KEYBOARD_STATE = 0x4
# The keys a global hotkey can be that also type: the digits, the letters and Space.
TYPING_KEYS = (*range(0x30, 0x3A), *range(0x41, 0x5B), 0x20)
CHARS = 8

if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.c_void_p]
    _user32.GetKeyboardLayoutList.restype = ctypes.c_int
    _user32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
    _user32.MapVirtualKeyExW.restype = wintypes.UINT
    _user32.ToUnicodeEx.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_int,
        wintypes.UINT,
        ctypes.c_void_p,
    ]
    _user32.ToUnicodeEx.restype = ctypes.c_int


def _installed_layouts() -> list[int]:
    count = _user32.GetKeyboardLayoutList(0, None)
    if count <= 0:
        return []
    handles = (ctypes.c_void_p * count)()
    got = _user32.GetKeyboardLayoutList(count, handles)
    return [handle or 0 for handle in handles[:got]]


def _typed(layout: int, vk: int, shift: bool) -> str:
    """The character Ctrl+Alt (AltGr) plus ``vk`` types on ``layout``: empty when it types none.

    A dead key (an accent that waits for the next letter) answers negative and counts: it is
    just as lost to the hotkey. Control codes are what Ctrl alone makes, not AltGr.
    """
    state = (ctypes.c_ubyte * 256)()
    for held in (VK_CONTROL, VK_MENU, VK_LCONTROL, VK_RMENU):
        state[held] = KEY_DOWN
    if shift:
        state[VK_SHIFT] = KEY_DOWN
    scan = _user32.MapVirtualKeyExW(vk, MAPVK_VK_TO_VSC, layout)
    out = ctypes.create_unicode_buffer(CHARS)
    count = _user32.ToUnicodeEx(vk, scan, state, out, CHARS, KEEP_KEYBOARD_STATE, layout)
    text = out.value[: abs(count)] if count else ""
    return text if text and text.isprintable() else ""


def altgr_table() -> AltGrTable:
    """What AltGr types on each installed layout; empty when the layouts cannot be read."""
    if not IS_WINDOWS:
        return {}
    try:
        table: AltGrTable = {}
        for layout in _installed_layouts():
            keys = {
                (vk, shift): typed
                for vk in TYPING_KEYS
                for shift in (False, True)
                if (typed := _typed(layout, vk, shift))
            }
            if keys:
                table[format(layout & 0xFFFFFFFF, "08x")] = keys
        return table
    except OSError as exc:
        log.warning("⚠️ could not read the keyboard layouts: %s", exc)
        return {}
