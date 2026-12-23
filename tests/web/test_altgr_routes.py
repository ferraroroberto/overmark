"""The settings server and the AltGr check: a hotkey that types a character on the keyboard."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.web.fake_app import FakeApp
from tests.web.test_server import BASE, LOOPBACK, ORIGIN

from overmark.settings.config import Settings, settings_to_dict
from overmark.web.server import create_app

AT_SIGN = {"es": {(ord("2"), False): "@", (ord("D"), False): "ð"}}


@pytest.fixture
def fake() -> FakeApp:
    return FakeApp()


@pytest.fixture
def client(fake: FakeApp, tmp_path: Path) -> TestClient:
    app = create_app(
        fake, git_sha="abc1234", built_at="2026-01-01T09:00:00+00:00", pid=42, restart_dir=tmp_path
    )
    return TestClient(app, base_url=BASE, client=LOOPBACK)


def test_a_hotkey_that_types_a_character_is_refused_and_a_saved_one_is_named(client, fake) -> None:
    fake.altgr = AT_SIGN
    raw = settings_to_dict(Settings())
    raw["hotkey"]["record_pause"] = "ctrl+alt+2"
    refused = client.put("/api/settings", json=raw, headers=ORIGIN)
    assert refused.status_code == 422
    assert "Ctrl+Alt+2 types @ on this keyboard; pick another" in refused.json()["error"]
    assert fake.applied == []

    # The draw hotkey is saved as Ctrl+Alt+D, which this keyboard types as a character: the page
    # is told so, and a save of something else still goes through.
    answer = client.get("/api/settings").json()
    assert list(answer["altgr_blocked"]) == ["ctrl+alt+d"]
    answer["settings"]["fade"]["delay_seconds"] = 4.0
    assert client.put("/api/settings", json=answer["settings"], headers=ORIGIN).status_code == 200
    assert fake.current.toggle_hotkey == "ctrl+alt+d"


def test_the_layouts_name_a_saved_hotkey_that_types_a_character(client, fake) -> None:
    client.post("/api/layouts/capture", json={"name": "Desk"}, headers=ORIGIN)
    assert client.get("/api/layouts").json()["altgr_blocked"] == {}
    fake.altgr = {"es": {(ord("1"), False): "|"}}
    assert list(client.get("/api/layouts").json()["altgr_blocked"]) == ["ctrl+alt+1"]


def test_a_new_profile_is_offered_a_hotkey_the_keyboard_does_not_type(client, fake) -> None:
    fake.altgr = {"es": {(ord("1"), False): "|", (ord("2"), False): "@"}}
    answer = client.post("/api/layouts/capture", json={"name": "Desk"}, headers=ORIGIN)
    assert answer.json()["layouts"]["display_profiles"][0]["hotkey"] == "ctrl+alt+3"
