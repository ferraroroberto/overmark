# Project Instructions

## This repository

Overmark: a public Windows screen-annotation app for live facilitation. Python + PySide6 overlay and tray first; the step-0 probe kept PySide6 (`docs/probe-results.md`). The MVP (tray, overlays, toolbar, settings) is in `src/overmark/`.

- Public repo: invented names only. No screenshots, hostnames, usernames, machine paths or personal data in code, docs, issues, PRs or commit messages.
- Never name or copy the branding of an existing commercial annotation tool in any public text.
- "Overmark" is a working name; a trademark check is pending (README says so).
- The app's own UI (toolbar, settings) follows the fleet design system (`~/.claude/design.md` and `design.dark.md`). Ink colours are the compression-safe palette, a separate concern.
- Settings live in `config.json` (git-ignored); `config.sample.json` is the committed template. Secrets go in `.env`.
- Scratch and runtime output go outside the code folders (never beside `src/`).

## Start and restart

`tray.bat` starts the tray with no console (a second start is a no-op: single-instance mutex in `app.py`); `.\.venv\Scripts\python.exe -m src.restart_check restart --port 8467` (the same from any shell, run from the repo root) runs `tray.bat --restart` by absolute path, which stops the running tray by pid, reclaims the build-probe port 8467 and starts a fresh one, and exits non-zero unless a new process serves `HEAD`; by hand only `.\tray.bat --restart` (PowerShell) or `./tray.bat --restart` (Git Bash) work, the bare name is found by no shell here (the tray's settings server answers `GET http://127.0.0.1:8467/api/version`, over https instead of http once an app password is set and the restart check tries both, see `src/overmark/web/server.py`). Run it from PowerShell or a real Windows shell, never `cmd.exe /c` from Git Bash. `--restart` needs `~/.claude/tray/tray_lifecycle.ps1` (fleet-config's `install.ps1`). Restart after any change under `src/`; `config.json` edits take effect on restart too. `scripts/run.ps1 -Console` is for debugging only.

## Verification gate

```
powershell -File scripts/verify-before-ship.ps1
```

Byte-compile, ruff, then `fleet_ratchets.run_ratchets`, which runs every enabled ratchet, the unit tests and the runtime write probe, then the test value ratchet and the browser suite, using this repo's `.venv`. `/issue-finish` runs the command through the evidence helper (`gate_evidence.py run --label gate`) so the pass is bound to the tree it ran on.

Ratchets in force (vendored byte-for-byte, listed in `.fleet.toml` `[vendored]`; re-run `adopt_ratchets.py` from a newer scaffold checkout rather than editing one). The rule, its exit codes and how to fix a hit are in `docs/<name>-ratchet.md`.

- `[static_ratchet]`: `docs/ratchets/code/static-ratchet.md`.
- `[test_value_ratchet]`: `docs/ratchets/testing/test-value-ratchet.md`. A new test module needs a baseline entry.
- `[comment_ratchet]`: `docs/ratchets/code/comment-ratchet.md`.
- `[docs_ratchet]`: `docs/ratchets/writing/docs-ratchet.md`.
- `[structure_ratchet]`: `docs/ratchets/code/structure-ratchet.md`.
- `[instruction_ratchet]`: `docs/ratchets/writing/instruction-ratchet.md`.
- `[doc_refs_ratchet]`: `docs/ratchets/writing/doc-refs-ratchet.md`.
- `[dead_code_ratchet]`: `docs/ratchets/code/dead-code-ratchet.md`.
- `[design_lint_ratchet]`: `docs/ratchets/web/design-lint-ratchet.md`.
- `[conventions_ratchet]`: `docs/ratchets/code/conventions-ratchet.md`.
- `[runtime_write_ratchet]`: `docs/ratchets/safety/runtime-write-ratchet.md`.
- `[request_budget_ratchet]`: `docs/ratchets/web/request-budget-ratchet.md`.
- `[ux_surface_ratchet]`: `docs/ratchets/web/ux-surface-ratchet.md`. A change to a settings page surface updates `docs/ux-surfaces.yaml` with it.
- `[install_standard_ratchet]`: `docs/ratchets/machine/install-standard-ratchet.md`.
- `[port_host_ratchet]`: `docs/ratchets/machine/port-host-ratchet.md`.
- `[clean_tree_ratchet]`: `docs/ratchets/machine/clean-tree-ratchet.md`. Its smoke is the throwaway settings server, never the tray.
- `[personal_data_ratchet]`: `docs/ratchets/safety/personal-data-ratchet.md`. The term list is machine-local and never committed or printed.
- `[glossary_ratchet]`: `docs/ratchets/writing/glossary-ratchet.md`.
- `[security_ratchet]`: `docs/ratchets/safety/security-ratchet.md`. semgrep, pip-audit and gitleaks are isolated tools on `PATH`.
Not adopted, and why: usage track is not adopted yet for the settings page (`src/overmark/static/`), the app's only web UI; the conventions rule `git-wrapper` has no wrapper to name (the one git call outside the vendored modules is in `src/overmark/system/buildprobe.py`). There is no CI workflow: report CI as **unknown**, never green.

The e2e suite (`tests/e2e/`) opens each surface of the settings page in Chromium and is part of the gate's pytest run; a fresh `.venv` needs `python -m playwright install chromium` once per PC. It and the design review's fleet inventory sweep both boot a throwaway settings server, never the live tray: `scripts/design_review_synthetic.py`, declared under `[design.review.synthetic]` in `.fleet.toml`. A new surface gets a test that opens it and calls `surface(page, name)`. Keep the suite to a few tests.

Tests read host identity only through the `synthetic_host` fixture (`tests/host/_synthetic_host.py`, registered in `tests/conftest.py`); the `host-identity` rule fails a test that calls `getpass.getuser()` or `Path.home()` directly.

## UX surface

- design spec applies: yes
- paths:
  - src/overmark/static/**/*.{css,js,html}
- key views:
  - /          (Draw, Record, Screens, Actions and General tabs)

## Layout

See `docs/layout.md`.

## Naming

Before naming anything, read the fleet glossary (`docs/fleet-glossary.md`) and this repo's `GLOSSARY.md`. The glossary ratchet (`fleet_ratchets.glossary_ratchet`) in the gate fails a new use of a word either lists under _Avoid_.
