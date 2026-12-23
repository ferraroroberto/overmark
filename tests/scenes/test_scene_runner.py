"""Running a scene with a fake timer: order, late answers, timeouts, one scene at a time."""

from collections.abc import Callable

import pytest

from overmark.scenes.model import Scene, Step
from overmark.scenes.outcome import DONE, FAILED, SKIPPED
from overmark.scenes.runner import SceneRun, SceneRunner, report

SCENE = Scene(
    "Presenting",
    "",
    [
        Step("keep_awake", {"on": True}),
        Step("workspace", {"workspace": "Writing"}),
        Step("unpin_all"),
    ],
)


class Timers:
    """Holds each scheduled call until the test fires it."""

    def __init__(self) -> None:
        self.pending: list[tuple[int, Callable[[], None]]] = []

    def schedule(self, ms: int, work: Callable[[], None]) -> Callable[[], None]:
        entry = (ms, work)
        self.pending.append(entry)
        return lambda: self.pending.remove(entry) if entry in self.pending else None

    def fire_all(self) -> None:
        while self.pending:
            self.pending.pop(0)[1]()


class Steps:
    """Answers each kind as the test says; a workspace answers only when ``finish`` is called."""

    def __init__(self) -> None:
        self.performed: list[str] = []
        self.waiting: list[Callable[[str, str], None]] = []

    def perform(self, step: Step, done) -> None:
        self.performed.append(step.kind)
        if step.kind == "workspace":
            self.waiting.append(done)
        elif step.kind == "unpin_all":
            done(SKIPPED, "no window was pinned")
        else:
            done(DONE, "")


@pytest.fixture
def parts():
    timers, steps, finished = Timers(), Steps(), []
    runner = SceneRunner(
        steps.perform, timers.schedule, lambda: "2026-01-01T09:00:00+00:00", finished.append
    )
    return runner, timers, steps, finished


def test_steps_run_in_order_and_a_late_answer_continues_the_scene(parts) -> None:
    runner, timers, steps, finished = parts
    assert runner.run(SCENE) is None
    assert steps.performed == ["keep_awake", "workspace"]
    assert runner.running == "Presenting"
    run = runner.last_run("presenting")
    assert [s.status for s in run.steps] == ["done", "running", "pending"]

    steps.waiting[0](FAILED, "Could not place notes.exe: no new window within 15 s.")
    assert steps.performed == ["keep_awake", "workspace", "unpin_all"]
    assert runner.running is None
    assert timers.pending == []  # every step's timeout was cancelled
    assert finished == [run]
    assert run.headline() == (
        'Scene "Presenting": 1 done, 1 skipped, 1 failed. Open workspace "Writing": '
        "Could not place notes.exe: no new window within 15 s."
    )


def test_a_step_that_never_answers_fails_on_its_timeout_and_a_late_answer_is_ignored(parts) -> None:
    runner, timers, steps, _finished = parts
    runner.run(SCENE)
    timers.fire_all()
    run = runner.last_run("Presenting")
    assert (run.steps[1].status, run.steps[1].reason) == (FAILED, "no answer within 150 s")
    assert not run.running
    steps.waiting[0](DONE, "")
    assert run.steps[1].status == FAILED


def test_a_step_that_raises_fails_with_its_error_and_the_rest_still_run(parts) -> None:
    runner, _timers, _steps, _finished = parts

    def broken(step: Step, done) -> None:
        if step.kind == "keep_awake":
            raise OSError("config.json is read-only")
        done(DONE, "")

    runner._perform = broken
    runner.run(SCENE)
    run = runner.last_run("Presenting")
    assert [(s.status, s.reason) for s in run.steps] == [
        (FAILED, "config.json is read-only"),
        (DONE, ""),
        (DONE, ""),
    ]


def test_one_scene_runs_at_a_time(parts) -> None:
    runner, _timers, steps, _finished = parts
    runner.run(SCENE)
    assert runner.run(SCENE) == 'Scene "Presenting" is still running; wait for it to finish.'
    steps.waiting[0](DONE, "")
    assert runner.run(SCENE) is None


def test_the_report_lists_every_scene_and_its_last_run(parts) -> None:
    runner, _timers, steps, _finished = parts
    other = Scene("Teaching", "ctrl+alt+t", [Step("unpin_all")])
    runner.run(SCENE)
    answer = report([SCENE, other], runner)
    assert answer["running"] == "Presenting"
    first, second = answer["scenes"]
    assert first["steps"][1] == 'Open workspace "Writing"'
    assert first["last_run"]["running"] is True
    assert first["last_run"]["finished_at"] is None
    assert first["last_run"]["current_step"] == 1
    assert first["last_run"]["counts"] == {"done": 1, "skipped": 0, "failed": 0}
    assert second == {
        "name": "Teaching",
        "hotkey": "ctrl+alt+t",
        "steps": ["Unpin every window"],
        "last_run": None,
    }
    steps.waiting[0](DONE, "")
    done = report([SCENE], runner)["scenes"][0]["last_run"]
    assert done["finished_at"] == "2026-01-01T09:00:00+00:00"
    assert done["steps"][2] == {
        "label": "Unpin every window",
        "status": "skipped",
        "reason": "no window was pinned",
    }


def test_a_run_answers_as_a_dict_the_api_can_send() -> None:
    run = SceneRun("Presenting", "t0", "t1")
    assert run.to_dict() == {
        "started_at": "t0",
        "finished_at": "t1",
        "running": False,
        "current_step": None,
        "counts": {"done": 0, "skipped": 0, "failed": 0},
        "steps": [],
    }
