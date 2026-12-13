"""The scene routes: list the scenes with their last run, and run one by name.

These are the routes other apps call (a launcher job, a button deck, a phone shortcut), so they
take a scene's name rather than its place in the list. A run starts and returns at once with
202; ``GET /api/scenes`` then shows each step's outcome as it arrives. The server's access rule
covers them like every other route: free from this PC, a signed-in session from anywhere else.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from overmark.scenes.model import find

if TYPE_CHECKING:
    from overmark.web.server import Backend


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def scenes_router(backend: Backend) -> APIRouter:
    router = APIRouter()

    @router.get("/api/scenes")
    def list_scenes() -> dict[str, Any]:
        return backend.scene_report()

    @router.post("/api/scenes/{name}/run")
    def run_scene(name: str) -> JSONResponse:
        scene = find(backend.layouts().scenes, name)
        if scene is None:
            return _error(404, f'There is no scene named "{name}".')
        problem = backend.run_scene(scene.name)
        if problem:
            return _error(409, problem)
        return JSONResponse({"running": scene.name}, status_code=202)

    return router
