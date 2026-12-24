# Actions: the command inventory

Every command that has a key is in exactly one of three groups. A group is one toolbar button that opens a menu, and one card on the settings page's **Actions** tab; both list the same actions, run the same code as the key, and show the key beside each, or `not bound`. An action that cannot run now says why. `src/overmark/actions/registry.py` is the one list behind the hotkey table, the action palette, the menus and the page, so an action added there appears in all of them.

**Choose and order** on the Actions tab picks what each group shows and in what order. The choice is `menus` in `config.json` (`order` and `hidden`, per group); the default shows everything, and an action added later shows after the ordered ones.

Keys below are the defaults; each is set in Settings or `config.json`. "While drawing" keys are the in-draw keys.

Every toolbar control and menu entry shows its key on hover, read from the keys bound now.

## Drawing

| Action | Global hotkey | While drawing | Its own toolbar button |
|---|---|---|---|
| Draw on and off | `Ctrl+Alt+D` | `Esc` stops | Draw |
| Preset 1 to 7 | unset, one per preset | `1` to `7` | the swatches |
| Pen, Highlighter, Eraser, Arrow, Text label | none | `P`, `H`, `R`, `A`, `T` | the tool buttons |
| Laser | none | hold `L` | none: the menu entry switches it on until chosen again |
| Undo, Clear all ink, Pin ink | none | `Ctrl+Z`, `E`, `F` | yes |
| Hide or show ink | none | `V` | the eye |
| Cheat-sheet | none | `?` | yes |

## Recording

| Action | Global hotkey |
|---|---|
| Start and stop recording | `Ctrl+Alt+F9` |
| Pause and resume recording | `Ctrl+Alt+F10` |

## Screen

| Action | Global hotkey |
|---|---|
| Screenshot; annotate screenshot (listed only while it has a key) | `Ctrl+Alt+S`; `Ctrl+Alt+Shift+S` |
| Pin on top | `Ctrl+Alt+P` |
| Snap left, right, up, down, centre, grid | `Ctrl+Alt+Left`, `Right`, `Up`, `Down`, `C`, `G` |
| Next screen, previous screen, distribute | `Ctrl+Alt+N`, `Ctrl+Alt+Shift+N`, `Ctrl+Alt+W` |
| Each saved display profile | `Ctrl+Alt+1` to `9` |
| Each saved workspace and scene | unset |
| Presenter timer, cue card, share-safe sweep | `Ctrl+Alt+T`, `Ctrl+Alt+K`, `Ctrl+Alt+H` |
| Action palette | `Ctrl+Alt+F` |

## Menus, tooltips and focus

Qt's tooltips and menus are windows of their own, which the toolbar's capture exclusion does not cover, so `canvas/capture_guard.py` excludes each one as it shows. An open menu takes the keyboard focus, so it hands the focus back to the window in front before running an action: a window action then acts on that window. From the settings page the window in front is the browser.
