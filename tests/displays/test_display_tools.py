"""Applying a display profile against invented screens: the keep-or-revert flow and its notices."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from overmark.displays.profiles import (  # noqa: E402
    Connected,
    Layouts,
    LayoutsError,
    Present,
    Profile,
    Screen,
)
from overmark.displays.prompt import CONFIRM_SECONDS, ConfirmPrompt  # noqa: E402
from overmark.displays.tools import REMOTE_TEXT, DisplayProfiles  # noqa: E402

LEFT, RIGHT, UP = "ABC1234-SN1", "ABC1234-SN2", "ABC1234-SN3"


def screen(fingerprint: str, x: int, primary: bool = False, width: int = 1920) -> Screen:
    return Screen(fingerprint, f"Screen {fingerprint[-1]}", x, 0, width, 1080, 60, 0, primary)


class Desk:
    """Two monitors on two devices, and a third plugged in but switched off; ``set_topology``
    and ``apply`` change them as Windows would."""

    def __init__(self) -> None:
        self.now = [
            Connected("D1", screen(LEFT, 0, primary=True)),
            Connected("D2", screen(RIGHT, 1920)),
        ]
        self.parked = {UP: screen(UP, 0)}  # fingerprint to the screen it shows once on
        self.applied: list[list[Connected]] = []
        self.switched: list[list[str]] = []
        self.remote = False
        self.refuse = ""
        self.refuse_topology = ""

    def _present(self) -> list[Present]:
        shown = [
            Present(c.screen.fingerprint, c.screen.fingerprint, c.screen.name, c) for c in self.now
        ]
        return shown + [Present(key, key, f"Screen {key[-1]}") for key in self.parked]

    def api(self) -> SimpleNamespace:
        def apply(changes):
            self.applied.append(list(changes))
            if self.refuse:
                return self.refuse
            by_device = {c.device: c for c in changes}
            self.now = [by_device.get(c.device, c) for c in self.now]
            return None

        def set_topology(keys):
            self.switched.append(list(keys))
            if self.refuse_topology:
                return self.refuse_topology
            everyone = {c.screen.fingerprint: c.screen for c in self.now} | self.parked
            self.now = [
                next((c for c in self.now if c.screen.fingerprint == key), None)
                or Connected(f"D{key[-1]}", everyone[key])
                for key in keys
            ]
            self.parked = {k: v for k, v in everyone.items() if k not in keys}
            return None

        return SimpleNamespace(
            connected=lambda: list(self.now),
            present=self._present,
            apply=apply,
            set_topology=set_topology,
            remote_session=lambda: self.remote,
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


def test_a_profile_with_fewer_screens_switches_the_others_off(tools, desk: Desk) -> None:
    tools.replace(Layouts([Profile("Solo", "", [screen(RIGHT, 0, primary=True)])]))
    assert tools.apply(0) is None
    assert desk.switched == [[RIGHT]]
    assert [c.screen.fingerprint for c in desk.now] == [RIGHT]
    assert desk.now[0].screen.x == 0 and desk.now[0].screen.primary
    assert desk.parked.keys() == {UP, LEFT}


def test_a_profile_lights_a_screen_that_is_plugged_in_but_off(tools, desk: Desk) -> None:
    desk.now = [Connected("D2", screen(RIGHT, 0, primary=True))]
    desk.parked = {LEFT: screen(LEFT, 1920), UP: screen(UP, 3840)}
    assert tools.apply(0) is None  # "Swap": the right screen primary at 0, the left at 1920
    assert desk.switched == [[RIGHT, LEFT]]
    assert {c.screen.fingerprint: c.screen.x for c in desk.now} == {RIGHT: 0, LEFT: 1920}


def test_the_same_screens_are_not_switched_again(tools, desk: Desk) -> None:
    assert tools.apply(0) is None
    assert desk.switched == []


def test_going_to_one_screen_and_back_restores_all_three(tools, desk: Desk) -> None:
    tools.replace(Layouts([Profile("Solo", "", [screen(RIGHT, 0, primary=True)])]))
    desk.now.append(Connected("D3", screen(UP, 0)))
    desk.parked = {}
    everything = {c.screen.fingerprint: c.screen for c in desk.now}
    assert tools.apply(0) is None
    tools.prompts[0].reverted.emit()
    assert {c.screen.fingerprint: c.screen for c in desk.now} == everything
    assert tools.notices[-1] == '"Solo" was not kept: the previous display settings are back.'


def test_a_refused_switch_names_its_reason_and_changes_nothing(tools, desk: Desk) -> None:
    tools.replace(Layouts([Profile("Solo", "", [screen(RIGHT, 0, primary=True)])]))
    before = list(desk.now)
    desk.refuse_topology = "the graphics driver would not run that combination of screens."
    problem = tools.apply(0)
    assert problem == (
        'Could not apply "Solo": the graphics driver would not run that combination of screens.'
    )
    assert tools.notices == [problem]
    assert desk.now == before and tools.prompts == []


def test_a_profile_screen_that_is_not_connected_is_named_when_kept(tools, desk: Desk) -> None:
    tools.replace(
        Layouts([Profile("Trio", "", [screen(LEFT, 0, primary=True), screen("XYZ0000-SN9", 1920)])])
    )
    assert tools.apply(0) is None
    tools.prompts[0].kept.emit()
    assert tools.notices == ['"Trio" applied; not connected: Screen 9.']
    assert [c.screen.fingerprint for c in desk.now] == [LEFT]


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
