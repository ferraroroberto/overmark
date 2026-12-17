"""ctypes calls into user32 for display profiles: read the connected screens, change their modes.

``QueryDisplayConfig`` names each monitor Windows can drive, and the GDI device of those that
are on; the EDID under the monitor's registry key gives its fingerprint;
``SetDisplayConfig`` switches monitors on and off; ``EnumDisplaySettingsEx`` reads a mode and
``ChangeDisplaySettingsEx`` sets one. None of these needs administrator rights. Off
Windows every call returns a neutral value, so importing this module never fails.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from overmark.displays.profiles import (
    Connected,
    Present,
    Screen,
    assign_sources,
    device_path_parts,
    parse_edid,
)

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

QDC_ALL_PATHS = 0x1
QDC_ONLY_ACTIVE_PATHS = 0x2
DISPLAYCONFIG_PATH_ACTIVE = 0x1
PATH_MODE_IDX_INVALID = 0xFFFFFFFF
SDC_TOPOLOGY_SUPPLIED = 0x10
SDC_APPLY = 0x80
SDC_ALLOW_PATH_ORDER_CHANGES = 0x2000
DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME = 1
DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME = 2
ERROR_SUCCESS = 0
ERROR_INSUFFICIENT_BUFFER = 122
QUERY_ATTEMPTS = 3  # the path count can grow between sizing the buffers and filling them
MODE_INFO_BYTES = 64  # sizeof(DISPLAYCONFIG_MODE_INFO); only its count is used here
ENUM_CURRENT_SETTINGS = -1
DM_POSITION = 0x00000020
DM_DISPLAYORIENTATION = 0x00000080
DM_PELSWIDTH = 0x00080000
DM_PELSHEIGHT = 0x00100000
DM_DISPLAYFREQUENCY = 0x00400000
CDS_UPDATEREGISTRY = 0x00000001
CDS_SET_PRIMARY = 0x00000010
CDS_NORESET = 0x10000000
DISP_CHANGE_SUCCESSFUL = 0
DISP_CHANGE_RESTART = 1
SM_REMOTESESSION = 0x1000
# What each ChangeDisplaySettingsEx result means, for a notice.
DISP_CHANGE_TEXT = {
    DISP_CHANGE_RESTART: "Windows needs a restart for this mode",
    -1: "the display driver failed the mode",
    -2: "the mode is not supported",
    -3: "Windows could not save the settings",
    -4: "the request was malformed",
    -5: "the request was malformed",
    -6: "the screens cannot be arranged that way",
}
# What each SetDisplayConfig error means, for a notice.
SDC_ERROR_TEXT = {
    5: "access was denied (display changes need the signed-in console session)",
    31: "the graphics driver would not run that combination of screens",
    50: "the graphics driver does not support that arrangement",
    87: "Windows rejected the screen arrangement",
    1610: "the display configuration is not available",
}
ENUM_DISPLAY_KEY = r"SYSTEM\CurrentControlSet\Enum\DISPLAY"


class _Luid(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _Rational(ctypes.Structure):
    _fields_ = [("Numerator", ctypes.c_uint32), ("Denominator", ctypes.c_uint32)]


class _PathSource(ctypes.Structure):
    _fields_ = [
        ("adapterId", _Luid),
        ("id", ctypes.c_uint32),
        ("modeInfoIdx", ctypes.c_uint32),
        ("statusFlags", ctypes.c_uint32),
    ]


class _PathTarget(ctypes.Structure):
    _fields_ = [
        ("adapterId", _Luid),
        ("id", ctypes.c_uint32),
        ("modeInfoIdx", ctypes.c_uint32),
        ("outputTechnology", ctypes.c_uint32),
        ("rotation", ctypes.c_uint32),
        ("scaling", ctypes.c_uint32),
        ("refreshRate", _Rational),
        ("scanLineOrdering", ctypes.c_uint32),
        ("targetAvailable", wintypes.BOOL),
        ("statusFlags", ctypes.c_uint32),
    ]


class _PathInfo(ctypes.Structure):
    _fields_ = [
        ("sourceInfo", _PathSource),
        ("targetInfo", _PathTarget),
        ("flags", ctypes.c_uint32),
    ]


class _InfoHeader(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("size", ctypes.c_uint32),
        ("adapterId", _Luid),
        ("id", ctypes.c_uint32),
    ]


class _SourceName(ctypes.Structure):
    _fields_ = [("header", _InfoHeader), ("viewGdiDeviceName", ctypes.c_wchar * 32)]


class _TargetName(ctypes.Structure):
    _fields_ = [
        ("header", _InfoHeader),
        ("flags", ctypes.c_uint32),
        ("outputTechnology", ctypes.c_uint32),
        ("edidManufactureId", ctypes.c_uint16),
        ("edidProductCodeId", ctypes.c_uint16),
        ("connectorInstance", ctypes.c_uint32),
        ("monitorFriendlyDeviceName", ctypes.c_wchar * 64),
        ("monitorDevicePath", ctypes.c_wchar * 128),
    ]


class _DevMode(ctypes.Structure):
    """DEVMODEW with the display members of its unions."""

    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPosition", wintypes.POINTL),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


if IS_WINDOWS:
    import winreg

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.GetDisplayConfigBufferSizes.argtypes = [
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
    ]
    _user32.GetDisplayConfigBufferSizes.restype = wintypes.LONG
    _user32.QueryDisplayConfig.argtypes = [
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(_PathInfo),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    _user32.QueryDisplayConfig.restype = wintypes.LONG
    _user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.POINTER(_InfoHeader)]
    _user32.DisplayConfigGetDeviceInfo.restype = wintypes.LONG
    _user32.SetDisplayConfig.argtypes = [
        ctypes.c_uint32,
        ctypes.POINTER(_PathInfo),
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    _user32.SetDisplayConfig.restype = wintypes.LONG
    _user32.EnumDisplaySettingsExW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(_DevMode),
        wintypes.DWORD,
    ]
    _user32.EnumDisplaySettingsExW.restype = wintypes.BOOL
    _user32.ChangeDisplaySettingsExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.POINTER(_DevMode),
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    _user32.ChangeDisplaySettingsExW.restype = wintypes.LONG
    _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _user32.GetSystemMetrics.restype = ctypes.c_int


def remote_session() -> bool:
    """True inside a Remote Desktop session, where Windows refuses display changes."""
    return IS_WINDOWS and bool(_user32.GetSystemMetrics(SM_REMOTESESSION))


def _paths(scope: int) -> list[_PathInfo]:
    """The display paths of ``scope``: the active ones, or every one Windows knows."""
    for _ in range(QUERY_ATTEMPTS):
        paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
        error = _user32.GetDisplayConfigBufferSizes(scope, ctypes.byref(paths), ctypes.byref(modes))
        if error != ERROR_SUCCESS:
            log.warning("⚠️ GetDisplayConfigBufferSizes failed (error %d)", error)
            return []
        path_array = (_PathInfo * paths.value)()
        mode_buffer = ctypes.create_string_buffer(MODE_INFO_BYTES * max(modes.value, 1))
        error = _user32.QueryDisplayConfig(
            scope,
            ctypes.byref(paths),
            path_array,
            ctypes.byref(modes),
            mode_buffer,
            None,
        )
        if error == ERROR_SUCCESS:
            return list(path_array[: paths.value])
        if error != ERROR_INSUFFICIENT_BUFFER:
            log.warning("⚠️ QueryDisplayConfig failed (error %d)", error)
            return []
    log.warning("⚠️ QueryDisplayConfig kept changing size; screens not read")
    return []


def _device_info(info: ctypes.Structure, kind: int, adapter: _Luid, target_id: int) -> bool:
    info.header.type = kind
    info.header.size = ctypes.sizeof(info)
    info.header.adapterId = adapter
    info.header.id = target_id
    error = _user32.DisplayConfigGetDeviceInfo(ctypes.byref(info.header))
    if error != ERROR_SUCCESS:
        log.warning("⚠️ DisplayConfigGetDeviceInfo(%d) failed (error %d)", kind, error)
    return error == ERROR_SUCCESS


def _edid(device_path: str) -> bytes | None:
    """The monitor's EDID from its registry key (readable without administrator rights)."""
    parts = device_path_parts(device_path)
    if parts is None:
        return None
    key = rf"{ENUM_DISPLAY_KEY}\{parts[0]}\{parts[1]}\Device Parameters"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            value, _kind = winreg.QueryValueEx(handle, "EDID")
    except OSError as exc:
        log.info("ℹ️ no EDID for a monitor (%s); it is known by its model id only", exc)
        return None
    return bytes(value) if isinstance(value, bytes | bytearray) else None


def _identity(target: _TargetName) -> tuple[str, str]:
    """Fingerprint and name: the EDID's when readable, else the device path's model id."""
    path = target.monitorDevicePath
    friendly = target.monitorFriendlyDeviceName.strip()
    edid = _edid(path)
    parsed = parse_edid(edid) if edid else None
    if parsed:
        fingerprint, model = parsed
        return fingerprint, friendly or model or fingerprint
    parts = device_path_parts(path)
    model_id = (
        parts[0] if parts else f"{target.edidManufactureId:04X}{target.edidProductCodeId:04X}"
    )
    return model_id, friendly or model_id


def _current_mode(device: str) -> _DevMode | None:
    mode = _DevMode()
    mode.dmSize = ctypes.sizeof(_DevMode)
    if not _user32.EnumDisplaySettingsExW(device, ENUM_CURRENT_SETTINGS, ctypes.byref(mode), 0):
        log.warning("⚠️ could not read the mode of %s", device)
        return None
    return mode


def _target_key(path: _PathInfo) -> str:
    adapter = path.targetInfo.adapterId
    return f"{adapter.HighPart:x}.{adapter.LowPart:x}.{path.targetInfo.id}"


def present() -> list[Present]:
    """Every monitor Windows can drive, switched on or not, with its device and mode when on."""
    if not IS_WINDOWS:
        return []
    chosen: dict[str, _PathInfo] = {}
    for path in _paths(QDC_ALL_PATHS):
        on = bool(path.flags & DISPLAYCONFIG_PATH_ACTIVE)
        if path.targetInfo.targetAvailable or on:
            key = _target_key(path)
            if on or key not in chosen:  # a monitor that is on is described by its live path
                chosen[key] = path
    result = []
    for key, path in chosen.items():
        target = _TargetName()
        if not _device_info(
            target,
            DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME,
            path.targetInfo.adapterId,
            path.targetInfo.id,
        ):
            continue
        fingerprint, name = _identity(target)
        result.append(Present(key, fingerprint, name, _live(path, fingerprint, name)))
    return result


def _live(path: _PathInfo, fingerprint: str, name: str) -> Connected | None:
    """The device and mode of a monitor that is on; None for one that is off."""
    if not path.flags & DISPLAYCONFIG_PATH_ACTIVE:
        return None
    source = _SourceName()
    if not _device_info(
        source,
        DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME,
        path.sourceInfo.adapterId,
        path.sourceInfo.id,
    ):
        return None
    device = source.viewGdiDeviceName
    mode = _current_mode(device)
    if mode is None:
        return None
    return Connected(
        device,
        Screen(
            fingerprint=fingerprint,
            name=name,
            x=mode.dmPosition.x,
            y=mode.dmPosition.y,
            width=mode.dmPelsWidth,
            height=mode.dmPelsHeight,
            refresh_hz=mode.dmDisplayFrequency,
            orientation=mode.dmDisplayOrientation * 90,
            primary=mode.dmPosition.x == 0 and mode.dmPosition.y == 0,
        ),
    )


def connected() -> list[Connected]:
    """Every monitor that is on, with its device, fingerprint, name and current mode."""
    seen: set[str] = set()
    result = []
    for item in present():
        if item.active is not None and item.active.device not in seen:
            seen.add(item.active.device)  # a duplicated (mirrored) screen: the source is set once
            result.append(item.active)
    return result


def set_topology(keys: list[str]) -> str | None:
    """Switch exactly the monitors ``keys`` name on and every other one off; the reason when
    Windows refuses, else None. Modes and positions are set afterwards, by ``apply``."""
    if not IS_WINDOWS:
        return "Display profiles need Windows."
    paths = _paths(QDC_ALL_PATHS)
    if not paths:
        return "Windows would not list the screens."
    allowed: dict[str, set[int]] = {}
    current: dict[str, int] = {}
    for path in paths:
        key = _target_key(path)
        if path.targetInfo.targetAvailable:
            allowed.setdefault(key, set()).add(path.sourceInfo.id)
        if path.flags & DISPLAYCONFIG_PATH_ACTIVE:
            current[key] = path.sourceInfo.id
    lost = [key for key in keys if key not in allowed]
    if lost:
        return "A screen of the profile was unplugged while it was being applied."
    sources = assign_sources([(key, current.get(key)) for key in keys], allowed)
    if sources is None:
        return "Windows has too few video outputs for those screens."
    chosen = []
    for path in paths:
        key = _target_key(path)
        if sources.get(key) == path.sourceInfo.id and path.targetInfo.targetAvailable:
            # Windows picks each mode itself for a supplied topology: no mode entries.
            wanted = _PathInfo.from_buffer_copy(path)
            wanted.flags |= DISPLAYCONFIG_PATH_ACTIVE
            wanted.sourceInfo.modeInfoIdx = PATH_MODE_IDX_INVALID
            wanted.targetInfo.modeInfoIdx = PATH_MODE_IDX_INVALID
            chosen.append(wanted)
    array = (_PathInfo * len(chosen))(*chosen)
    error = _user32.SetDisplayConfig(
        len(chosen),
        array,
        0,
        None,
        SDC_APPLY | SDC_TOPOLOGY_SUPPLIED | SDC_ALLOW_PATH_ORDER_CHANGES,
    )
    if error != ERROR_SUCCESS:
        log.warning("⚠️ SetDisplayConfig(%d screen(s)) returned %d", len(chosen), error)
        return f"{SDC_ERROR_TEXT.get(error, f'Windows refused the change (code {error})')}."
    log.info("ℹ️ screens switched: %d on, the rest off", len(chosen))
    return None


def _change_text(result: int) -> str:
    return DISP_CHANGE_TEXT.get(result, f"Windows refused the change (code {result})")


def apply(changes: list[Connected]) -> str | None:
    """Give each device its mode in one step; the reason when Windows refuses, else None."""
    if not IS_WINDOWS:
        return "Display profiles need Windows."
    for change in changes:
        wanted = change.screen
        mode = _current_mode(change.device)
        if mode is None:
            return f"Could not read the mode of {wanted.name or change.device}."
        mode.dmFields = (
            DM_POSITION | DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY | DM_DISPLAYORIENTATION
        )
        mode.dmPosition.x, mode.dmPosition.y = wanted.x, wanted.y
        mode.dmPelsWidth, mode.dmPelsHeight = wanted.width, wanted.height
        mode.dmDisplayFrequency = wanted.refresh_hz
        mode.dmDisplayOrientation = wanted.orientation // 90
        flags = CDS_UPDATEREGISTRY | CDS_NORESET | (CDS_SET_PRIMARY if wanted.primary else 0)
        result = _user32.ChangeDisplaySettingsExW(
            change.device, ctypes.byref(mode), None, flags, None
        )
        if result != DISP_CHANGE_SUCCESSFUL:
            log.warning("⚠️ ChangeDisplaySettingsEx(%s) returned %d", change.device, result)
            return f"{wanted.name or change.device}: {_change_text(result)}."
    # Nothing has changed on screen yet: this call applies every staged mode at once.
    result = _user32.ChangeDisplaySettingsExW(None, None, None, 0, None)
    if result != DISP_CHANGE_SUCCESSFUL:
        log.warning("⚠️ ChangeDisplaySettingsEx(apply) returned %d", result)
        return f"{_change_text(result)}."
    log.info("✅ display modes applied to %d screen(s)", len(changes))
    return None
