# Glossary

This app's own words. Read it, and the fleet glossary (`docs/fleet-glossary.md`), before naming anything. A fleet term is used as the fleet glossary defines it and never defined here again. Add a term when a decision settles it, in the PR that applies it. Format: docs/glossary.md in project-scaffolding.

**Pinned window**: A window the pin hotkey keeps above every other window, until it is unpinned, closed or Overmark quits. Not the in-draw `F` key, which pins the ink so it stops fading.\
_Spellings_: pin on top

**Display profile**: The screens' arrangement, resolution, refresh rate, orientation and primary screen, saved under a name in `layouts.json` and applied by hotkey. It finds its screens by EDID fingerprint, not by port.

**Workspace**: The open apps and where each one sat (program, window class, title pattern, screen and place), saved under a name in `layouts.json`. Applying it moves each open window that matches into place and starts the programs that are closed; a window it cannot match is named, never guessed.

**Scene**: An ordered list of steps over the other screen tools (display profile, workspace, pin, keep-awake, drawing preset, recording, share-safe sweep), saved under a name in `layouts.json` and run from a hotkey, the settings page or `POST /api/scenes/<name>/run`. Each step ends done, skipped or failed with its reason.

**Presenter pane**: The presenter timer or the cue card: a pane on the presenter's own screen that every screenshot, recording and screen share leaves out, shown only once Windows confirms the exclusion.\
_Spellings_: presenter-only pane

**Share-safe sweep**: A list of rules (minimise a program's windows, hide the desktop icons) run in order before a recording or a screen share, each ending done, skipped or failed with its reason; Undo brings back what it put away.\
_Spellings_: sweep

**Key preset**: A named set of keys (Overmark's own, or another annotator's defaults) that writes the draw, screenshot and in-draw keys; each stays editable afterwards. Not a preset, which is a colour and thickness.

**Snap**: Put the focused window in a place on its screen by hotkey (a half, a third, a grid cell). In the code, `snap/` is the region screenshot and window snapping lives in `windows/`.

<!-- One entry per term, replacing the example below:

**Widget pane**: The panel that shows one widget. It opens from the home view.\
_Avoid_: gizmo panel\
_Spellings_: widget sheet
-->
