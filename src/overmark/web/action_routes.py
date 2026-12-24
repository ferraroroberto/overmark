"""The action routes: the toolbar's three groups, and running one of their actions.

``GET /api/actions`` lists every action of each group in the chosen order, a hidden one marked,
so the page offers what the toolbar does and can change the choice. ``POST
/api/actions/<key>/run`` runs one as its key would; it answers 409 with the reason when it
cannot run now. The server's access rule covers both, like every other route.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

if TYPE_CHECKING:
    from overmark.web.server import Backend


def actions_router(backend: Backend) -> APIRouter:
    router = APIRouter()

    @router.get("/api/actions")
    def list_actions() -> dict[str, Any]:
        return {"groups": [asdict(group) for group in backend.action_groups()]}

    @router.post("/api/actions/{key}/run")
    def run_action(key: str) -> JSONResponse:
        problem = backend.run_action(key)
        if problem:
            return JSONResponse({"error": problem}, status_code=409)
        return JSONResponse({"ran": key})

    return router
