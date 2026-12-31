"""The settings page in a real browser: each surface a person can open on it.

Each ``surface`` call also adds that surface to the design review's inventory; it does nothing in
the normal gate.
"""

import json
import re

from playwright.sync_api import Page, expect
from tests.e2e._surface import surface

TABS = ("draw", "record", "screens", "actions", "general")


def _open_settings(page: Page, tab: str = "") -> None:
    page.goto("/#" + tab if tab else "/")
    expect(page.locator("#settingsBody")).not_to_have_attribute("aria-busy", "true")


def test_a_deep_link_opens_its_tab_and_the_address_follows_the_tab(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})  # a phone: hints are one line
    for tab in TABS:
        page.goto("about:blank")  # a fresh load each time, not a hash change on the same page
        _open_settings(page, tab)
        tab_button = page.locator(f'.tabs .tab[data-tab="{tab}"]')
        expect(tab_button).to_have_attribute("aria-selected", "true")
        expect(page.locator(f"#pane{tab.capitalize()}")).to_be_visible()
        surface(page, f"settings.{tab}")
        cut = page.locator(".settings-row-hint:visible").evaluate_all(
            "all => all.filter(e => e.scrollWidth > e.clientWidth).map(e => e.textContent)"
        )
        assert cut == [], f"cut hints on {tab}"
    page.locator('.tabs .tab[data-tab="record"]').click()
    expect(page).to_have_url(re.compile(r"#record$"))
    expect(page.locator("#paneGeneral")).to_be_hidden()
    page.evaluate("location.hash = '#screens'")
    expect(page.locator("#paneScreens")).to_be_visible()


def test_the_page_renders_and_saves_a_switch(page: Page) -> None:
    _open_settings(page)
    surface(page, "settings.page")
    page.keyboard.press("Tab")  # the fleet focus ring, never the browser's own ("auto")
    expect(page.locator(":focus")).to_have_css("outline-style", "solid")
    expect(page.locator(":focus")).to_have_css("outline-width", "2px")
    switch = page.locator('[data-path="fade.enabled"]')
    flipped = "false" if switch.get_attribute("aria-checked") == "true" else "true"
    switch.click()
    expect(switch).to_have_attribute("aria-checked", flipped)
    expect(page.locator("#toast")).to_contain_text("Saved")

    # A keyboard-focused row fills with no ring; a refused number says why under it, unsaved.
    delay = page.locator('[data-path="fade.delay_seconds"]')
    row = page.locator("#fadeDelayRow")
    if flipped == "false":  # the delay row shows only while fading is on
        switch.click()
    expect(row).to_be_visible()
    delay.press("Shift+Tab")
    page.keyboard.press("Tab")
    expect(delay).to_have_css("outline-style", "none")
    expect(row).not_to_have_css("background-color", "rgba(0, 0, 0, 0)")
    delay.fill("0")
    delay.press("Enter")
    expect(row.locator(".row-control-error")).to_have_text("Enter a number from 0.5 to 3600")
    assert page.request.get("/api/settings").json()["settings"]["fade"]["delay_seconds"] != 0


def test_each_settings_sheet_opens_and_closes(page: Page) -> None:
    _open_settings(page)
    sheets = (
        ("settings.hotkey", "general", '[data-hotkey="toggle_draw"]', "#hotkeySheet"),
        ("settings.text", "record", '[data-text="recording.folder"]', "#textSheet"),
        ("settings.preset", "draw", "#presetList .settings-row >> nth=0", "#presetSheet"),
        ("settings.draw-keys", "general", "#keysRow", "#keysSheet"),
        ("settings.profile", "screens", "#profileList [data-profile] >> nth=0", "#profileSheet"),
        (
            "settings.workspace",
            "screens",
            "#workspaceList [data-workspace] >> nth=0",
            "#workspaceSheet",
        ),
        ("settings.scene", "screens", "#sceneList [data-scene] >> nth=0", "#sceneSheet"),
        ("settings.cue-sheet", "record", "#cuesRow", "#cueSheet"),
        ("settings.sweep-rule", "record", "#sweepList [data-rule] >> nth=0", "#ruleSheet"),
    )
    for name, tab, opener, selector in sheets:
        page.locator(f'.tabs .tab[data-tab="{tab}"]').click()
        page.locator(opener).click()
        sheet = page.locator(selector)
        expect(sheet).to_be_visible()
        surface(page, name)
        sheet.locator(".detail-close").click()
        expect(sheet).to_be_hidden()


def test_a_scene_runs_from_its_button_and_its_sheet_edits_the_steps(page: Page) -> None:
    _open_settings(page, "screens")
    pad = page.locator("#scenePads .scene-pad", has_text="Presenting")
    pad.click()
    expect(page.locator("#toast")).to_contain_text('Running "Presenting"')
    expect(pad.locator(".scene-pad-status")).to_contain_text("4 done")
    surface(page, "settings.scenes")

    page.locator("#sceneList [data-scene] >> nth=0").click()
    sheet = page.locator("#sceneSheet")
    expect(sheet.locator(".scene-outcome")).to_have_count(4)
    sheet.locator("#sceneAddStep").click()
    sheet.locator(".scene-step-kind >> nth=4").select_option("recording")
    sheet.get_by_role("button", name="Step 5 actions").click()
    surface(page, "settings.scene-step-menu")
    page.get_by_role("menuitem", name="Move step 5 up").click()
    expect(sheet.locator(".scene-step-kind >> nth=3")).to_have_value("recording")
    sheet.locator("#sceneSheetDone").click()
    expect(sheet).to_be_hidden()
    expect(page.locator("#sceneList [data-scene] >> nth=0")).to_contain_text("5 steps")


def test_the_sweep_shows_each_rule_and_a_new_rule_and_the_cues_are_saved(page: Page) -> None:
    _open_settings(page, "record")
    page.locator("#sweepRunRow").click()
    expect(page.locator("#sweepOutcomes .scene-outcome")).to_have_count(5)
    surface(page, "settings.sweep")

    page.locator("#sweepNewRow").click()
    sheet = page.locator("#ruleSheet")
    sheet.locator("#ruleProgram").fill("chat.exe")
    sheet.locator("#ruleSheetDone").click()
    expect(sheet).to_be_hidden()
    expect(page.locator("#sweepList [data-rule] >> nth=5")).to_contain_text("Minimise chat.exe")

    page.locator("#cuesRow").click()
    page.locator("#cueText").fill("Welcome\nAgenda")
    page.locator("#cueSheetDone").click()
    expect(page.locator("#cuesValue")).to_have_text("Welcome …")


def test_a_settings_file_is_checked_imported_and_undone(page: Page) -> None:
    _open_settings(page, "general")
    expect(page.locator("#settingsFileUndoRow")).to_be_hidden()
    exported = page.request.get("/api/settings-file/export").json()
    exported["config"]["fade"]["delay_seconds"] = 12.5

    def choose(content: object, name: str = "overmark-settings.json") -> None:
        page.locator("#settingsFileInput").set_input_files(
            {"name": name, "mimeType": "application/json", "buffer": json.dumps(content).encode()}
        )

    choose({"hello": "world"})
    expect(page.locator("#toast")).to_contain_text("not an Overmark settings file")
    expect(page.locator("#settingsFileSheet")).to_be_hidden()

    choose(exported)
    sheet = page.locator("#settingsFileSheet")
    expect(sheet).to_be_visible()
    expect(sheet).to_contain_text("Settings that change: Fade")
    surface(page, "settings.file-import")
    page.locator("#settingsFileApply").click()
    expect(page.locator("#toast")).to_contain_text("Settings imported")
    expect(page.locator("#settingsFileUndoRow")).to_be_visible()

    page.locator("#settingsFileUndoRow").click()
    expect(page.locator("#toast")).to_contain_text("are back")
    expect(page.locator("#settingsFileUndoRow")).to_be_hidden()
    assert page.request.get("/api/settings").json()["settings"]["fade"]["delay_seconds"] != 12.5


def test_the_password_sheet_stores_a_password(page: Page) -> None:
    _open_settings(page, "general")
    surface(page, "shared.security")
    row = page.locator("#securityPasswordRow")
    expect(row.locator("[data-security-password-state]")).to_have_text("Not set")
    row.click()
    sheet = page.locator("dialog.security-password")
    expect(sheet).to_be_visible()
    surface(page, "shared.set-password")
    sheet.locator(".security-password-new").fill("invented pass")
    sheet.locator(".security-password-confirm").fill("invented pass")
    sheet.locator(".security-password-save").click()
    expect(sheet).to_contain_text("Sign-ins use the new password from now on.")
    expect(sheet.locator(".security-password-restart")).to_be_hidden()
    sheet.locator(".security-password-done").click()
    expect(row.locator("[data-security-password-state]")).to_have_text("Set")


def test_a_restart_that_moves_to_https_takes_the_page_there(page: Page) -> None:
    """The server is faked from the save on: it asks for a restart and then goes quiet on HTTP."""
    access = {"state": "no-password", "remote": False, "hint": "x", "restart_to_https": True}
    page.route("**/api/access", lambda route: route.fulfill(json=access))
    answers = {"GET": {"configured": False}, "POST": {"restart_needed": True}}
    page.route(
        "**/api/security/password",
        lambda route: route.fulfill(json=answers[route.request.method]),
    )
    page.route("https://**", lambda route: route.fulfill(body="moved", content_type="text/html"))
    page.clock.install()
    _open_settings(page, "general")
    expect(page.locator("#buildReadout")).to_have_attribute("role", "button")
    page.locator("#securityPasswordRow").click()
    sheet = page.locator("dialog.security-password")
    sheet.locator(".security-password-new").fill("invented pass")
    sheet.locator(".security-password-confirm").fill("invented pass")
    sheet.locator(".security-password-save").click()
    sheet.locator(".security-password-restart").click()
    restart = page.locator("dialog.restart-sheet")
    expect(restart).to_be_visible()
    page.route(
        "**/api/restart",
        lambda route: route.fulfill(status=202, json={"restart_id": "1"})
        if route.request.method == "POST"
        else route.abort(),
    )
    page.route("**/api/version", lambda route: route.abort())
    restart.locator('[data-track="build.restart-confirm"]').click()
    for _ in range(12):
        page.clock.run_for(1500)
        page.wait_for_timeout(100)  # real time, for the aborted polls to come back
        if page.url.startswith("https://"):
            break
    expect(page).to_have_url(re.compile(r"^https://127\.0\.0\.1:\d+/$"))


def test_the_build_line_opens_the_restart_sheet(page: Page) -> None:
    _open_settings(page)
    build_line = page.locator("#buildReadout")
    expect(build_line).to_have_attribute("role", "button")
    build_line.click()
    sheet = page.locator("dialog.restart-sheet")
    expect(sheet).to_be_visible()
    surface(page, "app.restart-sheet")


def test_a_punctuation_key_is_captured_by_position_and_saved(page: Page) -> None:
    _open_settings(page, "general")
    row = page.locator('[data-hotkey="toggle_draw"]')
    row.click()
    box = page.locator("#hotkeyCapture")
    box.focus()
    page.keyboard.press("Control+Backquote")
    expect(box).to_have_value(re.compile(r"^Ctrl \+ \S$"))
    page.locator("#hotkeySheetDone").click()
    expect(page.locator("#toast")).to_contain_text("Saved")
    expect(row.locator(".settings-row-value")).to_have_text(re.compile(r"^Ctrl \+ \S$"))


def test_the_actions_tab_lists_the_toolbar_groups_and_a_choice_saves(page: Page) -> None:
    _open_settings(page, "actions")
    groups = page.request.get("/api/actions").json()["groups"]
    for group in groups:
        rows = page.locator(f'.card[data-group="{group["id"]}"] .action-row')
        expect(rows).to_have_count(len(group["items"]))
        shown = rows.evaluate_all("all => all.map(row => row.dataset.action)")
        assert shown == [item["key"] for item in group["items"]]
    page.locator('[data-choose="recording"]').click()
    surface(page, "settings.action-menu")
    page.locator('#actionSheet .action-choice[data-action="record_pause"] .toggle').click()
    page.locator("#actionSheetDone").click()
    recording = page.locator('.card[data-group="recording"]')
    expect(recording.locator(".action-row")).to_have_count(1)
    expect(recording.locator('[data-choose="recording"]')).to_contain_text("1 hidden")
    # The server is shared by the suite: put the group back.
    recording.locator('[data-choose="recording"]').click()
    page.locator("#actionSheetReset").click()
    expect(recording.locator(".action-row")).to_have_count(2)
