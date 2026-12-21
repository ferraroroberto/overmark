"""The page's static files: revalidated on every load, at URLs that change with the build.

A bare ``StaticFiles`` mount sends no ``Cache-Control``, so a browser may reuse a cached module
without asking and mix it with newer ones, which fails at import and leaves the page dead. Every
file is served ``no-cache`` with an ``ETag``. Every script and stylesheet URL also carries
``?v=<build>``, which leaves behind a copy the browser cached without that header: it never asks
the server about one it still considers fresh.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.types import Scope

from overmark.web.fingerprint import matches

STATIC_CACHE = "no-cache"
_PAGE_ASSET_RE = re.compile(r"""((?:href|src)="/static/[\w\-./]+\.(?:css|js))(")""")
# ``from '…'``, ``import '…'`` and ``import('…')``, relative or under /static/.
_JS_IMPORT_RE = re.compile(
    r"""((?:\bfrom|\bimport\s*\(|^\s*import)\s*['"](?:\.\.?/|/static/)[\w\-./]+\.js)(['"])""",
    re.MULTILINE,
)


def stamp_page(page: str, build: str) -> str:
    """``?v=<build>`` on every script and stylesheet the page names."""
    return _PAGE_ASSET_RE.sub(rf"\g<1>?v={build}\g<2>", page)


def stamp_module(source: str, build: str) -> str:
    """``?v=<build>`` on every module this one imports, so none loads under its bare URL."""
    return _JS_IMPORT_RE.sub(rf"\g<1>?v={build}\g<2>", source)


# static-mount-exempt: this repo's own static mount; moving it to static_mount.py is its own change
class RevalidatingStaticFiles(StaticFiles):
    """A static mount whose every answer is ``no-cache``; modules are sent with stamped imports."""

    def __init__(self, directory: Path, build: str) -> None:
        super().__init__(directory=directory)
        self._build = build

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        if Path(full_path).suffix != ".js":
            response = super().file_response(full_path, stat_result, scope, status_code)
            response.headers["Cache-Control"] = STATIC_CACHE
            return response
        source = Path(full_path).read_text(encoding="utf-8")
        body = stamp_module(source, self._build).encode("utf-8")
        # Tagged over the bytes sent, so a module edited under the same URL is sent again.
        etag = f'W/"{hashlib.sha256(body).hexdigest()[:20]}"'
        headers = {"Cache-Control": STATIC_CACHE, "ETag": etag}
        if matches(Headers(scope=scope).get("if-none-match"), etag):
            return Response(status_code=304, headers=headers)
        return Response(body, status_code, headers, media_type="text/javascript")
