"""The clipboard payloads: the file list File Explorer pastes and the DIB older apps read."""

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402

from overmark.snap.clipboard import dib_from_bmp, file_drop  # noqa: E402
from overmark.snap.overlay import encode  # noqa: E402


def test_the_file_list_names_one_file_wide_and_double_terminated(tmp_path: Path) -> None:
    target = tmp_path / "shot.jpg"
    block = file_drop(target)
    offset, _x, _y, _non_client, wide = struct.unpack("<IiiII", block[:20])
    assert (offset, wide) == (20, 1)
    assert block[20:].decode("utf-16-le") == str(target.resolve()) + "\0\0"


def test_the_dib_is_the_bmp_without_its_file_header() -> None:
    image = QImage(4, 3, QImage.Format.Format_RGB888)
    image.fill(QColor("#336699"))
    dib = dib_from_bmp(encode(image, "BMP"))
    header_size, width, height = struct.unpack("<Iii", dib[:12])
    assert (header_size, width, height) == (40, 4, 3)  # BITMAPINFOHEADER, bottom-up rows
    with pytest.raises(ValueError, match="not a BMP"):
        dib_from_bmp(b"PNG data")
