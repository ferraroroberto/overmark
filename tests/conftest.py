import shutil
import tempfile
from collections.abc import Iterator

import pytest
from tests.host._synthetic_host import synthetic_host  # noqa: F401 -- registers the fixture


@pytest.fixture(autouse=True, scope="session")
def temp_root_stays_empty(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch_session: pytest.MonkeyPatch
) -> Iterator[None]:
    """Send every temp file the suite (and its child processes) makes to one folder, and
    fail the run when anything is left in it, so a test cannot leak into the real temp folder.
    """
    root = tmp_path_factory.mktemp("temp-root")
    for name in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch_session.setenv(name, str(root))
    monkeypatch_session.setattr(tempfile, "tempdir", str(root))
    yield
    # pytest-playwright removes its own artifacts folder when pytest closes the config,
    # after the session fixtures end, so it is not a leak to look for here.
    leaks = [e for e in root.iterdir() if not e.name.startswith("playwright-pytest-")]
    names = sorted(entry.name for entry in leaks)
    for entry in leaks:
        shutil.rmtree(entry, ignore_errors=True)
    assert not names, f"tests left {len(names)} entries in the temp folder: {names}"


@pytest.fixture(scope="session")
def monkeypatch_session() -> Iterator[pytest.MonkeyPatch]:
    with pytest.MonkeyPatch.context() as patch:
        yield patch


@pytest.fixture(autouse=True)
def no_startup_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test that runs the server's lifespan off the network.

    The startup update check fetches the checkout's remote; here it reads an in-sync checkout
    without touching git, and the tests that want another state replace it again.
    """
    monkeypatch.setattr(
        "src.self_restart.inspect_update",
        lambda root, *, fetch: {
            "state": "up-to-date", "branch": "main", "behind": 0, "ahead": 0, "subjects": [],
        },
    )


@pytest.fixture(autouse=True)
def us_keyboard_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    """Parse hotkeys as if no keyboard layout were active, whatever keyboard runs the tests.

    Punctuation keys then resolve to their US virtual keys; a test that wants another layout
    replaces ``layout_virtual_key`` again.
    """
    monkeypatch.setattr("overmark.system.win32.layout_virtual_key", lambda _scan: 0)
