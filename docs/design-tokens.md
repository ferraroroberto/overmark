# Design tokens in Qt

Fleet-wide decisions this repo follows are in the [architecture decision register](https://github.com/ferraroroberto/project-scaffolding/blob/main/docs/architecture-decisions.md); this document records only the decisions local to this repo.

Overmark's own Qt chrome (toolbar pill and handle, cheat-sheet, recording chip, display-profile prompt, tray menu, tray icon) follows the fleet design system: `design.md` (light) and `design.dark.md` (dark). The system is written for web apps (CSS custom properties, PWA shell, bottom-tab nav), so this file records how it maps onto a Qt desktop app. The ink palette, stroke widths and outlines are not chrome and are not covered here: they are tuned to survive video compression.

`src/overmark/theme/theme.py` is the one token module. No other chrome module holds a colour literal; `tests/test_design_tokens.py` fails if one appears, if light and dark ever define different token sets, if a glyph the UI uses stops rendering, or if the tray icon loses its brand tile or its keep-awake badge.

## Why the fleet design checks don't run here

- The settings page (`src/overmark/static/`) is a web page and does go through the design-sync lint: its tokens are CSS custom properties in `app.css`, its components are vendored, and `.fleet.toml` `[[design.accepted]]` records the one finding that does not apply (no rendered-geometry leg in the e2e suite); its tabs are the vendored `nav` component. The rest of this file is about the Qt chrome.
- For the Qt chrome, the design-sync lint finds no CSS, so it says nothing about drift. In its place, the values in `theme.LIGHT` and `theme.DARK` were compared one by one with the hex tokens in both spec files, and they match.
- The design review drives a running web app in a browser. A Qt window can't be loaded that way. Surfaces were checked by eye from local renders of each one in light and dark.

## Colours

`theme.LIGHT` and `theme.DARK` use the spec's token names with `_` for `-`. The spec's `color-mix()` tints become rgba at the same percentage (16% is alpha 41, 24% is 61, 28% is 71).

| Spec token | Qt use |
|---|---|
| `card` | toolbar pill, recording chip, display-profile prompt, tooltips |
| `border` | the hairline round the pill, menus, cheat-sheet, chip and prompt; menu separator and column rule; ghost-button border |
| `border-muted` | dark control fill; dark menu and cheat-sheet surface |
| `canvas-subtle` | light control fill; light menu and cheat-sheet surface; disabled button |
| `fg` / `fg-muted` | text and secondary text; icon glyph on hover / at rest |
| `accent` | focus ring, selected-swatch ring |
| `accent-fill` + `accent-fg` | the Draw toggle while drawing; the prompt's Keep button |
| `accent-soft` + `accent-text` (+ `accent-border-soft`) | selected tool; `accent-soft` alone is the menu's highlighted row |
| `accent-border-strong` | the primary button's hairline |
| `control-border` | input boundaries, swatch rim, scrollbar handle |
| `danger` | the recording dot |
| `danger-text` | the tray menu's Quit row |

## Type, spacing, shapes

| Spec | Qt |
|---|---|
| `body-sm`, `label` (14px, 400 / 600) | default text, button and tab labels, the chip |
| `heading-md` (20px / 700) | the prompt's question |
| `spacing` xs 4 / sm 8 / md 16 / lg 24, gutter 12 | `SPACE_*`, `GUTTER` |
| `rounded` sm 8 / md 12 / lg 16 | `RADIUS_*` |
| `control.height` 36 | inputs, buttons, the recording chip |
| `hit-target.min` 44 | every toolbar control and swatch |

The font is Segoe UI, Windows' `system-ui` face.

## Menus

`theme/menu.py` is the one menu style (the design system's `row-menu`): the toolbar's group menus, the tray menu and its submenu are `RowMenu`s, and the cheat-sheet uses its surface and row measures for the three-column variant. A proxy style draws the rows because a style sheet cannot colour one item or the shortcut hint. The optional theme shadow is left off.

## Icons

Lucide, 24×24 on a 2px stroke. The sprite is project-scaffolding's icon component, read from the pinned `fleet-helpers` package. The Qt side uses only the sprite; the settings page also loads the component's JS helper, which `row-menu` imports. `glyphs.py` reads the sprite; `icons.py` renders a glyph to a `QIcon` whose modes carry the icon-button states (rest `fg-muted`, hover `fg`, checked `accent-text`), so the button itself stays unpainted. A glyph the sprite lacks is added upstream and re-vendored, never defined here. Sizes follow `icons.size`: 16 inline (menus and cheat-sheet), 20 for the toolbar's standalone controls.

## Tray icon

The fleet brand tile (project-scaffolding `brand_gen`): the Lucide `pencil` master stroked `#F0F0F0` at 2.6px on a `#0A0A0A` square with 12% padding. It is the same in either theme, so the identity never flips. Overmark renders it at runtime rather than loading a generated `.ico`, because it carries live state: keep-awake armed adds a dark-theme `success` badge in the bottom-right corner, ringed in the tile colour.

## Where Overmark differs from the web contract

- **Theme follows Windows.** The web contract asks for an in-app light/dark toggle; Overmark follows the system scheme and restyles live when it changes. A desktop overlay has no main view to host the toggle.
- **No bottom nav, page header or text-size setting in Qt.** These are PWA-shell contracts; the Qt surfaces are a toolbar, a tray and the cheat-sheet. Settings is the web page, which has them.
- **Native widgets where Qt draws them**: checkbox indicators and spin-box arrows.
