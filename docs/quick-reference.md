# Quick reference: how Overmark works

Overmark lets a facilitator draw on any screen while an audience watches a share or a recording of it. It is a Windows tray app with a settings page that opens on this PC, and from a phone once an app password is set. Installing it: [start-here.md](start-here.md).

## Processes

| Process | Started by | Does |
|---|---|---|
| Tray app (`pythonw -m overmark`), one per Windows session | `tray.bat` | overlays, toolbar, tray menu, global hotkeys, keep-awake, and the settings web server on a thread of its own |
| ffmpeg | the tray app, while recording | captures the screen; it ends when the tray app does, even on a crash |
| Restart runner, short-lived | the restart and update sheet on the settings page | runs `tray.bat --restart` and records how it ended |

## Ports

| Port | Serves | Notes |
|---|---|---|
| 8467 | the settings page, its API, `/api/version` and `/api/restart` | the port is fixed in the code. `127.0.0.1` over HTTP until an app password is set; then every interface over HTTPS, where every device but this PC signs in (README, Remote access) |

## The overlay and screen capture

One transparent window per monitor holds the ink, and all of them share one drawing. While drawing is off, clicks pass through to the application underneath.

- **The ink is captured.** It is what the audience is meant to see. With `recording.include_ink` off, it is hidden from capture for the length of a recording.
- **The controls are not.** The toolbar, the cheat-sheet, the recording chip and the presenter timer and cue card are excluded from screen capture.
- **The capture source matters.** OBS Display Capture records the ink; Window Capture of another application does not.

## Where state lives

| State | Location | Kept across an update |
|---|---|---|
| Settings, including where the toolbar sits | `config.json` in the checkout (git-ignored); setup backs it up as `config.json.bak-<stamp>` before adding a key | yes |
| Display profiles, workspaces and scenes | `layouts.json` beside `config.json` (git-ignored); export and import it from Settings | yes |
| The undo copy of the last settings import | `settings-before-import.json` beside the log; the settings file's own format | yes |
| Log | `%LOCALAPPDATA%\Overmark\Overmark\overmark.log` | yes |
| The **Update automatically** switch and the last restart's record | `restart\` beside the log | yes |
| Settings page theme and text size | the browser's local storage | yes |
| Recordings, and the parts of one in progress | `recording.folder`, by default `Overmark` under your Videos folder | yes |
| Ink | memory only | no: gone when the app quits |
| Dependencies | `.venv` in the checkout | rebuilt by `setup.bat` as needed |

There is no database and no `.env` secret.

## Restart matrix

| You changed | Do |
|---|---|
| A setting on the settings page | nothing: it applies at once |
| `config.json` by hand | quit Overmark, edit, start it (a save by the running app overwrites a hand edit) |
| Python under `src/` | `.\tray.bat --restart` |
| The page files in `src/overmark/static/` | reload the page to see them; `.\tray.bat --restart` before calling the build live |
| `requirements.txt` | `.\setup.bat`, then `.\tray.bat --restart` |
| `tray.bat` | `.\tray.bat --restart` |
| Docs or tests | nothing |

Stop a recording before restarting: a restart ends ffmpeg and leaves the parts unjoined. `--restart` needs the shared tray helper from `fleet-config`; without it, quit from the tray menu and run `.\tray.bat`.

The build the running app serves is the `git_sha` of `GET http://127.0.0.1:8467/api/version`, read once at start. Compare it with `git rev-parse --short HEAD` before calling a change live.

## Go deeper

- [README](../README.md): features, hotkeys and keys, settings, configuration keys, recording.
- [layout.md](layout.md): where code goes and what each module does.
- [install.md](install.md): update, migrate, uninstall.
- [recording-probe.md](recording-probe.md): the capture checks behind recording.
- [probe-results.md](probe-results.md): why the overlay is PySide6, and what is still unmeasured.
- [design-tokens.md](design-tokens.md): how the design system maps onto the Qt chrome.
