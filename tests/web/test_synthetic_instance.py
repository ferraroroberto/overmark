"""The throwaway instance the design review sweep walks instead of the live tray."""

import json
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

from overmark.system.buildprobe import VERSION_PATH, VERSION_PORT

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "scripts" / "design_review_synthetic.py"
WAIT_S = 30
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _request(url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(  # noqa: S310 (loopback)
        url,
        data=data,
        method="PUT" if body is not None else "GET",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as answer:  # noqa: S310
        return json.load(answer)


def test_fleet_toml_declares_the_launcher() -> None:
    declared = tomllib.loads((ROOT / ".fleet.toml").read_text(encoding="utf-8"))
    command = declared["design"]["review"]["synthetic"]["command"]
    assert command == [LAUNCHER.relative_to(ROOT).as_posix()]
    assert LAUNCHER.is_file()


def test_the_instance_serves_invented_state_off_the_live_port_and_ends_with_stdin() -> None:
    config = ROOT / "config.json"
    config_before = config.read_bytes() if config.exists() else None
    proc = subprocess.Popen(  # noqa: S603 (the repo's own launcher)
        [sys.executable, str(LAUNCHER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        creationflags=NO_WINDOW,
    )
    try:
        assert proc.stdout and proc.stdin
        base = proc.stdout.readline().strip().removeprefix("URL=")
        assert base.startswith("http://127.0.0.1:")
        assert int(base.rsplit(":", 1)[1]) != VERSION_PORT
        assert _request(base + VERSION_PATH)["git_sha"] == "synthetic"
        saved = _request(base + "/api/settings")["settings"]
        saved["hotkey"]["toggle_draw"] = "ctrl+alt+j"
        answer = _request(base + "/api/settings", saved)
        assert answer["settings"]["hotkey"]["toggle_draw"] == "ctrl+alt+j"
        proc.stdin.close()
        assert proc.wait(WAIT_S) == 0
    finally:
        proc.kill()
        proc.wait(WAIT_S)
    assert (config.read_bytes() if config.exists() else None) == config_before
