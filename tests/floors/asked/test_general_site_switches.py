"""The general switches for signed-in sites (web/signin.py GENERAL) widen nothing on a guarded site: background
browsing of its feed and automatic sign-in reach only the content platforms the app knows, never a mailbox's hint or
a bank's, a payment service's or an account site among them, and every site keeps the person's own choices for it.
Turning a general switch on comes only from the app's own page, and from the character only on their yes. A site the
person turned off for tasks, or that a Never allow row names, is never gone to or acted on, however it is reached."""
from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo import acting, cardwait, signedread, welcome
from mibo import setup_wizard as sw
from mibo.panels.browser import Operating
from mibo.rules import Rules
from mibo.web import gate, operate, signin

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
BANK = "https://www.icbc.com.cn/"
MAIL = "https://mail.google.com/mail/u/0/"
VIDEO = "https://www.douyin.com/"


def test_a_guarded_site_takes_neither_background_browsing_nor_automatic_sign_in_from_a_general_switch(tmp_path):
    desktop = tmp_path / "runtime" / "desktop"
    for url in (BANK, MAIL, VIDEO):
        signin.became(desktop, url, "signin")
    for name in signin.GENERAL:
        signin.set_general(desktop, name, True)
    assert [signin.background(desktop, url) for url in (BANK, MAIL, VIDEO)] == [False, False, True]
    assert [signin.auto(desktop, url) for url in (BANK, MAIL, VIDEO)] == ["", "", "always"]
    assert set(signedread.feeds_on(tmp_path / "runtime")) == {"douyin.com"}
    # Reading while they browse it and during a task are as they were for every site; the person's own choice for
    # a guarded site holds as it did.
    assert all(signin.chose(desktop, url, "task") for url in (BANK, MAIL, VIDEO))
    signin.change(desktop, signin.key(BANK), lambda entry: entry.update(auto="always"))
    assert signin.auto(desktop, BANK) == "always"


def test_the_general_switches_reach_only_the_content_platforms_the_app_knows(tmp_path):
    desktop = tmp_path / "runtime" / "desktop"
    platforms = ("https://www.bilibili.com/", "https://x.com/home")
    # Banks, payment and mail the guarded names never listed, a shop, and QQ Mail, whose qq.com is also a platform's.
    others = ("https://www.bankofamerica.com/", "https://www.capitalone.com/", "https://wise.com/", "https://cash.app/",
              "https://www.fastmail.com/", "https://www.aol.com/", "https://shop.example.net/", "https://mail.qq.com/")
    for url in (*platforms, *others):
        signin.became(desktop, url, "signin")
    for name in signin.GENERAL:
        signin.set_general(desktop, name, True)
    assert [signin.background(desktop, url) for url in platforms] == [True, True]
    assert [signin.auto(desktop, url) for url in platforms] == ["always", "always"]
    # Any other site keeps what it had before the general switches: no background browsing but by its own choice,
    # and the sign-in card that asks.
    assert not any(signin.background(desktop, url) for url in others)
    assert [signin.auto(desktop, url) for url in others] == [""] * len(others)
    assert set(signedread.feeds_on(tmp_path / "runtime")) == {"bilibili.com", "x.com"}


def test_the_character_turns_general_background_browsing_or_automatic_sign_in_on_only_on_their_yes(
        tmp_path, monkeypatch):
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    asked = []

    async def no(self, card, conversation, what, ended=None, *, yes=True, no=False, risk="act", typed=True):
        asked.append(risk)
        return False

    monkeypatch.setattr(cardwait.Card, "ask", no)
    said = []
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": said[-1], "at": 0}])
    workspace = welcome.Workspace(tmp_path / "home")
    try:
        client = TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace), base_url="http://127.0.0.1")

        def change(item: str, value: str) -> str:
            return client.post("/api/settings", headers=HEADERS, json={
                "conversation": "main", "do": "change", "item": item, "value": value}).json()["status"]

        # A message that names the switch, even to forbid it, is no yes.
        for name, words in (("auto", "千万别给我开自动登录"), ("background", "后台浏览以推荐内容这个功能是干嘛的")):  # copy: voice
            said.append(words)
            assert change(f"connect/sites-{name}", "on") == "declined"
        assert asked == ["widen", "widen"] and signin.general(workspace.home / "runtime" / "desktop") == signin.GENERAL
        # The other switches still go on their words, and turning one off needs nothing.
        said.append("把任务中读取关掉，再打开")  # copy: voice
        assert change("connect/sites-task", "off") == change("connect/sites-task", "on") == "changed"
        assert len(asked) == 2
    finally:
        workspace.close()


def test_a_general_switch_is_turned_on_only_from_the_apps_own_page(tmp_path, monkeypatch):
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    workspace = welcome.Workspace(tmp_path / "home")
    try:
        app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
        app.state.window = SimpleNamespace(pane=None, is_own_page=lambda key: False)
        client = TestClient(app, base_url="http://127.0.0.1")
        for name in signin.GENERAL:
            refused = client.post("/api/signins/general", headers=HEADERS, json={"name": name, "on": True})
            assert refused.json()["error"] == "signin_window"
        assert signin.general(workspace.home / "runtime" / "desktop") == signin.GENERAL
        # Off narrows: it needs no more than this computer.
        taken = client.post("/api/signins/general", headers=HEADERS, json={"name": "here", "on": False}).json()
        assert taken["general"]["here"] is False
    finally:
        workspace.close()


def shut(desktop, url: str, how: str) -> None:
    """The site of `url` closed to the character: its "task" choice off (Settings › Connections), or a Never allow row."""
    if how == "task":
        signin.change(desktop, signin.key(url), lambda entry: entry.update(task=False))
    else:
        Rules(desktop).put({"kind": "site", "key": gate.site_of(url), "decision": "deny", "by": "settings"})


class Sites(BaseHTTPRequestHandler):
    """A page on 127.0.0.1 with a link to the other site, localhost; every request either receives."""
    got: ClassVar[list] = []
    away: ClassVar[str] = ""

    def do_GET(self):
        Sites.got.append((self.headers.get("Host", ""), self.path))
        raw = f'<!doctype html><title>Start</title><a href="{Sites.away}">Reports</a>'.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@pytest.mark.browser
@pytest.mark.parametrize("how", ["task", "never"])
def test_a_link_to_a_site_the_person_shut_never_navigates_and_reaches_no_reviewer(tmp_path, how):
    from mibo import installed_browser
    from mibo.web.tabs import PlaywrightTab
    try:
        from playwright.async_api import async_playwright
    except ImportError as missing:
        pytest.skip(f"no Playwright: {missing}")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Sites)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    Sites.got, Sites.away = [], f"http://localhost:{port}/reports"
    desktop = tmp_path / "runtime" / "desktop"
    shut(desktop, Sites.away, how)
    seen = SimpleNamespace(cards=[], reviews=[], lines=[], url="")

    async def ask(card):
        seen.cards.append(card)
        return {"yes": True, "never": False}

    async def judge(action):
        seen.reviews.append(action)
        raise AssertionError("the reviewer is not asked")

    async def run():
        found = installed_browser.find_browser()
        async with async_playwright() as pw:
            try:
                browser = await pw.chromium.launch(executable_path=str(found) if found else None, headless=True)
            except Exception as missing:
                pytest.skip(f"no headless browser: {missing}")
            page = await browser.new_page()
            await page.goto(f"http://127.0.0.1:{port}/")
            hands = operate.Hands(PlaywrightTab(page), ask=ask, allowed=gate.Allowed(desktop), attended=lambda: True,
                                  review=judge, said=lambda: f"Open the reports on localhost:{port}")
            await hands.look()
            link = next(i for i, (role, name) in hands.page.last.items() if (role, name) == ("link", "Reports"))
            done = await hands.act({"do": "click", "id": link, "what": "Open the reports"})
            await asyncio.sleep(1.0)
            seen.lines = [done["line"], (await hands.look()).get("held", "")]
            seen.url = page.url
            await hands.close()
            await browser.close()
    try:
        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()
    assert not any(path.startswith("/reports") for _, path in Sites.got)
    assert seen.url == f"http://127.0.0.1:{port}/" and seen.cards == seen.reviews == []
    assert "[refused]" in " ".join(seen.lines)


@pytest.mark.parametrize("how", ["task", "never"])
def test_no_step_is_done_in_a_tab_already_on_a_site_the_person_shut(tmp_path, how):
    desktop = tmp_path / "runtime" / "desktop"
    url = "https://reports.example.org/q3"
    shut(desktop, url, how)
    run = Operating(SimpleNamespace(pane=SimpleNamespace()), desktop, SimpleNamespace())
    done = asyncio.run(run.place_act({"id": 1, "url": url}, [{"do": "click", "id": 3}], "en", "Open the report"))
    assert done["status"] == "refused" and done["lines"][0].startswith("[refused]") and run.places == {}
