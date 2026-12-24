"""Lucide glyphs as standalone SVG text (pure, no Qt).

The glyphs come from the vendored fleet icon sprite (``_vendored/shell/icons``, copied
byte-for-byte from project-scaffolding, never edited here). A glyph the sprite
lacks is added upstream and re-vendored, never defined here.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

SPRITE = (
    Path(__file__).parents[1] / "static" / "_vendored" / "shell" / "icons" / "icons-sprite.html"
)
STROKE_WIDTH = 2.0  # Lucide's outline weight on its 24x24 grid

_SYMBOL = re.compile(r'<symbol id="i-([a-z0-9-]+)"[^>]*>(.*?)</symbol>', re.S)


@cache
def library() -> dict[str, str]:
    """Every known glyph name mapped to its inner SVG markup."""
    return {name: body.strip() for name, body in _SYMBOL.findall(SPRITE.read_text("utf-8"))}


def svg(name: str, color: str, stroke_width: float = STROKE_WIDTH) -> str:
    """A standalone 24x24 SVG document drawing glyph ``name`` in ``color``."""
    try:
        body = library()[name]
    except KeyError:
        raise KeyError(f"unknown Lucide glyph {name!r}") from None
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" color="{color}" stroke="{color}" stroke-width="{stroke_width}" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
