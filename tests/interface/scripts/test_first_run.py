"""The start screen (start.js, setup/modelpick.js) as a new person meets it, against the app: the main chat with no
model connected, every service in one list and the page of the one pressed, and the message box that takes its place once a
model answers. And the chat without a model where it is not new: messages kept from before, the small chat beside the pet."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import threading
from itertools import pairwise
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from harness import characters
from harness.model import MODEL, say
from harness.page import GUARD_MS, measured
from harness.vrmfile import kept, picture
from harness.wait import until

from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.model import abilities
from mibo.panels import detect, signin
from mibo.store import settingsfile, situation
from mibo.text import i18n, langs
from tools import window_smoke

pytestmark = pytest.mark.browser

LIST = ".mp-services"
ROWS = f"{LIST} .mp-service:visible"
FOUND = ".mp-found .mp-service"
MAIN = ".mp-page .mp-go"
KEY = ".mp-page .setup-secret-input"
ERROR = ".mp-page .setup-error[role=alert]:visible"
WAIT = ".mp-page .mp-wait:visible"
BOX = ".chat-empty .chat-input"
IDEAS = ".chat-ideas .chat-idea"
ASKED = ".chat-idea > span"
FREE = {key for key, kind in sw.FREE.items() if kind == "standing"}


def words(lang: str, key: str, **values) -> str:
    return i18n.t(key, lang, **values)


@pytest.fixture
def computer(app, monkeypatch):
    """The computer a new home is on, `set` as a test needs it: its region, and the programs and keys found on it.
    The home holds no model."""
    here = {"region": "US", "local": [], "keys": []}

    async def found():
        return {"local": here["local"], "keys": here["keys"]}
    monkeypatch.setattr(detect, "found", found)
    monkeypatch.setattr(situation, "os_region", lambda: here["region"])
    unconfigured(app)
    return here


def unconfigured(app, **settings) -> None:
    settingsfile.write(app.home, {"LLM_API_KEY": "", "LLM_BASE_URL": "", "LLM_MODEL": "", "PERSONA_NAME": "", **settings})
    assert app.get("/api/state").json()["configured"] is False


def served_by_the_model(monkeypatch, app, key: str) -> None:
    """The service `key` at the scripted model's address, measured, so connecting it reaches nothing else."""
    monkeypatch.setattr(sw, "PROVIDERS", tuple(
        dataclasses.replace(p, base_url=app.model.url, model=MODEL) if p.key == key else p for p in sw.PROVIDERS))
    measured(app)


def focused(p, selector: str) -> bool:
    return p.evaluate("(s) => document.activeElement === document.querySelector(s)", selector)


def place(p, selector: str) -> dict:
    return p.locator(selector).first.bounding_box()


def pick(p, service: str) -> None:
    """The page of one service, from the list."""
    p.locator(f"{LIST} [data-id={service}]").click()
    p.locator(".mp-page").wait_for()


def listed(p) -> list[str]:
    return p.locator(ROWS).evaluate_all("(all) => all.map((one) => one.dataset.id)")


def in_front(p) -> None:
    """Past the moment in which the window lets a focused button go (app.js)."""
    since = p.evaluate("performance.now()")
    p.wait_for_function(f"(since) => performance.now() - since > {GUARD_MS + 50}", arg=since)


@pytest.mark.parametrize("lang", langs.CODES)
@pytest.mark.parametrize("region", ["US", "CN"])
def test_the_start_screen_says_everything_in_each_language(app, browser, computer, lang, region):
    computer["region"] = region
    settingsfile.write(app.home, {"UI_LANG": lang, "AGENT_LANG": lang})
    page = browser.open(app)
    p = page.page
    p.locator(LIST).wait_for()
    assert p.locator(".chat-start h1").inner_text() == words(lang, "start_screen.title")
    # The pages too, in their own words.
    for service in ("openai", "openrouter", "ollama", "other"):
        pick(p, service)
        p.locator(".mp-back").click()
    assert page.missing_words(lang) == []
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize(("lang", "first", "last"), [
    ("en", ["anthropic", "deepseek", "ark", "qianfan", "gemini"], ["siliconflow", "zhipu", "other"]),
    # Chinese names by their pinyin, among the rest.
    ("zh", ["anthropic", "deepseek", "ark", "gemini", "xai"], ["qianfan", "zhipu", "other"])])
@pytest.mark.parametrize("region", ["US", "CN"])
def test_every_service_has_a_row_by_name_and_none_stands_out(app, browser, computer, lang, first, last, region):
    computer["region"] = region
    settingsfile.write(app.home, {"UI_LANG": lang, "AGENT_LANG": lang})
    page = browser.open(app)
    p = page.page
    p.locator(LIST).wait_for()
    ids = listed(p)
    # The ChatGPT plan is a way of OpenAI's page.
    assert sorted(ids) == sorted(set(sw.PROVIDER_KEYS) - {"chatgpt"})
    # The same order wherever the computer is.
    assert ids[:5] == first and ids[-3:] == last
    # Alike: a mark, a name and one ground, and no main button before one is chosen.
    drawn = p.locator(ROWS).evaluate_all("""(all) => all.map((one) => {
      const { height } = one.getBoundingClientRect(), look = getComputedStyle(one);
      return [Math.round(height), look.backgroundColor, look.color, look.fontWeight, one.querySelectorAll(".mp-mark svg").length].join();
    })""")
    assert len(set(drawn)) == 1
    assert p.locator(".chat-start :is(.setup-button-primary, .pa-btn-primary):visible").count() == 0
    # What costs nothing to begin is said in the same words of each it is known of, where it can be reached.
    free = [row for row in ids if p.locator(f"{LIST} [data-id={row}] .setup-fold-value").inner_text() == words(lang, "setup_model.allowance.standing")]
    assert set(free) == (FREE - {"gemini"} if region == "CN" else FREE)
    # Settings has the same list, in the same order, each mark with its own colours while this one is out of sight.
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=model]").click()
    p.locator(".setup-section-model .mp-services").wait_for()
    assert listed(p) == ids
    named = p.locator(".mp-mark [id]").evaluate_all("(all) => all.map((one) => one.id)")
    assert len(named) == len(set(named)) > 0
    assert page.errors == []


def test_a_search_finds_a_service_by_any_of_its_names_and_enter_opens_it(app, browser, computer):
    settingsfile.write(app.home, {"UI_LANG": "zh", "AGENT_LANG": "zh"})
    page = browser.open(app)
    p = page.page
    field = p.locator(".mp-chooser .skm-search-input")
    for typed, ids in (("qwen", ["bailian"]), ("ChatGPT", ["openai"]), ("月之", ["moonshot"]), ("doubao", ["ark"]), ("k", ["moonshot"])):
        field.fill(typed)
        assert listed(p) == ids, typed
    field.fill("nothing like it")
    assert listed(p) == [] and p.locator(".mp-none").inner_text() == words("zh", "setup_model.noService")
    field.fill("claude")
    field.press("Enter")
    assert p.locator(".mp-page h2").inner_text() == "Claude" and focused(p, KEY)
    # Back, what was looked for stands as it was, with the row pressed under the keys.
    p.locator(".mp-back").click()
    assert listed(p) == ["anthropic"] and focused(p, f"{LIST} [data-id=anthropic]")
    assert page.errors == []


def test_a_sign_in_connects_and_the_message_box_takes_its_place(app, browser, computer, monkeypatch, key_accepted):
    served_by_the_model(monkeypatch, app, "openrouter")
    opened, shown = [], threading.Event()
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")
    app.app.state.show = shown.set
    page = browser.open(app)
    p = page.page
    pick(p, "openrouter")
    main = p.locator(MAIN)
    assert main.inner_text() == words("en", "setup_model.signin")
    # The allowance, who keeps what, and where the key stays are read before the press.
    said = p.locator(".mp-page").inner_text()
    assert words("en", "catalog.providers.openrouter.note") in said and words("en", "setup_model.keyStays") in said
    assert main.get_attribute("aria-describedby") == p.locator(".mp-about").get_attribute("id")
    assert app.get("/api/look").json()["toured"] is False
    in_front(p)
    main.click()
    p.locator(WAIT).wait_for()
    assert main.is_hidden()
    assert p.locator(".mp-line[role=status]").inner_text() == words("en", "setup_model.signinWaiting")
    assert p.evaluate("document.activeElement.closest('.mp-wait') !== null")
    query = parse_qs(urlsplit(opened[0]).query)
    port = urlsplit(app.url).port
    back = httpx.get(f"{app.url}{signin.CALLBACK_PATH}", params={"code": "c", "state": query["state"][0]},
                     headers={"host": f"localhost:{port}"}, trust_env=False)
    assert back.status_code == 200 and shown.wait(10)
    box = p.locator(BOX)
    box.wait_for()
    assert focused(p, BOX)
    told = p.locator(".chat-connected[role=status]")
    told.filter(has_text=re.compile("OpenRouter")).wait_for()
    # Between the greeting and the box, over neither.
    line = place(p, ".chat-connected")
    assert place(p, ".chat-hello h1")["y"] + 34 <= line["y"] and line["y"] + line["height"] <= place(p, ".chat-composer:visible")["y"]
    assert p.locator(".mp-chooser, .start-language").count() == 0
    assert p.locator(".chat-hello h1").inner_text() != words("en", "start_screen.title")
    assert app.get("/api/chat/history?chat=main").json()["messages"] == []
    # Told by the page as the chat comes, and not waited for.
    until(lambda: app.get("/api/look").json()["toured"], what="the first run kept as over")
    values = settingsfile.values(app.home)
    assert (values["PERSONA_NAME"], values["AGENT_LANG"]) == ("Mibo", "en")
    # The line goes with the first message.
    app.model.script(say("Here is the news."))
    box.fill("What is new?")
    box.press("Enter")
    p.locator(".chat-messages .say", has_text="Here is the news.").wait_for()
    assert told.inner_text() == ""
    assert page.errors == [] and page.refused == []


def words_list(lang: str, key: str) -> list[str]:
    return i18n.words("chat", lang)[key]


def test_a_sign_in_that_fails_says_why_over_the_button_and_leaves_the_focus_on_it(app, browser, computer):
    page = browser.open(app)
    p = page.page
    in_front(p)
    p.route("**/api/signin/start", lambda r: r.fulfill(json={"state": "failed", "error": "signin_unreachable", "url": ""}))
    pick(p, "openrouter")
    p.locator(MAIN).click()
    failed = p.locator(ERROR)
    failed.wait_for()
    assert failed.inner_text() == words("en", "setup_model.errors.signin_unreachable")
    assert focused(p, MAIN) and p.locator(MAIN).inner_text() == words("en", "setup_model.signin")
    # The other way leaves the failure behind.
    p.locator(".mp-page [data-value=key]").click()
    assert failed.count() == 0
    assert page.errors == []


def test_a_no_in_the_browser_ends_the_wait_and_is_told(app, browser, computer, monkeypatch):
    opened = []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    page = browser.open(app)
    p = page.page
    in_front(p)
    pick(p, "openrouter")
    p.locator(MAIN).click()
    p.locator(WAIT).wait_for()
    state = parse_qs(urlsplit(opened[0]).query)["state"][0]
    httpx.get(f"{app.url}{signin.CALLBACK_PATH}", params={"state": state, "error": "access_denied"},
              headers={"host": f"localhost:{urlsplit(app.url).port}"}, trust_env=False)
    failed = p.locator(ERROR)
    failed.wait_for()
    assert failed.inner_text() == words("en", "setup_model.errors.signin_denied")
    assert focused(p, MAIN) and p.locator(MAIN).inner_text() == words("en", "setup_model.signin")
    assert page.errors == []


def test_a_sign_in_that_fails_after_the_approval_says_why_too(app, browser, computer, monkeypatch):
    opened, asked = [], []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")
    monkeypatch.setattr(sw, "probe_key", lambda base, *a, **kw: sw.Probe(
        base, 404, "No endpoints found matching your data policy (Free model publication)"))
    page = browser.open(app)
    p = page.page
    p.on("request", lambda r: asked.append(r.url) if r.url.endswith("/api/signin") else None)
    in_front(p)
    pick(p, "openrouter")
    p.locator(MAIN).click()
    p.locator(WAIT).wait_for()
    # The page has asked and been told that the approval is waited for.
    until(lambda: p.evaluate("1") and asked, what="a look at the sign-in")
    state = parse_qs(urlsplit(opened[0]).query)["state"][0]
    assert httpx.get(f"{app.url}{signin.CALLBACK_PATH}", params={"code": "c", "state": state},
                     headers={"host": f"localhost:{urlsplit(app.url).port}"}, trust_env=False).status_code == 400
    failed = p.locator(ERROR)
    failed.wait_for()
    assert failed.inner_text() == words("en", "setup_model.errors.model_privacy")
    # The button is back, to try again with, and the sign-in is no longer asked about.
    assert p.locator(MAIN).inner_text() == words("en", "setup_model.signin") and p.locator(WAIT).count() == 0
    seen = len(asked)
    p.wait_for_timeout(2000)
    assert len(asked) == seen and app.get("/api/signin").json()["state"] == "idle"
    assert page.errors == []


def test_a_sign_in_turned_from_while_the_browser_waits_is_given_up(app, browser, computer, monkeypatch):
    monkeypatch.setattr(signin, "open_browser", lambda url: True)
    page = browser.open(app)
    p = page.page
    in_front(p)
    for leave in (".mp-page [data-value=key]", ".mp-back"):
        pick(p, "openrouter")
        p.locator(MAIN).click()
        p.locator(WAIT).wait_for()
        assert app.get("/api/signin").json()["state"] == "waiting"
        p.locator(leave).click()
        until(lambda: app.get("/api/signin").json()["state"] == "idle", what="the sign-in given up")
        if p.locator(".mp-back").is_visible():
            assert p.locator(KEY).is_visible()
            p.locator(".mp-back").click()
    # Cancel leaves the button and the focus on it.
    pick(p, "openrouter")
    p.locator(MAIN).click()
    p.locator(f"{WAIT} .setup-button").click()
    p.locator(MAIN).wait_for()
    page.settle()
    assert focused(p, MAIN)
    assert page.errors == []


def test_a_language_chosen_while_the_browser_waits_is_kept(app, browser, computer, monkeypatch, key_accepted):
    served_by_the_model(monkeypatch, app, "openrouter")
    opened = []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")
    page = browser.open(app)
    p = page.page
    in_front(p)
    pick(p, "openrouter")
    p.locator(MAIN).click()
    p.locator(WAIT).wait_for()
    p.locator(".start-language select").select_option("zh")
    p.locator(".chat-start h1", has_text=words("zh", "start_screen.title")).wait_for()
    p.locator(WAIT).wait_for()
    page.settle()
    state = parse_qs(urlsplit(opened[0]).query)["state"][0]
    assert httpx.get(f"{app.url}{signin.CALLBACK_PATH}", params={"code": "c", "state": state},
                     headers={"host": f"localhost:{urlsplit(app.url).port}"}, trust_env=False).status_code == 200
    p.locator(BOX).wait_for()
    values = settingsfile.values(app.home)
    assert (values["AGENT_LANG"], values["PERSONA_NAME"]) == ("zh", "Mibo")
    assert app.get("/api/characters").json()["chosen"] == "mibo"
    assert page.errors == []


def test_a_key_connects_from_its_services_page(app, browser, computer, monkeypatch, key_accepted):
    computer["region"] = "CN"
    # No language for the character yet: it takes the one of the screens as it is connected.
    settingsfile.write(app.home, {"UI_LANG": "zh", "AGENT_LANG": ""})
    served_by_the_model(monkeypatch, app, "zhipu")
    posted = []
    page = browser.open(app)
    p = page.page
    p.on("request", lambda r: posted.append(r.url) if r.url.endswith("/api/config") else None)
    pick(p, "zhipu")
    main, key = p.locator(MAIN), p.locator(KEY)
    assert focused(p, KEY) and main.inner_text() == words("zh", "setup_model.connect")
    assert p.locator(".mp-page .setup-label-row a").get_attribute("href") == sw.provider_named("zhipu").key_url
    # Enter with nothing typed says so, tied to the field.
    key.press("Enter")
    error = p.locator(ERROR)
    assert error.inner_text() == words("zh", "setup_model.errors.key_required")
    assert key.get_attribute("aria-invalid") == "true" and error.get_attribute("id") in key.get_attribute("aria-describedby")
    key.fill("sk-first-run-typed-key-0001")
    assert error.count() == 0 and posted == []
    main.click()
    p.locator(BOX).wait_for()
    p.locator(".chat-connected", has_text="已连接智谱 GLM").wait_for()
    assert len(posted) == 1 and app.get("/api/state").json()["provider"] == "zhipu"
    values = settingsfile.values(app.home)
    assert (values["AGENT_LANG"], values["PERSONA_NAME"]) == ("zh", "Mibo")
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize("region", ["US", "CN"])
def test_where_the_text_goes_and_a_region_not_served_are_said_on_the_services_page(app, browser, computer, region):
    computer["region"] = region
    page = browser.open(app)
    p = page.page
    for service, host in (("anthropic", "api.anthropic.com"), ("moonshot", "api.moonshot.cn" if region == "CN" else "api.moonshot.ai")):
        pick(p, service)
        assert words("en", "setup_model.sendsTo", host=host) in p.locator(".mp-about").inner_text()
        assert p.get_by_text(words("en", "setup_model.unserved")).is_visible() is (region == "CN" and service == "anthropic")
        p.locator(".mp-back").click()
    assert page.errors == []


def test_openai_has_one_row_with_both_ways_on_its_page(app, browser, computer):
    page = browser.open(app)
    p = page.page
    pick(p, "openai")
    ways = p.locator(".mp-page [role=radio]")
    assert ways.all_inner_texts() == [words("en", "setup_model.waySignin"), words("en", "setup_model.key")]
    assert p.locator(".mp-page .setup-button-primary:visible").all_inner_texts() == [words("en", "setup_model.signinPlan")]
    assert words("en", "setup_model.planNote") in p.locator(".mp-page").inner_text() and p.locator(KEY).is_hidden()
    ways.nth(1).click()
    assert p.locator(".mp-page .setup-button-primary:visible").all_inner_texts() == [words("en", "setup_model.connect")]
    assert p.locator(KEY).is_visible() and words("en", "setup_model.planNote") not in p.locator(".mp-page").inner_text()
    assert page.errors == []


def test_ones_own_address_shows_its_fields_and_nowhere_to_get_a_key(app, browser, computer):
    page = browser.open(app)
    p = page.page
    pick(p, "other")
    assert p.locator(".mp-open input:visible").count() == 2 and focused(p, ".mp-open input")
    assert p.locator(".mp-page .setup-label-row a").is_hidden() and p.locator(MAIN).inner_text() == words("en", "setup_model.connect")
    p.locator(".mp-open input").first.fill("https://models.example/v1")
    assert words("en", "setup_model.sendsTo", host="models.example") in p.locator(".mp-about").inner_text()
    assert page.errors == []


def test_a_model_running_on_this_computer_stands_over_the_list_and_needs_nothing_typed(app, browser, computer, key_accepted):
    computer["local"] = [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": app.model.url,
                          "models": ["other-model", MODEL]}]
    measured(app)
    page = browser.open(app)
    p = page.page
    offer = p.locator(FOUND)
    offer.wait_for()
    assert offer.inner_text().split("\n") == ["Ollama", words("en", "setup_model.running")]
    # It keeps its row among the others.
    assert "ollama" in listed(p)
    offer.click()
    assert p.locator(".mp-local-line").inner_text() == words("en", "setup_model.localRunning", name="Ollama")
    p.locator(".mp-page select:visible").select_option(MODEL)
    p.locator(MAIN).click()
    p.locator(BOX).wait_for()
    state = app.get("/api/state").json()
    assert (state["model"], state["baseUrl"]) == (MODEL, app.model.url)
    assert page.errors == []


def test_a_model_on_this_computer_is_said_to_load_and_its_small_window_is_named(app, browser, computer, monkeypatch, key_accepted):
    computer["local"] = [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": app.model.url, "models": [MODEL]}]
    measured(app)
    loading, windows = threading.Event(), [0, 4096, 32768]

    async def served(url: str, model: str) -> int:
        return windows.pop(0) if len(windows) > 1 else windows[0]

    async def load(url: str, key: str, model: str) -> bool:
        await asyncio.to_thread(loading.wait, 30)
        return True
    monkeypatch.setattr(abilities, "_served_window", served)
    monkeypatch.setattr(abilities, "_load", load)
    page = browser.open(app)
    p = page.page
    main = p.locator(MAIN)
    p.locator(FOUND).click()
    main.click()
    line = p.locator(".mp-line")
    line.filter(has_text=words("en", "setup_model.loadingLine", model=MODEL)).wait_for()
    # The rest of the app goes on meanwhile.
    assert app.get("/api/state").json()["configured"] is False
    loading.set()
    error = p.locator(ERROR)
    error.wait_for()
    assert error.inner_text() == words("en", "setup_model.errors.model_window_small")
    assert app.get("/api/state").json()["configured"] is False
    # Given a longer context, the same press connects it.
    main.click()
    p.locator(BOX).wait_for()
    assert app.get("/api/state").json()["model"] == MODEL and page.errors == []


def test_what_is_found_late_changes_nothing_the_person_has_begun(app, browser, computer):
    computer["local"] = [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": "http://localhost:11434/v1",
                          "models": ["qwen3"]}]
    held = []
    page = browser.open(app, settle=False, first=lambda p: p.route("**/api/detect", lambda route: held.append(route)))
    p = page.page
    # A row about to be pressed stays where it is.
    row = f"{LIST} [data-id=deepseek]"
    p.locator(row).hover()
    before = place(p, row)
    until(lambda: p.evaluate("1") and held, what="the search for what is on the computer")
    held.pop().continue_()
    p.locator(f"{LIST} [data-id=ollama]", has_text=words("en", "setup_model.running")).wait_for()
    assert place(p, row) == before and p.locator(FOUND).count() == 0
    p.locator(row).click()
    p.locator(KEY).fill("sk-being-typed-0001")
    page.settle()
    assert p.locator(KEY).input_value() == "sk-being-typed-0001"
    # It is there when the list is next seen.
    p.locator(".mp-back").click()
    assert p.locator(FOUND).is_visible()
    assert page.errors == []


@pytest.mark.parametrize("whole", [False, True])
def test_what_is_typed_goes_on_as_the_chat_comes_under_it(app, browser, computer, whole):
    """The chat read late, on a slow computer: the way to a model, or the message box, comes to its place meanwhile."""
    if whole:
        settingsfile.write(app.home, {"LLM_API_KEY": "sk-test-0001", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
        measured(app)
    late = []
    page = browser.open(app, settle=False, first=lambda p: p.route(
        "**/api/chat/history*", lambda route: late.append(route) if not late else route.continue_()))
    p = page.page
    until(lambda: p.evaluate("1") and late, what="the chat read")
    if not whole:
        pick(p, "deepseek")
    field = p.locator(".chat-input:visible" if whole else KEY)
    field.click()
    p.keyboard.type("sk-being")
    p.wait_for_function("() => !document.querySelector('.chat-empty')?.checkVisibility()")
    late[0].continue_()
    p.locator(".chat-empty").wait_for()
    p.keyboard.type("-typed")
    assert p.locator(BOX if whole else KEY).input_value() == "sk-being-typed" and page.errors == []


def test_with_no_local_program_one_line_says_so_and_a_model_comes_by_itself_once_it_runs(app, browser, computer):
    page = browser.open(app)
    p = page.page
    for service, get in (("ollama", "https://ollama.com/download"), ("lmstudio", "https://lmstudio.ai/download")):
        pick(p, service)
        assert p.locator(".mp-local-line").inner_text() == words("en", "setup_model.localMissing")
        assert p.locator(".mp-page p > a:visible").get_attribute("href") == get and p.locator(MAIN).is_hidden()
        if service == "ollama":
            p.locator(".mp-back").click()
    computer["local"] = [{"id": "lmstudio", "name": "LM Studio", "provider": "lmstudio", "baseUrl": "http://localhost:1234/v1",
                          "models": ["qwen/qwen3-8b"]}]
    p.locator(MAIN).wait_for()
    assert p.locator(".mp-page select:visible").input_value() == "qwen/qwen3-8b" and page.errors == []


def test_what_was_found_is_in_the_lists_order_too(app, browser, computer):
    computer["local"] = [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": "http://localhost:11434/v1", "models": ["qwen3"]}]
    computer["keys"] = [{"variable": "OPENROUTER_API_KEY", "provider": "openrouter"}, {"variable": "DEEPSEEK_API_KEY", "provider": "deepseek"}]
    page = browser.open(app)
    found = page.page.locator(FOUND)
    found.first.wait_for()
    assert found.evaluate_all("(all) => all.map((one) => one.dataset.id)") == ["deepseek", "ollama", "openrouter"]
    # A search leaves only what it finds.
    page.page.locator(".mp-chooser .skm-search-input").fill("claude")
    assert found.first.is_hidden() and page.errors == []


def test_a_key_in_the_environment_is_offered_over_the_list_and_never_taken_unasked(app, browser, computer, monkeypatch,
                                                                                  key_accepted):
    secret = "sk-environment-key-0123456789"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    computer["keys"] = [{"variable": "OPENAI_API_KEY", "provider": "openai"}]
    served_by_the_model(monkeypatch, app, "openai")
    page = browser.open(app)
    p = page.page
    offer = p.locator(FOUND)
    offer.wait_for()
    assert offer.inner_text().split("\n") == ["OpenAI", "OPENAI_API_KEY"]
    # It opens the service's page at its key; the press there uses it.
    offer.click()
    assert words("en", "setup_model.envFound", variable="OPENAI_API_KEY") in p.locator(".mp-page").inner_text()
    assert app.get("/api/state").json()["configured"] is False
    main = p.locator(MAIN)
    p.locator(KEY).fill("sk-of-ones-own-0001")
    assert main.inner_text() == words("en", "setup_model.connect")
    p.locator(KEY).fill("")
    assert main.inner_text() == words("en", "setup_model.envUse")
    main.click()
    p.locator(BOX).wait_for()
    assert app.get("/api/state").json()["provider"] == "openai" and secret not in p.content()
    assert page.errors == []


def test_offline_it_says_what_still_works_until_the_network_is_back(app, browser, computer):
    page = browser.open(app)
    p = page.page
    line = p.locator(".start-offline[role=status]")
    assert line.inner_text() == ""
    page.context.set_offline(True)
    line.filter(has_text=words("en", "start_screen.offline")).wait_for()
    page.context.set_offline(False)
    p.wait_for_function("() => !document.querySelector('.start-offline').textContent")
    assert page.errors == []


@pytest.mark.parametrize(("start", "picked"), [("en", "zh"), ("zh", "en")])
def test_another_language_keeps_the_page_and_the_key_and_is_kept_itself(app, browser, computer, start, picked):
    settingsfile.write(app.home, {"UI_LANG": start, "AGENT_LANG": start})
    page = browser.open(app)
    p = page.page
    pick(p, "openai")
    p.locator(".mp-page [data-value=key]").click()
    p.locator(KEY).fill("sk-typed-before-0001")
    select = p.locator(".start-language select")
    assert select.get_attribute("aria-label") == words(start, "setup_language.display")
    assert select.locator("option").count() == len(langs.CODES)
    select.select_option(picked)
    p.locator(".chat-start h1", has_text=words(picked, "start_screen.title")).wait_for()
    p.locator(".mp-back", has_text=words(picked, "setup_model.allServices")).wait_for()
    assert p.locator(".mp-page h2").inner_text() == "OpenAI" and p.locator(KEY).input_value() == "sk-typed-before-0001"
    values = settingsfile.values(app.home)
    assert (values["AGENT_LANG"], values["UI_LANG"]) == (picked, picked)
    # And it is there after a restart of the page.
    page.reload()
    assert p.locator(".chat-start h1").inner_text() == words(picked, "start_screen.title")
    assert page.errors == []


@pytest.mark.parametrize("width", [1200, 400])
def test_the_keyboard_walks_a_services_page_in_the_order_it_is_seen(app, browser, computer, width):
    page = browser.open(app, width=width)
    p = page.page
    pick(p, "other")
    stops = p.locator(".mp-page :is(button, input, select, a, summary):visible").evaluate_all(
        "(all) => all.filter((one) => one.tabIndex === 0).map((one) => [one.getBoundingClientRect().top, one.getBoundingClientRect().bottom])")
    assert len(stops) >= 6
    # No stop lies wholly above the one before it.
    assert all(after[1] > before[0] for before, after in pairwise(stops)), stops
    # What a press sends and where is heard with the button.
    about = p.locator(".mp-about")
    assert words("en", "setup_model.keyStays") in about.inner_text()
    assert p.locator(MAIN).get_attribute("aria-describedby") == about.get_attribute("id")
    assert page.errors == []


def test_the_arrows_walk_the_list_from_the_search_and_enter_opens_the_row_under_them(app, browser, computer):
    page = browser.open(app)
    p = page.page
    field = p.locator(".mp-chooser .skm-search-input")
    field.press("ArrowDown")
    assert focused(p, f"{LIST} [data-id={listed(p)[0]}]")
    p.keyboard.press("ArrowDown")
    assert focused(p, f"{LIST} [data-id={listed(p)[1]}]")
    p.keyboard.press("End")
    assert focused(p, f"{LIST} [data-id=other]")
    p.keyboard.press("Enter")
    assert p.locator(".mp-page h2").inner_text() == words("en", "setup_model.services.other.name")
    assert page.errors == []


@pytest.mark.parametrize("width", [1200, 400])
@pytest.mark.parametrize("lang", ["zh", "de", "ru"])
def test_nothing_is_cut_and_the_button_stands_under_the_key(app, browser, computer, lang, width):
    settingsfile.write(app.home, {"UI_LANG": lang, "AGENT_LANG": lang})
    page = browser.open(app, width=width)
    p = page.page
    p.locator(LIST).wait_for()
    cut = "(all) => all.filter((one) => one.scrollWidth > one.clientWidth).map((one) => one.textContent)"
    assert p.locator(f"{ROWS} > span").evaluate_all(cut) == []
    for service in ("openai", "openrouter"):
        pick(p, service)
        assert p.locator(".mp-page :is(button, a):visible").evaluate_all(cut) == []
        p.locator(".mp-back").click()
    pick(p, "deepseek")
    box, main = place(p, ".mp-page .setup-secret"), place(p, MAIN)
    assert main["y"] >= box["y"] + box["height"] and (main["x"], main["width"]) == (box["x"], box["width"])
    assert page.errors == []


def test_in_the_smallest_window_a_connected_model_brings_the_page_to_its_top(app, browser, computer, monkeypatch, key_accepted):
    computer["region"] = "CN"
    served_by_the_model(monkeypatch, app, "zhipu")
    page = browser.open(app, width=400, height=560)
    p = page.page
    pick(p, "zhipu")
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.evaluate("document.querySelector('.chat-empty').scrollTop = 200")
    p.locator(MAIN).click()
    p.locator(BOX).wait_for()
    page.settle()
    assert p.evaluate("document.querySelector('.chat-empty').scrollTop") == 0 and focused(p, BOX)
    assert page.errors == []


def test_a_services_page_leaves_the_character_and_the_heading_where_they_stand(app, browser, computer):
    page = browser.open(app)
    p = page.page
    seen = [".chat-figure", ".chat-start h1"]
    p.locator(LIST).wait_for()
    before = [place(p, one) for one in seen]
    for service in ("deepseek", "openai", "ollama"):
        pick(p, service)
        assert [place(p, one) for one in seen] == before
        p.locator(".mp-back").click()
    # The list ends inside the window, and the figure stays as it scrolls.
    box = place(p, LIST)
    assert box["y"] + box["height"] < p.viewport_size["height"]
    p.locator(f"{LIST} [data-id=other]").scroll_into_view_if_needed()
    assert [place(p, one) for one in seen] == before
    assert page.errors == []


def test_the_language_is_the_first_stop_of_the_keyboard_on_the_start_screen(app, browser, computer):
    page = browser.open(app)
    p = page.page
    p.locator("#side-settings").focus()
    stops = []
    for _ in range(2):
        p.keyboard.press("Tab")
        stops.append(p.evaluate("document.activeElement.className || document.activeElement.parentNode.className"))
    assert stops == ["start-language", "setup-input skm-search-input"]
    assert page.errors == []


def test_where_the_services_could_not_be_read_a_model_connected_since_still_brings_the_box(app, browser, computer):
    page = browser.open(app, settle=False, first=lambda p: p.route("**/api/catalog", lambda route: route.abort()))
    p = page.page
    p.locator(".start-whole", has_text=words("en", "chat.reload")).wait_for()
    # Measured first: the page asks how the model stands on its own time.
    measured(app)
    settingsfile.write(app.home, {"LLM_API_KEY": "sk-harness-model-key", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    p.locator(BOX).wait_for()
    assert page.errors == []


def test_a_new_home_is_mibos_with_no_character_to_choose(app, browser, computer):
    page = browser.open(app)
    p = page.page
    in_front(p)
    assert p.locator(".chat-figure:visible").get_attribute("data-figure") == "mibo"
    assert p.locator("#side-main-name").inner_text() == "Mibo"
    assert p.locator(".chat-start [role=radiogroup]:visible, .chat-start .pa-face:visible").count() == 0
    assert app.get("/api/characters").json()["chosen"] == "mibo" and page.errors == []


@pytest.mark.parametrize("key", ["custom", "bailong"])
def test_a_character_there_already_stands_on_the_start_screen_and_is_connected_for(app, browser, computer, monkeypatch,
                                                                                    key_accepted, key):
    """Signed out of its model, a home keeps its character: a pack, or one's own as its model was drawn."""
    computer["region"] = "CN"
    served_by_the_model(monkeypatch, app, "zhipu")
    if key == "custom":
        characters.own(app.workspace, "Ami", "Quiet.")
        kept(app.workspace.desktop)
        assert app.request("POST", "/api/vrm/face", content=picture((320, 380))).status_code == 200
    else:
        characters.pack(app.home, key)
        app.post("/api/character", {"key": key})
    name = app.get("/api/characters").json()["name"]
    words = (app.home / "persona.txt").read_text(encoding="utf-8")
    page = browser.open(app)
    p = page.page
    drawn = p.locator(".chat-figure:visible img.ready")
    drawn.wait_for()
    figure = place(p, ".chat-figure:visible")
    assert drawn.bounding_box()["width"] == pytest.approx(figure["width"], abs=1)
    assert drawn.bounding_box()["height"] == pytest.approx(figure["height"], abs=1)
    pick(p, "zhipu")
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.locator(MAIN).click()
    p.locator(BOX).wait_for()
    now = app.get("/api/characters").json()
    assert (now["chosen"], now["name"]) == (key, name)
    assert (app.home / "persona.txt").read_text(encoding="utf-8") == words and page.errors == []


def test_a_model_connected_elsewhere_is_noticed_when_the_window_comes_to_the_front(app, browser, computer):
    page = browser.open(app)
    p = page.page
    p.locator(LIST).wait_for()
    assert p.locator("#side-main-sub").inner_text() == words("en", "app.now.noModel")
    # Measured first: the page asks how the model stands on its own time.
    measured(app)
    settingsfile.write(app.home, {"LLM_API_KEY": "sk-harness-model-key", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    p.locator(BOX).wait_for()
    p.wait_for_function("() => document.getElementById('side-main-sub').textContent === ''")
    assert page.errors == []


def test_a_home_with_a_model_opens_on_the_chat_whatever_the_first_run_left(app, browser):
    """A home stopped halfway through the steps an earlier version had, or set up by its settings alone."""
    measured(app)
    assert app.get("/api/look").json()["toured"] is False
    page = browser.open(app)
    page.page.locator(BOX).wait_for()
    assert page.page.locator(".mp-chooser").count() == 0
    page.settle()
    assert app.get("/api/look").json()["toured"] is True
    assert page.errors == []


def test_messages_stay_readable_with_no_model_and_the_box_comes_back_under_them(app, browser, computer, monkeypatch,
                                                                              key_accepted):
    computer["region"] = "CN"
    settingsfile.write(app.home, {"LLM_API_KEY": "sk-harness-model-key", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
    app.model.script(say("Low tide is at dawn."))
    assert app.post("/api/chat", {"text": "When is low tide?"}).status_code == 200
    unconfigured(app)
    served_by_the_model(monkeypatch, app, "zhipu")
    page = browser.open(app)
    p = page.page
    p.locator(".chat-messages .say", has_text="Low tide is at dawn.").wait_for()
    assert p.locator(".chat-off-text").inner_text() == words("en", "start_screen.dockText")
    assert not p.locator(".chat-empty").is_visible() and not p.locator(".start-language").is_visible()
    # The box waits out of sight.
    assert p.locator(".chat-main .chat-input").count() == 1 and not p.locator(".chat-input").is_visible()
    pick(p, "zhipu")
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.locator(MAIN).click()
    box = p.locator(".chat-dock .chat-input")
    box.wait_for()
    assert p.locator(".chat-messages .say", has_text="Low tide is at dawn.").is_visible()
    assert page.errors == []


def test_the_small_chat_leads_to_the_whole_window(app, browser, computer):
    page = browser.open(app, "/compact", bridge=True, width=420, height=560)
    p = page.page
    main = p.locator(".start-whole")
    main.wait_for()
    assert main.inner_text() == words("en", "compact.full")
    assert p.locator(f"{LIST}, .start-language, .chat-hello p:visible, {IDEAS}").count() == 0
    main.click()
    page.settle()
    assert [call[0] for call in page.calls()].count("full") == 1
    assert page.errors == []


@pytest.mark.parametrize(("found", "sentence", "ideas"), [
    ({"tools": "yes"}, "", [0, 1, 2]), ({"tools": "no"}, "modelbar.missing.tools", [1, 3, 4]), ({"tools": "unstable"}, "", [0, 1, 2])])
def test_the_empty_chat_promises_what_the_model_can_do(app, browser, found, sentence, ideas):
    app.post("/api/look/toured")
    measured(app, **found)
    page = browser.open(app)
    p = page.page
    p.locator(BOX).wait_for()
    about = p.locator(".chat-hello p")
    if sentence:
        assert about.inner_text().startswith(words("en", sentence))
    else:
        assert about.is_hidden()
    assert p.locator(ASKED).all_inner_texts() == [words_list("en", "ideas")[n] for n in ideas]
    # A press fills the box and sends nothing.
    p.locator(IDEAS).first.click()
    assert p.locator(BOX).input_value() == words_list("en", "ideas")[ideas[0]] and focused(p, BOX)
    assert app.get("/api/chat/history?chat=main").json()["messages"] == []
    if sentence:
        p.locator(".chat-hello .pa-btn-link").click()
        p.locator(".setup-section-model").wait_for()
    assert page.errors == []


@pytest.mark.parametrize("lang", ["en", "ja", "ru"])
def test_the_greeting_breaks_between_its_sentences(app, browser, lang):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    head = page.page.locator(".chat-empty h1:visible")
    head.wait_for()
    assert head.text_content() in i18n.words("chat", lang)["greet"].values()
    lines = head.locator(".chat-clause").evaluate_all("(all) => all.map((one) => one.getBoundingClientRect().height / parseFloat(getComputedStyle(one).lineHeight))")
    assert lines == [pytest.approx(1, abs=0.1)] * 2
    assert page.errors == []


def test_with_the_permission_mode_off_the_empty_chat_promises_no_work_on_the_computer(app, browser):
    app.post("/api/look/toured")
    measured(app)
    assert app.post("/api/shell", {"mode": "off"}).status_code == 200
    page = browser.open(app)
    p = page.page
    p.locator(BOX).wait_for()
    assert p.locator(".chat-hello p").is_hidden()
    assert p.locator(ASKED).all_inner_texts() == [words_list("en", "ideas")[n] for n in (1, 2, 3)]
    assert page.errors == []


def test_the_window_smokes_presses_connect_a_model_of_ones_own(app, browser, computer, key_accepted):
    """tools/window_smoke.py presses these in the real window in CI; here they are pressed on the page."""
    measured(app)
    page = browser.open(app)
    p = page.page
    p.wait_for_function(f"() => {window_smoke.SHOWN}({json.dumps(window_smoke.START)})")
    for step in window_smoke.connecting(app.model.url, MODEL):
        p.wait_for_function(f"() => {step}")
    p.wait_for_function(f"() => {window_smoke.SHOWN}({json.dumps(window_smoke.BOX)})")
    state = app.get("/api/state").json()
    assert (state["provider"], state["baseUrl"], state["model"]) == ("other", app.model.url, MODEL)
    assert page.errors == []
