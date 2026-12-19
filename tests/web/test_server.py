"""The settings server's routes, on a fake app: what the page reads, saves and is refused."""

import copy
import json
import re
import shutil
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pytest
from fastapi.testclient import TestClient
from src import password
from src.remote_bind import STATE_NO_PASSWORD, STATE_SELF_SIGNED, Bind, hint, resolve_bind

from overmark.altgr.collision import AltGrTable
from overmark.buildprobe import VERSION_PATH
from overmark.config import Settings, settings_to_dict
from overmark.displays.profiles import Layouts, LayoutsError, Screen
from overmark.outcome import DONE
from overmark.scenes.model import Scene, Step, find
from overmark.scenes.runner import SceneRunner, report
from overmark.sweep.model import RuleOutcome
from overmark.web import server
from overmark.web.server import WebServer, create_app
from overmark.workspaces.model import Spot, WorkspaceError

LOOPBACK = ("127.0.0.1", 50000)
BASE = "http://127.0.0.1:8467"
NOTES = Spot(r"C:\Apps\Notes\notes.exe", "NotesWindow", "*", 1, 0, 0, 960, 1040)
# A script or stylesheet named by the page or imported by a module.
ASSET_URL = re.compile(
    r"""(?:\bsrc=|\bhref=|\bfrom\s|\bimport\s*\(|^import\s)\s*["']"""
    r"""((?:\.\.?/|/static/)[^"']+\.(?:js|css)(?:\?v=\w+)?)["']""",
    re.MULTILINE,
)


class FakeApp:
    """Stands in for the tray: holds settings and refuses one hotkey as taken."""

    def __init__(self) -> None:
        self.current = Settings()
        self.applied: list[Settings] = []
        self.taken = "ctrl+alt+y"
        self.current_layouts = Layouts()
        self.altgr: AltGrTable = {}
        self.screens_now = [Screen("ABC1234-0001", "Desk Screen", 0, 0, 1920, 1080, 60, 0, True)]
        self.applied_profiles: list[int] = []
        self.windows_now = [NOTES]
        self.left_out = ["\"Admin Console\" (console.exe)"]
        self.applied_workspaces: list[int] = []
        self.waiting: list = []  # a workspace step's answer, held until the test gives it
        self.scenes = SceneRunner(self._perform, lambda _ms, _work: lambda: None, lambda: "t")
        self.sweeps = 0

    def _perform(self, step: Step, done) -> None:
        if step.kind == "workspace":
            self.waiting.append(done)
        else:
            done(DONE, "")

    def settings(self) -> Settings:
        return copy.deepcopy(self.current)

    def apply(self, settings: Settings) -> str | None:
        if settings.toggle_hotkey == self.taken:
            return f"{self.taken.upper()} is already used by another application."
        self.applied.append(settings)
        self.current = settings
        return None

    def microphones(self, ffmpeg_path: str) -> list[str]:
        return ["Desk Mic"] if not ffmpeg_path else []

    def system_audio(self) -> list[str]:
        return ["Desk Speakers"]

    def screens(self) -> list[str]:
        return ["Screen 1: 1920×1080 at 0, 0"]

    def pick_folder(self, start: str) -> str | None:
        return start + "\\picked"

    def altgr_table(self) -> AltGrTable:
        return self.altgr

    def layouts(self) -> Layouts:
        return copy.deepcopy(self.current_layouts)

    def apply_layouts(self, layouts: Layouts) -> str | None:
        if any(profile.hotkey == self.taken for profile in layouts.profiles):
            return f"{self.taken.upper()} is already used by another application."
        self.current_layouts = layouts
        return None

    def capture_screens(self) -> list[Screen]:
        if not self.screens_now:
            raise LayoutsError("Could not read the connected screens")
        return list(self.screens_now)

    def apply_display_profile(self, index: int) -> str | None:
        if index >= len(self.current_layouts.profiles):
            return "There is no such display profile."
        self.applied_profiles.append(index)
        return None

    def capture_windows(self) -> tuple[list[Spot], list[str]]:
        if not self.windows_now:
            raise WorkspaceError("No open window to save")
        return list(self.windows_now), list(self.left_out)

    def apply_workspace(self, index: int) -> str | None:
        if index >= len(self.current_layouts.workspaces):
            return "There is no such workspace."
        self.applied_workspaces.append(index)
        return None

    def scene_report(self) -> dict:
        return report(self.current_layouts.scenes, self.scenes)

    def run_scene(self, name: str) -> str | None:
        return self.scenes.run(find(self.current_layouts.scenes, name))

    def run_sweep(self) -> list[RuleOutcome]:
        self.sweeps += 1
        return [
            RuleOutcome("Minimise mail.exe", "done", "minimised 1 window"),
            RuleOutcome("Minimise chat.exe", "failed", '"Admin Chat" is not responding'),
        ]

    def undo_sweep(self) -> str:
        return "Share-safe sweep undone: brought back 1 window."


@pytest.fixture
def fake() -> FakeApp:
    return FakeApp()


@pytest.fixture
def client(fake: FakeApp, tmp_path: Path) -> TestClient:
    app = create_app(
        fake, git_sha="abc1234", built_at="2026-01-01T09:00:00+00:00", pid=42, restart_dir=tmp_path
    )
    return TestClient(app, base_url=BASE, client=LOOPBACK)


def test_version_carries_what_the_restart_check_and_footer_read(client: TestClient) -> None:
    answer = client.get(VERSION_PATH).json()
    assert answer == {
        "app": "overmark",
        "git_sha": "abc1234",
        "built_at": "2026-01-01T09:00:00+00:00",
        "pid": 42,
    }


def test_every_answer_carries_the_security_headers(client: TestClient) -> None:
    for path in ("/", VERSION_PATH, "/api/missing"):
        headers = client.get(path).headers
        assert headers["x-frame-options"] == "DENY"
        assert headers["content-security-policy"] == "frame-ancestors 'none'"
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"


def test_a_refused_caller_still_gets_the_security_headers(fake: FakeApp, tmp_path: Path) -> None:
    app = create_app(fake, git_sha="abc1234", built_at="t", pid=1, restart_dir=tmp_path)
    remote = TestClient(app, base_url=BASE, client=("192.0.2.10", 50000))
    refused = remote.get("/api/settings")
    assert refused.status_code == 403
    assert refused.headers["x-frame-options"] == "DENY"


def test_the_page_carries_the_inline_icon_sprite(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert server.SPRITE_MARK not in response.text
    assert server.SHEETS_MARK not in response.text
    assert 'id="textSheet"' in response.text
    assert 'id="i-settings"' in response.text
    assert response.headers["cache-control"] == server.PAGE_CACHE


def test_the_page_comes_back_compressed(client: TestClient) -> None:
    response = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"
    assert 'id="i-settings"' in response.text


def test_a_small_answer_and_an_icon_stay_uncompressed(client: TestClient) -> None:
    small = client.get(VERSION_PATH, headers={"Accept-Encoding": "gzip"})
    icon = client.get("/static/icon-512.png", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in small.headers
    assert icon.status_code == 200
    assert "content-encoding" not in icon.headers


def test_a_reopened_page_answers_304_until_the_build_changes(
    fake: FakeApp, tmp_path: Path, client: TestClient
) -> None:
    etag = client.get("/").headers["etag"]
    assert etag.startswith('W/"')
    for header in (etag, etag.removeprefix("W/"), f'"other", {etag}', "*"):
        repeat = client.get("/", headers={"If-None-Match": header})
        assert repeat.status_code == 304
        assert repeat.content == b""
        assert repeat.headers["cache-control"] == server.PAGE_CACHE
    assert client.get("/", headers={"If-None-Match": 'W/"other"'}).status_code == 200
    next_build = create_app(
        fake, git_sha="def5678", built_at="2026-01-02T09:00:00+00:00", pid=43, restart_dir=tmp_path
    )
    after = TestClient(next_build, base_url=BASE, client=LOOPBACK)
    assert after.get("/", headers={"If-None-Match": etag}).status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_every_script_and_stylesheet_revalidates_at_a_stamped_url(client: TestClient) -> None:
    found: set[str] = set()
    pending = ["/"]
    while pending:
        at = pending.pop()
        for name in ASSET_URL.findall(client.get(at).text):
            url = urljoin(at, name)
            if url not in found:
                found.add(url)
                pending.append(url)
    paths = {urlsplit(url).path for url in found}
    assert "/static/_vendored/page-foot/restart-sheet.js" in paths
    assert len(paths) == len(found)  # one URL per file, or a module loads twice
    for url in found:
        assert urlsplit(url).query.startswith("v="), url
    for url in [*found, "/static/icon-180.png"]:
        first = client.get(url)
        assert first.headers.get("cache-control") == "no-cache", url
        again = client.get(url, headers={"If-None-Match": first.headers["etag"]})
        assert (again.status_code, again.headers["cache-control"]) == (304, "no-cache"), url


def test_a_module_changed_without_a_restart_is_sent_again(
    fake: FakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    static = tmp_path / "static"
    shutil.copytree(server.STATIC_DIR, static)
    monkeypatch.setattr(server, "STATIC_DIR", static)
    app = create_app(
        fake, git_sha="abc1234", built_at="2026-01-01T09:00:00+00:00", pid=42, restart_dir=tmp_path
    )
    client = TestClient(app, base_url=BASE, client=LOOPBACK)
    etag = client.get("/static/common.js").headers["etag"]
    with (static / "common.js").open("a", encoding="utf-8") as module:
        module.write("\nexport const added = 1;\n")
    after = client.get("/static/common.js", headers={"If-None-Match": etag})
    assert after.status_code == 200
    assert "added" in after.text


def test_settings_round_trip_and_apply_live(client: TestClient, fake: FakeApp) -> None:
    body = client.get("/api/settings").json()
    assert body["settings"] == settings_to_dict(Settings())
    assert body["choices"]["frame_rates"]

    body["settings"]["fade"]["delay_seconds"] = 4.0
    response = client.put("/api/settings", json=body["settings"])
    assert response.status_code == 200
    assert response.json()["settings"]["fade"]["delay_seconds"] == 4.0
    assert fake.applied[-1].fade.delay_seconds == 4.0


def test_a_clash_is_refused_before_the_app_sees_it(client: TestClient, fake: FakeApp) -> None:
    raw = settings_to_dict(Settings())
    raw["hotkey"]["record_pause"] = raw["hotkey"]["toggle_draw"]
    response = client.put("/api/settings", json=raw)
    assert response.status_code == 422
    assert response.json()["error"].startswith("Hotkeys clash:")
    assert fake.applied == []


def test_a_hotkey_another_program_holds_changes_nothing(client: TestClient, fake: FakeApp) -> None:
    raw = settings_to_dict(Settings())
    raw["hotkey"]["toggle_draw"] = fake.taken
    response = client.put("/api/settings", json=raw)
    assert response.status_code == 409
    assert "already used" in response.json()["error"]
    assert fake.current.toggle_hotkey == Settings().toggle_hotkey


def test_a_bad_interval_is_refused(client: TestClient) -> None:
    raw = settings_to_dict(Settings())
    raw["keep_awake"]["interval_seconds"] = 1
    response = client.put("/api/settings", json=raw)
    assert response.status_code == 422
    assert response.json()["error"].startswith("Keep-awake: Interval")


def test_bad_presenter_values_and_sweep_rules_are_refused(client: TestClient) -> None:
    raw = settings_to_dict(Settings())
    raw["presenter"]["timer_minutes"] = 0
    response = client.put("/api/settings", json=raw)
    assert response.status_code == 422
    assert response.json()["error"].startswith("Presenter timer:")

    raw = settings_to_dict(Settings())
    raw["sweep"]["rules"].append({"action": "minimize", "program": r"C:\Apps\chat.exe"})
    response = client.put("/api/settings", json=raw)
    assert response.status_code == 422
    assert response.json()["error"].startswith("Share-safe sweep: Sweep rule 6")


def test_a_presenter_hotkey_may_not_take_another_ones_combo(client: TestClient) -> None:
    raw = settings_to_dict(Settings())
    raw["hotkey"]["share_sweep"] = raw["hotkey"]["screenshot"]
    response = client.put("/api/settings", json=raw)
    assert response.status_code == 422
    assert "Share-safe sweep" in response.json()["error"]


def test_the_sweep_answers_with_each_rule_and_undo_with_its_notice(
    client: TestClient, fake: FakeApp
) -> None:
    answer = client.post("/api/sweep", headers={"Origin": BASE}).json()
    assert fake.sweeps == 1
    assert [rule["status"] for rule in answer["rules"]] == ["done", "failed"]
    assert answer["rules"][1] == {
        "rule": "Minimise chat.exe",
        "status": "failed",
        "reason": '"Admin Chat" is not responding',
    }
    assert answer["headline"].startswith("Share-safe sweep: 1 done, 1 failed.")
    undone = client.post("/api/sweep/undo", headers={"Origin": BASE}).json()
    assert undone == {"headline": "Share-safe sweep undone: brought back 1 window."}


def test_devices_and_folder_pick(client: TestClient) -> None:
    assert client.get("/api/devices").json() == {
        "microphones": ["Desk Mic"],
        "system_audio": ["Desk Speakers"],
        "screens": ["Screen 1: 1920×1080 at 0, 0"],
    }
    picked = client.post("/api/pick-folder", json={"start": "D:\\videos"}, headers={"Origin": BASE})
    assert picked.json() == {"folder": "D:\\videos\\picked"}


def test_restart_is_offered_with_update(client: TestClient) -> None:
    body = client.get("/api/restart").json()
    assert [t["id"] for t in body["targets"]] == ["app"]
    assert body["update"] is True


def _startup_answer(client: TestClient) -> dict:
    """The startup check runs on a thread; wait for it to leave `checking`."""
    for _ in range(100):
        body = client.get("/api/restart/startup-check").json()
        if body["state"] != "checking":
            return body
        time.sleep(0.05)
    raise AssertionError("the startup check never answered")


def test_the_startup_check_runs_once_and_names_the_apps_own_target(
    fake: FakeApp, tmp_path: Path
) -> None:
    app = create_app(fake, git_sha="", built_at="", pid=1, restart_dir=tmp_path)
    with TestClient(app, base_url=BASE, client=LOOPBACK) as running:
        answer = _startup_answer(running)
    assert answer["state"] == "up-to-date"
    assert answer["target"] == "app"
    assert answer["auto_update"] is False


def test_a_checkout_that_is_behind_is_reported_and_not_pulled_while_the_setting_is_off(
    fake: FakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "src.self_restart.inspect_update",
        lambda root, *, fetch: {
            "state": "behind", "branch": "main", "behind": 2, "ahead": 0, "subjects": ["a", "b"],
        },
    )
    monkeypatch.setattr(
        "src.self_restart.pull_update", lambda *a, **k: pytest.fail("pulled with auto-update off")
    )
    app = create_app(fake, git_sha="", built_at="", pid=1, restart_dir=tmp_path)
    with TestClient(app, base_url=BASE, client=LOOPBACK) as running:
        answer = _startup_answer(running)
    assert answer["state"] == "behind"
    assert "pull" not in answer


def test_update_automatically_is_off_by_default_and_the_owner_can_turn_it_on(
    client: TestClient,
) -> None:
    assert client.get("/api/restart/auto-update").json() == {"enabled": False}
    turned_on = client.post(
        "/api/restart/auto-update", json={"enabled": True}, headers={"Origin": BASE}
    )
    assert turned_on.status_code == 200
    assert client.get("/api/restart/auto-update").json() == {"enabled": True}


def test_the_settings_server_runs_the_lifespan_the_startup_check_needs(
    fake: FakeApp, tmp_path: Path
) -> None:
    app = create_app(fake, git_sha="", built_at="", pid=1, restart_dir=tmp_path)
    web = WebServer(app, port=0)
    assert web.start()
    try:
        body = {}
        for _ in range(100):
            url = f"http://127.0.0.1:{web.port}/api/restart/startup-check"
            try:
                with urllib.request.urlopen(url, timeout=2) as response:
                    body = json.loads(response.read())
            except OSError:
                body = {}
            if body.get("state") not in (None, "checking", "not-started"):
                break
            time.sleep(0.05)
        assert body["state"] == "up-to-date"
    finally:
        web.stop()


def test_a_request_from_another_machine_is_refused(fake: FakeApp, tmp_path: Path) -> None:
    app = create_app(fake, git_sha="", built_at="", pid=1, restart_dir=tmp_path)
    remote = TestClient(app, base_url=BASE, client=("192.0.2.10", 50000))
    assert remote.get("/api/settings").status_code == 403


def test_a_page_on_another_host_name_is_refused(fake: FakeApp, tmp_path: Path) -> None:
    app = create_app(fake, git_sha="", built_at="", pid=1, restart_dir=tmp_path)
    rebound = TestClient(app, base_url="http://attacker.example:8467", client=LOOPBACK)
    assert rebound.get("/api/settings").status_code == 403


def test_a_write_from_another_site_is_refused(client: TestClient, fake: FakeApp) -> None:
    raw = settings_to_dict(Settings())
    response = client.put("/api/settings", json=raw, headers={"Origin": "http://other.example"})
    assert response.status_code == 403
    assert fake.applied == []


def test_a_stuck_app_answers_503(fake: FakeApp, tmp_path: Path) -> None:
    def stuck() -> Settings:
        raise TimeoutError("the app did not answer within 15 s")

    fake.settings = stuck
    app = create_app(fake, git_sha="", built_at="", pid=1, restart_dir=tmp_path)
    response = TestClient(app, base_url=BASE, client=LOOPBACK).get("/api/settings")
    assert response.status_code == 503
    assert "did not answer" in response.json()["error"]


def _read_version(port: int) -> dict:
    """The served version, retried while the server thread is still starting."""
    url = f"http://127.0.0.1:{port}{VERSION_PATH}"
    deadline = time.monotonic() + 5
    while True:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                return json.loads(response.read())
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)


def test_server_serves_on_loopback_and_a_taken_port_is_reported(fake: FakeApp, tmp_path) -> None:
    app = create_app(fake, git_sha="deadbeef", built_at="x", pid=7, restart_dir=tmp_path)
    first = WebServer(app, port=0)
    assert first.start()
    try:
        assert _read_version(first.port)["git_sha"] == "deadbeef"
        assert WebServer(app, port=first.port).start() is False
    finally:
        first.stop()


# ----- remote access: another device signs in, this PC stays free --------------------------

REMOTE = ("192.0.2.10", 50000)
SECRET = "correct horse"
REMOTE_BIND = Bind("0.0.0.0", 8467, STATE_SELF_SIGNED, Path("cert.pem"), Path("key.pem"))
REMOTE_BASE = "https://192.0.2.1:8467"


@pytest.fixture
def password_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "app_password.json"
    monkeypatch.setenv("APP_PASSWORD_FILE", str(path))
    return path


def _remote_app(fake: FakeApp, tmp_path: Path, bind: Bind = REMOTE_BIND):
    return create_app(
        fake, git_sha="abc1234", built_at="x", pid=1, restart_dir=tmp_path, bind=bind
    )


@pytest.fixture
def remote(fake: FakeApp, tmp_path: Path, password_file: Path) -> TestClient:
    password.set_password(SECRET, password_file)
    return TestClient(_remote_app(fake, tmp_path), base_url=REMOTE_BASE, client=REMOTE)


def _sign_in(client: TestClient) -> None:
    answer = client.post("/api/login", json={"password": SECRET}, headers={"Origin": REMOTE_BASE})
    assert answer.status_code == 200


def test_another_device_gets_the_page_but_no_settings_until_it_signs_in(
    remote: TestClient,
) -> None:
    assert remote.get("/").status_code == 200
    assert remote.get("/static/app.js").status_code == 200
    for path in ("/api/settings", "/api/devices", VERSION_PATH, "/api/access", "/api/restart"):
        assert remote.get(path).status_code == 401, path
    assert remote.put("/api/settings", json=settings_to_dict(Settings())).status_code == 401


def test_a_signed_in_device_reads_and_saves_the_settings(remote: TestClient, fake: FakeApp) -> None:
    _sign_in(remote)
    assert remote.get("/api/settings").status_code == 200
    raw = settings_to_dict(Settings())
    raw["fade"]["delay_seconds"] = 5.0
    saved = remote.put("/api/settings", json=raw, headers={"Origin": REMOTE_BASE})
    assert saved.status_code == 200
    assert fake.applied[-1].fade.delay_seconds == 5.0


def test_the_session_cookie_is_http_only_secure_and_same_site(remote: TestClient) -> None:
    answer = remote.post("/api/login", json={"password": SECRET}, headers={"Origin": REMOTE_BASE})
    cookie = answer.headers["set-cookie"].lower()
    assert cookie.startswith("overmark_session=")
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=strict" in cookie


def test_a_wrong_password_signs_nobody_in(remote: TestClient) -> None:
    refused = remote.post("/api/login", json={"password": "nope"}, headers={"Origin": REMOTE_BASE})
    assert refused.status_code == 401
    assert "set-cookie" not in refused.headers
    assert remote.get("/api/settings").status_code == 401


def test_a_forged_session_cookie_is_refused(remote: TestClient) -> None:
    remote.cookies.set("overmark_session", "made-up", domain="192.0.2.1")
    assert remote.get("/api/settings").status_code == 401


def test_repeated_wrong_passwords_lock_the_device_out_even_for_the_right_one(
    remote: TestClient,
) -> None:
    for _ in range(6):
        remote.post("/api/login", json={"password": "nope"}, headers={"Origin": REMOTE_BASE})
    locked = remote.post(
        "/api/login", json={"password": SECRET}, headers={"Origin": REMOTE_BASE}
    )
    assert locked.status_code == 429
    assert int(locked.headers["retry-after"]) > 0


def test_this_pc_stays_free_on_a_remote_bind(
    fake: FakeApp, tmp_path: Path, password_file: Path
) -> None:
    password.set_password(SECRET, password_file)
    this_pc = TestClient(_remote_app(fake, tmp_path), base_url=BASE, client=LOOPBACK)
    assert this_pc.get("/api/settings").status_code == 200
    assert this_pc.get("/api/access").json()["state"] == STATE_SELF_SIGNED


def test_a_proxy_on_this_pc_forwarding_another_device_signs_in_like_any_device(
    fake: FakeApp, tmp_path: Path, password_file: Path
) -> None:
    password.set_password(SECRET, password_file)
    proxied = TestClient(_remote_app(fake, tmp_path), base_url=REMOTE_BASE, client=LOOPBACK)
    assert proxied.get("/api/settings").status_code == 401


def test_the_folder_dialog_and_the_restart_stay_this_pcs_alone(remote: TestClient) -> None:
    _sign_in(remote)
    picked = remote.post("/api/pick-folder", json={}, headers={"Origin": REMOTE_BASE})
    assert picked.status_code == 403
    assert remote.get("/api/restart").status_code == 403


def test_without_a_password_sign_in_is_not_set_up(
    fake: FakeApp, tmp_path: Path, password_file: Path
) -> None:
    app = _remote_app(fake, tmp_path)
    device = TestClient(app, base_url=REMOTE_BASE, client=REMOTE)
    answer = device.post("/api/login", json={"password": "x"}, headers={"Origin": REMOTE_BASE})
    assert answer.status_code == 503


def test_a_loopback_only_bind_still_refuses_every_other_device(
    fake: FakeApp, tmp_path: Path
) -> None:
    app = _remote_app(fake, tmp_path, Bind("127.0.0.1", 8467, STATE_NO_PASSWORD))
    device = TestClient(app, base_url=BASE, client=REMOTE)
    assert device.get("/api/settings").status_code == 403
    assert device.get("/").status_code == 403


def test_the_access_line_says_what_the_bind_means(client: TestClient) -> None:
    answer = client.get("/api/access").json()
    assert answer == {
        "state": "off", "remote": False, "hint": hint("off"), "restart_to_https": False,
    }


def test_a_remote_bind_serves_https_on_every_interface_and_this_pc_reads_it_free(
    fake: FakeApp, tmp_path: Path, password_file: Path
) -> None:
    import ssl

    password.set_password(SECRET, password_file)
    bind = resolve_bind(
        0, remote_access=True, password_set=True, cert_dir=tmp_path / "certs", names=["127.0.0.1"]
    )
    assert (bind.state, bind.host, bind.scheme) == (STATE_SELF_SIGNED, "0.0.0.0", "https")
    web = WebServer(_remote_app(fake, tmp_path, bind), bind=bind)
    assert web.start()
    try:
        assert web.url.startswith("https://127.0.0.1:")
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        url = f"https://127.0.0.1:{web.port}{VERSION_PATH}"
        deadline = time.monotonic() + 5
        while True:
            try:
                with urllib.request.urlopen(url, timeout=1, context=context) as response:
                    assert json.loads(response.read())["git_sha"] == "abc1234"
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
    finally:
        web.stop()


# ----- setting the password from Settings ----------------------------------------------------

NEW_SECRET = "battery staple"


def _set_password(client: TestClient, value: str, origin: str = BASE):
    body = {"password": value}
    return client.post("/api/security/password", json=body, headers={"Origin": origin})


def _signs_in(app, value: str) -> int:
    device = TestClient(app, base_url=REMOTE_BASE, client=REMOTE)
    answer = device.post("/api/login", json={"password": value}, headers={"Origin": REMOTE_BASE})
    return answer.status_code


def test_a_password_set_in_settings_signs_a_device_in_without_a_restart(
    fake: FakeApp, tmp_path: Path, password_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    password.set_password(SECRET, password_file)
    app = _remote_app(fake, tmp_path)
    this_pc = TestClient(app, base_url=BASE, client=LOOPBACK)
    with caplog.at_level("DEBUG"):
        saved = _set_password(this_pc, NEW_SECRET)
    assert saved.json() == {"restart_needed": False, "access_token_created": False}
    assert NEW_SECRET not in caplog.text
    assert NEW_SECRET not in password_file.read_text(encoding="utf-8")
    assert _signs_in(app, NEW_SECRET) == 200
    assert _signs_in(app, SECRET) == 401


def test_the_first_password_needs_a_restart_and_the_access_line_says_so(
    fake: FakeApp, tmp_path: Path, password_file: Path
) -> None:
    app = _remote_app(fake, tmp_path, Bind("127.0.0.1", 8467, STATE_NO_PASSWORD))
    this_pc = TestClient(app, base_url=BASE, client=LOOPBACK)
    assert this_pc.get("/api/security/password").json() == {"configured": False}
    assert this_pc.get("/api/access").json()["restart_to_https"] is False
    assert _set_password(this_pc, NEW_SECRET).json() == {
        "restart_needed": True,
        "access_token_created": False,
    }
    assert this_pc.get("/api/security/password").json() == {"configured": True}
    access = this_pc.get("/api/access").json()
    assert access["restart_to_https"] is True
    assert "Restart Overmark" in access["hint"]


def test_only_this_pc_or_a_signed_in_device_sets_the_password(
    remote: TestClient, password_file: Path
) -> None:
    stored = password_file.read_bytes()
    assert remote.get("/api/security/password").status_code == 401
    assert _set_password(remote, NEW_SECRET, REMOTE_BASE).status_code == 401
    _sign_in(remote)
    assert _set_password(remote, NEW_SECRET, "http://other.example").status_code == 403
    assert password_file.read_bytes() == stored
    assert _set_password(remote, NEW_SECRET, REMOTE_BASE).status_code == 200
    assert password.check_password(NEW_SECRET, path=password_file)


ORIGIN = {"Origin": BASE}


def test_the_screens_are_saved_as_a_new_profile_with_a_free_hotkey(client, fake) -> None:
    answer = client.post("/api/layouts/capture", json={"name": "Desk"}, headers=ORIGIN)
    assert answer.status_code == 200
    profile = answer.json()["layouts"]["display_profiles"][0]
    assert (profile["name"], profile["hotkey"]) == ("Desk", "ctrl+alt+1")
    assert answer.json()["summaries"] == ["1920×1080 60 Hz"]
    assert client.post("/api/layouts/capture", json={"name": ""}, headers=ORIGIN).status_code == 422


def test_a_profile_hotkey_that_clashes_is_refused_with_its_reason(client, fake) -> None:
    client.post("/api/layouts/capture", json={"name": "Desk"}, headers=ORIGIN)
    layouts = client.get("/api/layouts").json()["layouts"]

    layouts["display_profiles"][0]["hotkey"] = "ctrl+alt+d"  # the draw hotkey
    refused = client.put("/api/layouts", json=layouts, headers=ORIGIN)
    assert refused.status_code == 422
    assert 'Draw and Profile "Desk" both use CTRL+ALT+D' in refused.json()["error"]

    layouts["display_profiles"][0]["hotkey"] = fake.taken  # held by another program
    assert client.put("/api/layouts", json=layouts, headers=ORIGIN).status_code == 409

    # The other way round: a settings hotkey may not take a profile's.
    draft = settings_to_dict(fake.current)
    draft["hotkey"]["toggle_draw"] = "ctrl+alt+1"
    refused = client.put("/api/settings", json=draft, headers=ORIGIN)
    assert refused.status_code == 422
    assert 'Profile "Desk"' in refused.json()["error"]


def test_export_downloads_layouts_json_and_import_replaces_it(client, fake) -> None:
    client.post("/api/layouts/capture", json={"name": "Desk"}, headers=ORIGIN)
    exported = client.get("/api/layouts/export")
    assert exported.headers["content-disposition"] == 'attachment; filename="layouts.json"'
    data = exported.json()
    data["display_profiles"][0]["name"] = "Home"
    assert client.put("/api/layouts", json=data, headers=ORIGIN).status_code == 200
    assert fake.current_layouts.profiles[0].name == "Home"
    broken = client.put("/api/layouts", json={"version": 7}, headers=ORIGIN)
    assert broken.status_code == 422
    assert fake.current_layouts.profiles[0].name == "Home"


def test_apply_starts_a_profile_or_says_why_not(client, fake) -> None:
    client.post("/api/layouts/capture", json={"name": "Desk"}, headers=ORIGIN)
    assert client.post("/api/layouts/apply", json={"index": 0}, headers=ORIGIN).json() == {
        "applied": 0
    }
    assert fake.applied_profiles == [0]
    missing = client.post("/api/layouts/apply", json={"index": 3}, headers=ORIGIN)
    assert missing.status_code == 409
    fake.screens_now = []
    assert client.post("/api/layouts/capture", json={"index": 0}, headers=ORIGIN).status_code == 409


def test_the_open_windows_are_saved_as_a_workspace_naming_those_left_out(client, fake) -> None:
    answer = client.post(
        "/api/layouts/workspaces/capture", json={"name": "Writing"}, headers=ORIGIN
    )
    assert answer.status_code == 200
    body = answer.json()
    workspace = body["layouts"]["workspaces"][0]
    assert (workspace["name"], workspace["hotkey"], workspace["timeout_s"]) == ("Writing", "", 15)
    assert workspace["windows"][0]["exe"] == NOTES.exe
    assert body["workspace_summaries"] == ["1 window: notes.exe"]
    assert body["left_out"] == fake.left_out
    unnamed = client.post("/api/layouts/workspaces/capture", json={"name": ""}, headers=ORIGIN)
    assert unnamed.status_code == 422


def test_a_workspace_is_edited_rebound_and_refused_on_a_clash(client, fake) -> None:
    client.post("/api/layouts/workspaces/capture", json={"name": "Writing"}, headers=ORIGIN)
    layouts = client.get("/api/layouts").json()["layouts"]
    layouts["workspaces"][0]["windows"][0]["title"] = "*notes*"
    layouts["workspaces"][0]["move_existing"] = False
    assert client.put("/api/layouts", json=layouts, headers=ORIGIN).status_code == 200
    saved = fake.current_layouts.workspaces[0]
    assert (saved.spots[0].title, saved.move_existing) == ("*notes*", False)

    layouts["workspaces"][0]["hotkey"] = "ctrl+alt+d"  # the draw hotkey
    refused = client.put("/api/layouts", json=layouts, headers=ORIGIN)
    assert refused.status_code == 422
    assert 'Draw and Workspace "Writing" both use CTRL+ALT+D' in refused.json()["error"]

    layouts["workspaces"][0]["hotkey"] = ""
    layouts["workspaces"][0]["timeout_s"] = 0
    assert client.put("/api/layouts", json=layouts, headers=ORIGIN).status_code == 422


def test_apply_starts_a_workspace_or_says_why_not(client, fake) -> None:
    client.post("/api/layouts/workspaces/capture", json={"name": "Writing"}, headers=ORIGIN)
    started = client.post("/api/layouts/workspaces/apply", json={"index": 0}, headers=ORIGIN)
    assert started.json() == {"applied": 0}
    assert fake.applied_workspaces == [0]
    missing = client.post("/api/layouts/workspaces/apply", json={"index": 4}, headers=ORIGIN)
    assert missing.status_code == 409
    fake.windows_now = []
    again = client.post("/api/layouts/workspaces/capture", json={"index": 0}, headers=ORIGIN)
    assert again.status_code == 409
    assert again.json()["error"] == "No open window to save."


# ----- scenes: listed and run by name, from this PC or a signed-in device -----------------

PRESENTING = Scene(
    "Presenting",
    "ctrl+alt+p",
    [Step("keep_awake", {"on": True}), Step("workspace", {"workspace": "Writing"})],
)


def test_a_scene_runs_by_name_and_its_steps_report_as_they_finish(client, fake) -> None:
    fake.current_layouts.scenes = [PRESENTING]
    assert client.get("/api/scenes").json() == {
        "scenes": [
            {
                "name": "Presenting",
                "hotkey": "ctrl+alt+p",
                "steps": ["Keep the display awake", 'Open workspace "Writing"'],
                "last_run": None,
            }
        ],
        "running": None,
    }
    started = client.post("/api/scenes/presenting/run")
    assert (started.status_code, started.json()) == (202, {"running": "Presenting"})
    busy = client.post("/api/scenes/Presenting/run")
    assert busy.status_code == 409
    assert busy.json()["error"] == 'Scene "Presenting" is still running; wait for it to finish.'
    run = client.get("/api/scenes").json()["scenes"][0]["last_run"]
    assert [step["status"] for step in run["steps"]] == ["done", "running"]

    fake.waiting[0]("failed", "Could not place notes.exe: no new window within 15 s.")
    answer = client.get("/api/scenes").json()
    assert answer["running"] is None
    assert answer["scenes"][0]["last_run"]["steps"][1] == {
        "label": 'Open workspace "Writing"',
        "status": "failed",
        "reason": "Could not place notes.exe: no new window within 15 s.",
    }


def test_an_unknown_scene_is_a_404(client, fake) -> None:
    missing = client.post("/api/scenes/Teaching/run")
    assert (missing.status_code, missing.json()) == (
        404,
        {"error": 'There is no scene named "Teaching".'},
    )


def test_scenes_save_with_layouts_json_and_a_hotkey_clash_is_refused(client, fake) -> None:
    raw = client.get("/api/layouts").json()["layouts"]
    raw["scenes"] = [{"name": "Teaching", "hotkey": "", "steps": [{"kind": "unpin_all"}]}]
    saved = client.put("/api/layouts", json=raw)
    assert saved.status_code == 200
    assert saved.json()["layouts"]["scenes"][0]["steps"] == [{"kind": "unpin_all"}]
    raw["scenes"][0]["hotkey"] = settings_to_dict(Settings())["hotkey"]["toggle_draw"]
    clash = client.put("/api/layouts", json=raw)
    assert clash.status_code == 422
    assert 'Scene "Teaching"' in clash.json()["error"]


def test_another_device_runs_a_scene_only_once_signed_in(remote: TestClient, fake) -> None:
    fake.current_layouts.scenes = [PRESENTING]
    origin = {"Origin": REMOTE_BASE}
    assert remote.get("/api/scenes").status_code == 401
    assert remote.post("/api/scenes/Presenting/run", headers=origin).status_code == 401
    assert fake.scenes.running is None
    _sign_in(remote)
    assert remote.post("/api/scenes/Presenting/run", headers=origin).status_code == 202
    assert remote.get("/api/scenes").json()["running"] == "Presenting"


def test_a_scene_run_from_another_site_is_refused(client, fake) -> None:
    fake.current_layouts.scenes = [PRESENTING]
    forged = client.post("/api/scenes/Presenting/run", headers={"Origin": "https://example.org"})
    assert forged.status_code == 403
    assert fake.scenes.running is None
