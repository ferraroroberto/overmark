"""The display profiles' routes: read, replace, save the screens into one, apply one, export.

An import is a replace: the page reads the file and sends it whole, so it gets every check a
save gets. Applying starts the change and returns; the keep-or-revert prompt is on this PC.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from overmark.displays.profiles import (
    Layouts,
    LayoutsError,
    Profile,
    free_hotkey,
    layouts_to_dict,
    summary,
)
from overmark.web.settings_api import SettingsError, checked_layouts, labelled_hotkeys

if TYPE_CHECKING:
    from overmark.web.server import Backend


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _answer(layouts: Layouts) -> dict[str, Any]:
    return {
        "layouts": layouts_to_dict(layouts),
        "summaries": [summary(profile.screens) for profile in layouts.profiles],
    }


def _index(body: Any) -> int | None:
    index = body.get("index") if isinstance(body, dict) else None
    return index if isinstance(index, int) and not isinstance(index, bool) else None


def layouts_router(backend: Backend) -> APIRouter:
    router = APIRouter()

    def save(layouts: Layouts) -> Any:
        problem = backend.apply_layouts(layouts)
        if problem:
            return _error(409, problem)
        return _answer(backend.layouts())

    @router.get("/api/layouts")
    def read_layouts() -> dict[str, Any]:
        return _answer(backend.layouts())

    @router.put("/api/layouts")
    def replace_layouts(body: Any = Body(...)) -> Any:  # noqa: B008 (FastAPI's own idiom)
        try:
            layouts = checked_layouts(backend.settings(), body)
        except SettingsError as exc:
            return _error(422, f"{exc}.")
        return save(layouts)

    @router.post("/api/layouts/capture")
    def capture_profile(body: Any = Body(...)) -> Any:  # noqa: B008
        """Save the screens as they are: into profile ``index``, or as a new one ``name``."""
        try:
            screens = backend.capture_screens()
        except LayoutsError as exc:
            return _error(409, f"{exc}.")
        settings = backend.settings()
        layouts = backend.layouts()
        index = _index(body)
        if index is not None:
            if not 0 <= index < len(layouts.profiles):
                return _error(404, "There is no such display profile.")
            layouts.profiles[index].screens = screens
        else:
            name = body.get("name") if isinstance(body, dict) else None
            hotkey = free_hotkey(layouts, list(labelled_hotkeys(settings).values()))
            layouts.profiles.append(Profile(str(name or "").strip(), hotkey, screens))
        try:
            layouts = checked_layouts(settings, layouts_to_dict(layouts))
        except SettingsError as exc:
            return _error(422, f"{exc}.")
        return save(layouts)

    @router.post("/api/layouts/apply")
    def apply_profile(body: Any = Body(...)) -> Any:  # noqa: B008
        index = _index(body)
        if index is None:
            return _error(422, "Name a display profile to apply.")
        problem = backend.apply_display_profile(index)
        if problem:
            return _error(409, problem)
        return {"applied": index}

    @router.get("/api/layouts/export")
    def export_layouts() -> JSONResponse:
        return JSONResponse(
            layouts_to_dict(backend.layouts()),
            headers={"Content-Disposition": 'attachment; filename="layouts.json"'},
        )

    return router
