"""The workspace data: its checks, the capture's title patterns and screen numbers, matching."""

import pytest

from overmark.displays.profiles import LayoutsError, layouts_from_dict, layouts_to_dict
from overmark.windows.layout import Rect
from overmark.workspaces.model import (
    ANY_TITLE,
    OpenWindow,
    Spot,
    WorkspaceError,
    absolute,
    assign,
    fits,
    screen_by_number,
    screen_numbers,
    summary,
    title_patterns,
    workspace_from,
)

NOTES = r"C:\Apps\Notes\notes.exe"
BROWSER = r"C:\Apps\Browser\browser.exe"


def spot(exe: str = NOTES, cls: str = "NotesWindow", title: str = ANY_TITLE) -> Spot:
    return Spot(exe, cls, title, 1, 0, 0, 800, 600)


def window(
    hwnd: int, exe: str = NOTES, cls: str = "NotesWindow", title: str = "a.txt"
) -> OpenWindow:
    return OpenWindow(hwnd, exe, cls, title)


def raw_workspace(**changes) -> dict:
    raw = {
        "name": "Writing",
        "windows": [
            {
                "exe": NOTES,
                "window_class": "NotesWindow",
                "monitor": 1,
                "x": 0,
                "y": 0,
                "width": 800,
                "height": 600,
            }
        ],
    }
    raw.update(changes)
    return raw


def test_a_workspace_reads_with_its_defaults_and_round_trips_through_layouts_json() -> None:
    layouts = layouts_from_dict({"version": 1, "workspaces": [raw_workspace(hotkey="Ctrl+Alt+W")]})
    workspace = layouts.workspaces[0]
    assert (workspace.hotkey, workspace.move_existing, workspace.timeout_s) == (
        "ctrl+alt+w",
        True,
        15,
    )
    assert workspace.spots[0].title == ANY_TITLE
    assert layouts_from_dict(layouts_to_dict(layouts)) == layouts


def test_a_layouts_file_from_before_workspaces_still_reads() -> None:
    assert layouts_from_dict({"version": 1, "display_profiles": []}).workspaces == []


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": " "}, "needs a name"),
        ({"windows": []}, "holds no windows"),
        ({"timeout_s": 0}, "timeout_s must be a whole number from 1 to 120"),
        ({"move_existing": "yes"}, "move_existing must be true or false"),
        ({"hotkey": "ctrl+nothing"}, "hotkey"),
        ({"windows": [{"exe": "", "monitor": 1}]}, "has no program"),
    ],
)
def test_a_bad_workspace_is_refused_by_name(changes: dict, message: str) -> None:
    with pytest.raises(WorkspaceError, match=message):
        workspace_from(raw_workspace(**changes), 1)


def test_two_workspaces_with_one_name_are_refused() -> None:
    raw = {"version": 1, "workspaces": [raw_workspace(), raw_workspace(name="writing")]}
    with pytest.raises(LayoutsError, match='Two workspaces are named "Writing"'):
        layouts_from_dict(raw)


def test_a_program_s_only_window_takes_any_title_and_two_keep_their_own() -> None:
    windows = [
        window(1, title="Report [draft].txt"),
        window(2, title="Plan.txt"),
        window(3, BROWSER, "BrowserFrame", "Some page"),
    ]
    patterns = title_patterns(windows)
    assert patterns == ["Report [[]draft].txt", "Plan.txt", ANY_TITLE]
    # The escaped pattern matches the title it came from, and only that one.
    assert fits(spot(title=patterns[0]), windows[0])
    assert not fits(spot(title=patterns[0]), windows[1])


def test_matching_needs_the_same_program_class_and_a_fitting_title() -> None:
    assert fits(spot(r"D:\Other\NOTES.EXE"), window(1))  # an updated install still matches
    assert not fits(spot(cls="OtherWindow"), window(1))
    assert not fits(spot(title="*.md"), window(1))
    assert fits(spot(title="*.TXT"), window(1))


def test_an_exact_spot_chooses_before_one_that_takes_any_title() -> None:
    spots = [spot(), spot(title="b.txt")]
    windows = [window(1, title="b.txt"), window(2, title="a.txt")]
    assert assign(spots, windows) == [2, 1]
    # A window goes to one spot at most; a spot with nothing left gets none.
    assert assign([spot(), spot()], [window(1)]) == [1, None]


def test_screens_are_numbered_left_to_right_and_a_spot_is_placed_on_its_own() -> None:
    right = Rect(1920, 0, 3840, 1080)
    left = Rect(0, 0, 1920, 1080)
    assert screen_numbers([right, left]) == [2, 1]
    assert screen_by_number([right, left], 2) == right
    assert screen_by_number([right, left], 3) is None
    placed = Spot(NOTES, "NotesWindow", ANY_TITLE, 2, 100, 50, 800, 600)
    assert absolute(placed, right) == Rect(2020, 50, 2820, 650)


def test_the_summary_counts_windows_and_names_each_program_once() -> None:
    workspace = workspace_from(raw_workspace(), 1)
    workspace.spots.append(spot())
    workspace.spots.append(spot(BROWSER, "BrowserFrame"))
    assert summary(workspace) == "3 windows: notes.exe, browser.exe"
