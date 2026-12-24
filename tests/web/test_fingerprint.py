"""The settings page's ETag: it moves for a new commit, an edited page or a changed module."""

import os
from pathlib import Path

import pytest

from overmark.web.fingerprint import StaticFingerprint, matches

PAGE = "<!DOCTYPE html><title>page</title>"


@pytest.fixture
def static(tmp_path: Path) -> Path:
    (tmp_path / "_vendored" / "surfaces" / "toast").mkdir(parents=True)
    (tmp_path / "app.js").write_text(
        "import './_vendored/surfaces/toast/toast.js';", encoding="utf-8"
    )
    (tmp_path / "_vendored" / "surfaces" / "toast" / "toast.js").write_text(
        "export {};", encoding="utf-8"
    )
    return tmp_path


def test_the_same_build_gives_the_same_weak_etag(static: Path) -> None:
    first = StaticFingerprint(static).etag("abc1234", PAGE)
    assert first.startswith('W/"')
    assert StaticFingerprint(static).etag("abc1234", PAGE) == first


def test_a_new_commit_changes_the_etag(static: Path) -> None:
    fingerprint = StaticFingerprint(static)
    assert fingerprint.etag("abc1234", PAGE) != fingerprint.etag("def5678", PAGE)


def test_an_edited_page_changes_the_etag(static: Path) -> None:
    fingerprint = StaticFingerprint(static)
    assert fingerprint.etag("abc1234", PAGE) != fingerprint.etag("abc1234", PAGE + " ")


def test_a_changed_module_the_page_never_names_changes_the_etag(static: Path) -> None:
    fingerprint = StaticFingerprint(static)
    before = fingerprint.etag("abc1234", PAGE)
    module = static / "_vendored" / "surfaces" / "toast" / "toast.js"
    stamp = module.stat().st_mtime_ns
    module.write_text("export const x = 1;", encoding="utf-8")
    os.utime(module, ns=(stamp + 10**9, stamp + 10**9))
    assert fingerprint.etag("abc1234", PAGE) != before


def test_if_none_match_compares_weakly_and_takes_a_list_or_star() -> None:
    etag = 'W/"abc"'
    assert matches('W/"abc"', etag)
    assert matches('"abc"', etag)
    assert matches('"x", W/"abc"', etag)
    assert matches("*", etag)
    assert not matches('W/"abd"', etag)
    assert not matches(None, etag)
    assert not matches("", etag)
