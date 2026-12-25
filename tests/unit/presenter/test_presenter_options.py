"""The presenter block's checks and the timer's countdown."""

import pytest

from overmark.presenter.options import (
    ENDING,
    MAX_CUE_CHARS,
    OVER,
    RUNNING,
    PresenterOptions,
    countdown,
    options_from_dict,
    options_to_dict,
    parse_cues,
    parse_timer_minutes,
)


def test_the_block_round_trips_and_a_bad_value_takes_its_default() -> None:
    options = PresenterOptions(timer_minutes=25, cues="Welcome\nAgenda")
    assert options_from_dict(options_to_dict(options)) == options
    assert options_from_dict({"timer_minutes": 0, "cues": 7}) == PresenterOptions()
    assert options_from_dict(None) == PresenterOptions()


@pytest.mark.parametrize("value", [0, 241, 2.5, True, "10"])
def test_a_timer_length_outside_whole_minutes_from_1_to_240_is_refused(value) -> None:
    with pytest.raises(ValueError):
        parse_timer_minutes(value)


def test_cues_are_trimmed_and_capped() -> None:
    assert parse_cues("  Intro  \n") == "Intro"
    with pytest.raises(ValueError, match="at most"):
        parse_cues("x" * (MAX_CUE_CHARS + 1))


def test_the_countdown_rounds_up_warns_in_the_last_minute_and_counts_the_overrun() -> None:
    assert countdown(600, 0) == ("10:00", RUNNING)
    assert countdown(600, 0.2) == ("10:00", RUNNING)  # 9:59.8 left still reads 10:00
    assert countdown(600, 540) == ("01:00", ENDING)
    assert countdown(600, 599.5) == ("00:01", ENDING)
    assert countdown(600, 600) == ("00:00", OVER)
    assert countdown(600, 665) == ("+01:05", OVER)
    assert countdown(7200, 0) == ("2:00:00", RUNNING)
