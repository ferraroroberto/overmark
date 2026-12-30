"""The settings web app: one page and its JSON API, served on loopback inside the tray.

Clicking Settings (tray or toolbar) opens ``http://127.0.0.1:8467/`` in the browser. The
page reads and saves the same ``config.json`` the app uses, through a ``Backend`` that
applies each save live; a save the app refuses (a hotkey another program holds) changes
nothing and says why. The same server answers ``/api/version`` for ``tray.bat --restart``
and the page footer, ``/api/restart`` for the footer's restart and update sheet,
``/api/security/password`` for the Security group, ``/api/layouts`` for the display
profiles, workspaces and scenes kept in ``layouts.json`` (``layouts_routes.py``), and
``/api/scenes`` to list and run the scenes (``scenes_routes.py``), ``/api/actions`` for the
toolbar's action groups (``action_routes.py``), and ``/api/sweep`` to run and undo the
share-safe sweep (``sweep_routes.py``), from the page or another app.

Where it listens is ``src/remote_bind.py``'s answer. Without a password, or with remote access
off, the socket binds 127.0.0.1, every request must come from loopback and name a loopback
``Host`` (a DNS-rebinding page cannot reach it), and a write from another site's page is
refused by its ``Origin``. With a password set, it serves HTTPS on every interface: this PC
stays free, and every other caller signs in (``POST /api/login``) before it reads or saves
anything. The folder dialog and the restart act on this PC, so they stay this PC's alone.
"""

from __future__ import annotations

import logging
import socket
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import uvicorn
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fleet_helpers import web_components
from src.remote_bind import LOOPBACK, STATE_OFF, Bind
from src.remote_bind import is_loopback as address_is_loopback
from src.request_timing import RequestTimingMiddleware
from src.self_restart import TRAY_RESTART, RestartTarget, restart_router
from src.static_mount import StampedStaticFiles, stamp_page
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from overmark.actions.groups import Group
from overmark.altgr.collision import AltGrTable
from overmark.displays.profiles import Layouts, Screen
from overmark.settings.config import Settings, settings_to_dict
from overmark.sweep.model import RuleOutcome
from overmark.system.buildprobe import HOST, VERSION_PATH, VERSION_PORT, version_payload
from overmark.theme.glyphs import SPRITE
from overmark.web.access import Sessions
from overmark.web.action_routes import actions_router
from overmark.web.bundle_routes import bundle_router
from overmark.web.fingerprint import StaticFingerprint, matches
from overmark.web.layouts_routes import layouts_router
from overmark.web.scenes_routes import scenes_router
from overmark.web.settings_api import (
    CHOICES,
    SettingsError,
    blocked_hotkeys,
    checked_update,
    key_preset_state,
)
from overmark.web.signin import sign_in_router, signed_in
from overmark.web.sweep_routes import sweep_router
from overmark.workspaces.model import Spot

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
SPRITE_MARK = "<!-- icons-sprite -->"  # where the page takes the inline icon sprite
SHEETS_MARK = "<!-- sheets -->"  # where the page takes its pop-up sheets (sheets.html)
LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})
READ_METHODS = frozenset({"GET", "HEAD"})
STOP_TIMEOUT_S = 5.0
GZIP_MIN_BYTES = 1000  # below this the gzip header and CPU outweigh the bytes saved
# The browser keeps the page but asks each time; a matching ETag gets a body-less 304.
PAGE_CACHE = "no-cache, must-revalidate"
# Set on every answer, a refusal included: no site may frame the page, a browser may not guess a
# type for a response, and a link out carries no Referer.
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
# What a caller that has not signed in may fetch: the page that asks for the password, its code
# and the login itself. None of it carries settings.
SIGN_IN_PATHS = frozenset({"/", "/api/login"})
SIGN_IN_PREFIXES = ("/static/",)
THIS_PC_ONLY_BIND = Bind(LOOPBACK, VERSION_PORT, STATE_OFF)


class Backend(Protocol):
    """What the server needs from the running app; the tray's lives in ``app.py``."""

    def settings(self) -> Settings: ...

    def apply(self, settings: Settings) -> str | None:
        """Apply and persist; return a message (and change nothing) when refused."""

    def microphones(self, ffmpeg_path: str) -> list[str]: ...

    def system_audio(self) -> list[str]: ...

    def screens(self) -> list[str]: ...

    def pick_folder(self, start: str) -> str | None:
        """A folder chosen in a dialog on this PC, or None when cancelled."""

    def layouts(self) -> Layouts: ...

    def altgr_table(self) -> AltGrTable:
        """What AltGr types on each installed keyboard layout; empty when none can be read."""

    def apply_layouts(self, layouts: Layouts) -> str | None:
        """Register the profiles' hotkeys and save; a message (and no change) when refused."""

    def apply_bundle(self, settings: Settings, layouts: Layouts, *, undo: bool) -> str | None:
        """Replace the settings and the layouts together (both files or neither) and apply them
        live; an import first keeps the current ones as the one undo copy, an undo clears it. A
        message (and no change) when refused."""

    def backup_bundle(self) -> dict[str, Any] | None:
        """The undo copy of the last import, as a settings file holds it, or none."""

    def capture_screens(self) -> list[Screen]:
        """The connected screens; ``LayoutsError`` when they cannot be read or changed."""

    def apply_display_profile(self, index: int) -> str | None:
        """Start applying a profile (it reverts unless kept); a message when it cannot."""

    def capture_windows(self) -> tuple[list[Spot], list[str]]:
        """The open windows as a workspace keeps them, and the ones left out;
        ``WorkspaceError`` when there are none."""

    def apply_workspace(self, index: int) -> str | None:
        """Start putting a workspace back; a message when it cannot start."""

    def scene_report(self) -> dict[str, Any]:
        """Every scene, its steps and its last run (``scenes/runner.py``'s ``report``)."""

    def run_scene(self, name: str) -> str | None:
        """Start the scene called ``name``; a message when there is none or one is running."""

    def run_sweep(self) -> list[RuleOutcome]:
        """Run the share-safe sweep now; each rule's outcome."""

    def undo_sweep(self) -> str:
        """Bring back what the sweep put away; what came back, as a notice says it."""

    def action_groups(self) -> list[Group]:
        """The toolbar's action groups as they are now, hidden actions included."""

    def run_action(self, key: str) -> str | None:
        """Run an action as its key would; a message when it cannot run now."""


def _host_name(host_header: str) -> str:
    return (urlsplit("//" + host_header).hostname or "").lower()


def is_this_pc(request: Request) -> bool:
    """True for a call from this PC itself: a loopback client that names a loopback host.

    A proxy on this PC that forwards another device's call arrives from loopback but names its
    own host, so it is not this PC and signs in like any other device.
    """
    client = request.client.host if request.client else ""
    return address_is_loopback(client) and _host_name(request.headers.get("host", "")) in (
        LOOPBACK_NAMES
    )


def loopback_guard(request: Request) -> None:
    """The guard of the routes that act on this PC (restart, folder dialog): this PC only."""
    if not is_this_pc(request):
        raise HTTPException(status_code=403, detail="this PC only")


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _access_guard(bind: Bind, sessions: Sessions):
    """The middleware every request passes: who may call, and a write must come from the page."""

    async def access_guard(request: Request, call_next):
        if not is_this_pc(request):
            if not bind.remote:
                return _error(403, "Overmark's settings open on this PC only")
            open_path = request.url.path in SIGN_IN_PATHS or request.url.path.startswith(
                SIGN_IN_PREFIXES
            )
            if not open_path and not signed_in(request, bind, sessions, is_this_pc):
                return _error(401, "Sign in to use Overmark's settings")
        origin = request.headers.get("origin")
        if request.method not in READ_METHODS and origin is not None:
            if urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower():
                return _error(403, "a write must come from this page")
        return await call_next(request)

    return access_guard


def _security_headers():
    """The outermost middleware: stamps ``SECURITY_HEADERS`` on every answer."""

    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    return security_headers


def _add_compression_and_timing(app: FastAPI) -> None:
    # Added first so it sits inside every other middleware and sees whole responses; PNGs are
    # already compressed.
    app.add_middleware(
        GZipMiddleware,
        minimum_size=GZIP_MIN_BYTES,
        exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, "image/png"),
    )
    # Logs a slow request with where its time went (a stuck Qt thread, a slow ffmpeg listing).
    app.add_middleware(RequestTimingMiddleware)


def _add_feature_routes(app: FastAPI, backend: Backend) -> None:
    for router in (layouts_router, bundle_router, scenes_router, sweep_router, actions_router):
        app.include_router(router(backend))


def _mount_static(app: FastAPI, build: str) -> None:
    # no-cache: the app's own files are served live from the checkout. The shared components come
    # from the package, at the /static/_vendored/ URLs the page and their own imports name.
    static = StampedStaticFiles(
        directory=STATIC_DIR,
        build=build,
        policy="no-cache",
        components=web_components.static_root(),
    )
    app.mount("/static", static, name="static")


def _page_source(sprite: str) -> str:
    """index.html with its two parts put in: the icon sprite and the pop-up sheets."""
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    sheets = (STATIC_DIR / "sheets.html").read_text(encoding="utf-8")
    return page.replace(SPRITE_MARK, sprite).replace(SHEETS_MARK, sheets)


def _settings_answer(backend: Backend) -> dict[str, Any]:
    """The settings, the key preset they match and the saved hotkeys this keyboard types."""
    settings = backend.settings()
    layouts = backend.layouts()
    return {
        "settings": settings_to_dict(settings),
        "key_preset": key_preset_state(settings, layouts),
        "altgr_blocked": blocked_hotkeys(settings, layouts, backend.altgr_table()),
    }


def create_app(
    backend: Backend,
    *,
    git_sha: str,
    built_at: str,
    pid: int,
    restart_dir: Path,
    restart_root: Path | None = None,
    restart_spawn: Callable[[Path, Path], None] | None = None,
    bind: Bind = THIS_PC_ONLY_BIND,
):
    """The FastAPI app; ``restart_dir`` holds the restart run's record (runtime data).

    ``bind`` is where the server listens: a remote one lets a signed-in device in, any other
    answers this PC only.

    ``restart_root`` and ``restart_spawn`` stand in for the checkout the update check reads and
    the restart launcher; only a throwaway instance sets them, so it never touches the real ones.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    sprite = SPRITE.read_text(encoding="utf-8")
    version = version_payload(git_sha, pid, built_at)
    fingerprint = StaticFingerprint(STATIC_DIR)
    build = web_components.stamped_build(fingerprint.digest())
    _add_compression_and_timing(app)
    sessions = Sessions()
    app.middleware("http")(_access_guard(bind, sessions))
    app.middleware("http")(_security_headers())
    app.include_router(sign_in_router(bind, sessions, is_this_pc))
    _add_feature_routes(app, backend)

    @app.exception_handler(TimeoutError)
    async def app_stuck(_request: Request, exc: TimeoutError) -> JSONResponse:
        return _error(503, f"Overmark did not answer: {exc}")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> Response:
        page = stamp_page(_page_source(sprite), build)
        etag = fingerprint.etag(git_sha, page)
        headers = {"Cache-Control": PAGE_CACHE, "ETag": etag}
        if matches(request.headers.get("if-none-match"), etag):
            return Response(status_code=304, headers=headers)
        return HTMLResponse(page, headers=headers)

    @app.get(VERSION_PATH)
    def version_route() -> dict[str, object]:
        return version

    @app.get("/api/settings")
    def read_settings() -> dict[str, Any]:
        return {**_settings_answer(backend), "choices": CHOICES}

    @app.put("/api/settings")
    def save_settings(body: Any = Body(...)) -> Any:  # noqa: B008 (FastAPI's own idiom)
        try:
            updated = checked_update(
                backend.settings(), body, backend.layouts(), backend.altgr_table()
            )
        except SettingsError as exc:
            return _error(422, f"{exc}.")
        problem = backend.apply(updated)
        if problem:
            return _error(409, problem)
        return _settings_answer(backend)

    @app.get("/api/devices")
    def devices(ffmpeg_path: str = "") -> dict[str, list[str]]:
        return {
            "microphones": backend.microphones(ffmpeg_path),
            "system_audio": backend.system_audio(),
            "screens": backend.screens(),
        }

    @app.post("/api/pick-folder")
    def pick_folder(
        request: Request,
        body: Any = Body(default=None),  # noqa: B008
    ) -> dict[str, str | None]:
        loopback_guard(request)
        start = body.get("start") if isinstance(body, dict) else None
        return {"folder": backend.pick_folder(start if isinstance(start, str) else "")}

    app.include_router(
        restart_router(
            targets=[RestartTarget("app", "Restart Overmark", TRAY_RESTART)],
            status_dir=restart_dir,
            guard=loopback_guard,
            startup_target="app",
            **({"root": restart_root} if restart_root else {}),
            **({"spawn": restart_spawn} if restart_spawn else {}),
        )
    )
    _mount_static(app, build)
    return app


def _bind(host: str, port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # Windows lets a second process bind a listening port unless the first holds it
        # exclusively, so a stale tray could keep answering the build check.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind((host, port))
    except OSError:
        sock.close()
        raise
    return sock


class WebServer:
    """Serves the app for the lifetime of the tray, on a daemon thread.

    Loopback HTTP unless ``bind`` (``src/remote_bind.py``'s answer) says otherwise.
    """

    def __init__(
        self, app: FastAPI, port: int = VERSION_PORT, bind: Bind | None = None
    ) -> None:
        self._app = app
        self._bind = bind or Bind(HOST, port, STATE_OFF)
        self._port = self._bind.port
        self._socket: socket.socket | None = None
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        """The bound port (differs from the requested one when that was 0)."""
        return self._socket.getsockname()[1] if self._socket else self._port

    @property
    def url(self) -> str:
        return f"{self._bind.scheme}://{HOST}:{self.port}/"

    def start(self) -> bool:
        """Bind and serve; False (logged) when the port is taken, the tray carries on."""
        try:
            self._socket = _bind(self._bind.host, self._port)
        except OSError as exc:
            log.warning(
                "⚠️ settings server not serving on %s:%s (%s); Settings and tray.bat --restart "
                "need it free",
                self._bind.host,
                self._port,
                exc,
            )
            return False
        # lifespan="on": the restart router's startup update check runs from a startup handler,
        # which only fires when the server runs the app's lifespan.
        # log_config=None: the tray's own logging (a file under pythonw) keeps every record.
        # ssl_*: the HTTPS pair a remote bind carries; None serves plain HTTP on loopback.
        config = uvicorn.Config(
            self._app,
            log_config=None,
            access_log=False,
            lifespan="on",
            log_level="warning",
            ssl_certfile=str(self._bind.cert) if self._bind.cert else None,
            ssl_keyfile=str(self._bind.key) if self._bind.key else None,
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(
            target=self._server.run,
            kwargs={"sockets": [self._socket]},
            name="settings-server",
            daemon=True,
        )
        self._thread.start()
        log.info(
            "ℹ️ settings server on %s (%s:%s, %s)",
            self.url,
            self._bind.host,
            self.port,
            self._bind.state,
        )
        return True

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(STOP_TIMEOUT_S)
        if self._socket is not None:
            self._socket.close()
        self._server = self._thread = self._socket = None
