"""The ChatGPT plan on the page, from its button on the start screen to the sign-out in Settings, against stand-ins of OpenAI's
sign-in and of the plan's endpoint (harness/plan.py): every state the person can meet has its words and its next step."""
from __future__ import annotations

import dataclasses
from urllib.parse import urlsplit

import httpx
import pytest
from harness import plan
from harness.model import MODEL, call, fail, say, think
from harness.page import measured
from playwright.sync_api import expect

from mibo.config import setup_wizard as sw
from mibo.model import chatgpt, spend
from mibo.panels import detect, signin
from mibo.store import settingsfile, situation
from mibo.text import i18n

pytestmark = pytest.mark.browser

PLAN = ".mp-page .mp-go"
WAIT = ".mp-page .mp-wait:visible"
ERROR = ".mp-page .setup-error[role=alert]:visible"
LIMIT = "subscription_sharing_usage_limit_exceeded"


def words(key: str, lang: str = "en", **values) -> str:
    return i18n.t(key, lang, **values)


@pytest.fixture(scope="module")
def stand_in():
    server = plan.OpenAI()
    yield server
    server.close()


@pytest.fixture
def auth(app, stand_in, monkeypatch):
    """OpenAI's sign-in at the stand-in, the plan's endpoint at the scripted model, and a home with no model yet."""
    stand_in.reset()
    plan.point(monkeypatch, stand_in, app.model.url)
    monkeypatch.setattr(situation, "os_region", lambda: "US")

    async def found():
        return {"local": [], "keys": []}
    monkeypatch.setattr(detect, "found", found)
    stand_in.opened = []
    monkeypatch.setattr(signin, "open_browser", lambda url: stand_in.opened.append(url) or True)
    settingsfile.write(app.home, {"LLM_API_KEY": "", "LLM_BASE_URL": "", "LLM_MODEL": "", "PERSONA_NAME": ""})
    return stand_in


def plan_page(p) -> None:
    """OpenAI's page on the start screen, which opens on the sign-in."""
    p.locator(".mp-services [data-id=openai]").click()
    p.locator(PLAN).wait_for()


def back(app, query: dict):
    """What the system's browser brings to the callback."""
    return httpx.get(app.url + signin.PLAN_CALLBACK_PATH, params=query, trust_env=False,
                     headers={"host": f"127.0.0.1:{urlsplit(app.url).port}"})


def approved(app, auth) -> None:
    app.model.script(say("OK"), purpose="probe")
    assert back(app, auth.approve(auth.opened[-1])).status_code == 200


def signed_in(app, auth, allowed: bool = True) -> None:
    """Signed in without the page, the question about background use answered."""
    app.post("/api/signin/start", {"provider": "chatgpt", "form": {"name": "Mibo", "lang": "en"}, "pageLang": "en"})
    approved(app, auth)
    app.post("/api/signin/cancel")
    app.post("/api/signin/plan/unasked", {"allowed": allowed})


def settings_of_the_model(p) -> None:
    p.locator("#side-settings").click()
    p.locator('.setup-nav-item[data-part="model"]').click()


def state(p):
    return p.locator(".mp-now .mp-state")


def test_the_plan_is_signed_in_to_from_the_start_screen_and_answers_the_first_message(app, browser, auth):
    page = browser.open(app)
    p = page.page
    plan_page(p)
    button = p.locator(PLAN)
    assert button.inner_text() == words("setup_model.signinPlan")
    # What it counts against, where the text goes and what stays here is read before the press.
    said = p.locator(".mp-page").inner_text()
    assert words("setup_model.planNote") in said and words("setup_model.planStays") in said
    button.click()
    p.locator(WAIT).wait_for()
    assert p.locator(".mp-wait .setup-link").inner_text() == words("setup_model.signinOpenPlan")
    assert not button.is_visible()
    approved(app, auth)
    # That the plan is in use is said once, and what else may use it is the person's to say.
    asked = p.locator("dialog.confirm")
    asked.wait_for()
    assert asked.locator(".confirm-title").inner_text() == words("modelbar.planTitle")
    assert asked.locator("a").get_attribute("href") == chatgpt.USAGE_PAGE
    assert asked.locator("button").all_inner_texts() == [words("modelbar.planOnly"), words("modelbar.planAllow")]
    asked.locator("button").first.click()
    asked.wait_for(state="detached")
    page.settle()
    assert spend.plan_unasked(app.workspace.runtime()) is False
    app.model.script([think("Greeting them."), say("Hello.")])
    page.type("Hi")
    p.locator(".chat-messages .say", has_text="Hello.").wait_for()
    sent = app.model.asked()[-1]
    assert sent["path"] == "/v1/responses" and sent["key"] in auth.live
    # Beside the model's name: that the plan answers, and the way to its usage.
    p.locator(".mb-pill").click()
    shown = p.locator(".mb-plan")
    shown.wait_for()
    assert shown.inner_text().split("\n") == [words("modelbar.plan"), words("modelbar.planUsage")]
    assert shown.locator("a").get_attribute("href") == chatgpt.USAGE_PAGE
    # A second page asks nothing again.
    again = browser.open(app)
    again.settle()
    assert again.page.locator("dialog.confirm").count() == 0
    assert page.errors == again.errors == []


def test_where_openai_does_not_serve_its_page_says_so_and_offers_both_ways(app, browser, auth, monkeypatch):
    monkeypatch.setattr(situation, "os_region", lambda: "CN")
    page = browser.open(app)
    plan_page(page.page)
    assert words("setup_model.unserved") in page.page.locator(".mp-page").inner_text()
    assert page.page.locator(".mp-page [role=radio]").count() == 2 and page.errors == []


@pytest.mark.parametrize("error", ["access_denied", "server_error"])
def test_a_sign_in_that_ends_in_the_browser_is_told_and_can_be_begun_again(app, browser, auth, error):
    page = browser.open(app)
    p = page.page
    plan_page(p)
    p.locator(PLAN).click()
    p.locator(WAIT).wait_for()
    query = auth.approve(auth.opened[-1])
    assert back(app, {"state": query["state"], "error": error}).status_code == 400
    p.locator(ERROR).wait_for()
    code = "signin_chatgpt_denied" if error == "access_denied" else "signin_chatgpt_failed"
    assert p.locator(ERROR).inner_text() == words(f"setup_model.errors.{code}")
    assert p.locator(PLAN).inner_text() == words("setup_model.signinPlan")
    # The other way beside it is still there.
    assert p.locator(".mp-page [role=radio][data-value=key]").is_visible()
    p.locator(PLAN).click()
    p.locator(WAIT).wait_for()
    p.locator(".mp-wait .setup-button").click()
    p.locator(PLAN).wait_for()
    assert app.get("/api/signin").json()["state"] == "idle" and page.errors == []


def test_a_plan_at_its_limit_as_it_is_signed_in_to_says_so_and_is_one_press_away_later(app, browser, auth):
    page = browser.open(app)
    p = page.page
    plan_page(p)
    p.locator(PLAN).click()
    p.locator(WAIT).wait_for()
    app.model.script(fail(429, {"error": {"code": LIMIT, "message": "limit"}}), purpose="probe")
    assert back(app, auth.approve(auth.opened[-1])).status_code == 400
    p.locator(ERROR).wait_for()
    assert p.locator(ERROR).inner_text().startswith(words("setup_model.errors.model_plan_limit"))
    assert p.locator(f"{ERROR} a").get_attribute("href") == chatgpt.USAGE_PAGE
    # Signed in all the same: the next press needs no browser.
    expect(p.locator(PLAN)).to_have_text(words("setup_model.planUse"))
    app.model.script(say("OK"), purpose="probe")
    p.locator(PLAN).click()
    p.locator("dialog.confirm").wait_for()
    assert len(auth.opened) == 1 and page.errors == []


def test_the_plan_tried_after_a_model_on_this_device_is_named_as_the_plan(app, browser, auth, monkeypatch):
    async def found():
        return {"local": [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": "http://localhost:11434/v1",
                           "models": ["qwen3"]}], "keys": []}
    monkeypatch.setattr(detect, "found", found)
    signed_in(app, auth)
    settingsfile.write(app.home, {"LLM_API_KEY": "", "LLM_BASE_URL": "", "LLM_MODEL": "", "PERSONA_NAME": ""})
    page = browser.open(app)
    p = page.page
    held = []
    p.route("**/api/config", lambda r: r.fulfill(status=400, json={"error": "model_window_small"}))
    p.route("**/api/signin/plan/use", lambda r: held.append(r))
    p.locator(".mp-found .mp-service").click()
    p.locator(PLAN).click()
    p.locator(ERROR).wait_for()
    assert p.locator(ERROR).inner_text() == words("setup_model.errors.model_window_small")
    p.locator(".mp-back").click()
    plan_page(p)
    expect(p.locator(PLAN)).to_have_text(words("setup_model.planUse"))
    p.locator(PLAN).click()
    expect(p.locator(".mp-line")).to_contain_text(words("setup_model.connectingLine", name=words("setup_model.services.chatgpt.name")))
    held[0].fulfill(status=400, json={"error": "model_timeout"})
    expect(p.locator(ERROR)).to_have_text(words("setup_model.errors.model_timeout"))
    assert page.errors == []


def test_a_limit_reached_in_a_chat_is_told_with_the_way_to_it_and_nothing_else_answers(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    app.model.script(fail(429, {"error": {"code": LIMIT, "message": "limit"}}))
    page.type("Hi")
    notice = p.locator(".chat-messages .notice")
    notice.wait_for()
    assert words("chat.model_plan_limit") in notice.inner_text()
    assert notice.locator("a").inner_text() == words("modelbar.planUsage")
    assert notice.locator("a").get_attribute("href") == chatgpt.USAGE_PAGE
    # The other ways are in Settings, and the message can be sent again.
    assert notice.locator("button").count() == 2 and len(app.model.asked()) == 1
    settings_of_the_model(p)
    expect(state(p)).to_have_text(words("setup_model.states.plan_limit"))
    assert p.locator(".mp-now .setup-button-primary").all_inner_texts() == [words("setup_model.planUsage")]
    expect(p.locator(".mp-now .mp-fix-words")).to_have_text(words("setup_model.fixes.plan_limit"))
    assert page.errors == []


def test_a_region_openai_does_not_serve_is_told_as_that_and_the_test_that_passes_ends_it(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    app.model.script(fail(403, {"error": {"code": "unsupported_country_region_territory", "message": "not supported"}}))
    page.type("Hi")
    notice = p.locator(".chat-messages .notice")
    notice.wait_for()
    assert words("chat.model_region") in notice.inner_text()
    settings_of_the_model(p)
    expect(state(p)).to_have_text(words("setup_model.states.region"))
    expect(p.locator(".mp-now .mp-fix-words")).to_have_text(words("setup_model.fixes.region"))
    app.model.script(say("OK"), purpose="probe")
    p.locator(".mp-now .setup-button-primary", has_text=words("setup_model.test")).click()
    expect(p.locator(".mp-now .mp-fix")).to_be_hidden()
    assert page.errors == []


def test_a_test_that_openai_refuses_for_no_known_reason_is_told_as_its_refusal(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    settings_of_the_model(p)
    app.model.script(fail(400, {"detail": "Unsupported request"}), purpose="probe")
    p.locator(".mp-now button", has_text=words("setup_model.test")).click()
    # Neither the network nor an address is the person's to look at.
    expect(p.locator(".mp-now .mp-fix-words")).to_have_text(words("setup_model.errors.model_rejected"))
    assert page.errors == []


def test_a_limit_reached_after_a_step_is_told_under_the_reply_it_broke_off(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    app.model.script(call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}]),
                     fail(429, {"error": {"code": LIMIT, "message": "limit"}}))
    page.type("Plan the weekend")
    for _ in range(2):
        line = p.locator(".chat-messages .line", has=p.locator(".msg-stopped"))
        line.wait_for()
        assert line.locator(".say").inner_text() == words("chat.unfinishedDone")
        assert line.locator(".msg-stopped .why").inner_text() == words("chat.model_plan_limit")
        assert line.locator(".out-act").inner_text() == words("modelbar.planUsage")
        assert line.locator(".out-act").get_attribute("href") == chatgpt.USAGE_PAGE
        # As kept, too.
        page.reload()
    assert page.errors == []


def test_a_session_ended_elsewhere_is_told_in_the_chat_and_signed_in_again_from_settings(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    auth.instead["token"] = (400, {"error": "invalid_grant"})
    app.model.script(fail(401, {"detail": "Unauthorized"}))
    page.type("Hi")
    notice = p.locator(".chat-messages .notice")
    notice.wait_for()
    assert words("chat.model_signed_out") in notice.inner_text()
    settings_of_the_model(p)
    expect(state(p)).to_have_text(words("setup_model.states.signed_out"))
    again = p.locator(".mp-now .setup-button-primary")
    assert again.all_inner_texts() == [words("setup_model.planAgain")]
    auth.instead.clear()
    again.click()
    p.locator(".mp-wait .setup-link:visible").wait_for()
    approved(app, auth)
    expect(state(p)).to_have_text(words("setup_model.states.ok"))
    # The registration it had, so its limits in ChatGPT hold.
    assert [one["client_id"] for one in auth.asked] == ["dynamic_agent_client", "oaiapp_1"]
    assert page.errors == []


def test_settings_show_the_account_and_its_ways_and_sign_out(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    settings_of_the_model(p)
    box = p.locator(".mp-plan")
    expect(box.locator(".setup-option-name").first).to_have_text(words("setup_model.planAccount", email=auth.email))
    said = box.inner_text()
    assert all(words(f"setup_model.{key}") in said for key in ("planOut", "planUsage", "planOther"))
    unasked = box.locator("[role=switch]")
    assert unasked.is_checked()
    unasked.uncheck()
    page.settle()
    assert spend.plan_unasked(app.workspace.runtime()) is False
    # What the backup model does not do for a plan is said beside it.
    p.locator('[data-item="more"] summary').click()
    expect(p.locator('[data-item="more"]')).to_contain_text(words("setup_model.fallbackPlan"))
    # A list of the account's models, by the names the service shows.
    p.locator(".mp-pick-button").click()
    p.locator(".mp-row-name", has_text="GPT-6.2 Sol").wait_for()
    p.keyboard.press("Escape")
    box.locator("button", has_text=words("setup_model.planOut")).click()
    expect(p.locator(".mp-plan-gone")).to_have_text(words("setup_model.planGone"))
    assert p.locator(".mp-now").is_hidden() and chatgpt.account(app.home) is None
    assert app.get("/api/state").json()["configured"] is False
    assert page.errors == []


def test_a_sign_out_that_openai_did_not_confirm_says_where_to_end_it(app, browser, auth):
    signed_in(app, auth)
    page = browser.open(app)
    p = page.page
    settings_of_the_model(p)
    auth.instead["revoke"] = (503, {})
    p.locator(".mp-plan button", has_text=words("setup_model.planOut")).click()
    expect(p.locator(".mp-plan-gone")).to_have_text(words("setup_model.planGoneHere"))
    assert page.errors == []


def test_the_chooser_takes_the_plan_of_the_account_signed_in_or_another_one(app, browser, auth, monkeypatch, key_accepted):
    signed_in(app, auth)
    monkeypatch.setattr(sw, "PROVIDERS", tuple(
        dataclasses.replace(p, base_url=app.model.url, model=MODEL) if p.key == "deepseek" else p for p in sw.PROVIDERS))
    app.post("/api/config", {"provider": "deepseek", "apiKey": "sk-other", "name": "Mibo", "character": "mibo", "lang": "en"})
    measured(app)
    page = browser.open(app)
    p = page.page
    settings_of_the_model(p)
    # In use is another service: the plan's card is not.
    assert p.locator(".mp-plan").is_hidden()
    p.locator(".mp-change-service").click()
    p.locator(".mp-services [data-id=openai]").click()
    chooser = p.locator(".mp-choose-card")
    expect(chooser.locator(".mp-plan-line")).to_have_text(words("setup_model.planAccount", email=auth.email))
    # No key is asked for, and no address.
    assert chooser.locator(".setup-secret-input").is_hidden() and chooser.locator(".mp-advanced").is_hidden()
    chooser.locator("button", has_text=words("setup_model.planUse")).click()
    expect(p.locator(".mp-now .mp-now-service")).to_have_text(words("catalog.providers.chatgpt.name"))
    p.locator(".mp-plan button", has_text=words("setup_model.planOther")).click()
    chooser.locator(".setup-link:visible").first.wait_for()
    auth.email, auth.sub = "bo@example.com", "user-bo"
    approved(app, auth)
    expect(p.locator(".mp-plan .setup-option-name").first).to_have_text(words("setup_model.planAccount", email="bo@example.com"))
    assert page.errors == []


@pytest.mark.parametrize("lang", ["zh", "de", "ru"])
def test_every_word_of_the_plan_is_there_in_other_languages(app, browser, auth, lang):
    settingsfile.write(app.home, {"UI_LANG": lang, "AGENT_LANG": lang})
    page = browser.open(app)
    plan_page(page.page)
    assert page.missing_words(lang) == []
    signed_in(app, auth)
    page = browser.open(app)
    settings_of_the_model(page.page)
    page.page.locator(".mp-plan").wait_for()
    assert page.missing_words(lang) == [] and page.errors == []
