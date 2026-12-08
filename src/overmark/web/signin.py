"""The sign-in routes of the settings server: ``POST /api/login`` and ``GET /api/access``.

A device that is not this PC posts the app password here and gets a session cookie; the
lock-out slows a device that keeps guessing, and this PC is never locked out or asked.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from src import password
from src.login_lockout import LoginLockout, retry_after_header
from src.remote_bind import Bind, hint

from overmark.web.access import COOKIE, Sessions

# A sign-in lasts a month on a phone; the server forgets every session when it restarts anyway.
SESSION_MAX_AGE_S = 30 * 24 * 3600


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
        return {"state": bind.state, "remote": bind.remote, "hint": hint(bind.state)}

    return router
