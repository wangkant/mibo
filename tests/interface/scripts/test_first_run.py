"""The start screen (start.js, setup/modelpick.js) as a new person meets it, against the app: the main chat with no
model connected, one way to a model at a time, and the message box that takes its place once a model answers. And the
chat without a model where it is not new: messages kept from before, the small chat beside the pet."""
from __future__ import annotations

import dataclasses
import json
import re
import threading
from itertools import pairwise
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from harness.model import MODEL, say
from harness.page import GUARD_MS, measured
from harness.vrmfile import glb, picture

from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.panels import detect, signin
from mibo.store import settingsfile, situation
from mibo.text import i18n, langs
from tools import window_smoke

pytestmark = pytest.mark.browser

MAIN = ".start-main"
KEY = ".start-block .setup-secret-input"
BOX = ".chat-empty .chat-input"
LINKS = ".start-links .setup-button-link"
IDEAS = ".chat-ideas .chat-idea"
ASKED = ".chat-idea-words > span"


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
    p.locator(MAIN).wait_for()
    assert p.locator(".chat-start h1").inner_text() == words(lang, "start_screen.title")
    assert p.locator(IDEAS).count() == 3 and p.locator(".chat-foot").inner_text() == words(lang, "chat.emptyMain")
    # What becomes of a task is said once one is chosen.
    assert p.locator(".start-tasks").is_hidden()
    p.locator(IDEAS).first.click()
    assert p.locator(".start-tasks").inner_text() == words(lang, "start_screen.tasksHelp")
    # The other ways too, in their own words.
    for n in range(2):
        p.locator(LINKS).nth(n).click()
    assert page.missing_words(lang) == []
    assert page.errors == [] and page.refused == []


def test_one_button_signs_in_and_the_message_box_takes_its_place(app, browser, computer, monkeypatch, key_accepted):
    served_by_the_model(monkeypatch, app, "openrouter")
    opened, shown = [], threading.Event()
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")
    app.app.state.show = shown.set
    page = browser.open(app)
    p = page.page
    main = p.locator(MAIN)
    assert main.inner_text() == words("en", "setup_model.signin")
    # The allowance, where the text goes and where the key stays are read before the press.
    about = p.locator(".start-about:visible").inner_text()
    for key in ("start_screen.signinNote", "setup_model.keyStays"):
        assert words("en", key) in about
    assert app.get("/api/look").json()["toured"] is False
    p.locator(IDEAS).nth(1).click()
    in_front(p)
    main.click()
    p.locator(".start-wait:visible").wait_for()
    assert p.locator(".start-block [role=status]").inner_text() == words("en", "setup_model.signinWaiting")
    assert p.evaluate("document.activeElement.closest('.start-wait') !== null")
    query = parse_qs(urlsplit(opened[0]).query)
    port = urlsplit(app.url).port
    back = httpx.get(f"{app.url}{signin.CALLBACK_PATH}", params={"code": "c", "state": query["state"][0]},
                     headers={"host": f"localhost:{port}"}, trust_env=False)
    assert back.status_code == 200 and shown.wait(10)
    box = p.locator(BOX)
    box.wait_for()
    # The task chosen before waits in the box, unsent, with the caret after it.
    task = words_list("en", "ideas")[1]
    assert box.input_value() == task
    assert p.evaluate("[document.activeElement.selectionStart, document.activeElement.value.length]") == [len(task)] * 2
    told = p.locator(".chat-connected[role=status]")
    told.filter(has_text=re.compile("OpenRouter")).wait_for()
    # Said beside the character, which goes on standing on the box.
    figure, line = place(p, ".chat-figure:visible"), place(p, ".chat-connected")
    assert abs(figure["y"] + figure["height"] - place(p, ".chat-composer:visible")["y"]) < 12
    assert line["x"] + line["width"] <= figure["x"]
    assert p.locator(".start-block, .start-faces, .start-language").count() == 0
    assert p.locator(".chat-hello h1").inner_text() != words("en", "start_screen.title")
    assert app.get("/api/chat/history?chat=main").json()["messages"] == []
    assert app.get("/api/look").json()["toured"] is True
    values = settingsfile.values(app.home)
    assert (values["PERSONA_NAME"], values["AGENT_LANG"]) == ("Mibo", "en")
    # The line goes with the first message.
    app.model.script(say("Here is the news."))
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
    p.locator(MAIN).click()
    failed = p.locator(".start-block .setup-error[role=alert]:visible")
    failed.wait_for()
    assert failed.inner_text() == words("en", "setup_model.errors.signin_unreachable")
    assert focused(p, MAIN) and p.locator(MAIN).inner_text() == words("en", "setup_model.signin")
    # Another way leaves the failure behind.
    p.locator(LINKS).first.click()
    assert failed.count() == 0
    assert page.errors == []


def test_another_way_chosen_while_the_browser_waits_gives_the_sign_in_up(app, browser, computer, monkeypatch):
    monkeypatch.setattr(signin, "open_browser", lambda url: True)
    page = browser.open(app)
    p = page.page
    in_front(p)
    p.locator(MAIN).click()
    p.locator(".start-wait:visible").wait_for()
    assert app.get("/api/signin").json()["state"] == "waiting"
    p.locator(LINKS, has_text=words("en", "start_screen.wayKey")).click()
    page.settle()
    assert app.get("/api/signin").json()["state"] == "idle"
    assert p.locator(KEY).is_visible() and p.evaluate("document.activeElement.getAttribute('role')") == "radio"
    # Back again, Cancel leaves the button and the focus on it.
    p.locator(LINKS, has_text=words("en", "setup_model.signin")).click()
    p.locator(MAIN).click()
    p.locator(".start-wait .setup-button").click()
    p.locator(MAIN).wait_for()
    page.settle()
    assert focused(p, MAIN)
    assert page.errors == []


def test_a_character_and_a_language_chosen_while_the_browser_waits_are_kept(app, browser, computer, monkeypatch, key_accepted):
    served_by_the_model(monkeypatch, app, "openrouter")
    opened = []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")
    page = browser.open(app)
    p = page.page
    in_front(p)
    p.locator(MAIN).click()
    p.locator(".start-wait:visible").wait_for()
    p.locator(".start-face[data-key=claude]").click()
    p.locator(".start-face[data-key=claude][aria-checked=true][aria-busy=false]").wait_for()
    p.locator(".start-language select").select_option("zh")
    p.locator(".chat-start h1", has_text=words("zh", "start_screen.title")).wait_for()
    p.locator(".start-wait:visible").wait_for()
    page.settle()
    state = parse_qs(urlsplit(opened[0]).query)["state"][0]
    assert httpx.get(f"{app.url}{signin.CALLBACK_PATH}", params={"code": "c", "state": state},
                     headers={"host": f"localhost:{urlsplit(app.url).port}"}, trust_env=False).status_code == 200
    p.locator(BOX).wait_for()
    values = settingsfile.values(app.home)
    assert (values["AGENT_LANG"], values["PERSONA_NAME"]) == ("zh", i18n.t("names.characters.claude", "zh"))
    assert app.get("/api/characters").json()["chosen"] == "claude"
    assert page.errors == []


def test_a_face_pressed_while_the_page_takes_in_the_last_one_is_put_on_too(app, browser, computer):
    page = browser.open(app)
    p = page.page
    held = []

    def answer(route) -> None:
        # The state asked for once the first is on is held, and the second face pressed meanwhile.
        if held or app.get("/api/characters").json()["chosen"] != "claude":
            route.continue_()
            return
        held.append(route)

    p.route("**/api/state*", answer)
    p.locator(".start-face[data-key=claude]").click()
    while not held:
        p.wait_for_timeout(20)
    p.locator(".start-face[data-key=chatgpt]").click()
    held[0].continue_()
    p.locator(".start-face[data-key=chatgpt][aria-checked=true][aria-busy=false]").wait_for()
    page.settle()
    assert app.get("/api/characters").json()["chosen"] == "chatgpt" and page.errors == []


def test_a_model_is_connected_for_the_character_still_being_put_on(app, browser, computer):
    computer["region"] = "CN"
    page = browser.open(app)
    p = page.page
    held, sent = [], []
    p.route("**/api/character", lambda route: held.append(route))
    p.route("**/api/config", lambda route: (sent.append(route.request.post_data_json),
                                            route.fulfill(status=400, json={"error": "model_unreachable"})))
    p.locator(".start-face[data-key=claude]").click()
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.locator(MAIN).click()
    p.locator(".start-block .mp-error:visible").wait_for()
    assert sent[0]["character"] == "claude" and "name" not in sent[0]
    held.pop().continue_()
    page.settle()
    assert page.errors == []


def test_with_no_key_the_button_leads_to_where_one_is_given_and_with_one_it_connects(app, browser, computer, monkeypatch,
                                                                                    key_accepted):
    """Mainland China: the key way, on the service there that stays free."""
    computer["region"] = "CN"
    # No language for the character yet: it takes the one of the screens as it is connected.
    settingsfile.write(app.home, {"UI_LANG": "zh", "AGENT_LANG": ""})
    served_by_the_model(monkeypatch, app, "zhipu")
    opened, posted = [], []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    page = browser.open(app)
    p = page.page
    p.on("request", lambda r: posted.append(r.url) if r.url.endswith("/api/config") else None)
    main, key = p.locator(MAIN), p.locator(KEY)
    chosen = p.locator(".mp-tile[aria-checked=true]")
    assert chosen.get_attribute("data-id") == "zhipu" and words("zh", "setup_model.free") in chosen.inner_text()
    assert p.locator(".mp-tile[role=radio]").count() == 5
    assert main.inner_text() == words("zh", "setup_model.getKey")
    main.click()
    page.settle()
    assert opened == [sw.provider_named("zhipu").key_url] and focused(p, KEY)
    assert posted == []
    # Enter with nothing typed says so, tied to the field.
    key.press("Enter")
    error = p.locator(".start-block .setup-error[role=alert]:visible")
    assert error.inner_text() == words("zh", "setup_model.errors.key_required")
    assert key.get_attribute("aria-invalid") == "true" and error.get_attribute("id") in key.get_attribute("aria-describedby")
    key.fill("sk-first-run-typed-key-0001")
    assert main.inner_text() == words("zh", "setup_model.connect") and error.count() == 0
    assert posted == []
    main.click()
    p.locator(BOX).wait_for()
    p.locator(".chat-connected", has_text="已连接智谱 GLM。").wait_for()
    assert len(posted) == 1 and app.get("/api/state").json()["provider"] == "zhipu"
    values = settingsfile.values(app.home)
    assert (values["AGENT_LANG"], values["PERSONA_NAME"]) == ("zh", "Mibo")
    assert page.errors == [] and page.refused == []


def test_where_no_browser_opens_the_key_page_is_a_link(app, browser, computer, monkeypatch):
    computer["region"] = "CN"
    monkeypatch.setattr(signin, "open_browser", lambda url: False)
    page = browser.open(app)
    p = page.page
    link = p.locator(".start-block .setup-label-row .setup-link")
    assert link.is_hidden()
    p.locator(MAIN).click()
    link.wait_for()
    assert link.get_attribute("href") == sw.provider_named("zhipu").key_url
    assert page.errors == []


def test_the_services_are_walked_with_the_arrow_keys_and_the_rest_open_in_place(app, browser, computer):
    page = browser.open(app)
    p = page.page
    in_front(p)
    p.locator(LINKS, has_text=words("en", "start_screen.wayKey")).click()
    first = p.evaluate("document.activeElement.dataset.id")
    assert first == "openrouter"
    p.keyboard.press("ArrowRight")
    second = p.evaluate("document.activeElement.dataset.id")
    assert second != first and p.locator(".mp-tile[aria-checked=true]").get_attribute("data-id") == second
    p.keyboard.press("ArrowLeft")
    p.keyboard.press("ArrowLeft")
    assert p.evaluate("document.activeElement.dataset.id") == p.locator(".mp-tile[role=radio]").last.get_attribute("data-id")
    assert p.locator(".mp-tile[role=radio][tabindex='0']").count() == 1
    more = p.locator(".mp-tile-more")
    more.click()
    assert more.get_attribute("aria-expanded") == "true" and focused(p, ".mp-tile-more")
    ids = p.locator(".mp-tile[role=radio]").evaluate_all("(all) => all.map((one) => one.dataset.id)")
    assert set(ids) == {spec.key for spec in sw.PROVIDERS if spec.needs_key}
    # One's own address: its fields in sight, and nowhere to get a key from.
    p.locator(".mp-tile[data-id=other]").click()
    assert p.locator(".mp-open input:visible").count() == 2
    assert p.locator(MAIN).inner_text() == words("en", "setup_model.connect")
    assert page.errors == []


def test_a_model_running_on_this_computer_comes_first_and_needs_nothing_typed(app, browser, computer, key_accepted):
    computer["local"] = [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": app.model.url,
                          "models": ["other-model", MODEL]}]
    measured(app)
    page = browser.open(app)
    p = page.page
    main = p.locator(MAIN)
    main.filter(has_text="other-model").wait_for()
    p.locator(".start-block select").select_option(MODEL)
    assert main.inner_text() == words("en", "start_screen.useLocal", model=MODEL, name="Ollama")
    assert p.locator(".start-block .start-line").inner_text() == words("en", "setup_model.localRunning", name="Ollama")
    main.click()
    p.locator(BOX).wait_for()
    state = app.get("/api/state").json()
    assert (state["model"], state["baseUrl"]) == (MODEL, app.model.url)
    assert page.errors == []


def test_what_is_found_late_changes_nothing_the_person_has_begun(app, browser, computer):
    computer["local"] = [{"id": "ollama", "name": "Ollama", "provider": "ollama", "baseUrl": "http://localhost:11434/v1",
                          "models": ["qwen3"]}]
    page = browser.open(app, settle=False)
    p = page.page
    held = []
    p.route("**/api/detect", lambda route: held.append(route))
    p.reload()
    p.locator(LINKS, has_text=words("en", "start_screen.wayKey")).click()
    p.locator(KEY).fill("sk-being-typed-0001")
    # Its field left, too: what counts is that something was begun.
    p.evaluate("document.activeElement.blur()")
    assert held
    held.pop().continue_()
    page.settle()
    assert p.locator(KEY).input_value() == "sk-being-typed-0001"
    assert p.locator(MAIN).inner_text() == words("en", "setup_model.connect")
    # It is there when asked for.
    p.locator(LINKS, has_text=words("en", "start_screen.wayLocal")).click()
    assert "qwen3" in p.locator(MAIN).inner_text()
    assert page.errors == []


@pytest.mark.parametrize("whole", [False, True])
def test_what_is_typed_goes_on_as_the_chat_comes_under_it(app, browser, computer, whole):
    """The chat read late, on a slow computer: the way to a model, or the message box, comes to its place meanwhile."""
    if whole:
        settingsfile.write(app.home, {"LLM_API_KEY": "sk-test-0001", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
        measured(app)
    page = browser.open(app)
    p = page.page
    late = []
    p.route("**/api/chat/history*", lambda route: late.append(route) if not late else route.continue_())
    p.reload()
    if not whole:
        p.locator(LINKS, has_text=words("en", "start_screen.wayKey")).click()
    field = p.locator(".chat-input:visible" if whole else KEY)
    field.click()
    p.keyboard.type("sk-being")
    p.wait_for_function("() => !document.querySelector('.chat-empty')?.checkVisibility()")
    late[0].continue_()
    p.locator(".chat-empty").wait_for()
    p.keyboard.type("-typed")
    assert p.locator(BOX if whole else KEY).input_value() == "sk-being-typed" and page.errors == []


def test_with_no_local_program_each_is_named_and_looked_for_again(app, browser, computer):
    page = browser.open(app)
    p = page.page
    p.locator(LINKS, has_text=words("en", "start_screen.wayLocal")).click()
    rows = p.locator(".start-program")
    assert [rows.nth(n).locator("a").get_attribute("href") for n in range(rows.count())] == [
        "https://ollama.com/download", "https://lmstudio.ai/download"]
    main = p.locator(MAIN)
    assert main.inner_text() == words("en", "setup_model.localRetry")
    computer["local"] = [{"id": "lmstudio", "name": "LM Studio", "provider": "lmstudio", "baseUrl": "http://localhost:1234/v1",
                          "models": ["qwen/qwen3-8b"]}]
    main.click()
    main.filter(has_text="qwen/qwen3-8b").wait_for()
    assert rows.count() == 0 or not rows.first.is_visible()
    assert page.errors == []


def test_a_key_in_the_environment_is_offered_beside_the_way_and_never_taken_unasked(app, browser, computer, monkeypatch,
                                                                                  key_accepted):
    secret = "sk-environment-key-0123456789"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    computer["keys"] = [{"variable": "OPENAI_API_KEY", "provider": "openai"}]
    served_by_the_model(monkeypatch, app, "openai")
    page = browser.open(app)
    p = page.page
    assert p.locator(MAIN).inner_text() == words("en", "setup_model.signin")
    # The first of the lines, with where it leads right under it.
    offer = p.locator(LINKS).first
    assert offer.inner_text() == words("en", "start_screen.useEnv", variable="OPENAI_API_KEY")
    assert "127.0.0.1" in p.locator(".start-env").inner_text()
    offer.click()
    p.locator(BOX).wait_for()
    assert app.get("/api/state").json()["provider"] == "openai" and secret not in p.content()
    assert page.errors == []


def test_a_refused_key_of_the_environment_is_said_over_the_button_and_not_under_another_services_field(app, browser, computer):
    computer.update(region="CN", keys=[{"variable": "OPENAI_API_KEY", "provider": "openai"}])
    page = browser.open(app)
    p = page.page
    p.route("**/api/config", lambda route: route.fulfill(status=400, json={"error": "key_rejected"}))
    p.locator(LINKS).first.click()
    refused = p.locator(".start-block .setup-error[role=alert]:visible")
    refused.wait_for()
    assert refused.inner_text() == words("en", "setup_model.errors.key_rejected")
    assert p.locator(".start-block .mp-error:visible").count() == 1 and p.locator(KEY).get_attribute("aria-invalid") != "true"
    # One's own key refused is said at its field.
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.locator(MAIN).click()
    p.wait_for_function("(s) => document.querySelector(s).getAttribute('aria-invalid') === 'true'", arg=KEY)
    assert p.locator(".start-block .mp-error:visible").count() == 0 and focused(p, KEY)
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
def test_another_language_keeps_the_way_the_key_and_the_task_and_is_kept_itself(app, browser, computer, start, picked):
    settingsfile.write(app.home, {"UI_LANG": start, "AGENT_LANG": start})
    page = browser.open(app)
    p = page.page
    p.locator(LINKS, has_text=words(start, "start_screen.wayKey")).click()
    p.locator(".mp-tile[data-id=deepseek]").click()
    p.locator(KEY).fill("sk-typed-before-0001")
    p.locator(IDEAS).nth(2).click()
    select = p.locator(".start-language select")
    assert select.get_attribute("aria-label") == words(start, "setup_language.display")
    assert select.locator("option").count() == len(langs.CODES)
    select.select_option(picked)
    p.locator(".chat-start h1", has_text=words(picked, "start_screen.title")).wait_for()
    p.locator(LINKS, has_text=words(picked, "setup_model.signin")).wait_for()
    assert p.locator(KEY).input_value() == "sk-typed-before-0001"
    assert p.locator(".mp-tile[aria-checked=true]").get_attribute("data-id") == "deepseek"
    idea = p.locator(IDEAS).nth(2)
    assert idea.get_attribute("aria-pressed") == "true" and idea.locator(ASKED).inner_text() == words_list(picked, "ideas")[2]
    assert p.locator(".chat-input").input_value() == words_list(picked, "ideas")[2]
    line = re.split(r"[:：]", i18n.t("catalog.characters.mibo", picked), maxsplit=1)[-1].strip()
    assert line in p.locator(".start-face").first.get_attribute("aria-label")
    values = settingsfile.values(app.home)
    assert (values["AGENT_LANG"], values["UI_LANG"]) == (picked, picked)
    # And it is there after a restart of the page.
    page.reload()
    assert p.locator(".chat-start h1").inner_text() == words(picked, "start_screen.title")
    assert page.errors == []


@pytest.mark.parametrize("width", [1200, 400])
@pytest.mark.parametrize("opened", ["advanced", "other"])
def test_the_keyboard_walks_the_key_way_in_the_order_it_is_seen(app, browser, computer, opened, width):
    computer["region"] = "CN"
    page = browser.open(app, width=width)
    p = page.page
    p.locator(MAIN).wait_for()
    if opened == "advanced":
        p.locator(".start-advanced").click()
    else:
        p.locator(".mp-tile-more").click()
        p.locator(".mp-tile[data-id=other]").click()
    stops = p.locator(".start-block :is(button, input, a):visible").evaluate_all(
        "(all) => all.filter((one) => one.tabIndex === 0).map((one) => [one.getBoundingClientRect().top, one.getBoundingClientRect().bottom])")
    assert len(stops) >= 8
    # No stop lies wholly above the one before it.
    assert all(after[1] > before[0] for before, after in pairwise(stops)), stops
    # What a press sends and where is heard with the button.
    about = p.locator(".start-about")
    assert words("en", "setup_model.keyStays") in about.inner_text()
    assert p.locator(MAIN).get_attribute("aria-describedby") == about.get_attribute("id")
    assert page.errors == []


# Pairs of a tile's mark, name and word that lie over one another.
COVERED = """(tiles) => tiles.flatMap((tile) => {
  const parts = [...tile.querySelectorAll(".mp-mark, .mp-tile-name, .mp-tile-sub, .mp-tile-tick")].map((one) => one.getBoundingClientRect());
  return parts.flatMap((a, i) => parts.slice(i + 1).filter((b) =>
    Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1)
    .map(() => tile.textContent));
})"""


@pytest.mark.parametrize("width", [1200, 400])
@pytest.mark.parametrize("lang", ["zh", "de", "ru"])
def test_every_service_is_readable_and_the_button_stands_level_with_the_key(app, browser, computer, lang, width):
    computer["region"] = "CN"
    settingsfile.write(app.home, {"UI_LANG": lang, "AGENT_LANG": lang})
    page = browser.open(app, width=width)
    p = page.page
    p.locator(".mp-tile-more").click()
    tiles = p.locator(".mp-tile[role=radio]")
    assert tiles.locator(".mp-tile-sub").count() == len(sw.STANDING_FREE)
    assert tiles.evaluate_all(COVERED) == []
    assert tiles.evaluate_all("(all) => all.filter((one) => one.scrollWidth > one.clientWidth).map((one) => one.textContent)") == []
    # The one chosen is told by more than its colour.
    assert p.locator(".mp-tile-tick:visible").count() == 1
    box, main = place(p, ".start-block .setup-secret"), place(p, MAIN)
    if width == 1200:
        assert abs(box["y"] - main["y"]) < 1 and abs(box["height"] - main["height"]) < 1
    else:
        assert main["y"] >= box["y"] + box["height"]
    assert page.errors == []


# Lines of a chosen task's words that its tick lies over.
UNDER_THE_TICK = """(idea) => {
  const tick = idea.querySelector(".chat-idea-tick").getBoundingClientRect(), words = document.createRange();
  return ["strong", "span"].flatMap((one) => {
    words.selectNodeContents(idea.querySelector(`.chat-idea-words > ${one}`));
    return [...words.getClientRects()];
  }).filter((line) => Math.min(line.right, tick.right) - Math.max(line.left, tick.left) > 1 &&
    Math.min(line.bottom, tick.bottom) - Math.max(line.top, tick.top) > 1).length;
}"""


@pytest.mark.parametrize("width", [1200, 400])
def test_the_tick_of_a_chosen_task_lies_clear_of_its_words(app, browser, computer, width):
    for lang in langs.CODES:
        settingsfile.write(app.home, {"UI_LANG": lang, "AGENT_LANG": lang})
        page = browser.open(app, width=width)
        ideas = page.page.locator(IDEAS)
        for one in range(3):
            ideas.nth(one).click()
            ideas.nth(one).locator(".chat-idea-tick").wait_for()
            assert ideas.nth(one).evaluate(UNDER_THE_TICK) == 0, (lang, one)
        assert page.errors == []


def test_in_the_smallest_window_a_connected_model_brings_the_page_to_its_top(app, browser, computer, monkeypatch, key_accepted):
    computer["region"] = "CN"
    served_by_the_model(monkeypatch, app, "zhipu")
    page = browser.open(app, width=400, height=560)
    p = page.page
    p.locator(IDEAS).last.click()
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.evaluate("document.querySelector('.chat-empty').scrollTop = 200")
    p.locator(MAIN).click()
    p.locator(BOX).wait_for()
    page.settle()
    assert p.evaluate("document.querySelector('.chat-empty').scrollTop") == 0 and focused(p, BOX)
    assert page.errors == []


def test_a_press_on_a_first_task_moves_nothing(app, browser, computer):
    page = browser.open(app)
    p = page.page
    seen = [MAIN, IDEAS, ".chat-start h1"]
    before = [place(p, one) for one in seen]
    p.locator(IDEAS).first.click()
    p.locator(".start-tasks:visible").wait_for()
    assert [place(p, one) for one in seen] == before
    assert page.errors == []


def test_the_language_is_the_first_stop_of_the_keyboard_on_the_start_screen(app, browser, computer):
    page = browser.open(app)
    p = page.page
    p.locator("#side-settings").focus()
    stops = []
    for _ in range(4):
        p.keyboard.press("Tab")
        stops.append(p.evaluate("document.activeElement.className || document.activeElement.parentNode.className"))
    assert stops == ["start-language", "start-face", "start-face start-own", "setup-button setup-button-primary start-main"]
    assert page.errors == []


def test_where_the_services_could_not_be_read_a_model_connected_since_still_brings_the_box(app, browser, computer):
    page = browser.open(app, settle=False)
    p = page.page
    p.route("**/api/catalog", lambda route: route.abort())
    p.reload()
    p.locator(MAIN, has_text=words("en", "chat.reload")).wait_for()
    # Measured first: the page asks how the model stands on its own time.
    measured(app)
    settingsfile.write(app.home, {"LLM_API_KEY": "sk-harness-model-key", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    p.locator(BOX).wait_for()
    assert page.errors == []


def test_a_press_on_a_face_puts_the_character_on_whole(app, browser, computer):
    page = browser.open(app)
    p = page.page
    in_front(p)
    faces = p.locator(".start-figures [role=radio]")
    assert faces.count() == 4 and p.locator(".start-face[aria-checked=true]").get_attribute("data-key") == "mibo"
    faces.nth(3).click()
    p.locator(".start-face[data-key=claude][aria-checked=true][aria-busy=false]").wait_for()
    page.settle()
    name = i18n.t("names.characters.claude", "en")
    assert p.locator("#side-main-name").inner_text() == name
    assert p.locator(".chat-figure:visible").get_attribute("data-figure") == "claude"
    listed = app.get("/api/characters").json()
    assert (listed["chosen"], listed["figure"], listed["name"]) == ("claude", "claude", name)
    # The arrow keys walk the faces and put each on, the last one pressed for good.
    p.keyboard.press("ArrowRight")
    p.keyboard.press("ArrowRight")
    p.locator(".start-face[data-key=chatgpt][aria-checked=true][aria-busy=false]").wait_for()
    page.settle()
    assert app.get("/api/characters").json()["chosen"] == "chatgpt" and focused(p, ".start-face[data-key=chatgpt]")
    # A character of one's own is made in Settings.
    p.locator(".start-own").click()
    p.locator(".setup-section-character").wait_for()
    assert page.errors == []


def test_ones_own_character_stands_there_as_its_model_was_drawn(app, browser, computer):
    assert app.request("POST", "/api/vrm", content=glb()).status_code == 200
    assert app.request("POST", "/api/vrm/face", content=picture((320, 380))).status_code == 200
    app.post("/api/character", {"key": "custom", "name": "Ami", "about": "Quiet."})
    page = browser.open(app)
    p = page.page
    drawn = p.locator(".chat-figure:visible img.ready")
    drawn.wait_for()
    # The one frame of its still, whole, on the box.
    figure = place(p, ".chat-figure:visible")
    assert drawn.bounding_box()["width"] == pytest.approx(figure["width"], abs=1)
    assert drawn.bounding_box()["height"] == pytest.approx(figure["height"], abs=1)
    assert p.locator(".start-face[aria-checked=true]").get_attribute("aria-label").startswith("Ami")
    assert page.errors == []


def test_a_character_chosen_before_the_language_goes_by_its_name_in_that_language(app, browser, computer, monkeypatch,
                                                                                 key_accepted):
    computer["region"] = "CN"
    served_by_the_model(monkeypatch, app, "zhipu")
    page = browser.open(app)
    p = page.page
    p.locator(".start-face[data-key=claude]").click()
    p.locator(".start-face[data-key=claude][aria-checked=true][aria-busy=false]").wait_for()
    p.locator(".start-language select").select_option("zh")
    name = i18n.t("names.characters.claude", "zh")
    p.locator("#side-main-name", has_text=name).wait_for()
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.locator(MAIN).click()
    p.locator(BOX).wait_for()
    assert settingsfile.values(app.home)["PERSONA_NAME"] == name
    assert page.errors == []


def test_a_model_connected_elsewhere_is_noticed_when_the_window_comes_to_the_front(app, browser, computer):
    page = browser.open(app)
    p = page.page
    p.locator(MAIN).wait_for()
    assert p.locator("#side-main-sub").inner_text() == words("en", "app.now.noModel")
    # Measured first: the page asks how the model stands on its own time.
    measured(app)
    settingsfile.write(app.home, {"LLM_API_KEY": "sk-harness-model-key", "LLM_BASE_URL": app.model.url, "LLM_MODEL": MODEL})
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    p.locator(BOX).wait_for()
    p.locator("#side-main-sub", has_text=words("en", "app.now.home")).wait_for()
    assert page.errors == []


def test_a_home_with_a_model_opens_on_the_chat_whatever_the_first_run_left(app, browser):
    """A home stopped halfway through the steps an earlier version had, or set up by its settings alone."""
    measured(app)
    assert app.get("/api/look").json()["toured"] is False
    page = browser.open(app)
    page.page.locator(BOX).wait_for()
    assert page.page.locator(".start-block").count() == 0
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
    # The box waits out of sight and still takes what is put in it from outside.
    assert p.locator(".chat-main .chat-input").count() == 1 and not p.locator(".chat-input").is_visible()
    p.evaluate("window.paAsk('about this page')")
    p.locator(KEY).fill("sk-first-run-typed-key-0001")
    p.locator(MAIN).click()
    box = p.locator(".chat-dock .chat-input")
    box.wait_for()
    assert box.input_value() == "about this page"
    assert p.locator(".chat-messages .say", has_text="Low tide is at dawn.").is_visible()
    assert page.errors == []


def test_the_small_chat_leads_to_the_whole_window(app, browser, computer):
    page = browser.open(app, "/compact", bridge=True, width=420, height=560)
    p = page.page
    main = p.locator(MAIN)
    main.wait_for()
    assert main.inner_text() == words("en", "compact.full")
    assert p.locator(".chat-hello p").inner_text() == words("en", "start_screen.text", name="Mibo")
    assert p.locator(f"{KEY}, .start-faces, .start-language, {IDEAS}").count() == 0
    main.click()
    page.settle()
    assert [call[0] for call in page.calls()].count("full") == 1
    assert page.errors == []


@pytest.mark.parametrize(("found", "sentence", "ideas"), [
    ({"tools": "yes"}, "", [0, 1, 2]), ({"tools": "no"}, "noTools", [1]), ({"tools": "unstable"}, "", [0, 1, 2])])
def test_the_empty_chat_promises_what_the_model_can_do(app, browser, found, sentence, ideas):
    app.post("/api/look/toured")
    measured(app, **found)
    page = browser.open(app)
    p = page.page
    p.locator(BOX).wait_for()
    about, foot = p.locator(".chat-hello p"), p.locator(".chat-foot")
    if sentence:
        assert about.inner_text().startswith(words("en", f"chat.{sentence}")) and foot.is_hidden()
    else:
        assert about.is_hidden() and foot.inner_text() == words("en", "chat.emptyMain")
    assert p.locator(f"{IDEAS} {ASKED}").all_inner_texts() == [words_list("en", "ideas")[n] for n in ideas]
    assert p.locator(f"{IDEAS} strong").all_inner_texts() == [words_list("en", "ideaNames")[n] for n in ideas]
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
    assert p.locator(".chat-hello p").is_hidden() and p.locator(".chat-foot").is_hidden()
    assert p.locator(IDEAS).count() == 2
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
