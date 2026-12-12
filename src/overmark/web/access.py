"""Who may call the settings server from another device: sessions after a password sign-in.

Pure Python, no Qt. A caller that is not this PC signs in with the app password
(``POST /api/login``); the server then sets a session cookie, which the page's own calls and
the vendored footer components send on their own. A session lives in memory only, so a restart
asks every device to sign in again.
"""

from __future__ import annotations

import hmac
import secrets
import threading
from collections import OrderedDict

COOKIE = "overmark_session"
# A phone and a laptop or two; each sign-in beyond this ends the oldest session.
MAX_SESSIONS = 16
_TOKEN_BYTES = 32


class Sessions:
    """The sign-ins this run has granted."""

    def __init__(self, limit: int = MAX_SESSIONS) -> None:
        self._limit = limit
        self._tokens: OrderedDict[str, None] = OrderedDict()
        self._lock = threading.Lock()

    def issue(self) -> str:
        token = secrets.token_urlsafe(_TOKEN_BYTES)
        with self._lock:
            self._tokens[token] = None
            while len(self._tokens) > self._limit:
                self._tokens.popitem(last=False)
        return token

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            known = list(self._tokens)
        # Every comparison runs, so the time taken says nothing about where a guess diverged.
        match = False
        for candidate in known:
            # secret-compare-exempt: session tokens, not the password, and the
            # vendored password module has no general compare helper
            match |= hmac.compare_digest(candidate.encode("ascii"), token.encode("utf-8"))
        return match

