"""The settings file routes: export, check, import and undo, on the fake app of the server tests."""

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.web.fake_app import FakeApp
from tests.web.test_server import BASE, LOOPBACK

from overmark.displays.profiles import Layouts, Profile, Screen
from overmark.settings.config import Settings, settings_to_dict
from overmark.settings.settings_bundle import bundle_to_dict
from overmark.web.server import create_app

SCREEN = Screen("ABC1234-0001", "Desk Screen", 0, 0, 1920, 1080, 60, 0, True)


@pytest.fixture
def fake() -> FakeApp:
    app = FakeApp()
    app.current_layouts = Layouts([Profile("Desk", "ctrl+alt+1", [SCREEN])])
    return app


@pytest.fixture
def client(fake: FakeApp, tmp_path: Path) -> TestClient:
    app = create_app(fake, git_sha="abc1234", built_at="t", pid=42, restart_dir=tmp_path)
    return TestClient(app, base_url=BASE, client=LOOPBACK)


def _other_bundle() -> dict:
    settings = Settings()
    settings.fade.delay_seconds = 9.0
    settings.snap.jpeg_quality = 55
    return bundle_to_dict(settings, Layouts(), "2026-01-01T09:00:00+00:00")


def test_the_export_holds_both_stores_and_downloads_as_one_file(client: TestClient) -> None:
    answer = client.get("/api/settings-file/export")
    assert "overmark-settings.json" in answer.headers["content-disposition"]
    body = answer.json()
    assert (body["format"], body["version"]) == ("overmark-settings", 1)
    assert body["config"] == settings_to_dict(Settings())
    assert body["layouts"]["display_profiles"][0]["name"] == "Desk"
    assert body["exported_at"]


def test_importing_the_export_again_changes_nothing(client: TestClient, fake: FakeApp) -> None:
    exported = client.get("/api/settings-file/export").json()
    answer = client.post("/api/settings-file/import", json=exported)
    assert answer.status_code == 200
    assert answer.json()["imported"] is False
    assert answer.json()["unchanged"] is True
    assert fake.bundle_applied == []
    assert fake.backup is None


def test_a_check_says_what_an_import_replaces_and_changes_nothing(
    client: TestClient, fake: FakeApp
) -> None:
    answer = client.post("/api/settings-file/check", json=_other_bundle()).json()
    assert answer["unchanged"] is False
    assert answer["settings_changed"] == ["Fade", "Screenshot"]
    profiles = answer["layouts"][0]
    assert (profiles["label"], profiles["now"], profiles["incoming"]) == ("Display profiles", 1, 0)
    assert fake.bundle_applied == []


def test_an_import_replaces_both_stores_and_keeps_the_old_ones_to_undo(
    client: TestClient, fake: FakeApp
) -> None:
    before = settings_to_dict(fake.current)
    answer = client.post("/api/settings-file/import", json=_other_bundle())
    assert answer.status_code == 200
    assert answer.json()["imported"] is True
    assert fake.current.fade.delay_seconds == 9.0
    assert fake.current_layouts.profiles == []
    assert client.get("/api/settings-file").json() == {"undo": {"saved_at": "2026-01-01"}}

    undone = client.post("/api/settings-file/undo")
    assert undone.status_code == 200
    assert settings_to_dict(fake.current) == before
    assert [p.name for p in fake.current_layouts.profiles] == ["Desk"]
    assert client.get("/api/settings-file").json() == {"undo": None}
    assert client.post("/api/settings-file/undo").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        [],
        {"hotkey": {}},
        {"format": "overmark-settings", "version": 9, "config": {}, "layouts": {}},
    ],
)
def test_a_file_that_is_not_a_settings_file_changes_nothing(
    client: TestClient, fake: FakeApp, body: object
) -> None:
    answer = client.post("/api/settings-file/import", json=body)
    assert answer.status_code == 422
    assert answer.json()["error"]
    assert fake.bundle_applied == []
    assert fake.current_layouts.profiles[0].name == "Desk"


def test_a_value_the_checks_refuse_changes_nothing(client: TestClient, fake: FakeApp) -> None:
    bundle = _other_bundle()
    bundle["config"]["snap"]["file_prefix"] = "bad/prefix"
    answer = client.post("/api/settings-file/import", json=bundle)
    assert answer.status_code == 422
    assert fake.bundle_applied == []
    assert fake.current.snap.jpeg_quality == Settings().snap.jpeg_quality


def test_layouts_the_checks_refuse_change_nothing(client: TestClient, fake: FakeApp) -> None:
    bundle = _other_bundle()
    bundle["layouts"]["display_profiles"] = [{"name": "A", "hotkey": "", "screens": []}] * 2
    answer = client.post("/api/settings-file/import", json=bundle)
    assert answer.status_code == 422
    assert answer.json()["error"]
    assert fake.bundle_applied == []


def test_a_hotkey_clash_between_the_two_stores_is_refused(
    client: TestClient, fake: FakeApp
) -> None:
    settings = Settings()
    layouts = Layouts([Profile("Desk", settings.toggle_hotkey, [SCREEN])])
    answer = client.post("/api/settings-file/import", json=bundle_to_dict(settings, layouts, "t"))
    assert answer.status_code == 422
    assert "clash" in answer.json()["error"]
    assert fake.bundle_applied == []


def test_remote_access_stays_as_this_pc_has_it(client: TestClient, fake: FakeApp) -> None:
    fake.current.remote_access = False
    bundle = _other_bundle()
    bundle["config"]["remote_access"] = True
    client.post("/api/settings-file/import", json=bundle)
    assert fake.current.remote_access is False


def test_the_keys_sizes_and_toolbar_spots_come_from_the_file(
    client: TestClient, fake: FakeApp
) -> None:
    bundle = copy.deepcopy(_other_bundle())
    bundle["config"]["toolbar"]["positions"] = {"1920x1080": [10, 20]}
    bundle["config"]["sizes"]["text_px"] = 40
    client.post("/api/settings-file/import", json=bundle)
    assert fake.current.toolbar_positions == {"1920x1080": (10, 20)}
    assert fake.current.sizes.text_px == 40


def test_a_refusal_by_the_app_is_a_conflict_and_leaves_the_undo_copy(
    client: TestClient, fake: FakeApp
) -> None:
    bundle = _other_bundle()
    bundle["config"]["hotkey"]["toggle_draw"] = fake.taken
    answer = client.post("/api/settings-file/import", json=bundle)
    assert answer.status_code == 409
    assert fake.backup is None
