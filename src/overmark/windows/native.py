"""ctypes calls into user32, dwmapi, kernel32 and advapi32 for the window tools and the sweep.

All coordinates are physical desktop pixels: the app is per-monitor DPI aware, so Windows
reports and accepts other processes' window rectangles unscaled. Off Windows every call
returns a neutral value, so importing this module never fails.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import PureWindowsPath

from overmark.windows.layout import Rect

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TRANSPARENT = 0x00000020
WS_EX_APPWINDOW = 0x00040000
GW_OWNER = 4
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0004, 0x0010
SW_HIDE, SW_MAXIMIZE, SW_SHOWNOACTIVATE, SW_MINIMIZE, SW_SHOWNA, SW_RESTORE = 0, 3, 4, 6, 8, 9
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20  # the TOKEN_INFORMATION_CLASS value TokenElevation
MONITORINFOF_PRIMARY = 1
ERROR_ACCESS_DENIED = 5

# The WinEvent range a pin border follows: destroy, show, hide, reorder, location change.
EVENT_OBJECT_DESTROY = 0x8001
EVENT_OBJECT_HIDE = 0x8003
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_WINDOW = 0

# The desktop and the taskbar are windows too, but never ones to move.
SHELL_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})
# The desktop's icons are a list view inside the shell view, under Progman or one WorkerW.
DESKTOP_HOSTS = ("Progman", "WorkerW")
DESKTOP_VIEW_CLASS = "SHELLDLL_DefView"
DESKTOP_ICONS_CLASS = "SysListView32"


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


@dataclass(frozen=True)
class Screen:
    """One monitor: its whole area and the work area the taskbar leaves free."""

    area: Rect
    work: Rect
    primary: bool


_WINEVENTPROC = (
    ctypes.WINFUNCTYPE(
        None,
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.HWND,
        wintypes.LONG,
        wintypes.LONG,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    if IS_WINDOWS
    else None
)
_ENUMWINDOWSPROC = (
    ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if IS_WINDOWS else None
)
_MONITORENUMPROC = (
    ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )
    if IS_WINDOWS
    else None
)

if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _dwmapi = ctypes.WinDLL("dwmapi")
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetWindow.restype = wintypes.HWND
    _user32.IsWindow.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsZoomed.argtypes = [wintypes.HWND]
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.IsHungAppWindow.argtypes = [wintypes.HWND]
    _user32.FindWindowExW.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
    ]
    _user32.FindWindowExW.restype = wintypes.HWND
    _user32.EnumWindows.argtypes = [_ENUMWINDOWSPROC, wintypes.LPARAM]
    _user32.EnumDisplayMonitors.argtypes = [
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        _MONITORENUMPROC,
        wintypes.LPARAM,
    ]
    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
    _user32.SetWinEventHook.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HMODULE,
        _WINEVENTPROC,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    _user32.SetWinEventHook.restype = wintypes.HANDLE
    _user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    _user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    _user32.GetDpiForWindow.restype = wintypes.UINT
    _user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    _advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]


def _rect(raw: wintypes.RECT) -> Rect:
    return Rect(raw.left, raw.top, raw.right, raw.bottom)


def screens() -> list[Screen]:
    """Every monitor attached to the desktop, in the order Windows enumerates them."""
    if not IS_WINDOWS:
        return []
    found: list[Screen] = []

    def visit(monitor, _hdc, _rect_ptr, _data) -> bool:
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        if _user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            primary = bool(info.dwFlags & MONITORINFOF_PRIMARY)
            found.append(Screen(_rect(info.rcMonitor), _rect(info.rcWork), primary))
        return True

    _user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(visit), 0)
    return found


def is_window(hwnd: int) -> bool:
    return bool(IS_WINDOWS and hwnd and _user32.IsWindow(hwnd))


def window_rect(hwnd: int) -> Rect | None:
    """The rectangle ``SetWindowPos`` works in, invisible resize border included."""
    if not IS_WINDOWS:
        return None
    raw = wintypes.RECT()
    return _rect(raw) if _user32.GetWindowRect(hwnd, ctypes.byref(raw)) else None


def frame_rect(hwnd: int) -> Rect | None:
    """The window as drawn on screen, without the invisible border; the window rectangle when
    DWM cannot say."""
    if not IS_WINDOWS:
        return None
    raw = wintypes.RECT()
    if (
        _dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(raw), ctypes.sizeof(raw)
        )
        == 0
    ):
        return _rect(raw)
    return window_rect(hwnd)


def set_window_rect(hwnd: int, rect: Rect) -> int:
    """Move and size a window without activating it; 0, or the Windows error code."""
    if not IS_WINDOWS:
        return 0
    flags = SWP_NOZORDER | SWP_NOACTIVATE
    if _user32.SetWindowPos(hwnd, None, rect.left, rect.top, rect.width, rect.height, flags):
        return 0
    return ctypes.get_last_error() or -1


def set_topmost(hwnd: int, topmost: bool) -> int:
    """Put a window in the always-on-top band or take it out; 0, or the Windows error code."""
    if not IS_WINDOWS:
        return 0
    after = HWND_TOPMOST if topmost else HWND_NOTOPMOST
    if _user32.SetWindowPos(hwnd, after, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
        return 0
    return ctypes.get_last_error() or -1


def dpi_scale(hwnd: int) -> float:
    """The scale of the screen ``hwnd`` is on (1.0 at 100%), or 1.0 if Windows cannot say."""
    if not IS_WINDOWS:
        return 1.0
    dpi = _user32.GetDpiForWindow(hwnd)
    return dpi / 96 if dpi else 1.0


def is_topmost(hwnd: int) -> bool:
    if not IS_WINDOWS:
        return False
    return bool(_user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)


def is_minimized(hwnd: int) -> bool:
    return bool(IS_WINDOWS and _user32.IsIconic(hwnd))


def is_maximized(hwnd: int) -> bool:
    return bool(IS_WINDOWS and _user32.IsZoomed(hwnd))


def restore(hwnd: int) -> None:
    """Take a window out of the maximised or minimised state, so it can be placed."""
    if IS_WINDOWS:
        _user32.ShowWindow(hwnd, SW_RESTORE)


def maximize(hwnd: int) -> None:
    if IS_WINDOWS:
        _user32.ShowWindow(hwnd, SW_MAXIMIZE)


def minimize(hwnd: int) -> bool:
    """Minimise a window; whether it is minimised now."""
    if not IS_WINDOWS:
        return False
    _user32.ShowWindow(hwnd, SW_MINIMIZE)
    return is_minimized(hwnd)


def show_no_activate(hwnd: int) -> None:
    """Bring a minimised window back where it was, without taking the focus."""
    if IS_WINDOWS:
        _user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)


def is_hung(hwnd: int) -> bool:
    """A window whose program has not answered for a few seconds: a call into it could hang."""
    return bool(IS_WINDOWS and _user32.IsHungAppWindow(hwnd))


def desktop_icons() -> int:
    """The list view that draws the desktop icons, or 0 when no desktop is found."""
    if not IS_WINDOWS:
        return 0
    for host_class in DESKTOP_HOSTS:
        host = _user32.FindWindowExW(None, None, host_class, None)
        while host:
            view = _user32.FindWindowExW(host, None, DESKTOP_VIEW_CLASS, None)
            if view:
                icons = _user32.FindWindowExW(view, None, DESKTOP_ICONS_CLASS, None)
                return int(icons or 0)
            host = _user32.FindWindowExW(None, host, host_class, None)
    return 0


def is_visible(hwnd: int) -> bool:
    return bool(IS_WINDOWS and _user32.IsWindowVisible(hwnd))


def set_visible(hwnd: int, visible: bool) -> bool:
    """Show or hide a window without activating it; whether it is as asked now."""
    if not IS_WINDOWS:
        return False
    _user32.ShowWindow(hwnd, SW_SHOWNA if visible else SW_HIDE)
    return is_visible(hwnd) == visible


def title(hwnd: int) -> str:
    if not IS_WINDOWS:
        return ""
    length = _user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def class_name(hwnd: int) -> str:
    if not IS_WINDOWS:
        return ""
    buffer = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def thread_and_process(hwnd: int) -> tuple[int, int]:
    """The ids of the thread and the process that own ``hwnd``, or zeros."""
    if not IS_WINDOWS:
        return 0, 0
    pid = wintypes.DWORD()
    thread = _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(thread), int(pid.value)


def _open_process(pid: int) -> int:
    return int(_kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid) or 0)


def process_path(hwnd: int) -> str:
    """The full path of the program that owns ``hwnd``, or "" if unknown."""
    if not IS_WINDOWS:
        return ""
    handle = _open_process(thread_and_process(hwnd)[1])
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        _kernel32.CloseHandle(handle)


def process_name(hwnd: int) -> str:
    """The file name of the program that owns ``hwnd`` (``notepad.exe``), or "" if unknown."""
    path = process_path(hwnd)
    return PureWindowsPath(path).name if path else ""


def _token_elevated(process: int, denied: bool | None = None) -> bool | None:
    """Whether ``process``'s token is elevated; ``denied`` when Windows will not let this
    process read the token, and None when it fails any other way."""
    token = wintypes.HANDLE()
    if not _advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
        return denied if ctypes.get_last_error() == ERROR_ACCESS_DENIED else None
    try:
        value = wintypes.DWORD()
        size = wintypes.DWORD()
        ok = _advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)
        )
        return bool(value.value) if ok else None
    finally:
        _kernel32.CloseHandle(token)


def self_elevated() -> bool:
    """Whether this process runs as administrator (then no window is out of its reach)."""
    if not IS_WINDOWS:
        return False
    return bool(_token_elevated(_kernel32.GetCurrentProcess()))


def window_elevated(hwnd: int) -> bool | None:
    """Whether the program owning ``hwnd`` runs as administrator; None when it cannot be read.

    Windows refuses a normal process the token of an elevated one (access denied), so a denied
    token is the signature of an administrator's window, not an unknown."""
    if not IS_WINDOWS:
        return False
    handle = _open_process(thread_and_process(hwnd)[1])
    if not handle:
        return None
    try:
        return _token_elevated(handle, denied=True)
    finally:
        _kernel32.CloseHandle(handle)


def _cloaked(hwnd: int) -> bool:
    """A cloaked window is on another virtual desktop or a suspended app: present, unseen."""
    value = wintypes.DWORD()
    result = _dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)
    )
    return result == 0 and value.value != 0


def is_arrangeable(hwnd: int) -> bool:
    """A visible, titled application window of another process: one a person would move."""
    if not is_window(hwnd) or not _user32.IsWindowVisible(hwnd):
        return False
    if thread_and_process(hwnd)[1] == os.getpid() or class_name(hwnd) in SHELL_CLASSES:
        return False
    ex_style = _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    if ex_style & WS_EX_TOOLWINDOW:
        return False
    if _user32.GetWindow(hwnd, GW_OWNER) and not ex_style & WS_EX_APPWINDOW:
        return False
    return bool(title(hwnd)) and not _cloaked(hwnd)


def application_windows(include_minimized: bool = False) -> list[int]:
    """Every arrangeable window, front to back; minimised ones only when asked for."""
    if not IS_WINDOWS:
        return []
    found: list[int] = []

    def visit(hwnd, _data) -> bool:
        if is_arrangeable(hwnd) and (include_minimized or not _user32.IsIconic(hwnd)):
            found.append(int(hwnd))
        return True

    _user32.EnumWindows(_ENUMWINDOWSPROC(visit), 0)
    return found


def capture_hidden(hwnd: int) -> bool:
    """Whether the window asks Windows to keep it out of screen captures; False if unreadable."""
    if not IS_WINDOWS:
        return False
    value = wintypes.DWORD()
    ok = _user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(value))
    return bool(ok and value.value)


def visible_windows() -> list[int]:
    """Every window of another process a person can see, front to back, for picking a capture
    region: dialogs, menus and the taskbar count, the desktop and click-through overlays do not."""
    if not IS_WINDOWS:
        return []
    found: list[int] = []

    def visit(hwnd, _data) -> bool:
        if (
            _user32.IsWindowVisible(hwnd)
            and not _user32.IsIconic(hwnd)
            and thread_and_process(hwnd)[1] != os.getpid()
            and class_name(hwnd) not in DESKTOP_HOSTS
            and not _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT
            and not _cloaked(hwnd)
        ):
            found.append(int(hwnd))
        return True

    _user32.EnumWindows(_ENUMWINDOWSPROC(visit), 0)
    return found


class WindowWatch:
    """Calls ``on_event(hwnd, event)`` when one thread's top-level windows move, hide or close.

    A WinEvent hook, out of context, delivered through the calling thread's message loop (the
    Qt thread), filtered to the owning thread so the pointer's own moves never reach Python.
    """

    def __init__(self, hwnd: int, on_event: Callable[[int, int], None]) -> None:
        self._handle = 0
        self._proc = None
        if not IS_WINDOWS:
            return
        thread, pid = thread_and_process(hwnd)

        def callback(_hook, event, event_hwnd, id_object, id_child, _thread, _time) -> None:
            if id_object == OBJID_WINDOW and id_child == 0 and event_hwnd:
                on_event(int(event_hwnd), int(event))

        self._proc = _WINEVENTPROC(callback)  # kept on self: Windows calls it until unhooked
        self._handle = int(
            _user32.SetWinEventHook(
                EVENT_OBJECT_DESTROY,
                EVENT_OBJECT_LOCATIONCHANGE,
                None,
                self._proc,
                pid,
                thread,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS,
            )
            or 0
        )
        if not self._handle:
            log.warning(
                "⚠️ SetWinEventHook failed (error %d); the pin border will not follow",
                ctypes.get_last_error(),
            )

    @property
    def active(self) -> bool:
        return bool(self._handle)

    def close(self) -> None:
        if self._handle:
            _user32.UnhookWinEvent(self._handle)
            self._handle = 0
