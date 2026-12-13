"""The ``snap`` block of config.json: defaults, key-by-key fallback, the default folder."""

from pathlib import Path

import pytest

from overmark.snap.options import (
    SnapOptions,
    options_from_dict,
    options_to_dict,
    resolve_folder,
    validate_prefix,
)


def test_the_block_round_trips() -> None:
    options = SnapOptions(enabled=False, folder="D:/shots", jpeg_quality=75, file_prefix="x")
    assert options_from_dict(options_to_dict(options)) == options


def test_a_bad_value_takes_its_default_and_keeps_the_rest() -> None:
    options = options_from_dict(
        {"jpeg_quality": 0, "file_prefix": "a/b", "show_loupe": "yes", "hold_to_capture": True}
    )
    assert options == SnapOptions(hold_to_capture=True)


@pytest.mark.parametrize(
    ("prefix", "message"),
    [("", "must not be empty"), ("x" * 41, "limited to 40"), ("a:b", "cannot contain :")],
)
def test_a_prefix_windows_cannot_use_is_refused(prefix: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        validate_prefix(prefix)


def test_an_empty_folder_means_pictures_overmark(tmp_path: Path) -> None:
    assert resolve_folder("", tmp_path) == tmp_path / "Overmark"
    assert resolve_folder(str(tmp_path / "mine"), Path("unused")) == tmp_path / "mine"
