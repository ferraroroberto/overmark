"""Applying a display profile against invented screens: the keep-or-revert flow and its notices."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.displays.profiles import Connected, Layouts, LayoutsError, Profile, Screen  # noqa: E402
from overmark.displays.prompt import CONFIRM_SECONDS, ConfirmPrompt  # noqa: E402
from overmark.displays.tools import REMOTE_TEXT, DisplayProfiles  # noqa: E402

LEFT, RIGHT = "ABC1234-SN1", "ABC1234-SN2"


def screen(fingerprint: str, x: int, primary: bool = False, width: int = 1920) -> Screen:
    return Screen(fingerprint, f"Screen {fingerprint[-1]}", x, 0, width, 1080, 60, 0, primary)


class Desk:
    """Two monitors on two devices; ``apply`` moves them as Windows would."""

    def __init__(self) -> None:
        self.now = [
            Connected("D1", screen(LEFT, 0, primary=True)),
            Connected("D2", screen(RIGHT, 1920)),
        ]
        self.applied: list[list[Connected]] = []
        self.remote = False
        self.refuse = ""

    def api(self) -> SimpleNamespace:
        def apply(changes):
            self.applied.append(list(changes))
            if self.refuse:
                return self.refuse
            by_device = {c.device: c for c in changes}
            self.now = [by_device.get(c.device, c) for c in self.now]
            return None

        return SimpleNamespace(
            connected=lambda: list(self.now), apply=apply, remote_session=lambda: self.remote
        )


class FakePrompt(QObject):
    kept = Signal()
    reverted = Signal()

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name
        self.started = False

    def start(self) -> None:
        self.started = True


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def desk() -> Desk:
    return Desk()


@pytest.fixture
def tools(qapp, desk: Desk, tmp_path):
    prompts: list[FakePrompt] = []

    def make_prompt(name: str) -> FakePrompt:
        prompts.append(FakePrompt(name))
        return prompts[-1]

    made = DisplayProfiles(tmp_path / "layouts.json", desk.api(), make_prompt)
    made.prompts = prompts
    made.notices = []
    made.notify.connect(made.notices.append)
    # Swapped: the right screen becomes primary on the left.
    made.replace(
        Layouts([Profile("Swap", "", [screen(RIGHT, 0, primary=True), screen(LEFT, 1920)])])
    )
    return made


def test_an_applied_profile_is_kept_when_confirmed(tools, desk: Desk) -> None:
    assert tools.apply(0) is None
    assert desk.now[1].screen.primary and desk.now[1].screen.x == 0
    tools.prompts[0].kept.emit()
    assert len(desk.applied) == 1
    assert tools.notices == []


def test_an_unconfirmed_profile_puts_the_old_settings_back(tools, desk: Desk) -> None:
    before = list(desk.now)
    tools.apply(0)
    tools.prompts[0].reverted.emit()
    assert desk.now == before
    assert tools.notices == ['"Swap" was not kept: the previous display settings are back.']


def test_a_second_apply_waits_for_the_first_to_be_kept_or_reverted(tools) -> None:
    tools.apply(0)
    assert tools.apply(0) == "Keep or revert the last display change first."
    tools.prompts[0].kept.emit()
    assert tools.apply(0) is None


def test_remote_desktop_is_refused_by_name(tools, desk: Desk) -> None:
    desk.remote = True
    assert tools.apply(0) == REMOTE_TEXT
    assert desk.applied == []
    with pytest.raises(LayoutsError, match="Remote Desktop"):
        tools.capture()


def test_a_missing_primary_screen_is_refused(tools, desk: Desk) -> None:
    desk.now = [Connected("D1", screen(LEFT, 0, primary=True))]
    assert tools.apply(0) == 'The primary screen of "Swap" is not connected.'
    assert desk.applied == []


def test_a_refused_mode_is_named_and_the_old_modes_are_restored(tools, desk: Desk) -> None:
    before = list(desk.now)
    desk.refuse = "Screen 2: the mode is not supported."
    assert tools.apply(0) == 'Could not apply "Swap": Screen 2: the mode is not supported.'
    assert desk.applied[-1] == before
    assert tools.prompts == []


def test_a_dock_names_the_screen_that_came_and_went(tools, desk: Desk) -> None:
    desk.now = [Connected("D1", screen(LEFT, 0, primary=True))]
    tools._announce()
    assert tools.notices == ["Screen disconnected: Screen 2."]
    desk.now.append(Connected("D5", screen(RIGHT, 1920)))  # back on another device
    tools._announce()
    assert tools.notices[-1] == "Screen connected: Screen 2."


def test_the_real_prompt_reverts_when_its_time_runs_out(qapp) -> None:
    prompt = ConfirmPrompt("Desk")
    outcome: list[str] = []
    prompt.kept.connect(lambda: outcome.append("kept"))
    prompt.reverted.connect(lambda: outcome.append("reverted"))
    for _ in range(CONFIRM_SECONDS):
        prompt._tick()
    prompt.keep()  # too late: the prompt already reverted
    assert outcome == ["reverted"]


def test_a_scene_hears_whether_the_profile_was_kept(tools) -> None:
    heard = []
    tools.apply(0, lambda kept, text: heard.append((kept, text)))
    tools.prompts[0].kept.emit()
    tools.apply(0, lambda kept, text: heard.append((kept, text)))
    tools.prompts[1].reverted.emit()
    assert heard == [
        (True, "kept"),
        (False, '"Swap" was not kept: the previous display settings are back.'),
    ]
