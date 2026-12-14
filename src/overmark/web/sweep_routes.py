"""The share-safe sweep routes: run the sweep now, and undo it.

``POST /api/sweep`` runs every rule on this PC and answers once they have all ended, with each
rule's outcome, so the page (or another app, before it starts a share) sees what was put away
and what could not be. ``POST /api/sweep/undo`` brings back what the sweep put away. The
server's access rule covers both, like every other route.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter

from overmark.sweep.model import headline, outcomes_to_dict

if TYPE_CHECKING:
    from overmark.web.server import Backend


def sweep_router(backend: Backend) -> APIRouter:
    router = APIRouter()

    @router.post("/api/sweep")
    def run_sweep() -> dict[str, Any]:
        outcomes = backend.run_sweep()
        return {"headline": headline(outcomes), "rules": outcomes_to_dict(outcomes)}

    @router.post("/api/sweep/undo")
    def undo_sweep() -> dict[str, str]:
        return {"headline": backend.undo_sweep()}

    return router
