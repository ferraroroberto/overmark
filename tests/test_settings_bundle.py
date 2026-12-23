"""The settings file: its shape, what differs from the settings now, the two-file write and the
undo copy."""

import copy
import json
from pathlib import Path

import pytest

from overmark.displays.profiles import Layouts, Profile, Screen
from overmark.settings.config import Settings, settings_from_dict, settings_to_dict
from overmark.settings.settings_bundle import (
    BundleError,
    bundle_to_dict,
    clear_backup,
    differences,
    layout_counts,
    parse_bundle,
    read_backup,
    write_backup,
    write_files,
)
from overmark.workspaces.model import Workspace

SCREEN = Screen("ABC1234-0001", "Desk Screen", 0, 0, 1920, 1080, 60, 0, True)


def _layouts() -> Layouts:
    return Layouts([Profile("Desk", "ctrl+alt+1", [SCREEN])], [Workspace("Writing")], [])


def test_a_round_trip_gives_back_the_same_settings_and_layouts() -> None:
    settings = Settings()
    settings.fade.delay_seconds = 7.5
    bundle = bundle_to_dict(settings, _layouts(), "2026-01-01T09:00:00+00:00")
    config, layouts = parse_bundle(json.loads(json.dumps(bundle)))
    assert settings_to_dict(settings_from_dict(config)) == settings_to_dict(settings)
    assert layouts == bundle["layouts"]
    assert not differences(settings, settings_from_dict(config))


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ([], "not an Overmark settings file"),
        ({"version": 1, "config": {}, "layouts": {}}, "not an Overmark settings file"),
        ({"format": "overmark-settings", "version": 2, "config": {}, "layouts": {}}, "version 2"),
        ({"format": "overmark-settings", "version": 1, "layouts": {}}, "no settings"),
        ({"format": "overmark-settings", "version": 1, "config": {}}, "no layouts"),
    ],
)
def test_a_file_of_the_wrong_shape_or_version_is_refused(raw: object, message: str) -> None:
    with pytest.raises(BundleError, match=message):
        parse_bundle(raw)


def test_differences_name_the_blocks_that_change() -> None:
    changed = copy.deepcopy(Settings())
    changed.snap.jpeg_quality = 50
    changed.recording.frame_rate = 15
    assert differences(Settings(), changed) == ["Recording", "Screenshot"]


def test_layout_counts_say_what_each_kind_holds_now_and_in_the_file() -> None:
    counts = layout_counts(_layouts(), Layouts())
    assert counts[0] == {"label": "Display profiles", "now": 1, "incoming": 0, "changed": True}
    assert counts[2] == {"label": "Scenes", "now": 0, "incoming": 0, "changed": False}


def test_both_files_are_replaced(tmp_path: Path) -> None:
    config, layouts_file = tmp_path / "config.json", tmp_path / "layouts.json"
    config.write_text("old config", encoding="utf-8")
    layouts_file.write_text("old layouts", encoding="utf-8")
    write_files(config, layouts_file, Settings(), _layouts())
    assert json.loads(config.read_text(encoding="utf-8"))["fade"]["enabled"] in (True, False)
    assert json.loads(layouts_file.read_text(encoding="utf-8"))["display_profiles"][0]["name"] == (
        "Desk"
    )
    assert sorted(path.name for path in tmp_path.iterdir()) == ["config.json", "layouts.json"]


def test_a_failure_staging_the_second_file_changes_neither(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, layouts_file = tmp_path / "config.json", tmp_path / "layouts.json"
    config.write_text("old config", encoding="utf-8")
    layouts_file.write_text("old layouts", encoding="utf-8")
    real = Path.write_text

    def refuse_layouts(self: Path, *args: object, **kwargs: object) -> int:
        if self.name.startswith("layouts"):
            raise OSError(28, "No space left on device", str(self))
        return real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "write_text", refuse_layouts)
    with pytest.raises(BundleError, match="No space left"):
        write_files(config, layouts_file, Settings(), _layouts())
    monkeypatch.undo()
    assert config.read_text(encoding="utf-8") == "old config"
    assert layouts_file.read_text(encoding="utf-8") == "old layouts"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["config.json", "layouts.json"]


def test_a_failure_swapping_the_second_file_puts_the_first_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, layouts_file = tmp_path / "config.json", tmp_path / "layouts.json"
    config.write_text("old config", encoding="utf-8")
    layouts_file.write_text("old layouts", encoding="utf-8")
    real = Path.replace

    def refuse_layouts(self: Path, target: Path) -> Path:
        if Path(target).name == "layouts.json":
            raise OSError(5, "Access is denied", str(target))
        return real(self, target)

    monkeypatch.setattr(Path, "replace", refuse_layouts)
    with pytest.raises(BundleError, match="Access is denied"):
        write_files(config, layouts_file, Settings(), _layouts())
    monkeypatch.undo()
    assert config.read_text(encoding="utf-8") == "old config"
    assert layouts_file.read_text(encoding="utf-8") == "old layouts"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["config.json", "layouts.json"]


def test_the_undo_copy_is_kept_read_and_cleared(tmp_path: Path) -> None:
    path = tmp_path / "keep" / "before.json"
    assert read_backup(path) is None
    bundle = bundle_to_dict(Settings(), _layouts(), "2026-01-01T09:00:00+00:00")
    write_backup(path, bundle)
    newer = bundle_to_dict(Settings(), Layouts(), "2026-02-02T09:00:00+00:00")
    write_backup(path, newer)
    assert read_backup(path) == newer
    clear_backup(path)
    assert read_backup(path) is None


def test_an_unreadable_undo_copy_reads_as_none(tmp_path: Path) -> None:
    path = tmp_path / "before.json"
    path.write_text("{not json", encoding="utf-8")
    assert read_backup(path) is None
