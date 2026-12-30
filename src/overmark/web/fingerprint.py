"""The settings page's build fingerprint: the ETag that lets a reopened page answer 304,
and what the ``<build>`` its static URLs carry is made from (``server.py``).

The page names only the files it loads directly, so a changed module those files import
leaves the page byte-identical. The fingerprint therefore covers the git sha, the stamped
page and every file under the static folder, which is served live from the checkout and can
change without a restart.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

DIGEST_CHARS = 20  # 80 bits: ample to tell builds apart, short on the wire


class StaticFingerprint:
    """Digests a static folder per request, re-reading only files whose mtime or size moved."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._digests: dict[str, tuple[int, int, str]] = {}

    def _file_digest(self, path: str, mtime_ns: int, size: int) -> str:
        cached = self._digests.get(path)
        if cached is not None and cached[:2] == (mtime_ns, size):
            return cached[2]
        with open(path, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        self._digests[path] = (mtime_ns, size, digest)
        return digest

    def _walk(self, folder: str) -> list[tuple[str, str]]:
        # os.scandir hands back size and mtime with the listing, so no stat per file.
        found: list[tuple[str, str]] = []
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_dir():
                    found.extend(self._walk(entry.path))
                elif entry.is_file():
                    info = entry.stat()
                    digest = self._file_digest(entry.path, info.st_mtime_ns, info.st_size)
                    found.append((os.path.relpath(entry.path, self._root), digest))
        return found

    def etag(self, git_sha: str, page: str) -> str:
        """A weak validator: the wire bytes differ with compression, the build does not."""
        head = git_sha.encode("utf-8") + b"\0" + page.encode("utf-8")
        return f'W/"{self.digest(head)}"'

    def digest(self, head: bytes = b"") -> str:
        """Names the folder's content, after ``head`` when one is given."""
        whole = hashlib.sha256(head)
        for name, digest in sorted(self._walk(str(self._root))):
            whole.update(f"\0{name}:{digest}".encode())
        return whole.hexdigest()[:DIGEST_CHARS]


def matches(if_none_match: str | None, etag: str) -> bool:
    """Whether an ``If-None-Match`` header names ``etag``, comparing weakly, ``*`` included."""
    if not if_none_match:
        return False
    bare = etag.removeprefix("W/")
    for candidate in if_none_match.split(","):
        tag = candidate.strip()
        if tag == "*" or tag.removeprefix("W/") == bare:
            return True
    return False
