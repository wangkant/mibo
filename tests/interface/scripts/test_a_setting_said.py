"""A setting changed at the person's word, as the page shows it (chatthread.js, app.js settingsChanged): a row under the
reply with what it was and is, and Undo, said as undone when the chat is opened again; and what shows the setting follows at
once: the model's name at the message box, the character's figure, Settings open on its section, and the language of the
screens."""
from __future__ import annotations

import pytest
from harness.model import call, say
from harness.page import measured
from harness.turn import run_turn
from playwright.sync_api import expect

from mibo.panels import models as listing
from mibo.skills import characters
from mibo.text import i18n

pytestmark = pytest.mark.browser


def _set(item: str, value: str) -> dict:
    return call("settings", do="change", item=item, value=value)


@pytest.fixture
def page(app, browser, monkeypatch):
    async def models(workspace):
        return {"baseUrl": "", "models": [{"id": "scripted"}, {"id": "maker/small-2"}]}
    monkeypatch.setattr(listing, "listing", models)
    app.post("/api/look/toured")
    measured(app)
    opened = browser.open(app)
    opened.in_front()
    yield opened
    assert opened.errors == [] and opened.missing_words("en") == []


def test_the_row_says_what_it_was_and_is_and_undo_puts_it_back(app, model, page):
    p = page.page
    model.script(_set("model/service", "small"), say("Now on the small one."))
    page.type("Use the small one")
    row = p.locator(".line .out-row", has_text="scripted → maker/small-2")
    expect(row).to_be_visible()
    expect(p.locator(".composer, .chat-dock").get_by_text("small-2").first).to_be_visible()
    row.get_by_role("button", name=i18n.t("schedulechat.undo", "en")).click()
    undone = i18n.t("schedulechat.undone", "en")
    expect(p.locator(".line .out-row", has_text=undone)).to_be_visible()
    assert app.workspace.config()["LLM_MODEL"] == "scripted"
    page.reload()
    expect(p.locator(".line .out-row", has_text=undone)).to_be_visible()
    assert p.locator(".line .out-row button").count() == 0


def test_the_figure_on_the_page_is_the_character_asked_for_and_undo_gives_the_one_before_back(app, model, page, monkeypatch):
    async def fetch(home, key):
        return {name: (characters.carried() / key / name).read_bytes() for name in characters.listed()[key]["files"]}
    monkeypatch.setattr(characters, "fetch", fetch)
    p = page.page
    # One picked by hand on this page earlier does not hold back the one asked for.
    p.evaluate("""async () => { for (const key of ["bailong", "mibo"]) {
      if (key === "bailong") await paKit.api("characters/add", { key });
      paShown.worn(await paKit.api("character", { key })); } }""")
    expect(p.locator("html")).to_have_attribute("data-figure", "mibo")
    model.script(_set("character/characters", "Big Fish"), say("Here I am."))
    page.type("Be the big fish")
    row = p.locator(".line .out-row", has_text="Mibo → Big Fish")
    expect(row).to_be_visible()
    expect(p.locator("html")).to_have_attribute("data-figure", "dafeiyu")
    row.get_by_role("button", name=i18n.t("schedulechat.undo", "en")).click()
    expect(p.locator("html")).to_have_attribute("data-figure", "mibo")
    assert [pack.key for pack in characters.kept(app.home)] == ["bailong"]


def test_settings_open_on_its_section_shows_the_change_at_once(app, page):
    p = page.page
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="privacy"]').click()
    switch = p.locator("#setup-switch-fewer")
    expect(switch).not_to_be_checked()
    run_turn(app, "Send me fewer messages", _set("privacy/fewer", "on"), say("Done."))
    p.evaluate("paChats()")
    expect(switch).to_be_checked()


def test_another_language_starts_the_page_again_in_it(app, page):
    p = page.page
    run_turn(app, "Show the app in German", _set("language/display", "de"), say("Done."))
    p.evaluate("paChats()")
    expect(p.locator("html")).to_have_attribute("lang", "de")
    expect(p.locator(".line .out-row", has_text=i18n.t("setup_language.display", "en"))).to_be_visible()
