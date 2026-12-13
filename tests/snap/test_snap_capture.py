"""A window excluded from capture, as the toolbar is, is absent from the screenshot's grab."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROBE = Path(__file__).with_name("_excluded_window_probe.py")
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(sys.platform != "win32", reason="the grab is Windows GDI")
def test_an_excluded_window_is_left_out_of_the_grab() -> None:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)])}
    env.pop("QT_QPA_PLATFORM", None)  # this one needs the real desktop
    result = subprocess.run(
        [sys.executable, str(PROBE)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode == 3:
        pytest.skip("no observable desktop: the visible window did not show in a grab")
    assert result.returncode == 0, result.stderr
    visible, excluded = map(int, result.stdout.split())
    assert visible == 100  # the control: the same window, not excluded, is seen in full
    assert excluded == 0
