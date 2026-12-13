"""A scene's checks, how its steps are named, and how layouts.json keeps it."""

import pytest

from overmark.displays.profiles import Layouts, hotkey_problems, layouts_from_dict, layouts_to_dict
from overmark.scenes.model import (
    MAX_STEPS,
    Scene,
    SceneError,
    Step,
    find,
    scene_from,
    scenes_from,
    step_label,
    summary,
)

PRESENTING = {
    "name": "Presenting",
    "hotkey": "Ctrl+Alt+P",
    "steps": [
        {"kind": "display_profile", "profile": "Desk"},
        {"kind": "workspace", "workspace": "Writing"},
        {"kind": "pin", "program": "notes.exe"},
        {"kind": "keep_awake", "on": True},
        {"kind": "preset", "preset": 2, "draw": True},
        {"kind": "recording", "action": "start"},
        {"kind": "unpin_all"},
    ],
}


def test_a_scene_reads_with_defaults_and_a_normalised_hotkey() -> None:
    scene = scene_from(PRESENTING, 1)
    assert scene.hotkey == "ctrl+alt+p"
    assert scene.steps[2] == Step("pin", {"program": "notes.exe", "title": "*"})
    assert [step_label(step) for step in scene.steps] == [
        'Apply display profile "Desk"',
        'Open workspace "Writing"',
        "Pin notes.exe",
        "Keep the display awake",
        "Preset 2, drawing",
        "Start recording",
        "Unpin every window",
    ]
    assert summary(scene).startswith("7 steps: Apply display profile")


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        ({"kind": "teleport"}, "kind must be one of"),
        ({"kind": "workspace"}, "needs workspace"),
        ({"kind": "workspace", "workspace": "  "}, "needs workspace"),
        ({"kind": "keep_awake", "on": "yes"}, "on must be true or false"),
        ({"kind": "preset", "preset": 9}, "preset must be from 1 to 7"),
        ({"kind": "preset", "preset": True}, "preset must be a whole number"),
        ({"kind": "recording", "action": "pause"}, "action must be start or stop"),
    ],
)
def test_a_bad_step_is_refused_by_its_place(step: dict, reason: str) -> None:
    with pytest.raises(SceneError, match=reason) as refused:
        scene_from({"name": "Bad", "steps": [{"kind": "unpin_all"}, step]}, 3)
    assert str(refused.value).startswith("Scene 3 step 2")


def test_a_scene_needs_a_name_and_steps_and_two_cannot_share_a_name() -> None:
    with pytest.raises(SceneError, match="needs a name"):
        scene_from({"steps": [{"kind": "unpin_all"}]}, 1)
    with pytest.raises(SceneError, match="has no steps"):
        scene_from({"name": "Empty", "steps": []}, 1)
    with pytest.raises(SceneError, match=f"at most {MAX_STEPS} steps"):
        scene_from({"name": "Long", "steps": [{"kind": "unpin_all"}] * (MAX_STEPS + 1)}, 1)
    with pytest.raises(SceneError, match='Two scenes are named "Presenting"'):
        scenes_from([PRESENTING, {**PRESENTING, "name": "presenting"}])


def test_layouts_json_keeps_scenes_and_an_older_file_has_none() -> None:
    raw = {"version": 1, "display_profiles": [], "workspaces": [], "scenes": [PRESENTING]}
    layouts = layouts_from_dict(raw)
    again = layouts_to_dict(layouts)
    assert again["scenes"][0]["steps"][2] == {"kind": "pin", "program": "notes.exe", "title": "*"}
    assert layouts_from_dict(again) == layouts
    assert layouts_from_dict({"version": 1}).scenes == []


def test_a_scene_hotkey_clashing_with_another_is_named() -> None:
    layouts = Layouts(scenes=[Scene("Presenting", "ctrl+alt+r", [Step("unpin_all")])])
    problems = hotkey_problems(layouts, {"Start/stop recording": "ctrl+alt+r"}, {})
    assert len(problems) == 1
    assert 'Scene "Presenting"' in problems[0]


def test_a_scene_is_found_by_name_whatever_its_case() -> None:
    scenes = scenes_from([PRESENTING])
    assert find(scenes, " presenting ") is scenes[0]
    assert find(scenes, "Teaching") is None
