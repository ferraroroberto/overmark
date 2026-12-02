import pytest
from tests.host._synthetic_host import synthetic_host  # noqa: F401 -- registers the fixture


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
