"""The e2e suite's server: the throwaway instance, never the live tray on port 8467."""

import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.e2e._surface import pytest_collection_modifyitems  # noqa: F401 -- surface capture mode

LAUNCHER = Path(__file__).resolve().parents[2] / "scripts" / "design_review_synthetic.py"
WAIT_S = 30


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    """Boot the launcher the design review also boots; closing its stdin ends it."""
    proc = subprocess.Popen(  # noqa: S603 (the repo's own launcher)
        [sys.executable, str(LAUNCHER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    watchdog = threading.Timer(WAIT_S, proc.kill)  # a launcher that never answers ends the wait
    watchdog.start()
    try:
        assert proc.stdin and proc.stdout
        line = proc.stdout.readline().strip()
        watchdog.cancel()
        assert line.startswith("URL=http://127.0.0.1:"), f"the launcher printed {line!r}"
        yield line.removeprefix("URL=")
        proc.stdin.close()
        proc.wait(WAIT_S)
    finally:
        watchdog.cancel()
        proc.kill()
        proc.wait(WAIT_S)
