"""The ``layouts.json`` routes: read, replace and export the file; save the screens into a
display profile or the open windows into a workspace; apply either.

An import is a replace: the page reads the file and sends it whole, so it gets every check a
save gets. Applying starts the change and returns: a profile's keep-or-revert prompt is on this
PC, and a workspace's outcome arrives as a notice there once every window is placed or timed out.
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
from overmark.web.settings_api import (
    SettingsError,
    blocked_hotkeys,
    checked_layouts,
    labelled_hotkeys,
)
from overmark.workspaces.model import Workspace, WorkspaceError
from overmark.workspaces.model import summary as workspace_summary

if TYPE_CHECKING:
    from overmark.web.server import Backend


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _answer(backend: Backend, layouts: Layouts) -> dict[str, Any]:
    return {
        "layouts": layouts_to_dict(layouts),
        "altgr_blocked": blocked_hotkeys(backend.settings(), layouts, backend.altgr_table()),
        "summaries": [summary(profile.screens) for profile in layouts.profiles],
        "workspace_summaries": [workspace_summary(space) for space in layouts.workspaces],
    }


def _index(body: Any) -> int | None:
    index = body.get("index") if isinstance(body, dict) else None
    return index if isinstance(index, int) and not isinstance(index, bool) else None


def _save(backend: Backend, layouts: Layouts) -> Any:
    problem = backend.apply_layouts(layouts)
    if problem:
        return _error(409, problem)
    return _answer(backend, backend.layouts())


def _checked_save(backend: Backend, layouts: Layouts) -> Any:
    """Save ``layouts`` after every check an import gets."""
    try:
        layouts = checked_layouts(
            backend.settings(), layouts_to_dict(layouts), backend.layouts(), backend.altgr_table()
        )
    except SettingsError as exc:
        return _error(422, f"{exc}.")
    return _save(backend, layouts)


def layouts_router(backend: Backend) -> APIRouter:
    router = APIRouter()

    @router.get("/api/layouts")
    def read_layouts() -> dict[str, Any]:
        return _answer(backend, backend.layouts())

    @router.put("/api/layouts")
    def replace_layouts(body: Any = Body(...)) -> Any:  # noqa: B008 (FastAPI's own idiom)
        try:
            layouts = checked_layouts(
                backend.settings(), body, backend.layouts(), backend.altgr_table()
            )
        except SettingsError as exc:
            return _error(422, f"{exc}.")
        return _save(backend, layouts)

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
            hotkey = free_hotkey(
                layouts, list(labelled_hotkeys(settings).values()), backend.altgr_table()
            )
            layouts.profiles.append(Profile(str(name or "").strip(), hotkey, screens))
        return _checked_save(backend, layouts)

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

    _add_workspace_routes(router, backend)
    return router


def _add_workspace_routes(router: APIRouter, backend: Backend) -> None:
    @router.post("/api/layouts/workspaces/capture")
    def capture_workspace(body: Any = Body(...)) -> Any:  # noqa: B008
        """Save the open windows: into workspace ``index``, or as a new one ``name``. The answer
        names the windows left out, so the page can say so."""
        try:
            spots, left_out = backend.capture_windows()
        except WorkspaceError as exc:
            return _error(409, f"{exc}.")
        layouts = backend.layouts()
        index = _index(body)
        if index is not None:
            if not 0 <= index < len(layouts.workspaces):
                return _error(404, "There is no such workspace.")
            layouts.workspaces[index].spots = spots
        else:
            name = body.get("name") if isinstance(body, dict) else None
            layouts.workspaces.append(Workspace(str(name or "").strip(), spots=spots))
        answer = _checked_save(backend, layouts)
        if isinstance(answer, dict):
            answer["left_out"] = left_out
        return answer

    @router.post("/api/layouts/workspaces/apply")
    def apply_workspace(body: Any = Body(...)) -> Any:  # noqa: B008
        index = _index(body)
        if index is None:
            return _error(422, "Name a workspace to apply.")
        problem = backend.apply_workspace(index)
        if problem:
            return _error(409, problem)
        return {"applied": index}
