# Overmark

Screens, screenshots, annotation and recording. Today it is screen annotation for live facilitation: draw on any screen (pen, highlighter, arrow, text, laser) while the toolbar stays out of the capture, so an audience sees only the ink, record the screen, take region screenshots, pin a window on top, snap windows by keyboard, switch display profiles by hotkey, put saved workspaces of apps back in their places, run scenes that compose all of these from a hotkey, a phone or another app, keep a timer and cue card that only the presenter sees, and sweep mail, chat and the desktop icons out of sight before sharing.

> **Name.** "Overmark" is a working name. A trademark and store-name check is still pending; do not treat it as final.

**Status:** MVP. Python with PySide6, chosen by the step-0 probe ([docs/probe-results.md](docs/probe-results.md)); the on-screen latency, OBS Display Capture and pen checks listed there are still owed on real hardware. Later steps are issues in this repo's tracker.

**New here:** [docs/start-here.md](docs/start-here.md) installs and runs it step by step; [docs/quick-reference.md](docs/quick-reference.md) is one page on how it works (processes, port, state, restarts).

## What it does

- A tray app with one global hotkey (`Ctrl+Alt+D` by default, rebindable in Settings) that toggles between drawing and click-through. Ink stays visible while you click through to the application underneath.
- Every monitor at once: one transparent overlay per screen, sharing one drawing in desktop coordinates, so a stroke can cross from one monitor to the next.
- Tools: pen, highlighter (translucent, drawn under other ink), arrow, text label (click, type, `Enter`; `Shift+Enter` for a new line), eraser (`R` or the toolbar's Eraser button, then drag over ink: it removes whole strokes, fading and pinned ink included, and undo brings them back), laser (hold `L`: a dot with a short fading trail, never stored or undone, system cursor hidden), undo, clear.
- Seven presets (colour, thickness, transparency on/off and amount, outline on/off and thickness): keys `1` to `7`, the mouse wheel over the toolbar, or a [global hotkey](#global-hotkeys) of your own per preset.
- Fading is a setting: on or off plus a delay in seconds; strokes then ease out over about 0.6 s. `F` pins the ink on screen so it stops fading.
- Hide ink without clearing it: `V` or the toolbar's eye button takes every stroke off screen and brings it back exactly as it was (fading pauses meanwhile), for example for a clean screenshot. Drawing, erasing or undo shows it again first; Clear (`E`) still deletes for good. With **Folding the toolbar hides ink** on (the default), the toolbar's fold button hides the ink and keeps the pill folded until it is clicked, which shows the ink again; the collapse after the pointer leaves the pill never hides ink.
- The toolbar (a pill that collapses to a small handle and expands on hover) can be moved: press anywhere on it and drag it to any screen. It stays where you drop it, remembered per screen layout; a click without a drag still works the button under the pointer. **Toolbar unfolds** in Settings picks the side the pill opens to from its handle: to the right, centre (the default) or to the left. The handle does not move when you change it, so a handle in a left corner opens to the right and one in a right corner to the left; drop an open pill and the handle lands at its left end, middle or right end to match.
- The toolbar, its menus and tooltips, and the cheat-sheet are excluded from screen capture.
- Compression-safe defaults: widths in capture pixels (pen 6, highlighter 28, text 32, laser dot 18 with a 6 px halo), a dark outline on every stroke (a light one on dark ink), and a brightness-first palette with no pure red or blue.
- Keep-awake, off by default, for presentations and long sessions: a tray item and the toolbar's sun button toggle it, and the tray icon gets a green badge while it is armed. The default method asks Windows to keep the display on, so the pointer never moves; the alternative nudges the pointer 1 px and back after a whole interval of inactivity, and never while a stroke is drawn, a label typed or the laser held.
- Screen recording through ffmpeg (see [Recording](#recording)): all screens in one video, or one screen, with the toolbar and the recording chip kept out of the video.
- Region screenshot (see [Screenshot](#screenshot)): `Ctrl+Alt+S` freezes every monitor, you select an area with a pixel loupe (or a window), and it is saved as a JPEG or PNG and copied to the clipboard, as an image and as the file. `Ctrl+Alt+Shift+S` does the same and lets you draw on the capture before it is saved.
- Window tools (see [Windows](#windows)): pin the focused window on top with a ring around it, snap it to halves, thirds or a grid cell, move it to the next or previous screen, or tile every open window on the screen, all by hotkey.
- Display profiles (see [Display profiles](#display-profiles)): save the screens' arrangement, resolution, refresh rate, orientation and primary screen, apply one from its hotkey, and keep it or let it go back after 15 seconds.
- Workspaces (see [Workspaces](#workspaces)): save which apps are open and where, then move each one back into place, or start it if it is closed, from Settings or a hotkey of your choice.
- Scenes (see [Scenes](#scenes)): ordered steps over display profiles, workspaces, pinning, keep-awake, drawing presets, recording and the share-safe sweep, run from a hotkey, a button on the settings page (a phone included) or another app through `POST /api/scenes/<name>/run`, each step reporting done, skipped or failed with its reason.
- Action palette (see [Action palette](#action-palette)): one hotkey opens a search box over every action and its current key, hidden from capture.
- Presenter panes (see [Presenter panes](#presenter-panes)): a countdown timer and a cue card on your own screen that screenshots, recordings and screen shares leave out.
- Share-safe sweep (see [Share-safe sweep](#share-safe-sweep)): one hotkey minimises mail and chat and hides the desktop icons before you share, reporting each rule's outcome, with Undo; it can run before every recording and as a scene step.
- Settings is a web page: Settings in the tray menu or on the toolbar opens `http://127.0.0.1:8467/` in the browser (see [Settings](#settings)); once an app password is set it is also open from a phone (see [Remote access](#remote-access)).
- The toolbar, cheat-sheet, recording chip and tray menu follow the fleet design system in light and dark, switching with the Windows theme, with Lucide icons throughout ([docs/design-tokens.md](docs/design-tokens.md)); the settings page is built from the fleet's vendored web components.
- Mouse, touch and pen share one input path; pen pressure varies the width and the pen's eraser end (or barrel button) erases whole strokes.

## Global hotkeys

| Key | Action |
|---|---|
| `Ctrl+Alt+D` | draw on and off |
| `Ctrl+Alt+F9` | start and stop recording |
| `Ctrl+Alt+F10` | pause and resume recording |
| `Ctrl+Alt+S` | region screenshot |
| `Ctrl+Alt+Shift+S` | region screenshot, annotated before it is saved |
| unset, one per preset | pick preset 1 to 7 and start drawing |
| `Ctrl+Alt+P` | pin the focused window on top, or unpin it |
| `Ctrl+Alt+Left`, `Right`, `Up`, `Down` | snap the focused window (see [Windows](#windows)) |
| `Ctrl+Alt+C`, `Ctrl+Alt+G` | snap to the middle; step through the grid |
| `Ctrl+Alt+N`, `Ctrl+Alt+Shift+N`, `Ctrl+Alt+W` | move to the next screen; move to the previous screen; distribute the open windows |
| `Ctrl+Alt+1` to `9` | apply a display profile: each new profile takes the first free one that no keyboard layout types (else `Ctrl+Alt+Shift+1` to `9`) |
| `Ctrl+Alt+T`, `Ctrl+Alt+K` | show or hide the presenter timer; the cue card |
| `Ctrl+Alt+H` | run the share-safe sweep |
| `Ctrl+Alt+F` | open the [action palette](#action-palette) |

These work in any application, and each is set in Settings. A hotkey is Ctrl, Alt or Win (with Shift if you like) and any key Windows can register: a letter, a digit, F1 to F24, an arrow, a navigation, editing or numpad key, or a punctuation key such as the one left of `1` (`Âº` on a Spanish keyboard). A hotkey that clashes with another one or with an in-draw key is refused. One that Windows will not register (another program holds it) is refused when you save it with "Used by another app", and named in a notification when Overmark starts.

A punctuation key is saved by its position, not by the character a layout prints on it, so `config.json` holds `ctrl+backquote` for that key on every keyboard and it keeps working if the layout changes. The other names are `minus`, `equal`, `bracketleft`, `bracketright`, `backslash`, `intlbackslash`, `semicolon`, `quote`, `comma`, `period` and `slash`; the numpad keys are `numpad0` to `numpad9`, `numpadadd`, `numpadsubtract`, `numpadmultiply`, `numpaddivide` and `numpaddecimal`; and `pageup`, `pagedown`, `delete`, `backspace`, `tab`, `enter`, `esc`, `capslock`, `numlock`, `scrolllock` and `contextmenu` complete the list. Settings shows the key with the layout's own character where the browser can read it.

Windows reads AltGr as Ctrl+Alt, so a Ctrl+Alt hotkey would take a character such as `@` (AltGr+2 on a Spanish keyboard) from every application. Overmark reads what AltGr types on each installed keyboard layout: Settings refuses a new Ctrl+Alt hotkey that is one of those characters, naming it ("Ctrl+Alt+2 types @ on this keyboard; pick another"). A hotkey already saved that is one is not registered, is shown as **Needs a new key** (the reason on hover) and is named in the startup notification; Overmark never rebinds it, so you pick the new key. The layouts are read when Overmark starts and on each Settings read, so a layout added later is checked after the next restart.

## Action palette

`Ctrl+Alt+F` (rebindable or cleared in Settings > General > Hotkeys) opens a search box over the screen under the pointer, listing every global action with its current key or **not bound**, and the saved display profiles, workspaces and scenes by their names. Type a few letters, move with `Up` and `Down`, and press `Enter` (or click) to run: the focus goes back to the window you were using first, and the action runs the same code as its hotkey, so it needs no hotkey of its own. `Esc`, the hotkey again or a click elsewhere closes it. An action that cannot run now (switched off, or pause with nothing recording) says why and the palette stays open. The box is left out of screenshots, recordings and screen shares, and is not shown at all if Windows does not confirm that.

## Keys while drawing

| Key | Action |
|---|---|
| `P` / `H` / `A` / `T` | pen / highlighter / arrow / text |
| `R` | eraser |
| hold `L` | laser |
| `1` to `7` | preset |
| `Ctrl+Z` | undo |
| `E` | clear |
| `F` | pin ink (stop fading) |
| `?` | cheat-sheet |
| `Esc` | stop drawing (ink stays); a second `Esc` within a second clears |

Keys reach the app only while drawing, so they never collide with the application underneath. All of them are rebindable in `config.json` (`keys`).

### Key presets

**Key preset** in Settings > General > Hotkeys writes a whole set of keys at once; each stays editable afterwards, and choosing **Overmark** restores the keys above and the two hotkeys. **Epic Pen-style** uses that tool's shipped defaults, from the hotkey list in its [user guide](https://epicpen.com/userguide):

| Key | Action |
|---|---|
| `Ctrl+Shift+2` | draw on and off (anywhere) |
| `Ctrl+Shift+PrintScreen` | region screenshot (anywhere) |
| `Ctrl+Shift+3` / `4` / `5` | pen / highlighter / eraser |
| `Ctrl+Shift+A` / `T` | arrow / text |
| `Ctrl+Shift+6` / `7` | undo / clear |
| `Ctrl+Shift+1` | hide or show ink |

The tool keys work only while drawing, unlike in that tool. Laser, presets, pin, the cheat-sheet and `Esc` keep their keys. A preset key that one of your other hotkeys holds is left as it was and named under the picker; one that another program holds refuses the change, naming the key.

## Settings

Settings in the tray menu or on the toolbar stops drawing and opens the settings page in the default browser. It is a small app with five tabs, a floating bottom-tab pill on a phone and a top control (a left rail on a wide window) on a PC:

- **Draw**: Drawing (cover all screens, the side the toolbar unfolds to, folding the toolbar hides ink, fading), Presets, Preset hotkeys (one optional hotkey per preset, with Clear).
- **Record**: Recording, Recording file, Recording audio, Presenter panes (the timer and cue card hotkeys, the timer length, the cues) and Share-safe sweep (run, undo, before recording, its hotkey, the rules and the last sweep's outcome).
- **Screens**: Screenshot (on or off, its two hotkeys, hold to capture, the loupe, the clipboard) and Screenshot file (folder, file prefix, file format, JPEG quality), Windows (on or off, the pin border, the grid size), Window hotkeys (each optional, with Clear), Display profiles (save, rename, rebind, apply, delete), Workspaces (save, rename, bind a hotkey, edit each window's title and start arguments, apply, delete), Scenes (run, add, edit steps, bind a hotkey, delete) and Layouts file (export and import).
- **Actions**: the three [action groups](docs/actions.md).
- **General**: Hotkeys (the [key preset](#key-presets), the draw, recording and action palette hotkeys, each set by pressing the combination, and the in-draw keys, shown read-only), Keep-awake, Display (text size), Security (the app password and the Access row), Settings file (export, import and undo, see [Settings file](#settings-file)) and About.

Each tab has a deep link, `#draw`, `#record`, `#screens`, `#actions` or `#general` (for example `http://127.0.0.1:8467/#record`), so the tray or another app can open one directly; without one the page opens the tab last used. A sun or moon button in each tab's header switches the page between light and dark.

Every change is applied at once and nothing needs a restart (the one exception is the first password, see [Remote access](#remote-access)); app settings are saved to `config.json` (where the rest is kept: [docs/quick-reference.md](docs/quick-reference.md#where-state-lives)). A change the app refuses changes nothing and says why: a hotkey that clashes with another hotkey or an in-draw key, a hotkey another program already holds, an invalid keep-awake interval or file-name pattern, or the microphone on with no device. The folder row's Browse opens a folder picker on this PC.

The footer shows the running build. Tapping it opens the fleet restart sheet: check for an update, pull it when the checkout is only behind, and restart Overmark through `tray.bat --restart`. Overmark checks for an update once each time it starts and offers **Pull and restart** when it is behind; the **Update automatically** switch in Settings (off by default) pulls at start and then offers **Restart**.

The page is served by the tray itself (FastAPI on port 8467, bound to 127.0.0.1). Until an app password is set it answers only requests from this PC that name a loopback host and refuses writes from another site's page. [Remote access](#remote-access) opens it to other devices behind a sign-in.

### Remote access

Remote access is on by default, and the fleet's vendored `src/remote_bind.py` decides where the page listens:

| State | Listens on | The Access row in Security says |
|---|---|---|
| remote access off (`remote_access` is `false`) | `127.0.0.1`, HTTP | this PC only |
| on, no app password yet (the default on a new install) | `127.0.0.1`, HTTP | set a password to open it from a phone |
| on, a password set | every interface, HTTPS | reachable from the phone, other devices sign in |

Set the password in Settings: **Security**, **Password**, type it twice and save. Only a hash is stored, in `config/app_password.json` (git-ignored). A changed password applies to the next sign-in, with no restart. The first password needs one, because the app chooses where it listens at start: the sheet offers **Restart now**, and once the old server has stopped answering, the page moves to the HTTPS address. From a terminal, `.\.venv\Scripts\python.exe -m src.password set` in the repo root stores the same hash (then `tray.bat --restart` for a first password). The `remote_access` setting is also read at start. Open `https://<this PC's address>:8467/` on the phone. The first start with a password makes a self-signed certificate in `webapp/certificates/` (git-ignored; renewed a month before it expires), so the browser warns once and the visit goes on with Proceed. A certificate pair already in that folder (for example from `tailscale cert`) is used as it is. On this PC the tray and the page then open at `https://127.0.0.1:8467/`, which the browser also warns about once.

Another device signs in with the password before it reads or saves anything (five wrong guesses in a row start a growing wait); this PC never signs in. The folder dialog and the restart sheet act on this PC, so they answer this PC only. Windows may ask once to let Python through the firewall; allow it on private networks. A signed-in device can change the password too. A new password signs nobody out: a session lasts until Overmark restarts.

## Configuration

`config.json` (git-ignored) is created from `config.sample.json` on first run. The settings page saves it; you can also edit it by hand while the app is closed.

| Key | Meaning |
|---|---|
| `hotkey.toggle_draw` | global draw hotkey; needs `ctrl`, `alt` or `win` |
| `screens.cover_all` | `true`: draw on every monitor; `false`: primary monitor only |
| `fade.enabled`, `fade.delay_seconds` | fading on or off, and the delay before a stroke fades |
| `presets` | the seven presets: `color` (`#RRGGBB`), `thickness_px`, `transparency` (`enabled`, `percent`), `outline` (`enabled`, `thickness_px`) |
| `sizes` | highlighter, text and laser sizes in capture pixels |
| `keep_awake.enabled` | keep the display awake (default `false`) |
| `keep_awake.mode` | `execution_state` (ask Windows, pointer untouched; default) or `nudge` (move the pointer and back) |
| `keep_awake.interval_seconds` | nudge mode: idle seconds before a nudge, 5 to 3600 (default 60; Settings offers 30 and 60 or a free value) |
| `keep_awake.distance_px` | nudge mode: pixels moved out and back, 1 to 20 (default 1) |
| `keys` | the in-draw key for each action |
| `hotkey.record_toggle`, `hotkey.record_pause` | global recording hotkeys (default `ctrl+alt+f9`, `ctrl+alt+f10`) |
| `hotkey.screenshot` | global screenshot hotkey (default `ctrl+alt+s`) |
| `hotkey.screenshot_annotate` | screenshot, then annotate (default `ctrl+alt+shift+s`); empty for none |
| `hotkey.palette` | the [action palette](#action-palette)'s hotkey (default `ctrl+alt+f`); empty for none |
| `snap` | screenshot settings; see [Screenshot](#screenshot) |
| `hotkey.window_pin`, `hotkey.window_left`, `hotkey.window_right`, `hotkey.window_up`, `hotkey.window_down`, `hotkey.window_centre`, `hotkey.window_grid`, `hotkey.window_next_screen`, `hotkey.window_previous_screen`, `hotkey.window_distribute` | the window tools' hotkeys (defaults in [Global hotkeys](#global-hotkeys)); empty for none |
| `windows` | window-tool settings; see [Windows](#windows) |
| `hotkey.preset_1` to `hotkey.preset_7` | a global hotkey per preset that picks it and starts drawing; empty (default) for none |
| `recording` | recording settings; see [Recording](#recording) |
| `hotkey.presenter_timer`, `hotkey.presenter_cues`, `hotkey.share_sweep` | the presenter panes' and the sweep's hotkeys (defaults `ctrl+alt+t`, `ctrl+alt+k`, `ctrl+alt+h`); empty for none |
| `presenter.timer_minutes`, `presenter.cues` | the timer's length, 1 to 240 minutes (default 10), and the cue card's text (up to 2,000 characters) |
| `sweep.before_recording`, `sweep.rules` | run the sweep as each recording starts (default `false`), and its rules: `{"action": "minimize", "program", "title"}` or `{"action": "hide_desktop_icons"}`; see [Share-safe sweep](#share-safe-sweep) |
| `remote_access` | `true` (default): serve the settings page to other devices once an app password is set; `false`: this PC only. Read at start |
| `toolbar.fold_hides_ink` | `true` (default): the toolbar's fold button hides the ink and unfolding shows it; `false`: folding leaves the ink alone |
| `toolbar.fold` | the side the toolbar unfolds to from its handle: `left`, `centre` (default) or `right` |
| `toolbar.positions` | where the toolbar was dragged: one `[x, y]` (its handle's top centre) per screen layout, written by the app. Delete an entry to return to the default top centre; a point that is on no screen is ignored |

Invalid values fall back to the default for that key, with a warning in the log. The log is `overmark.log` in the app's local data folder (`%LOCALAPPDATA%\Overmark\Overmark`), one line per drawing session.

## Recording

Recording needs [ffmpeg](https://ffmpeg.org/download.html) on `PATH` (or `recording.ffmpeg_path`); without it the tray says so. `Ctrl+Alt+F9` starts and stops, `Ctrl+Alt+F10` pauses and resumes; both are rebindable in Settings, which refuses a combo that clashes with another hotkey or an in-draw key. The tray menu has the same two items. While recording, a chip with a red dot and the elapsed time sits in the top-right corner of the recorded screen; like the toolbar, it never appears in the video.

| `recording` key | Meaning |
|---|---|
| `screen` | `all` (every monitor in one video, placed as on the desktop), `active` (the screen under the pointer at start), `follow` (the screen the pointer is on, switching when it stays on another screen for half a second; every screen is recorded and the video is cut to the right one on stop, re-encoded, so stopping takes longer; screens of different sizes are fitted into the largest one) or a number from 1, counting screens left to right, then top to bottom |
| `folder` | destination; empty means the Videos folder plus `Overmark` |
| `name_pattern` | file name with `{date}`, `{time}`, `{screen}`; a taken name gets `-2`, `-3` and so on, never overwritten |
| `container` | `mp4` (H.264), `mkv` (H.264) or `webm` (VP9) |
| `quality`, `bitrate_kbps` | `low`, `medium` or `high`; a bitrate above 0 overrides the preset |
| `frame_rate` | 15, 24, 30 or 60 |
| `cursor`, `include_ink` | show the pointer; keep the ink in the video (off hides it for the length of the recording) |
| `microphone.enabled`, `microphone.device` | record one DirectShow microphone (picked in Settings) |
| `system_audio.enabled`, `system_audio.device` | record what the computer plays, through WASAPI loopback; an empty device means the default output |
| `backend` | `auto` (GPU desktop duplication, falling back to GDI), `ddagrab` or `gdigrab` |
| `ffmpeg_path` | ffmpeg's location if it is not on `PATH` |

H.264 uses the first hardware encoder that passes a one-frame test (NVIDIA, Intel, AMD), else `libx264`. Pause ends a segment and resume starts the next; about a second around each pause is not recorded, and stop joins the segments into one file without re-encoding the video. System audio is captured beside each segment as `.<name>.part<N>.wav` (ffmpeg on Windows cannot record it, so [PyAudioWPatch](https://pypi.org/project/PyAudioWPatch/) does) and mixed in on stop: with the microphone also on, the two become one track, and only the audio is re-encoded. While recording, the segments are `.<name>.part<N>.mkv` files (plus their WAVs) in the destination folder, so an interrupted recording never looks finished; they can still be played or joined by hand. The microphone input asks ffmpeg for a larger packet queue (`-thread_queue_size`) so no audio is lost while the video input starts; a build that rejects that option is retried once without it and remembered for that binary, and the log line for each segment says which form ran. ffmpeg runs in a kill-on-close Windows job object, so if Overmark itself dies mid-recording (a crash, a kill, a forced log-off) the OS ends ffmpeg too; the segments written so far stay on disk. Each saved recording writes one log line with the screen choice, duration, size and encoder. If a hotkey does nothing, another application may be intercepting it even though registration succeeded; pick another combo. The capture checks behind this are in [docs/recording-probe.md](docs/recording-probe.md).

## Screenshot

`Ctrl+Alt+S` (rebindable in Settings, or **Screenshot** in the tray menu) freezes every monitor. Click one corner, move, click again; with `snap.hold_to_capture`, press, drag and release; or press `W` and click the window under the pointer. The selection is saved as `<file_prefix>_YYYY-MM-DD_HH-MM-SS-mmm.jpg`, or `.png` with `snap.file_format` (never overwritten), and copied to the clipboard as an image and as the file. `Esc` or a right-click cancels. The toolbar and the recording chip are never in a screenshot; the ink is.

`Ctrl+Alt+Shift+S` (`hotkey.screenshot_annotate`; cleared, there is no annotation) selects the same way, then keeps the region up to be drawn on with the keys of [draw mode](#keys-while-drawing): `Enter` saves and copies the marked picture, `Esc` saves nothing. The plain hotkey never asks. The loupe, windows, annotating and the clipboard formats: [docs/snap.md](docs/snap.md).

The `snap` keys (on or off, folder, prefix, `file_format`, JPEG quality, clipboard, loupe, hold to capture) are in [docs/snap.md](docs/snap.md#settings).

## Windows

Every window tool acts on the window you are using. `Ctrl+Alt+P` pins it above every other window and draws a ring in the accent colour around it; the ring follows the window across screens and DPI scales, hides while it is minimised, and is never in a screenshot or a recording. **Pinned windows** in the tray menu lists each one (choose it to unpin it) and **Unpin all**; quitting Overmark unpins everything, and a window that was already on top before you pinned it stays on top.

Snapping steps on with each press of the same hotkey: `Left` and `Right` give a half, a third, then two thirds of the screen; `Up` the top half, then the whole work area; `Down` the bottom half; `Ctrl+Alt+C` the middle third, then the middle two thirds; `Ctrl+Alt+G` each cell of the grid in reading order. `Ctrl+Alt+N` moves the window to the same spot on the next screen, left to right, scaled to that screen and still maximised if it was. `Ctrl+Alt+W` tiles every open window on the focused window's screen in a near-square grid. Places are measured on the visible frame, so snapped windows meet without gaps, and the taskbar is left free.

A window of a program running as administrator cannot be moved or pinned by Overmark, which does not run as administrator: a notification names the window and its program instead, and distribute names each one it left out.

| `windows` key | Meaning |
|---|---|
| `enabled` | the window hotkeys and the tray submenu (default `true`) |
| `pin_border` | the ring around pinned windows (default `true`) |
| `grid_columns`, `grid_rows` | the grid `Ctrl+Alt+G` steps through: 2 to 4 columns, 1 to 3 rows (default 2 by 2) |

## Display profiles

A display profile is the screens as they were when you saved it: where each one sits, its resolution, refresh rate and orientation, and which is the primary screen. **Save the screens as a profile** in Settings > Screens keeps them under a name and the first free hotkey of `Ctrl+Alt+1` to `9` (up to nine profiles); a profile's sheet renames it, rebinds or clears its hotkey, applies it, saves the current screens into it, or deletes it.

Applying a profile switches its screens on, including monitors that are plugged in but switched off, and every connected screen it does not hold off; it then sets each screen's place and mode in one step and asks on this PC whether to keep it. Enter or **Keep** keeps it; Esc, **Revert**, or doing nothing for 15 seconds puts the previous settings back, so a profile that leaves a screen dark never strands you. A profile finds its screens by their EDID (maker, model and serial number), so it follows the monitors whichever port or dock they come back on; a screen it holds that is not connected is named in a notification, and a profile whose primary screen is missing is not applied. A change Windows or the graphics driver refuses (some monitors on a dock cannot be on without the others) is named in a notification and the log, and nothing is changed. A screen connected or disconnected (a dock or undock) is named in a notification too. Windows refuses display changes inside a Remote Desktop session, and Overmark says so rather than trying. Nothing here needs administrator rights. The per-screen scale percentage is not part of a profile: Windows has no documented way to set it.

Profiles live in `layouts.json` beside `config.json` (git-ignored; setup creates an empty one from `layouts.sample.json`), with the workspaces and scenes. **Export layouts.json** downloads it; **Import layouts.json** replaces every profile, workspace and scene with the file's, after the same checks a save gets (a hotkey that clashes is refused with the reason). An unreadable `layouts.json` is moved aside as `layouts.json.unreadable-<stamp>` and never overwritten.

## Settings file

**Settings file** in Settings > General exports every setting and layout as one file, imports such a file after showing what it replaces, and undoes the last import. An import changes nothing unless the whole file passes the checks a save gets. How it works, and what it keeps: [docs/settings-file.md](docs/settings-file.md).

## Workspaces

A workspace is the apps that were open when you saved it and where each one sat. **Save the open windows as a workspace** in Settings > Screens keeps, for every visible window, its program, window class, a title pattern, its screen (numbered left to right, then top to bottom) and its place on that screen, and whether it was maximised; up to nine workspaces. Minimised windows are not saved, and a window whose program Overmark may not read (one running as administrator) is left out and named. A workspace's sheet renames it, binds or clears a hotkey (none by default), switches **Move open windows**, sets how long to wait for each app (15 seconds by default), edits each window's title pattern and start arguments or leaves a window out, applies it, saves the open windows into it, or deletes it.

Applying a workspace moves each open window that matches a saved one into its place, then starts the program of every saved window left over and places the new window as soon as it appears. With **Move open windows** off, every app is started again and the windows already open are left alone. A window matches when its program file name and window class are the same and its title fits the pattern: `*` matches any text, and a program's only window is saved with `*`, while two windows of one program keep their own titles so each finds its own. Matching is best-effort and never guesses: browsers, Office and Teams often open a new document inside a window already running, so an app that shows no new window in time is named in the notice ("Could not place notes.exe: no new window within 15 s."). A program that is no longer installed, a Store app (which cannot be started from its window), a window running as administrator, and a saved screen that is not connected (its window goes to screen 1) are each named too. One notification says how many windows are in place.

## Scenes

A scene is an ordered list of steps that puts the screens into one state in one go: apply a display profile, open a workspace, pin a window (the frontmost window of a program whose title fits a pattern), unpin every window, switch keep-awake on or off, pick a drawing preset (and start drawing, or not), start or stop a recording, and run the share-safe sweep (failed when any of its rules failed). **New scene** in Settings > Screens opens its sheet: a name, a hotkey (none by default), and its steps, each added, changed, moved up or down, or removed; up to nine scenes of up to twenty steps. Scenes live in `layouts.json` with the profiles and workspaces, so export and import carry them too. A step names its profile or workspace by name: a renamed or deleted one makes that step fail with the reason, and the sheet marks it "not found".

A scene runs from its hotkey, from its button at the top of the Scenes group (the page's phone view shows them as large tiles), from **Run now** in its sheet, or from another app through the API below. Its steps run one after another; each ends **done**, **skipped** (already so: keep-awake already on, nothing pinned, a recording already running, the window tools switched off) or **failed**, with the reason, and a failed step does not stop the ones after it. A display profile step waits for its keep-or-revert prompt on this PC, so it is kept only when someone clicks Keep within 15 seconds, and a workspace step waits until its windows are placed or timed out. A recording step where ffmpeg is missing or blocked fails as "recording is unavailable". One scene runs at a time. When it ends, one notification names each failure, and the Scenes group and the sheet show each step's outcome until Overmark quits.

### Running a scene from another app

The settings server answers two routes, on the same address and under the same access rule as the page: free from this PC, a signed-in session from any other device (see [Remote access](#remote-access)).

| Route | Answer |
|---|---|
| `GET /api/scenes` | `{"scenes": [{"name", "hotkey", "steps": [label, ...], "last_run": null or {"started_at", "finished_at", "running", "current_step", "counts": {"done", "skipped", "failed"}, "steps": [{"label", "status", "reason"}, ...]}}, ...], "running": name or null}`; a step's `status` is `pending`, `running`, `done`, `skipped` or `failed` |
| `POST /api/scenes/<name>/run` | `202 {"running": name}` once it starts; `404` when no scene has that name (case ignored), `409` while another scene runs, each with `{"error": reason}` |

The run returns at once; read `GET /api/scenes` for the outcome. From this PC (a launcher job, a button deck):

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8467/api/scenes/Presenting/run
Invoke-RestMethod http://127.0.0.1:8467/api/scenes
```

From another device, sign in once with the app password and send the session cookie with each call (the certificate is self-signed unless you supplied one, hence `-k`):

```bash
curl -k -c overmark.cookies -H "Content-Type: application/json" -d '{"password": "..."}' https://<this PC's address>:8467/api/login
curl -k -b overmark.cookies -X POST https://<this PC's address>:8467/api/scenes/Presenting/run
```

A scene name with spaces or other characters goes URL-encoded (`Board%20review`). A call that is not signed in gets `401`, and a write sent from another site's page gets `403`.

A sample app-launcher job, its `http-check` kind with no script (a phone tap or a Stream Deck button on the Jobs tab runs it; the job succeeds when the scene starts):

```json
{
  "id": "overmark-presenting",
  "name": "Overmark: Presenting",
  "kind": "http-check",
  "kind_config": {
    "url": "http://127.0.0.1:8467/api/scenes/Presenting/run",
    "method": "POST",
    "expect_status": 202
  }
}
```

Once an app password is set the server serves HTTPS, so the URL becomes `https://127.0.0.1:8467/...`.

## Presenter panes

Two panes only the presenter sees: screenshots, recordings and screen shares leave them out, as they leave out the toolbar (`SetWindowDisplayAffinity`). A pane is shown only once Windows confirms the exclusion; if it does not, the pane stays hidden and a notification says so, so the audience never sees your notes by accident.

- **Presenter timer**: `Ctrl+Alt+T` (or the tray menu) shows a countdown from the timer length in Settings (10 minutes by default, 1 to 240) and starts it; the same key hides it. It turns amber in its last minute, then red, and counts the time over (`+01:05`).
- **Cue card**: `Ctrl+Alt+K` (or the tray menu) shows your cues, written in Settings > Record > Cues (up to 2,000 characters, shown as written); the same key hides them. A change saved while the card is shown appears at once.

Both sit in the top-left corner of the screen under the pointer, the timer above the card, and let clicks through to what is below them. Both hotkeys can be changed or cleared in Settings.

## Share-safe sweep

The sweep tidies the screens before you share one: it runs a list of rules in order, each ending **done**, **skipped** (nothing to do) or **failed** with its reason, and a failed rule does not stop the rest. A rule either minimises every open window of a program (its file name, such as `outlook.exe`; `*` and `?` match any text, in the program and the title) whose title fits a pattern, or hides the desktop icons. The default rules minimise the common mail and chat apps and hide the desktop icons; edit, add or delete them in Settings > Record > Share-safe sweep (up to twenty).

Run it with `Ctrl+Alt+H`, the tray menu, **Run the sweep now** in Settings (which lists each rule's outcome), a scene step, or `POST /api/sweep`. **Sweep before recording** (off by default) runs it each time a recording starts, before its first frame; then only a failure gets a notification. A window running as administrator, or one that is not responding, is named in the rule's outcome, never skipped in silence.

**Undo sweep** (tray menu, Settings, or `POST /api/sweep/undo`) brings back the windows the sweep minimised that are still minimised, and the desktop icons. Quitting Overmark shows the icons again too. Hiding the icons does not change the desktop's own "Show desktop icons" setting.

| Route | Answer |
|---|---|
| `POST /api/sweep` | `{"headline": text, "rules": [{"rule", "status", "reason"}, ...]}` once every rule has ended; `status` is `done`, `skipped` or `failed` |
| `POST /api/sweep/undo` | `{"headline": text}`: what came back |

Both follow the same access rule as the scene routes above.

## Install

Follow [docs/start-here.md](docs/start-here.md) from a fresh clone to a running app; update, migration and uninstall are in [docs/install.md](docs/install.md).

## Run

```powershell
.\tray.bat             # start the tray app, no console; a second start does nothing
.\tray.bat --restart   # stop the running instance, start a fresh one, confirm the new build
.\tray.bat -r          # same
powershell -File scripts/run.ps1 -Console   # run in the console with the log, for debugging
```

`tray.bat` is the standard fleet tray launcher: it stops by process id (never a blanket kill) and needs the shared tray helper from `fleet-config`'s `install.ps1` for `--restart`; a plain start works without it. The tray holds a session-wide single-instance mutex, so a second copy exits at once. The tray's settings server also answers `GET http://127.0.0.1:8467/api/version` (loopback only: the commit it loaded, its start time and its process id); `--restart` reads that before and after and fails unless a new process serves the checkout's `HEAD`. `scripts/run.ps1` without `-Console` calls `tray.bat`. To start Overmark at log-on, point a Startup shortcut at `tray.bat`, or register it in the app launcher (a scan of this folder recognises `tray.bat` as a tray).

## Verify

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
powershell -File scripts/verify-before-ship.ps1
```

The gate prints `GATE-RESULT: PASS` or `GATE-RESULT: FAIL (<stage>)`. After byte-compile and ruff it runs `fleet_ratchets.run_ratchets`: thirteen baseline-and-ratchet checks (static, comment, docs, structure, instruction, doc refs, dead code, conventions, runtime write, UX surface, request budget, install standard, personal data, the last of which needs a machine-local term list at `~/.config/personal-data/terms.toml` and fails as not confirmed without one), then the unit tests and the runtime write probe, the test value ratchet (a new test module has to show its value), and a short browser suite (`tests/e2e/`) over the settings page, on a throwaway server with invented data. Each ratchet records today's debt in a committed `.ratchets/<name>.json` and fails only on new debt; the scripts are copied unedited from project-scaffolding (`.fleet.toml` `[vendored]`). Tests read the machine's identity only through the `synthetic_host` fixture.

## Notes

- Capture behaviour depends on the OBS source type: Display Capture records the ink; Window Capture of another application does not.
- This repository is public: no screenshots, hostnames, usernames or machine paths in code, docs, issues or pull requests.

## License

MIT, see `LICENSE`.
