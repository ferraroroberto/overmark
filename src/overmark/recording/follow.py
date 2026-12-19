"""Follow the pointer: record every screen, log which one the pointer is on, and on stop
cut the video to that screen piece by piece.

Pure apart from ``PointerTrack``, a sampling thread with an injected probe and clock.
Times are seconds from a segment's first video frame; ``cuts`` lays the segments end to
end with their measured lengths, the same way the concat join does.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from overmark.recording.monitors import Monitor, bounding_box

# Long enough that brushing past a screen edge does not switch the video, short enough
# that a deliberate move to another screen shows up at once.
DWELL_S = 0.5
SAMPLE_S = 0.1  # five samples per dwell, so a crossing is timed to a fifth of it

Sample = tuple[float, int | None]  # (seconds, screen index or None when off every screen)


def pointer_screen(monitors: tuple[Monitor, ...], pointer: tuple[int, int] | None) -> int | None:
    """The index in ``monitors`` of the screen holding ``pointer``, or None."""
    if pointer is None:
        return None
    for i, monitor in enumerate(monitors):
        if monitor.contains(*pointer):
            return i
    return None


def switches(
    samples: list[Sample], initial: int, dwell_s: float = DWELL_S
) -> list[tuple[float, int]]:
    """Where one segment shows which screen: ``(seconds, screen)``, the first at 0.

    A screen takes over once the pointer has stayed on it ``dwell_s``, from the moment
    the pointer arrived; a shorter visit, or time off every screen, changes nothing.
    The segment opens on its first sample's screen, else on ``initial``.
    """
    first = next((s for _t, s in samples if s is not None), None)
    current = initial if first is None else first
    shown: list[tuple[float, int]] = [(0.0, current)]
    candidate: int | None = None
    since = 0.0
    for t, screen in samples:
        if screen is None:
            continue
        if screen == current:
            candidate = None
            continue
        if screen != candidate:
            candidate, since = screen, t
        if t - since >= dwell_s:
            shown.append((max(since, 0.0), candidate))
            current, candidate = candidate, None
    return shown


@dataclass(frozen=True)
class Cut:
    """One stretch of the joined video showing one screen; ``end`` None runs to the end."""

    start: float
    end: float | None
    screen: int


def cuts(segments: list[tuple[list[tuple[float, int]], float]], initial: int) -> list[Cut]:
    """The whole recording's cuts from each segment's ``(switch points, length)``."""
    marks: list[tuple[float, int]] = []
    offset = 0.0
    for points, length in segments:
        for t, screen in points:
            if t < length:
                marks.append((offset + t, screen))
        offset += length
    if not marks:
        marks = [(0.0, initial)]
    merged: list[tuple[float, int]] = []
    for t, screen in marks:
        if merged and merged[-1][1] == screen:
            continue
        merged.append((t, screen))
    starts = [0.0] + [t for t, _s in merged[1:]]
    ends: list[float | None] = [*starts[1:], None]
    return [Cut(s, e, screen) for s, e, (_t, screen) in zip(starts, ends, merged, strict=True)]


def output_size(monitors: tuple[Monitor, ...]) -> tuple[int, int]:
    """One frame size for every cut: the widest and tallest screen, rounded up to even."""
    width = max(m.width for m in monitors)
    height = max(m.height for m in monitors)
    return width + width % 2, height + height % 2


def video_graph(monitors: tuple[Monitor, ...], parts: list[Cut], source: str = "0:v") -> str:
    """The filter graph from the composed all-screens video to ``[vout]``.

    Each cut is trimmed, cropped to its screen and fitted into one output size, so a
    smaller screen is scaled and letterboxed rather than changing the frame size.
    """
    if not parts:
        raise ValueError("at least one cut is needed")
    left, top, _w, _h = bounding_box(list(monitors))
    width, height = output_size(monitors)
    chains = []
    if len(parts) > 1:
        splits = "".join(f"[f{i}]" for i in range(len(parts)))
        chains.append(f"[{source}]split={len(parts)}{splits}")
    for i, part in enumerate(parts):
        label = f"[f{i}]" if len(parts) > 1 else f"[{source}]"
        m = monitors[part.screen]
        end = f":end={part.end:.3f}" if part.end is not None else ""
        chains.append(
            f"{label}trim=start={part.start:.3f}{end},setpts=PTS-STARTPTS,"
            f"crop={m.width}:{m.height}:{m.x - left}:{m.y - top},"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1[c{i}]"
        )
    pieces = "".join(f"[c{i}]" for i in range(len(parts)))
    chains.append(f"{pieces}concat=n={len(parts)}:v=1:a=0,format=yuv420p[vout]")
    return ";".join(chains)


class PointerTrack:
    """Samples which screen the pointer is on, every ``interval_s``, on its own thread."""

    def __init__(
        self,
        probe: Callable[[], int | None],
        clock: Callable[[], float] = time.perf_counter,
        interval_s: float = SAMPLE_S,
    ) -> None:
        self._probe = probe
        self._clock = clock
        self._interval_s = interval_s
        self._samples: list[Sample] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="overmark-follow", daemon=True)
        self._thread.start()

    def stop(self) -> list[Sample]:
        """End sampling; the samples carry the clock's own times."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        return list(self._samples)

    def _run(self) -> None:
        while True:
            try:
                screen = self._probe()
            except OSError:
                screen = None  # a failed pointer read counts as off every screen
            self._samples.append((self._clock(), screen))
            if self._stop.wait(self._interval_s):
                return
