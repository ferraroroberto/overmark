"""The native layout scan: what this PC answers, never what it must answer."""

import sys

import pytest

from overmark.altgr.native import altgr_table

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="reads Windows keyboard layouts")


@windows_only
def test_the_scan_answers_printable_characters_only() -> None:
    table = altgr_table()
    for keys in table.values():
        assert keys, "a layout that types nothing is left out"
        for (vk, shift), character in keys.items():
            assert isinstance(shift, bool)
            assert 0x20 <= vk <= 0x5A
            assert character.isprintable()


def test_a_scan_off_windows_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("overmark.altgr.native.IS_WINDOWS", False)
    assert altgr_table() == {}
