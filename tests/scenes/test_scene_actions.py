"""What each step kind does to the tray's tools, on fakes: done, skipped or failed, and why."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.displays.profiles import Layouts, Profile  # noqa: E402
from overmark.recording.segments import State  # noqa: E402
from overmark.scenes import actions as actions_mod  # noqa: E402
from overmark.scenes.actions import SceneActions  # noqa: E402
from overmark.scenes.model import Step  # noqa: E402
from overmark.settings.config import Settings  # noqa: E402
from overmark.sweep.model import RuleOutcome  # noqa: E402
from overmark.workspaces.model import Workspace  # noqa: E402


class FakeRecording(QObject):
    """Starts and stops on a worker the test finishes by hand, as RecordingControls does."""

    state_changed = Signal()
    notify = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.state = State.IDLE
        self.busy = False

    def start(self) -> None:
        self.busy = True
        self.state_changed.emit()

    def stop(self) -> None:
        self.busy = True
        self.state_changed.emit()

    def finish(self, state: State, notice: str = "") -> None:
        self.busy = False
        self.state = state
        if notice:
            self.notify.emit(notice)
        self.state_changed.emit()


class Tools:
    """The display profiles, workspaces, window tools and controller a scene drives."""

    def __init__(self) -> None:
        self.settings = Settings()
        self.layouts = Layouts([Profile("Desk", "", [])], [Workspace("Writing")])
        self.profile_done = None
        self.workspace_done = None
        self.pins: list[tuple[int, str]] = []
        self.drawing = False
        self.preset = 0
        self.sweep_outcomes: list[RuleOutcome] = []

    def apply_profile(self, index: int, on_done):
        self.profile_done = on_done
        return None

    def apply_workspace(self, index: int, on_done):
        self.workspace_done = on_done
        return None

    def toggle_keep_awake(self) -> None:
        self.settings.keep_awake.enabled = not self.settings.keep_awake.enabled


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def tools() -> Tools:
    return Tools()


@pytest.fixture
def recording(qapp) -> FakeRecording:
    return FakeRecording()


@pytest.fixture
def run(tools: Tools, recording: FakeRecording):
    controller = SimpleNamespace(
        toggle_keep_awake=tools.toggle_keep_awake,
        select_preset=lambda i: setattr(tools, "preset", i),
        set_drawing=lambda on: setattr(tools, "drawing", on),
    )
    windows = SimpleNamespace(
        pin_matching=lambda program, title: (program == "notes.exe", f"pinned {program}"),
        pinned=lambda: list(tools.pins),
        unpin_all=lambda: tools.pins.clear(),
    )
    made = SceneActions(
        lambda: tools.settings,
        lambda: tools.layouts,
        controller,
        SimpleNamespace(apply=tools.apply_profile),
        SimpleNamespace(apply=tools.apply_workspace),
        windows,
        recording,
        SimpleNamespace(run=lambda: list(tools.sweep_outcomes)),
    )

    def perform(kind: str, **args) -> list[tuple[str, str]]:
        answers: list[tuple[str, str]] = []
        made.perform(Step(kind, args), lambda status, reason: answers.append((status, reason)))
        return answers

    return perform


def test_a_profile_and_a_workspace_answer_when_they_finish(run, tools: Tools) -> None:
    answers = run("display_profile", profile="desk")
    assert answers == []
    tools.profile_done(False, '"Desk" was not kept: the previous display settings are back.')
    assert answers == [("failed", '"Desk" was not kept: the previous display settings are back.')]

    answers = run("workspace", workspace="Writing")
    tools.workspace_done(True, 'Workspace "Writing": 2 of 2 windows in place.')
    assert answers == [("done", 'Workspace "Writing": 2 of 2 windows in place.')]


def test_a_name_that_is_gone_fails_by_name(run) -> None:
    assert run("display_profile", profile="Lab") == [
        ("failed", 'there is no display profile named "Lab"')
    ]
    assert run("workspace", workspace="Lab") == [("failed", 'there is no workspace named "Lab"')]


def test_pinning_follows_the_window_tools_switch(run, tools: Tools) -> None:
    assert run("pin", program="notes.exe", title="*") == [("done", "pinned notes.exe")]
    assert run("pin", program="sheets.exe", title="*") == [("failed", "pinned sheets.exe")]
    tools.settings.windows.enabled = False
    assert run("pin", program="notes.exe", title="*") == [
        ("skipped", "the window tools are switched off in Settings")
    ]


def test_unpin_all_and_keep_awake_skip_what_is_already_so(run, tools: Tools) -> None:
    assert run("unpin_all") == [("skipped", "no window was pinned")]
    tools.pins = [(1, "Notes"), (2, "Sheets")]
    assert run("unpin_all") == [("done", "unpinned 2 windows")]
    tools.settings.keep_awake.enabled = False
    assert run("keep_awake", on=True) == [("done", "")]
    assert tools.settings.keep_awake.enabled
    assert run("keep_awake", on=True) == [("skipped", "keep-awake was already on")]


def test_a_preset_is_picked_and_drawing_starts_only_when_asked(run, tools: Tools) -> None:
    assert run("preset", preset=3, draw=False) == [("done", "")]
    assert (tools.preset, tools.drawing) == (2, False)
    run("preset", preset=1, draw=True)
    assert (tools.preset, tools.drawing) == (0, True)


def test_recording_reports_unavailable_started_and_saved(
    run, recording: FakeRecording, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(actions_mod, "find_ffmpeg", lambda _path: None)
    assert run("recording", action="start") == [
        ("failed", "recording is unavailable: ffmpeg was not found")
    ]
    assert run("recording", action="stop") == [("skipped", "no recording was running")]

    monkeypatch.setattr(actions_mod, "find_ffmpeg", lambda _path: "ffmpeg.exe")
    answers = run("recording", action="start")
    assert answers == []  # ffmpeg is starting on the worker
    recording.finish(State.RECORDING)
    assert answers == [("done", "")]
    assert run("recording", action="start") == [("skipped", "a recording is already running")]

    answers = run("recording", action="stop")
    recording.finish(State.IDLE, "Recording saved as talk.mp4")
    assert answers == [("done", "Recording saved as talk.mp4")]


def test_a_recording_that_does_not_start_fails_with_what_it_said(
    run, recording: FakeRecording, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(actions_mod, "find_ffmpeg", lambda _path: "ffmpeg.exe")
    answers = run("recording", action="start")
    recording.finish(State.IDLE, "Recording did not start: no screen to capture")
    assert answers == [("failed", "Recording did not start: no screen to capture")]
    recording.finish(State.IDLE, "later notice")  # the step stopped listening
    assert len(answers) == 1


def test_a_sweep_step_fails_when_any_rule_failed(run, tools: Tools) -> None:
    assert run("share_sweep") == [("skipped", "the sweep has no rules")]
    tools.sweep_outcomes = [
        RuleOutcome("Minimise mail.exe", "done", "minimised 1 window"),
        RuleOutcome("Hide the desktop icons", "skipped", "already hidden"),
    ]
    assert run("share_sweep") == [("done", "1 of 2 rules acted")]
    tools.sweep_outcomes.append(RuleOutcome("Minimise chat.exe", "failed", "not responding"))
    assert run("share_sweep") == [("failed", "Minimise chat.exe: not responding")]
