"""Settings › Model, the fallback and the lightweight model (setup/model.js): each is one row whose list is the service's
own, saved as it is chosen; another service's address and key are asked for only when one is chosen for the fallback; and
what an earlier version kept here stands in sight until it is emptied."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.store import settingsfile
from mibo.text import i18n

pytestmark = pytest.mark.browser

LISTED = {"current": "scripted", "recent": ["reef-large"], "good": ["tide-pro"], "free": [], "listed": True,
          "models": ["reef-large", "tide-pro", "tide-mini", "shore-1", "shore-2-vision"],
          "facts": {"tide-pro": {"context": 200000}}}


def _open(app, browser, **how):
    measured(app)
    app.post("/api/look/toured")
    page = browser.open(app, **how)
    p = page.page
    p.route("**/api/modelbar/models", lambda route: route.fulfill(json=LISTED))
    if how.get("width", 1200) < 600:
        p.locator("#side-toggle").click()
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="model"]').click()
    p.locator('[data-item="more"] summary').click()
    page.settle()
    return page


def word(page, key: str, **values) -> str:
    return page.page.evaluate("([key, values]) => paI18n.t(`setup_model.${key}`, values)", [key, values])


def _row(page, key: str):
    return page.page.locator('[data-item="more"] .setup-option').filter(
        has=page.page.get_by_text(word(page, key), exact=True))


def _kept(app) -> dict:
    return app.get("/api/tuning").json()["values"]


def test_a_model_is_chosen_from_the_services_list_and_saved_at_once(app, browser):
    page = _open(app, browser)
    p = page.page
    # A fallback and a light model, and nothing else to fill in.
    expect(p.locator('[data-item="more"] .setup-option:visible')).to_have_count(3)
    assert p.locator('[data-item="more"] form:visible').count() == 0
    backup = _row(page, "fallback")
    opener = backup.locator(".mp-pick > button")
    expect(opener).to_have_text(word(page, "unused"))
    opener.click()
    names = backup.locator(".mp-row-name")
    # The main model is no fallback for itself; another service stands last.
    expect(names).to_have_text([word(page, "unused"), "reef-large", "tide-pro", "tide-mini", "shore-1", "shore-2-vision",
                                word(page, "otherService")])
    assert backup.locator('.mp-row[aria-selected="true"]').inner_text() == word(page, "unused")
    # By the keys alone: typed, down to the second, and Enter takes it.
    p.keyboard.type("tide")
    expect(names).to_have_text(["tide-pro", "tide-mini", word(page, "useTyped", name="tide")])
    for key in ("ArrowDown", "ArrowDown", "Enter"):
        p.keyboard.press(key)
    expect(opener).to_have_text("tide-mini")
    expect(opener).to_be_focused()
    # One the service does not list is taken as typed.
    light = _row(page, "judge")
    light.locator(".mp-pick > button").click()
    p.keyboard.type("house-model")
    p.keyboard.press("Enter")
    expect(light.locator(".mp-pick > button")).to_have_text("house-model")
    assert (_kept(app)["LLM_FALLBACK_MODEL"], _kept(app)["LLM_JUDGE_MODEL"]) == ("tide-mini", "house-model")
    # And taken back; Esc puts a list away and Settings stays.
    light.locator(".mp-pick > button").click()
    light.locator(".mp-row").first.click()
    expect(light.locator(".mp-pick > button")).to_have_text(word(page, "unused"))
    opener.click()
    p.keyboard.press("Escape")
    expect(backup.locator(".mp-list")).to_be_hidden()
    assert _kept(app)["LLM_JUDGE_MODEL"] == "" and page.errors == []


def test_a_fallback_at_another_service_takes_its_key_and_needs_no_address(app, browser):
    page = _open(app, browser)
    p = page.page
    sent = []

    def answer(route) -> None:
        if route.request.method == "GET":
            route.fallback()
            return
        sent.append(route.request.post_data_json["values"])
        now = app.get("/api/tuning").json()
        route.fulfill(json={**now, "values": {**now["values"], **{k: v for k, v in sent[-1].items() if k != "LLM_FALLBACK_API_KEY"}},
                            "secrets": {"LLM_FALLBACK_API_KEY": "sk-…"}})
    p.route("**/api/tuning", answer)
    backup = _row(page, "fallback")
    backup.locator(".mp-pick > button").click()
    backup.locator(".mp-row").last.click()
    form = p.locator('[data-item="more"] form')
    form.locator("select").select_option("deepseek")
    expect(form.locator("input[inputmode=url]")).to_be_hidden()
    form.locator("input[type=password]").fill("sk-backup-key-0001")
    form.locator("[type=submit]").click()
    expect(form).to_be_hidden()
    assert sent == [{"LLM_FALLBACK_MODEL": "deepseek-flash", "LLM_FALLBACK_BASE_URL": "https://api.deepseek.com",
                     "LLM_FALLBACK_API_KEY": "sk-backup-key-0001"}]
    expect(backup.locator(".mp-pick > button")).to_have_text("deepseek-flash · DeepSeek")
    # Opened again it stands there as kept, its key only as saved.
    backup.locator(".mp-pick > button").click()
    assert backup.locator('.mp-row[aria-selected="true"]').inner_text() == word(page, "otherService")
    backup.locator(".mp-row").last.click()
    assert form.locator("select").input_value() == "deepseek" and form.locator("input[type=password]").input_value() == ""
    assert form.locator("input[type=password]").get_attribute("placeholder") == word(page, "fallbackKeyKeep")
    # A model of the main service takes the address away.
    form.get_by_role("button", name=word(page, "cancel")).click()
    backup.locator(".mp-pick > button").click()
    backup.locator(".mp-row", has_text="tide-pro").click()
    expect(backup.locator(".mp-pick > button")).to_have_text("tide-pro")
    assert sent[-1] == {"LLM_FALLBACK_MODEL": "tide-pro", "LLM_FALLBACK_BASE_URL": ""} and page.errors == []


def test_a_fallback_without_a_key_for_its_service_is_said_and_the_form_stays(app, browser):
    page = _open(app, browser)
    p = page.page
    _row(page, "fallback").locator(".mp-pick > button").click()
    _row(page, "fallback").locator(".mp-row").last.click()
    form = p.locator('[data-item="more"] form')
    form.locator("select").select_option("deepseek")
    form.locator("[type=submit]").click()
    expect(form.locator(".setup-error:visible")).to_have_text(word(page, "errors.tuning_key_needed"))
    assert form.locator("[type=submit]").inner_text() == word(page, "save") and _kept(app)["LLM_FALLBACK_MODEL"] == ""
    assert page.errors == []


def test_what_was_set_before_stands_there_until_it_is_emptied(app, browser):
    settingsfile.write(app.home, {"LLM_DM_MODEL": "tide-1", "CONTEXT_WINDOW": "50000"})
    page = _open(app, browser)
    replies, room = _row(page, "dm"), page.page.locator("[name=CONTEXT_WINDOW]")
    expect(replies.locator(".mp-pick > button")).to_have_text("tide-1")
    expect(room).to_have_value("50000")
    room.fill("12")
    room.press("Enter")
    expect(page.page.locator('[data-item="more"] .setup-error:visible')).to_have_text(word(page, "errors.tuning_invalid"))
    replies.locator(".mp-pick > button").click()
    replies.locator(".mp-row").first.click()
    expect(replies).to_be_hidden()
    assert _kept(app)["LLM_DM_MODEL"] == "" and _kept(app)["CONTEXT_WINDOW"] == "50000" and page.errors == []


@pytest.mark.parametrize("lang", ["en", "zh", "de"])
def test_the_list_has_its_words_and_room_at_every_width(app, browser, lang):
    for width in (1200, 400):
        for scheme in ("light", "dark"):
            page = _open(app, browser, lang=lang, width=width, height=820)
            p = page.page
            p.emulate_media(color_scheme=scheme)
            backup = p.locator('[data-item="more"] .mp-pick').first
            backup.locator("> button").click()
            offers = backup.locator(".mp-list")
            offers.locator(".mp-row").nth(1).wait_for()
            shown = offers.bounding_box()
            assert shown["x"] >= 0 and shown["x"] + shown["width"] <= width
            assert offers.get_by_role("listbox").get_attribute("aria-label") == i18n.t("setup_model.fallback", lang)
            assert page.missing_words(lang) == [] and page.errors == []
            if out := os.environ.get("OUT"):
                p.screenshot(path=str(Path(out) / f"models-{lang}-{width}-{scheme}.png"))
