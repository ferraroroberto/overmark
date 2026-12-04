# Start here: install and run Overmark

This page takes Overmark from a fresh clone to a running app, one step at a time. Each step has a command, a check that it worked, and what to do if it did not. Run the commands in PowerShell. How the app works once it runs: [quick-reference.md](quick-reference.md). Updating, moving a copy and uninstalling: [install.md](install.md).

## 1. Check the prerequisites

You need Windows 10 or 11, [Git](https://git-scm.com/download/win) and [Python](https://www.python.org/downloads/windows/) 3.12 or newer.

```powershell
git --version
py -3 --version
```

- **Check:** both print a version, and Python's is 3.12 or newer. Without the `py` launcher, `python --version` does as well.
- **If it fails:** install the missing tool from the link above, open a new terminal and run the check again.

## 2. Clone and set up

`<repository URL>` is the clone address shown on the repository's page.

```powershell
git clone <repository URL> overmark
cd overmark
.\setup.bat
```

Setup creates `.venv`, installs the requirements and creates `config.json` from `config.sample.json`. Every later command runs from the `overmark` folder.

- **Check:** the run ends with `Setup complete: every required item is ok.` and `$LASTEXITCODE` is `0`.
- **If it fails:** the report names the failing item (`failed`, `missing` or `unknown`). Fix it and run `.\setup.bat` again; what is already done stays unchanged.

## 3. Optional: ffmpeg for recording

Skip this step if you do not record the screen; everything else works without [ffmpeg](https://ffmpeg.org/download.html). Install it and put it on `PATH`, or set `recording.ffmpeg_path` in `config.json` to its location.

```powershell
.\setup.bat -WhatIf
```

- **Check:** under `Optional features`, `ffmpeg` reads `available`.
- **If it fails:** `off` means ffmpeg is on neither `PATH` nor `recording.ffmpeg_path`. Open a new terminal after changing `PATH` and run the command again.

## 4. Start the app

```powershell
.\tray.bat
Start-Sleep -Seconds 5
Invoke-RestMethod http://127.0.0.1:8467/api/version
git rev-parse --short HEAD
```

- **Check:** the Overmark icon is in the notification area, and the answer names `app` as `overmark` with a `git_sha` equal to the commit the last line prints.
- **If it fails:** read the log with `Get-Content "$env:LOCALAPPDATA\Overmark\Overmark\overmark.log" -Tail 20`. `settings server not serving` means another program holds port 8467: close it, quit Overmark from its tray menu and start again. `Overmark is already running`, or a different `git_sha`, means an earlier copy is still up: quit it from its tray menu and run `.\tray.bat` again.

## 5. Open Settings

```powershell
Start-Process http://127.0.0.1:8467/
```

Every change on the page is saved and applied at once.

- **Check:** the browser shows the page titled `Overmark settings`.
- **If it fails:** run the check of step 4. The page answers only on the PC that runs Overmark.

## 6. Draw (human)

```powershell
Select-String -Path "$env:LOCALAPPDATA\Overmark\Overmark\overmark.log" -Pattern "Draw hotkey" | Select-Object -Last 1
```

Then press `Ctrl+Alt+D` and drag the mouse. `Esc` stops drawing and leaves the ink; a second `Esc` within a second clears it.

- **Check:** the log line ends with `registered`, the drag leaves ink on the screen and the toolbar shows.
- **If it fails:** a line saying `not registered` means another program holds the combination: pick another under Hotkeys in Settings. If the line is fine and nothing draws, another program may be intercepting the keys; pick another combination too.

## 7. Optional: start at log on (human)

```powershell
explorer shell:startup
```

In the folder that opens, create a shortcut to this checkout's `tray.bat`. Setup registers nothing to run at log on by itself.

- **Check:** after the next log-on the Overmark icon is in the notification area.
- **If it fails:** open the shortcut's properties and check that its target is this checkout's `tray.bat`.

## Next

- How the app works behind the screens: [quick-reference.md](quick-reference.md).
- Keys, settings and recording options: the [README](../README.md).
- Update, migrate, uninstall: [install.md](install.md).

## For an agent

Work the steps in order, 1 to 7, and run each success check before the next step; steps 3 and 7 are only for an owner who asks for recording or for starting at log on. Overmark needs no sign-in, no certificate and no `.env` secret. Stop and ask the owner at:

- **Steps 1 and 3**, when installing a missing tool raises a Windows permission prompt.
- **Step 6**, always: only a person can press the hotkey and see the ink.
- **Step 7**, always: whether Overmark starts at log on is the owner's choice.
- **Recording with a microphone**: the owner picks the device in Settings and allows it if Windows' microphone privacy setting blocks it.

Never delete a file to get past a failed step.
