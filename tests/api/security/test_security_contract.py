"""Remote-control security contract: this app's redirect, replay and ticket behaviour.

The settings server is the only network surface. It fetches no URL a caller names, accepts no
webhook and serves no WebSocket, so none of the three checks in `_security_contract.py` has a path
to drive; each control is exempted below with its reason, and the test at the bottom fails the day
a route appears that would make an exemption untrue. Contract:
docs/ratchets/safety/security-ratchet.md
("Safe remote control").
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute
from starlette.routing import WebSocketRoute

from overmark.web.server import create_app

# security-contract-exempt: redirect: no fetch of a URL a caller or setting names exists
# security-contract-exempt: replay: no webhook route and no signed delivery exist to replay
# security-contract-exempt: ticket: no WebSocket exists; sign-in is a session cookie

ROUTE_WORDS = ("webhook", "hook", "ticket", "callback")


def test_no_route_makes_an_exemption_untrue(tmp_path: Path) -> None:
    # Building the routes never calls the backend, so a bare object stands in for the tray.
    backend: Any = object()
    app = create_app(backend, git_sha="abc1234", built_at="t", pid=1, restart_dir=tmp_path)
    sockets = [route.path for route in app.routes if isinstance(route, WebSocketRoute)]
    assert not sockets, f"a WebSocket route needs a ticket check, not an exemption: {sockets}"
    named = [
        route.path
        for route in app.routes
        if isinstance(route, APIRoute) and any(word in route.path.lower() for word in ROUTE_WORDS)
    ]
    assert not named, f"a webhook or ticket route needs its check, not an exemption: {named}"
