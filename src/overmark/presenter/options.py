"""Presenter-pane settings and the timer's countdown. Pure Python, no Qt, so all of it is tested.

The ``presenter`` block of ``config.json`` holds the timer's length and the cue card's text. The
countdown runs from that length to zero and then counts the time over, which the pane shows in
the danger colour so an overrun is plain at a glance.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

MIN_TIMER_MINUTES = 1
MAX_TIMER_MINUTES = 240
MAX_CUE_CHARS = 2000  # a card of notes, not a script
# The last stretch before zero, shown in the attention colour.
WARNING_SECONDS = 60

# The countdown's phases, which pick the pane's colour.
RUNNING = "running"
ENDING = "ending"
OVER = "over"


@dataclass
class PresenterOptions:
    timer_minutes: int = 10
    cues: str = ""


def parse_timer_minutes(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"the timer length must be a whole number of minutes, got {value!r}")
    if not MIN_TIMER_MINUTES <= value <= MAX_TIMER_MINUTES:
        raise ValueError(
            f"the timer length must be from {MIN_TIMER_MINUTES} to {MAX_TIMER_MINUTES} minutes"
        )
    return value


def parse_cues(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("the cue card must be text")
    text = value.strip()
    if len(text) > MAX_CUE_CHARS:
        raise ValueError(f"the cue card has at most {MAX_CUE_CHARS} characters")
    return text


def options_from_dict(raw: Any) -> PresenterOptions:
    """Build options from the parsed ``presenter`` block; a bad value is logged and takes its
    default."""
    base = PresenterOptions()
    if not isinstance(raw, dict):
        return base

    def checked(parse, key: str, default):
        if key not in raw:
            return default
        try:
            return parse(raw[key])
        except ValueError as exc:
            log.warning(
                "⚠️ config: presenter.%s=%r invalid (%s); using %r", key, raw[key], exc, default
            )
            return default

    return PresenterOptions(
        timer_minutes=checked(parse_timer_minutes, "timer_minutes", base.timer_minutes),
        cues=checked(parse_cues, "cues", base.cues),
    )


def options_to_dict(options: PresenterOptions) -> dict[str, Any]:
    return {"timer_minutes": options.timer_minutes, "cues": options.cues}


def countdown(total_seconds: int, elapsed_seconds: float) -> tuple[str, str]:
    """The timer's text and phase ``elapsed_seconds`` into a countdown of ``total_seconds``:
    the time left (rounded up, so it reads 00:00 only once the time is up), then ``+`` the time
    over."""
    left = total_seconds - elapsed_seconds
    if left > 0:
        whole = int(left) + (0 if left == int(left) else 1)
        phase = ENDING if left <= WARNING_SECONDS else RUNNING
        return _clock(whole), phase
    over = int(-left)
    return ("+" + _clock(over)) if over else _clock(0), OVER


def _clock(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"
