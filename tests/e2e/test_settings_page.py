"""The settings page in a real browser: each surface a person can open on it.

Each ``surface`` call also adds that surface to the design review's inventory; it does nothing in
the normal gate.
"""

from playwright.sync_api import Page, expect
from tests.e2e._surface import surface


def _open_settings(page: Page) -> None:
    page.goto("/")
    expect(page.locator("#settingsBody")).not_to_have_attribute("aria-busy", "true")


def test_the_page_renders_and_saves_a_switch(page: Page) -> None:
    _open_settings(page)
    surface(page, "settings.page")
    switch = page.locator('[data-path="fade.enabled"]')
    flipped = "false" if switch.get_attribute("aria-checked") == "true" else "true"
    switch.click()
    expect(switch).to_have_attribute("aria-checked", flipped)
    expect(page.locator("#toast")).to_contain_text("Saved")


def test_each_settings_sheet_opens_and_closes(page: Page) -> None:
    _open_settings(page)
    sheets = (
        ("settings.hotkey", '[data-hotkey="toggle_draw"]', "#hotkeySheet"),
        ("settings.text", '[data-text="recording.folder"]', "#textSheet"),
        ("settings.preset", "#presetList .settings-row >> nth=0", "#presetSheet"),
        ("settings.draw-keys", "#keysRow", "#keysSheet"),
    )
    for name, opener, selector in sheets:
        page.locator(opener).click()
        sheet = page.locator(selector)
        expect(sheet).to_be_visible()
        surface(page, name)
        sheet.locator(".detail-close").click()
        expect(sheet).to_be_hidden()


def test_the_build_line_opens_the_restart_sheet(page: Page) -> None:
    _open_settings(page)
    build_line = page.locator("#buildReadout")
    expect(build_line).to_have_attribute("role", "button")
    build_line.click()
    sheet = page.locator("dialog.restart-sheet")
    expect(sheet).to_be_visible()
    surface(page, "app.restart-sheet")
