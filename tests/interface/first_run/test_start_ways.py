"""The ways to a first model the start screen draws (start.js), as the app tells them: which one opens for the region
this computer is in, which services stay free, where a key is given, and the window coming forward once the sign-in in
the system's browser is approved."""
from __future__ import annotations

import threading
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.panels import signin
from mibo.store import settingsfile, situation
from mibo.text import i18n

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
# The page's port as the callback address names it; nothing listens on it.
PORT = 18912
KEY_WAY = {"way": "key", "first": "zhipu"}
SIGNIN_WAY = {"way": "signin", "first": "openrouter"}


@pytest.mark.parametrize(("region", "lang", "start"), [
    ("CN", "zh", KEY_WAY), ("CN", "en", KEY_WAY), ("TW", "zh", SIGNIN_WAY), ("US", "zh", SIGNIN_WAY), ("US", "en", SIGNIN_WAY),
    # Where the system names no region, the language's.
    ("", "zh", KEY_WAY), ("", "zh-TW", SIGNIN_WAY), ("", "de", SIGNIN_WAY)])
def test_the_way_opened_first_follows_the_region_and_only_without_one_the_language(client, monkeypatch, region, lang, start):
    monkeypatch.setattr(situation, "os_region", lambda: region)
    told = client.get("/api/catalog", headers={**HEADERS, "accept-language": lang}).json()
    assert told["start"] == start
    # The service is one of those listed, and needs no payment to start.
    first = next(row for row in told["providers"] if row["id"] == start["first"])
    assert first["free"] is True and first["local"] is False


def test_only_a_service_that_stays_free_is_marked_so(client):
    told = client.get("/api/catalog", headers=HEADERS).json()["providers"]
    assert {row["id"] for row in told if row["free"]} == {"openrouter", "gemini", "groq", "zhipu"}
    # Each is one whose own page says so; a voucher or trial tokens are in that list too and do not count.
    assert {key for key, free in sw._FREE.items() if free} > sw.STANDING_FREE


def test_the_key_page_opens_in_the_systems_browser_at_the_services_own_address_only(client, monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)

    def ask(**payload):
        return client.post("/api/signin/keypage", headers=HEADERS, json=payload)
    assert ask(provider="deepseek", url="https://evil.example/").json() == {"opened": True}
    assert opened == [sw.provider_named("deepseek").key_url]
    for wrong in ({}, {"provider": "https://evil.example/"}, {"provider": "ollama"}, {"provider": "other"}):
        assert ask(**wrong).status_code == 400, wrong
    assert len(opened) == 1
    monkeypatch.setattr(signin, "open_browser", lambda url: False)
    assert ask(provider="deepseek").json() == {"opened": False}


@pytest.fixture
def page(workspace, monkeypatch, key_accepted):
    monkeypatch.setattr(signin, "open_browser", lambda url: True)
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}", client=("127.0.0.1", 50000))


def _approved(page) -> int:
    started = page.post("/api/signin/start", headers=HEADERS, json={"provider": "openrouter", "form": {"character": "mibo"}}).json()
    state = parse_qs(urlsplit(started["url"]).query)["state"][0]
    return page.get(signin.CALLBACK_PATH, params={"code": "c", "state": state},
                    headers={"host": f"localhost:{PORT}"}).status_code


def test_a_character_and_a_language_chosen_while_the_browser_waits_are_what_the_sign_in_saves(page, workspace, monkeypatch):
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")

    def change(**form):
        return page.post("/api/signin/change", headers=HEADERS, json={"form": form, "pageLang": form["lang"]}).json()
    # With nothing waiting there is nothing to change.
    assert change(character="claude", lang="zh")["state"] == "idle"
    started = page.post("/api/signin/start", headers=HEADERS, json={
        "provider": "openrouter", "pageLang": "en", "form": {"character": "mibo", "lang": "en"}}).json()
    assert change(character="claude", lang="zh") == {key: started[key] for key in ("state", "error", "url")}
    state = parse_qs(urlsplit(started["url"]).query)["state"][0]
    back = page.get(signin.CALLBACK_PATH, params={"code": "c", "state": state}, headers={"host": f"localhost:{PORT}"})
    assert back.status_code == 200 and 'lang="zh' in back.text
    saved = workspace.summary()
    assert (saved["configured"], saved["character"], saved["lang"]) == (True, "claude", "zh")
    assert saved["name"] == i18n.t("names.characters.claude", "zh")


@pytest.mark.parametrize(("given", "then"), [("", "names.characters.claude"), ("Ada", "")])
def test_a_character_goes_by_its_name_in_the_language_chosen_unless_the_person_named_it(client, workspace, given, then):
    client.post("/api/look/lang", headers=HEADERS, json={"lang": "en"})
    assert client.post("/api/character", headers=HEADERS, json={"key": "claude"}).status_code == 200
    assert workspace.summary()["name"] == i18n.t("names.characters.claude", "en")
    if given:
        settingsfile.write(workspace.home, {"PERSONA_NAME": given})
    assert client.post("/api/look/lang", headers=HEADERS, json={"lang": "zh"}).json() == {"lang": "zh"}
    listed = client.get("/api/characters", headers=HEADERS).json()
    assert (listed["chosen"], listed["name"]) == ("claude", i18n.t(then, "zh") if then else given)
    if not given:
        # Its words are in that language too.
        assert workspace.persona()["text"].strip() == sw.persona_text("claude", name=listed["name"], lang="zh").strip()
    assert workspace.summary()["lang"] == "zh"


def test_an_approved_sign_in_brings_the_apps_window_forward_and_a_failed_one_does_not(page, monkeypatch):
    shown, release = threading.Event(), threading.Event()

    def show():
        # Coming forward may take a while: the browser's tab has its answer without waiting for it.
        release.wait(10)
        shown.set()
    page.app.state.show = show
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")
    assert _approved(page) == 200 and not shown.is_set()
    release.set()
    assert shown.wait(10)

    called = []
    page.app.state.show = lambda: called.append(True)

    def refused(code, verifier):
        raise osr.SignInError("signin_code_rejected")
    monkeypatch.setattr(osr, "exchange", refused)
    before = {thread.name for thread in threading.enumerate()}
    assert _approved(page) == 400
    assert called == [] and "mibo-signed-in" not in {thread.name for thread in threading.enumerate()} - before
