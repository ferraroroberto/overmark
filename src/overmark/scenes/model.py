"""Scenes: the data ``layouts.json`` keeps for them, its checks, and how a step is named.

Pure Python, no Qt and no Win32, so all of it is unit-tested. A scene is an ordered list of
steps; each step names one thing the other screen tools do (apply a display profile, open a
workspace, pin a window, keep the display awake, pick a drawing preset, start or stop a
recording, run the share-safe sweep). A step refers to a profile or workspace by name, so a
renamed or deleted one makes that step fail with a reason when it runs, never a guess.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from overmark.settings.config import PRESET_COUNT
from overmark.settings.keymap import normalize_combo, parse_hotkey
from overmark.workspaces.model import ANY_TITLE

# One hotkey id is reserved per scene.
MAX_SCENES = 9
MAX_STEPS = 20
MAX_NAME_CHARS = 40
MAX_TEXT_CHARS = 260  # a program or title pattern, not a free text

DISPLAY_PROFILE = "display_profile"
WORKSPACE = "workspace"
PIN = "pin"
UNPIN_ALL = "unpin_all"
KEEP_AWAKE = "keep_awake"
PRESET = "preset"
RECORDING = "recording"
RECORDING_ACTIONS = ("start", "stop")
SHARE_SWEEP = "share_sweep"

# Each kind of step and the arguments it takes: name to (type, default). A default of None
# makes the argument required.
STEP_ARGS: dict[str, dict[str, tuple[type, Any]]] = {
    DISPLAY_PROFILE: {"profile": (str, None)},
    WORKSPACE: {"workspace": (str, None)},
    PIN: {"program": (str, None), "title": (str, ANY_TITLE)},
    UNPIN_ALL: {},
    KEEP_AWAKE: {"on": (bool, True)},
    PRESET: {"preset": (int, None), "draw": (bool, False)},
    RECORDING: {"action": (str, None)},
    SHARE_SWEEP: {},
}

# What a step's outcome says before it ends; how it ends is ``overmark.scenes.outcome``'s.
PENDING = "pending"
RUNNING = "running"


class SceneError(ValueError):
    """A scene that is refused; the message is shown as it is."""


@dataclass(frozen=True)
class Step:
    kind: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Scene:
    name: str
    hotkey: str = ""
    steps: list[Step] = field(default_factory=list)


# ----- checks ------------------------------------------------------------------------------


def _arg(raw: dict[str, Any], key: str, kind: type, default: Any, what: str) -> Any:
    value = raw.get(key, default)
    if value is None:
        raise SceneError(f"{what} needs {key}")
    if kind is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise SceneError(f"{what}: {key} must be a whole number")
        return value
    if not isinstance(value, kind):
        raise SceneError(f"{what}: {key} must be {'true or false' if kind is bool else 'text'}")
    if kind is str:
        value = value.strip()
        if not value:
            raise SceneError(f"{what} needs {key}")
        if len(value) > MAX_TEXT_CHARS:
            raise SceneError(f"{what}: {key} has at most {MAX_TEXT_CHARS} characters")
    return value


def step_from(raw: Any, what: str) -> Step:
    if not isinstance(raw, dict):
        raise SceneError(f"{what} is not an object")
    kind = raw.get("kind")
    if kind not in STEP_ARGS:
        raise SceneError(f"{what}: kind must be one of {', '.join(STEP_ARGS)}")
    args = {
        key: _arg(raw, key, arg_type, default, what)
        for key, (arg_type, default) in STEP_ARGS[kind].items()
    }
    if kind == PRESET and not 1 <= args["preset"] <= PRESET_COUNT:
        raise SceneError(f"{what}: preset must be from 1 to {PRESET_COUNT}")
    if kind == RECORDING and args["action"] not in RECORDING_ACTIONS:
        raise SceneError(f"{what}: action must be start or stop")
    return Step(kind, args)


def scene_from(raw: Any, number: int) -> Scene:
    what = f"Scene {number}"
    if not isinstance(raw, dict):
        raise SceneError(f"{what} is not an object")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise SceneError(f"{what} needs a name")
    if len(name.strip()) > MAX_NAME_CHARS:
        raise SceneError(f"{what}: a name has at most {MAX_NAME_CHARS} characters")
    hotkey = raw.get("hotkey", "")
    if not isinstance(hotkey, str):
        raise SceneError(f"{what}: the hotkey must be text")
    if hotkey:
        try:
            parse_hotkey(hotkey)
        except ValueError as exc:
            raise SceneError(f"{what} hotkey: {exc}") from None
        hotkey = normalize_combo(hotkey)
    steps = raw.get("steps")
    if not isinstance(steps, list) or not steps:
        raise SceneError(f'{what} ("{name.strip()}") has no steps')
    if len(steps) > MAX_STEPS:
        raise SceneError(f"{what}: at most {MAX_STEPS} steps")
    return Scene(
        name=name.strip(),
        hotkey=hotkey,
        steps=[step_from(step, f"{what} step {n}") for n, step in enumerate(steps, 1)],
    )


def scenes_from(raw: Any) -> list[Scene]:
    """The scenes ``raw`` (the file's ``scenes`` list) holds, or ``SceneError``."""
    if not isinstance(raw, list):
        raise SceneError("scenes must be a list")
    if len(raw) > MAX_SCENES:
        raise SceneError(f"At most {MAX_SCENES} scenes")
    parsed = [scene_from(item, n) for n, item in enumerate(raw, 1)]
    names = [scene.name.casefold() for scene in parsed]
    for scene in parsed:
        if names.count(scene.name.casefold()) > 1:
            raise SceneError(f'Two scenes are named "{scene.name}"')
    return parsed


def scene_to_dict(scene: Scene) -> dict[str, Any]:
    return {
        "name": scene.name,
        "hotkey": scene.hotkey,
        "steps": [{"kind": step.kind, **step.args} for step in scene.steps],
    }


def find(scenes: list[Scene], name: str) -> Scene | None:
    """The scene called ``name`` (case ignored), or None."""
    wanted = name.strip().casefold()
    return next((scene for scene in scenes if scene.name.casefold() == wanted), None)


# ----- naming ------------------------------------------------------------------------------


def step_label(step: Step) -> str:
    """A step as the page, the API and a notice name it."""
    args = step.args
    if step.kind == DISPLAY_PROFILE:
        return f'Apply display profile "{args["profile"]}"'
    if step.kind == WORKSPACE:
        return f'Open workspace "{args["workspace"]}"'
    if step.kind == PIN:
        title = args["title"]
        return f"Pin {args['program']}" + ("" if title == ANY_TITLE else f' ("{title}")')
    if step.kind == UNPIN_ALL:
        return "Unpin every window"
    if step.kind == KEEP_AWAKE:
        return "Keep the display awake" if args["on"] else "Let the display sleep"
    if step.kind == PRESET:
        return f"Preset {args['preset']}" + (", drawing" if args["draw"] else "")
    if step.kind == SHARE_SWEEP:
        return "Run the share-safe sweep"
    return "Start recording" if args["action"] == "start" else "Stop recording"


def summary(scene: Scene) -> str:
    """A scene as one line: its step count and its steps, in order."""
    count = len(scene.steps)
    labels = "; ".join(step_label(step) for step in scene.steps)
    return f"{count} step{'s' if count != 1 else ''}: {labels}"
