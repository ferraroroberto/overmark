"""Follow the pointer: dwell, the segment timeline, the cut graph and the sampler."""

import itertools
import threading

import pytest

from overmark.recording.follow import (
    Cut,
    PointerTrack,
    cuts,
    output_size,
    pointer_screen,
    switches,
    video_graph,
)
from overmark.recording.monitors import Monitor

LEFT = Monitor("left", -1920, 0, 1920, 1080)
RIGHT = Monitor("right", 0, 120, 1280, 720)
SCREENS = (LEFT, RIGHT)


def track(*spans: tuple[float, float, int | None], step: float = 0.1) -> list:
    """Samples every ``step`` seconds: ``(from, to, screen)`` spans, end exclusive."""
    samples = []
    for start, end, screen in spans:
        n = round((end - start) / step)
        samples += [(round(start + i * step, 3), screen) for i in range(n)]
    return samples


def test_screen_index_finds_the_screen_under_the_pointer() -> None:
    assert pointer_screen(SCREENS, (-10, 500)) == 0
    assert pointer_screen(SCREENS, (100, 500)) == 1
    assert pointer_screen(SCREENS, (100, 10)) is None  # above the shorter right screen
    assert pointer_screen(SCREENS, None) is None


def test_a_stay_longer_than_the_dwell_switches_from_the_moment_of_arrival() -> None:
    samples = track((0, 2, 0), (2, 4, 1))
    assert switches(samples, initial=0) == [(0.0, 0), (2.0, 1)]


def test_a_crossing_shorter_than_the_dwell_does_not_switch() -> None:
    samples = track((0, 1, 0), (1, 1.4, 1), (1.4, 3, 0))
    assert switches(samples, initial=0) == [(0.0, 0)]


def test_time_off_every_screen_neither_switches_nor_resets_the_dwell() -> None:
    samples = track((0, 1, 0), (1, 1.3, 1), (1.3, 1.6, None), (1.6, 2, 1))
    assert switches(samples, initial=0) == [(0.0, 0), (1.0, 1)]


def test_a_segment_opens_on_its_first_sample_else_on_the_initial_screen() -> None:
    assert switches(track((0, 1, 1)), initial=0) == [(0.0, 1)]
    assert switches([], initial=1) == [(0.0, 1)]
    assert switches(track((0, 1, None)), initial=1) == [(0.0, 1)]


def test_a_switch_left_unconfirmed_at_the_end_of_a_segment_is_dropped() -> None:
    assert switches(track((0, 2, 0), (2, 2.3, 1)), initial=0) == [(0.0, 0)]


def test_cuts_lay_segments_end_to_end_and_merge_the_same_screen() -> None:
    timeline = [
        ([(0.0, 0), (2.0, 1)], 4.0),
        ([(0.0, 1), (1.5, 0)], 3.0),  # resumes on the screen the last segment ended on
    ]
    assert cuts(timeline, initial=0) == [Cut(0.0, 2.0, 0), Cut(2.0, 5.5, 1), Cut(5.5, None, 0)]


def test_a_switch_past_a_segment_end_is_ignored_and_no_marks_means_one_cut() -> None:
    assert cuts([([(0.0, 0), (4.2, 1)], 4.0)], initial=0) == [Cut(0.0, None, 0)]
    assert cuts([], initial=1) == [Cut(0.0, None, 1)]


def test_the_output_is_the_widest_and_tallest_screen_rounded_to_even() -> None:
    assert output_size(SCREENS) == (1920, 1080)
    assert output_size((Monitor("odd", 0, 0, 1365, 767),)) == (1366, 768)


def test_one_cut_crops_its_screen_without_splitting() -> None:
    graph = video_graph(SCREENS, [Cut(0.0, None, 1)])
    assert "split" not in graph
    # The canvas starts at the left screen's x and the top-most y.
    assert graph.startswith("[0:v]trim=start=0.000,setpts=PTS-STARTPTS,crop=1280:720:1920:120,")
    assert "scale=1920:1080:force_original_aspect_ratio=decrease" in graph
    assert "pad=1920:1080:(ow-iw)/2:(oh-ih)/2" in graph
    assert graph.endswith("[c0]concat=n=1:v=1:a=0,format=yuv420p[vout]")


def test_several_cuts_split_trim_and_concat_in_order() -> None:
    graph = video_graph(SCREENS, [Cut(0.0, 2.0, 0), Cut(2.0, None, 1)])
    assert graph.startswith("[0:v]split=2[f0][f1];")
    assert "[f0]trim=start=0.000:end=2.000,setpts=PTS-STARTPTS,crop=1920:1080:0:0," in graph
    assert "[f1]trim=start=2.000,setpts=PTS-STARTPTS,crop=1280:720:1920:120," in graph
    assert "[c0][c1]concat=n=2:v=1:a=0" in graph


def test_no_cuts_is_an_error() -> None:
    with pytest.raises(ValueError):
        video_graph(SCREENS, [])


def test_the_pointer_track_samples_until_stopped() -> None:
    clock = itertools.count()
    probed = threading.Event()
    screens = itertools.cycle([0, 1, None])

    def probe():
        probed.set()
        return next(screens)

    pointer = PointerTrack(probe, clock=lambda: float(next(clock)), interval_s=0.001)
    pointer.start()
    probed.wait(1)
    samples = pointer.stop()
    assert samples
    assert [t for t, _s in samples] == sorted(t for t, _s in samples)
    assert {s for _t, s in samples} <= {0, 1, None}


def test_a_failed_pointer_read_counts_as_off_every_screen() -> None:
    def probe():
        raise OSError("no desktop")

    pointer = PointerTrack(probe, clock=lambda: 1.0, interval_s=0.001)
    pointer.start()
    assert pointer.stop()[0] == (1.0, None)
