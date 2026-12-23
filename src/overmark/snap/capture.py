"""Grab the whole virtual screen in physical pixels through GDI (ctypes, no extra package).

The process is per-monitor DPI aware, so the virtual-screen metrics and the copy are
physical pixels on every monitor, scaled or not. A window marked excluded from capture
(the toolbar, the recording chip) is left out of the copy by Windows itself.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

from overmark.snap.geometry import Rect
from overmark.system.win32 import IS_WINDOWS

log = logging.getLogger(__name__)

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79
SRCCOPY = 0x00CC0020
# Includes layered windows (the ink overlays) in the copy; without it they are skipped.
CAPTUREBLT = 0x40000000
BI_RGB = 0
DIB_RGB_COLORS = 0


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.BitBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
    ]  # fmt: skip
    _gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
        ctypes.c_void_p, ctypes.POINTER(_BitmapInfoHeader), wintypes.UINT,
    ]  # fmt: skip
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]


def virtual_screen() -> Rect:
    """The bounding rectangle of every monitor, in physical desktop pixels."""
    if not IS_WINDOWS:
        return Rect(0, 0, 0, 0)
    metric = _user32.GetSystemMetrics
    left, top = metric(SM_XVIRTUALSCREEN), metric(SM_YVIRTUALSCREEN)
    return Rect(left, top, left + metric(SM_CXVIRTUALSCREEN), top + metric(SM_CYVIRTUALSCREEN))


def grab(area: Rect) -> bytearray:
    """``area`` of the screen as top-down 32-bit BGRX rows; raise ``OSError`` if Windows refuses."""
    if not IS_WINDOWS:
        raise OSError("screen capture needs Windows")
    screen_dc = _user32.GetDC(None)
    if not screen_dc:
        raise OSError("GetDC failed")
    memory_dc = _gdi32.CreateCompatibleDC(screen_dc)
    bitmap = _gdi32.CreateCompatibleBitmap(screen_dc, area.width, area.height)
    try:
        if not memory_dc or not bitmap:
            raise OSError(f"no {area.width}x{area.height} bitmap (error {ctypes.get_last_error()})")
        previous = _gdi32.SelectObject(memory_dc, bitmap)
        copied = _gdi32.BitBlt(
            memory_dc, 0, 0, area.width, area.height,
            screen_dc, area.left, area.top, SRCCOPY | CAPTUREBLT,
        )  # fmt: skip
        _gdi32.SelectObject(memory_dc, previous)
        if not copied:
            raise OSError(f"BitBlt failed (error {ctypes.get_last_error()})")
        header = _BitmapInfoHeader(
            biSize=ctypes.sizeof(_BitmapInfoHeader),
            biWidth=area.width,
            biHeight=-area.height,  # negative: rows top-down, as QImage expects
            biPlanes=1,
            biBitCount=32,
            biCompression=BI_RGB,
        )
        bits = bytearray(area.width * area.height * 4)
        buffer = (ctypes.c_char * len(bits)).from_buffer(bits)
        rows = _gdi32.GetDIBits(
            memory_dc, bitmap, 0, area.height, buffer, ctypes.byref(header), DIB_RGB_COLORS
        )
        del buffer  # release the export so the bytearray can be resized or freed later
        if rows != area.height:
            raise OSError(f"GetDIBits copied {rows} of {area.height} rows")
        return bits
    finally:
        if bitmap:
            _gdi32.DeleteObject(bitmap)
        if memory_dc:
            _gdi32.DeleteDC(memory_dc)
        _user32.ReleaseDC(None, screen_dc)
