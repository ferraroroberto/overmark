"""Put a capture, and optionally its saved file, on the Windows clipboard (ctypes only).

One clipboard open writes every format and each app takes the one it understands:
``PNG`` keeps mail clients showing the image inline (offered only a DIB and a file they
attach the file), ``CF_DIB`` serves older apps, and ``CF_HDROP`` with a copy drop effect
lets File Explorer paste a copy of the saved file.
"""

from __future__ import annotations

import ctypes
import logging
import os
import struct
import time
from ctypes import wintypes
from pathlib import Path

from overmark.system.win32 import IS_WINDOWS

log = logging.getLogger(__name__)

CF_DIB = 8
CF_HDROP = 15
PNG_FORMAT = "PNG"
DROP_EFFECT_FORMAT = "Preferred DropEffect"
DROPEFFECT_COPY = 1
GMEM_MOVEABLE = 0x0002
BMP_FILE_HEADER = 14  # a .bmp file's own header, which a DIB does not carry
DROPFILES_HEADER = 20
# Another app may hold the clipboard open for a moment; a few short retries ride that out.
CLIPBOARD_ATTEMPTS = 5
CLIPBOARD_RETRY_S = 0.02

if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    _user32.SetClipboardData.restype = wintypes.HANDLE
    _user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    _user32.RegisterClipboardFormatW.restype = wintypes.UINT
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    _kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]


def file_drop(file: Path) -> bytes:
    """A ``DROPFILES`` block naming one file: list offset, drop point, non-client and wide
    flags, then the double-null-terminated UTF-16 list."""
    header = struct.pack("<IiiII", DROPFILES_HEADER, 0, 0, 0, 1)
    return header + (os.path.abspath(file) + "\0\0").encode("utf-16-le")


def dib_from_bmp(bmp: bytes) -> bytes:
    """A ``CF_DIB`` payload: a .bmp file without its 14-byte file header."""
    if bmp[:2] != b"BM":
        raise ValueError("not a BMP file")
    return bmp[BMP_FILE_HEADER:]


def _put(format_id: int, data: bytes) -> None:
    handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise OSError("GlobalAlloc failed")
    pointer = _kernel32.GlobalLock(handle)
    ctypes.memmove(pointer, data, len(data))
    _kernel32.GlobalUnlock(handle)
    if not _user32.SetClipboardData(format_id, handle):
        _kernel32.GlobalFree(handle)  # the clipboard owns the memory only once it accepts it
        raise OSError(f"SetClipboardData({format_id}) failed (error {ctypes.get_last_error()})")


def copy_image(png: bytes, dib: bytes, file: Path | None = None) -> bool:
    """Put the image (and ``file``, when given) on the clipboard; False when another app kept
    it open through every attempt or Windows refused a format."""
    if not IS_WINDOWS:
        return False
    for _ in range(CLIPBOARD_ATTEMPTS):
        if _user32.OpenClipboard(None):
            break
        time.sleep(CLIPBOARD_RETRY_S)
    else:
        return False
    try:
        _user32.EmptyClipboard()
        _put(_user32.RegisterClipboardFormatW(PNG_FORMAT), png)
        _put(CF_DIB, dib)
        if file is not None:
            _put(CF_HDROP, file_drop(file))
            effect = _user32.RegisterClipboardFormatW(DROP_EFFECT_FORMAT)
            _put(effect, struct.pack("<I", DROPEFFECT_COPY))
        return True
    except OSError as exc:
        log.warning("⚠️ snap: clipboard write failed: %s", exc)
        return False
    finally:
        _user32.CloseClipboard()
