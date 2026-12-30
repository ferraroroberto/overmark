"""Starting on packages that do not match the code: said where it is seen, never a silent exit."""

import pytest
from fleet_helpers import web_components

from overmark import __main__ as entry


def test_an_older_package_stops_the_start_and_names_the_fix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse() -> None:
        raise web_components.WebComponentsError(
            "fleet-helpers 1.5.0 is installed and 1.6.0 is pinned"
        )

    monkeypatch.setattr(web_components, "static_root", refuse)
    said: list[str] = []
    assert entry.start(show=said.append) == 1
    assert "1.5.0 is installed and 1.6.0 is pinned" in said[0]
    assert "pip install -r requirements.txt" in said[0]


def test_a_package_from_before_the_web_components_says_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing(name: str) -> None:
        raise ImportError(f"No module named {name!r}")

    monkeypatch.setattr(entry, "import_module", missing)
    said: list[str] = []
    assert entry.start(show=said.append) == 1
    assert "pip install -r requirements.txt" in said[0]
