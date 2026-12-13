"""The password routes of the settings server: sign in, the access line and set a password.

A device that is not this PC posts the app password to ``POST /api/login`` and gets a session
cookie; the lock-out slows a device that keeps guessing, and this PC is never locked out or
asked. ``/api/security/password`` (``src/security_routes.py``) stores a new one from Settings,
for this PC or a signed-in device.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from src import password
from src.login_lockout import LoginLockout, retry_after_header
from src.remote_bind import STATE_NO_PASSWORD, Bind, hint
from src.security_routes import security_router

from overmark.web.access import COOKIE, Sessions

# A sign-in lasts a month on a phone; the server forgets every session when it restarts anyway.
SESSION_MAX_AGE_S = 30 * 24 * 3600
RESTART_HINT = "Password set. Restart Overmark to open this from your phone."


def signed_in(
    request: Request, bind: Bind, sessions: Sessions, is_this_pc: Callable[[Request], bool]
) -> bool:
    """Whether this caller may use the settings: this PC, or a signed-in device on a remote bind."""
    return is_this_pc(request) or (bind.remote and sessions.valid(request.cookies.get(COOKIE)))


def sign_in_router(
    bind: Bind, sessions: Sessions, is_this_pc: Callable[[Request], bool]
) -> APIRouter:
    router = APIRouter()
    lockout = LoginLockout()

    @router.post("/api/login")
    def login(request: Request, body: Any = Body(default=None)) -> Response:  # noqa: B008
        client = request.client.host if request.client else "?"
        this_pc = is_this_pc(request)
        wait = 0.0 if this_pc else lockout.retry_after(client)
        if wait > 0:
            raise HTTPException(429, "too many attempts", headers=retry_after_header(wait))
        if not password.is_configured():
            raise HTTPException(503, "password sign-in is not set up")
        presented = body.get("password") if isinstance(body, dict) else None
        if not isinstance(presented, str) or not password.check_password(presented):
            if not this_pc:
                lockout.record_failure(client)
            raise HTTPException(401, "wrong password")
        lockout.reset(client)
        token = sessions.issue()
        response = JSONResponse({"token": token})
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_MAX_AGE_S,
            httponly=True,
            secure=bind.scheme == "https",
            samesite="strict",
        )
        return response

    @router.get("/api/access")
    def access() -> dict[str, object]:
        # A password stored since a start without one: the next start serves HTTPS instead.
        pending = bind.state == STATE_NO_PASSWORD and password.is_configured()
        return {
            "state": bind.state,
            "remote": bind.remote,
            "hint": RESTART_HINT if pending else hint(bind.state),
            "restart_to_https": pending,
        }

    def require_signed_in(request: Request) -> None:
        if not signed_in(request, bind, sessions, is_this_pc):
            raise HTTPException(401, "Sign in to use Overmark's settings")

    router.include_router(
        security_router(
            guard=require_signed_in,
            restart_needed=lambda: bind.state == STATE_NO_PASSWORD,
        )
    )
    return router
