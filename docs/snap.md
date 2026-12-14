# Region screenshot

The screenshot runs inside the tray process: the hotkey (`hotkey.screenshot`) or the tray's **Screenshot** item freezes every monitor, a selection is saved as a new JPEG and copied to the clipboard, and no editor or dialog follows. It is switched on and off by `snap.enabled`; off, the hotkey is not registered and the tray item is hidden. Usage and the `snap` keys are in the README; this page is how it works.

## Capture

`snap/capture.py` copies the whole virtual screen once through GDI (`BitBlt` with `CAPTUREBLT`, so the layered ink overlays are in it), with ctypes and no extra package. Overmark is per-monitor DPI aware, so the copy and every coordinate are physical pixels on scaled and unscaled monitors alike; a monitor left of or above the primary has a negative origin. A window marked excluded from capture (the toolbar, the cheat-sheet, the recording chip) is left out of the copy by Windows, which `tests/snap/test_snap_capture.py` checks on the real desktop against a visible control.

A monitor whose part of the grab is pure black is a capture Windows refused (a protected window, a locked session), not a dark screen. One such monitor is logged and the overlay still opens; when every monitor is black, no overlay is shown and a tray notification says so.

## Selecting

`snap/overlay.py` shows one frameless top-most window per monitor, each painting its part of the frozen frame at its physical size. Each Qt screen is tied to its monitor through its native monitor handle (`GetMonitorInfoW` gives the device name the DXGI outputs are keyed by), because Qt 6 names a screen after the monitor model; when no screen can be matched, nothing is shown, the error is logged and a tray notification says so. Positions come from the real cursor in physical pixels, never from Qt's logical ones, so a selection can cross monitors of different scaling. The selection rules are `snap/selection.py`: by default the first click anchors a corner, releasing it changes nothing, and the second click saves on its release; a second click that would crop under 3 px keeps the anchor. With `snap.hold_to_capture`, press anchors and release saves, and a release under 3 px cancels.

- **Loupe:** a 25 x 25 pixel square around the cursor, magnified 8x with nearest-neighbour so each pixel is a block, a crosshair on the centre pixel, and a label `x,y`, or `x,y (w×h)` once a corner is anchored. It is drawn from the frame already grabbed and flips to the other side of the cursor near a monitor's right and bottom edge. `F6` shows or hides it and saves the choice as `snap.show_loupe`.
- **Arrow keys** move the real cursor one pixel, `Shift`+arrow ten, before or after the first click, so an edge lands exactly.
- `Esc` or a right-click cancels and saves nothing.

## Saving and the clipboard

The crop is encoded as a JPEG at `snap.jpeg_quality` and written to a new file, opened for exclusive creation, so an existing file is never opened or overwritten; a name taken in the meantime moves to the next `_2`, `_3`. With `snap.copy_to_clipboard`, `snap/clipboard.py` writes in one clipboard open: the registered `PNG` format (what keeps a mail client showing the image inline; offered only a DIB and a file, it attaches the file), `CF_DIB` for older apps, and with `snap.copy_as_file` the saved file as `CF_HDROP` with `Preferred DropEffect` set to copy, which File Explorer pastes as a copy of the file. PNG and DIB are encoded from the screen pixels, not from the JPEG. A capture that could not be saved puts only the image on the clipboard; the write retries briefly while another app holds the clipboard.

## Log

`overmark.log` gets one line per capture with the grab time and hotkey-to-overlay milliseconds, and one per save with the file name, size, clipboard result and release-to-file time.
