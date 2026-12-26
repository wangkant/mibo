"""Settings › Character in the page (setup/character.js): the character in use, and under a fold the others: the ones Mibo
offers, each added and put on by a press; a pack from a file, shown whole before it is added, with what does not fit said
plainly; and a character written before 0.6.0, exported or taken away."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from harness.characters import pack as characters_pack
from harness.model import call, reading, say, text
from harness.page import measured

from mibo.panels import look
from mibo.skills import characters, market
from mibo.store.appfiles import save_app_settings
from mibo.text import i18n
from mibo.web import ingestion

pytestmark = pytest.mark.browser
WICK = Path(__file__).resolve().parents[3] / "docs" / "character-kit" / "example" / "wick"
OUT = os.environ.get("OUT")


@pytest.fixture(autouse=True)
def _downloads(monkeypatch):
    """The app's own packs come from what this copy carries, as the repository would send them; no verdict is kept."""
    async def fetch(home, key):
        return {name: (characters.carried() / key / name).read_bytes() for name in characters.listed()[key]["files"]}
    monkeypatch.setattr(characters, "fetch", fetch)
    monkeypatch.setattr(market, "_answered", {})


def pack(folder: Path = WICK, **changes: bytes | None) -> bytes:
    files = {path.name: path.read_bytes() for path in folder.iterdir()} | {
        name.replace("__", "."): data for name, data in changes.items()}
    return market.zip_of("wick", {name: data for name, data in files.items() if data is not None})


def character(app, browser, lang: str = "en", open_more: bool = True, **size):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang, **size)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="character"]').click()
    page.page.locator(".pack-now .setup-option-name").filter(has_text="Mibo").wait_for()
    if open_more:
        page.page.locator("[data-item=characters] summary").click()
    page.settle()
    return page


def picture(page, name: str, settle: bool = True) -> None:
    if OUT:
        if settle:
            page.settle()
        page.page.screenshot(path=f"{OUT}/{name}.png")


def _good(app) -> None:
    app.model.script(text('{"turns_on_person": false, "sends_data": false, "why": ""}'), purpose="skill")


def row(page, name: str):
    return page.page.locator(".pack-row").filter(has=page.page.locator(".setup-option-name", has_text=name))


@pytest.mark.parametrize("lang", i18n.CODES)
def test_the_page_is_about_mibo_and_the_others_wait_under_a_fold(app, browser, lang):
    page = character(app, browser, lang, open_more=False)
    p, t = page.page, i18n.words("characters", lang)
    assert p.locator(".pack-now .setup-option-text").inner_text() == t["miboLine"]
    assert p.locator(".pack-row").first.is_hidden()
    picture(page, f"character-{lang}")
    p.locator("[data-item=characters] summary").click()
    names = p.locator(".pack-row .setup-option-name").all_inner_texts()
    assert names == [one.said(lang)[0] for one in characters.offered()]
    # The licence and who it was drawn after, at each.
    assert all("CC-BY-NC-SA-4.0" in one for one in p.locator(".pack-origin").all_inner_texts())
    picture(page, f"character-more-{lang}")
    assert page.errors == [] and page.refused == [] and page.missing_words(lang) == []


def test_a_pack_is_added_put_on_and_taken_away_with_a_press_each(app, browser):
    page = character(app, browser)
    p, t = page.page, i18n.words("characters", "en")
    row(page, "White Dragon").get_by_role("button").click()
    use = row(page, "White Dragon").get_by_role("button", name=t["use"], exact=True)
    use.wait_for()
    assert app.get("/api/characters").json()["chosen"] == "mibo"
    use.click()
    p.locator(".pack-now .setup-option-name").filter(has_text="White Dragon").wait_for()
    page.settle()
    picture(page, "character-dragon")
    assert app.get("/api/characters").json()["figure"] == "bailong"
    row(page, "White Dragon").locator(".setup-word-off").click()
    p.locator(".confirm-ok").click()
    p.locator(".pack-now .setup-option-name").filter(has_text="Mibo").wait_for()
    assert app.get("/api/characters").json()["chosen"] == "mibo" and characters.kept(app.home) == []
    assert page.errors == [] and page.refused == []


def test_a_pack_from_a_file_is_shown_whole_before_it_is_added(app, browser):
    page = character(app, browser)
    p, t = page.page, i18n.words("characters", "en")
    p.locator(".pack-links input").set_input_files({"name": "wick.zip", "mimeType": "application/zip", "buffer": pack()})
    new = p.locator(".pack-new")
    new.wait_for()
    said = new.inner_text()
    assert "Wick" in said and "License: Apache-2.0" in said and "warm flame and a red scarf" in said
    assert new.locator("img").evaluate("(img) => img.decode().then(() => img.naturalWidth)") == 640
    assert characters.kept(app.home) == []
    picture(page, "character-file")
    _good(app)
    new.get_by_role("button", name=t["add"], exact=True).click()
    row(page, "Wick").wait_for()
    assert new.count() == 0 and app.get("/api/characters").json()["chosen"] == "mibo"
    row(page, "Wick").get_by_role("button", name=t["use"], exact=True).click()
    p.locator(".pack-now .setup-option-name").filter(has_text="Wick").wait_for()
    picture(page, "character-wick")
    assert page.errors == [] and page.refused == []


def test_what_does_not_fit_in_a_file_is_said_and_nothing_is_added(app, browser):
    page = character(app, browser)
    p, t = page.page, i18n.words("characters", "en")
    p.locator(".pack-links input").set_input_files(
        {"name": "wick.zip", "mimeType": "application/zip", "buffer": pack(figure__png=b"no picture", run__py=b"print(1)")})
    new = p.locator(".pack-new")
    new.wait_for()
    assert t["problems"]["figure_picture"] in new.inner_text() and "Not used: run.py" in new.inner_text()
    assert new.locator(".pack-text").count() == 0
    assert new.get_by_role("button", name=t["add"], exact=True).count() == 0
    picture(page, "character-unfit")
    new.get_by_role("button", name=t["cancel"]).click()
    p.locator(".pack-links input").set_input_files({"name": "a.zip", "mimeType": "application/zip", "buffer": b"no zip"})
    p.locator("[data-item=characters] .setup-error").filter(has_text=t["errors"]["character_no_archive"]).wait_for()
    assert characters.kept(app.home) == [] and page.errors == []


def test_a_character_written_before_is_kept_exported_and_taken_away_but_not_edited(app, browser, monkeypatch):
    monkeypatch.setenv("SHELL_OPEN_DRY", "1")
    save_app_settings(app.home / "runtime" / "desktop", custom={"name": "Mira", "about": "A sleepy ginger cat."})
    page = character(app, browser)
    mine, t = row(page, "Mira"), i18n.words("characters", "en")
    assert mine.locator("input, textarea").count() == 0
    picture(page, "character-own")
    mine.get_by_role("button", name=t["export"]).click()
    mine.get_by_text("Saved to Downloads: mira.zip").wait_for()
    mine.get_by_role("button", name=t["use"], exact=True).click()
    page.page.locator(".pack-now .setup-option-name").filter(has_text="Mira").wait_for()
    assert app.get("/api/characters").json()["chosen"] == look.CUSTOM
    row(page, "Mira").locator(".setup-word-off").click()
    page.page.locator(".confirm-ok").click()
    page.page.locator(".pack-now .setup-option-name").filter(has_text="Mibo").wait_for()
    assert app.get("/api/characters").json()["custom"] is None and page.errors == []


@pytest.mark.parametrize("width", [560, 380])
def test_the_rows_keep_to_a_narrow_page(app, browser, width):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="de", width=width, height=800)
    page.page.evaluate("window.paShown.settings('character')")
    page.page.locator("[data-item=characters] summary").click()
    page.settle()
    picture(page, f"character-{width}")
    assert page.page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_a_character_added_in_the_chat_is_put_on_and_taken_back_under_the_reply(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.model.script(call("add_character", pack="White Dragon"), say("White Dragon is added. Use it below this reply."))
    assert app.post("/api/chat", {"text": "Install the character pack White Dragon."}).status_code == 200
    page = browser.open(app, lang="en")
    p, t = page.page, i18n.words("characters", "en")
    made = p.locator(".ai .out .out-row")
    made.locator(".out-name", has_text="White Dragon").wait_for()
    assert "CC-BY-NC-SA-4.0" in made.inner_text()
    picture(page, "chat-added")
    made.get_by_role("button", name=t["use"]).click()
    p.locator("#side-main-name", has_text="White Dragon").wait_for()
    p.locator(".ai-name", has_text="White Dragon").wait_for()
    made.get_by_text(t["using"]).wait_for()
    picture(page, "chat-used")
    made.get_by_role("button", name=t["undo"]).click()
    p.locator("#side-main-name", has_text="Mibo").wait_for()
    made.get_by_text(t["removed"]).wait_for()
    assert made.get_by_role("button").count() == 0
    assert characters.kept(app.home) == [] and page.errors == []


def test_one_that_was_there_before_the_reply_offers_no_undo(app, browser):
    app.post("/api/look/toured")
    measured(app)
    characters_pack(app.home, "bailong")
    app.model.script(call("add_character", pack="White Dragon"), say("It is there already."))
    assert app.post("/api/chat", {"text": "Install the character pack White Dragon."}).status_code == 200
    page = browser.open(app, lang="en")
    made = page.page.locator(".ai .out .out-row")
    made.locator(".out-name", has_text="White Dragon").wait_for()
    made.get_by_role("button").first.wait_for()
    assert made.get_by_role("button").all_inner_texts() == [i18n.t("characters.use", "en")]
    assert "is already here" in page.page.locator(".ai").last.inner_text()
    picture(page, "chat-there")
    assert page.errors == []


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_a_pack_from_an_address_is_shown_in_the_question(app, model, browser, monkeypatch, lang):
    async def get(url, **limits):
        return type("Got", (), {"content": pack()})() if "codeload" in url else None
    monkeypatch.setattr(ingestion, "safe_fetch_url", get)
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/look/ui", {"lang": lang})
    _good(app)
    address = "https://github.com/someone/wick"
    model.script(call("add_character", pack=address), say("Not added."))
    page = browser.open(app)
    p = page.page
    page.type(f"Add the character pack at {address}")
    asked = p.locator(".asking .pack-asked")
    asked.locator("img").wait_for()
    # Its figure, its licence, where it is from and its whole text, in sight with nothing to open.
    seen = asked.inner_text()
    for name in ("CHARACTER.md", "CHARACTER.zh.md"):
        assert characters.front((WICK / name).read_bytes())[1].split("\n")[0] in seen
    assert address in seen and "Apache-2.0" in seen
    p.wait_for_function("() => document.querySelector('.pack-asked img').naturalWidth === 640")
    picture(page, f"chat-asked-{lang}", settle=False)
    model.script(reading(False), purpose="answer")
    model.script(say("All right."))
    page.type("no")
    page.settle()
    assert characters.kept(app.home) == [] and page.errors == []
