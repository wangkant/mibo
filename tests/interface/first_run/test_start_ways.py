"""The services the start screen draws (start.js), as the app tells them for the region this computer is in: what costs
nothing to begin, where a service is not offered and where a key is given; and the window coming forward once the sign-in
in the system's browser is approved."""
from __future__ import annotations

import threading
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from harness import characters
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import openrouter_signin as osr
from mibo.panels import signin
from mibo.skills import characters as packs
from mibo.store import settingsfile, situation

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
# The page's port as the callback address names it; nothing listens on it.
PORT = 18912


STANDING = {"openrouter", "gemini", "groq", "zhipu"}


@pytest.mark.parametrize(("region", "lang", "here"), [
    ("CN", "zh", "CN"), ("CN", "en", "CN"), ("TW", "zh", "TW"), ("US", "zh", "US"), ("RU", "en", "RU"),
    # Where the system names no region, the language's; a browser's Accept-Language counts by its first tag.
    ("", "zh-CN,zh;q=0.9", "CN"), ("", "zh-TW,zh;q=0.9", "TW"), ("", "de", "DE"), ("", "ru", "RU")])
def test_what_is_told_of_a_service_follows_the_region_and_only_without_one_the_language(client, monkeypatch, region, lang, here):
    monkeypatch.setattr(situation, "os_region", lambda: region)
    told = client.get("/api/catalog", headers={**HEADERS, "accept-language": lang}).json()["providers"]
    away = {"openai", "chatgpt", "anthropic", "gemini"} if here in ("CN", "RU") else set()
    assert {row["id"] for row in told if not row["served"]} == away
    # Nothing is called free that cannot be reached; an amount for new accounts is told of the address that gives it.
    assert {row["id"] for row in told if row["free"] == "standing"} == STANDING - away
    assert {row["id"] for row in told if row["free"] == "trial"} == {"ark", "qianfan", "hunyuan"} | ({"moonshot"} if here == "CN" else set())


@pytest.mark.parametrize(("region", "here", "there"), [("CN", "moonshot.cn", "moonshot.ai"), ("US", "moonshot.ai", "moonshot.cn")])
def test_a_service_opens_at_the_address_of_the_persons_region_and_names_the_other(client, monkeypatch, region, here, there):
    monkeypatch.setattr(situation, "os_region", lambda: region)
    kimi = next(row for row in client.get("/api/catalog", headers=HEADERS).json()["providers"] if row["id"] == "moonshot")
    assert kimi["baseUrl"] == f"https://api.{here}/v1"
    (other,) = kimi["elsewhere"]
    assert other["baseUrl"] == f"https://api.{there}/v1" and other["keyUrl"] != kimi["keyUrl"]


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


def test_a_language_chosen_while_the_browser_waits_is_what_the_sign_in_saves(page, workspace, monkeypatch):
    monkeypatch.setattr(osr, "exchange", lambda code, verifier: "sk-or-v1-standin-0123456789")

    def change(**form):
        return page.post("/api/signin/change", headers=HEADERS, json={"form": form, "pageLang": form["lang"]}).json()
    # With nothing waiting there is nothing to change.
    assert change(character="mibo", lang="zh")["state"] == "idle"
    started = page.post("/api/signin/start", headers=HEADERS, json={
        "provider": "openrouter", "pageLang": "en", "form": {"character": "mibo", "lang": "en"}}).json()
    assert change(character="mibo", lang="zh") == {key: started[key] for key in ("state", "error", "url", "provider")}
    state = parse_qs(urlsplit(started["url"]).query)["state"][0]
    back = page.get(signin.CALLBACK_PATH, params={"code": "c", "state": state}, headers={"host": f"localhost:{PORT}"})
    assert back.status_code == 200 and 'lang="zh' in back.text
    saved = workspace.summary()
    assert (saved["configured"], saved["character"], saved["lang"], saved["name"]) == (True, "mibo", "zh", "Mibo")


@pytest.mark.parametrize(("given", "then"), [("", "大小姐"), ("Ada", "Ada")])
def test_a_character_goes_by_its_name_in_the_language_chosen_unless_the_person_named_it(client, workspace, given, then):
    pack = characters.pack(workspace.home)
    client.post("/api/look/lang", headers=HEADERS, json={"lang": "en"})
    assert client.post("/api/character", headers=HEADERS, json={"key": "daxiaojie"}).status_code == 200
    assert workspace.summary()["name"] == "Milady"
    if given:
        settingsfile.write(workspace.home, {"PERSONA_NAME": given})
    assert client.post("/api/look/lang", headers=HEADERS, json={"lang": "zh"}).json() == {"lang": "zh"}
    listed = client.get("/api/characters", headers=HEADERS).json()
    assert (listed["chosen"], listed["name"]) == ("daxiaojie", then)
    if not given:
        # Its words are in that language too.
        assert workspace.persona()["text"].strip() == packs.persona_text(pack, "zh", name=then).strip()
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
