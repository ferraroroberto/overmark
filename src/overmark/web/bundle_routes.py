"""The ``/api/settings-file`` routes: export every setting and layout as one file, check and
import such a file, and undo the last import.

An import goes through every check a save gets, on both stores, before anything is written, so a
bad file changes nothing. Hotkeys, folders and monitor identities come in as the file has them:
a hotkey another app holds is named when it is registered, and a profile whose monitors are
missing cannot be applied, as today. Remote access stays as this PC has it, since a file from
another PC must not open this one to the network.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from overmark.displays.profiles import Layouts, LayoutsError, layouts_from_dict
from overmark.settings.config import Settings, settings_from_dict
from overmark.settings.settings_bundle import (
    BundleError,
    bundle_to_dict,
    differences,
    layout_counts,
    parse_bundle,
)
from overmark.web.settings_api import SettingsError, checked_layouts, checked_update

if TYPE_CHECKING:
    from overmark.web.server import Backend

EXPORT_NAME = "overmark-settings.json"


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def checked_bundle(current: Settings, raw: Any) -> tuple[Settings, Layouts]:
    """The settings and layouts a settings file holds, or ``SettingsError`` saying why not."""
    try:
        config, layouts_raw = parse_bundle(raw)
        incoming = settings_from_dict(config)
        # The layouts first: the settings' hotkeys are checked against them, and theirs against
        # the settings'.
        layouts = layouts_from_dict(layouts_raw)
    except (BundleError, LayoutsError) as exc:
        raise SettingsError(str(exc)) from None
    # ``incoming`` stands in for the current settings, so the keys, sizes and toolbar spots the
    # page never edits come from the file; the AltGr check is left out, as a hotkey is imported
    # as it is and the one the keyboard types is named at registration.
    settings = checked_update(incoming, config, layouts, None)
    layouts = checked_layouts(settings, layouts_raw, None, None)
    settings.remote_access = current.remote_access
    return settings, layouts


def _summary(
    current: Settings, layouts_now: Layouts, settings: Settings, layouts: Layouts, saved_at: Any
) -> dict[str, Any]:
    changed = differences(current, settings)
    counts = layout_counts(layouts_now, layouts)
    return {
        "exported_at": saved_at if isinstance(saved_at, str) else None,
        "unchanged": not changed and not any(part["changed"] for part in counts),
        "settings_changed": changed,
        "layouts": counts,
    }


def bundle_router(backend: Backend) -> APIRouter:
    router = APIRouter()

    def checked(raw: Any) -> tuple[Settings, Layouts, dict[str, Any]] | JSONResponse:
        current = backend.settings()
        try:
            settings, layouts = checked_bundle(current, raw)
        except SettingsError as exc:
            return _error(422, f"{exc}.")
        saved_at = raw.get("exported_at") if isinstance(raw, dict) else None
        summary = _summary(current, backend.layouts(), settings, layouts, saved_at)
        return settings, layouts, summary

    @router.get("/api/settings-file")
    def state() -> dict[str, Any]:
        """Whether an import can be undone, and when the copy it would restore was taken."""
        backup = backend.backup_bundle()
        saved_at = backup.get("exported_at") if backup else None
        return {"undo": None if backup is None else {"saved_at": saved_at}}

    @router.get("/api/settings-file/export")
    def export_bundle() -> JSONResponse:
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        return JSONResponse(
            bundle_to_dict(backend.settings(), backend.layouts(), stamp),
            headers={"Content-Disposition": f'attachment; filename="{EXPORT_NAME}"'},
        )

    @router.post("/api/settings-file/check")
    def check_bundle(body: Any = Body(...)) -> Any:  # noqa: B008 (FastAPI's own idiom)
        """What importing ``body`` would replace, or why it is refused; nothing changes."""
        answer = checked(body)
        return answer if isinstance(answer, JSONResponse) else answer[2]

    @router.post("/api/settings-file/import")
    def import_bundle(body: Any = Body(...)) -> Any:  # noqa: B008
        answer = checked(body)
        if isinstance(answer, JSONResponse):
            return answer
        settings, layouts, summary = answer
        if summary["unchanged"]:
            return {**summary, "imported": False}
        problem = backend.apply_bundle(settings, layouts, undo=False)
        if problem:
            return _error(409, problem)
        return {**summary, "imported": True}

    @router.post("/api/settings-file/undo")
    def undo_import() -> Any:
        backup = backend.backup_bundle()
        if backup is None:
            return _error(404, "There is no import to undo.")
        answer = checked(copy.deepcopy(backup))
        if isinstance(answer, JSONResponse):
            return answer
        settings, layouts, summary = answer
        problem = backend.apply_bundle(settings, layouts, undo=True)
        if problem:
            return _error(409, problem)
        return {**summary, "imported": True}

    return router
