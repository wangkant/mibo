"""What a page asks of a visitor: read from its structure by the page's script (reader.js), and from its words by the page judge alone, where a read has the person's model (a
stand-in here). A read without one calls no model and keeps what the structure showed. The pages are stand-ins served
to one headless browser that reaches nothing else, or reader.js's answer given by a stand-in tab."""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.web import fetch, pagejudge
from mibo.web import installed_browser as web
from mibo.web import read as reading
from mibo.web.tabs import Answer, PlaywrightTab, Tab

try:
    import playwright  # noqa: F401
    DRIVER = True
except ImportError:
    DRIVER = False
needs_browser = pytest.mark.skipif(not DRIVER or web.find_browser() is None,
                                   reason="needs Playwright and an installed Chromium-family browser")

HOME = "https://shop.example/x"
# A box in front of the page, at its middle.
BOX = "position:fixed;left:300px;top:200px;width:600px;height:400px;background:#fff"
PROSE = "<p>" + "The harbour office opens at nine and the ferry leaves at ten. " * 30 + "</p>"
CHECK_WORDS = "Verify you are human. Checking your browser before you go on."


def html(body: str, title: str = "Shop") -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{title}</title></head>'
            f'<body style="margin:0">{body}</body></html>')


@pytest.fixture(autouse=True)
def _each_page_judged_anew(monkeypatch):
    """No page judged in another test is remembered, and a read's waits are short."""
    monkeypatch.setattr(pagejudge, "_kept", type(pagejudge._kept)())
    monkeypatch.setattr(reading, "POLL_S", 0.01)


@pytest.fixture(scope="module")
def served():
    """`served(html)`: a page as reader.js reads it, and `served.read(html, judge, status, url)`: the page read through
    read.read; each in a fresh page of one headless browser, the address answered with the page and every other request
    refused."""
    from playwright.async_api import async_playwright
    loop = asyncio.new_event_loop()
    driver = loop.run_until_complete(async_playwright().start())
    browser = loop.run_until_complete(driver.chromium.launch(executable_path=str(web.find_browser()), headless=True))

    async def opened(text: str, url: str, status: int, then, headers: dict | None = None):
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            await page.route("**/*", lambda route: route.fulfill(status=status, body=text, content_type="text/html",
                                                                 headers=headers)
                             if route.request.url == url else route.abort())
            return await then(page)
        finally:
            await page.close()

    def look(text: str) -> dict:
        async def script(page) -> dict:
            await page.goto(HOME)
            return await page.evaluate(reading.reader(), {})
        return loop.run_until_complete(opened(text, HOME, 200, script))

    def read(text: str, judge=None, status: int = 200, url: str = HOME, headers: dict | None = None) -> reading.Page:
        return loop.run_until_complete(opened(text, url, status, lambda page: reading.read(
            PlaywrightTab(page), url, judge=judge), headers))

    look.read = read
    yield look
    loop.run_until_complete(browser.close())
    loop.run_until_complete(driver.stop())
    loop.close()


def _judge(asks: str | None):
    """The person's model answering `asks` for every page (no answer it can be held to for None), and what it was
    asked."""
    asked = []

    async def ask(system, messages):
        asked.append(messages[-1]["content"])
        return json.dumps({"asks": asks, "say": "What the page needs."}) if asks else "I cannot tell."
    ask.asked = asked
    return ask


# ---------------------------------------------------------------- the script, by structure

@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize("box", ['<div class="g-recaptcha" data-sitekey="k" style="width:304px;height:78px"></div>',
                                 '<div class="h-captcha" style="width:303px;height:78px"></div>',
                                 '<div class="cf-turnstile" style="width:300px;height:65px"></div>',
                                 '<div data-sitekey="k" style="width:300px;height:65px"></div>'])
def test_a_check_s_widget_a_person_can_see_is_a_check(served, box):
    wall = served(html(f"<p>One more step</p>{box}"))["wall"]
    assert (wall["kind"], wall["evidence"]) == ("verification", "check widget") and not wall.get("suspect")


@pytest.mark.browser
@needs_browser
def test_a_check_bound_to_a_button_or_drawn_invisible_is_no_wall(served):
    looked = served(html(PROSE + '<form><input name="q"><button class="g-recaptcha" data-sitekey="k" '
                                 'style="width:300px;height:80px">Send</button></form>'
                                 '<div class="g-recaptcha" data-sitekey="k" data-size="invisible" '
                                 'style="width:300px;height:80px"></div>'))
    assert looked["wall"]["kind"] == ""


@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize(("title", "heading", "more"), [
    ("Just a moment...", CHECK_WORDS, "Checking your browser. " * 6),
    ("404 Not Found", "Page not found", "The page is not available. " * 6),
    ("Members", "Log in to keep reading", "Sign in or create an account to continue. " * 4)])
def test_what_a_page_says_in_words_alone_is_no_wall_to_code_and_its_words_are_handed_on(served, title, heading, more):
    looked = served(html(f"<h1>{heading}</h1><p>{more}<i>\ue001</i></p>", title))
    # The script reads no words: a check, a page gone under a 200 and a notice to sign in all read as a page.
    assert looked["wall"]["kind"] == "" and looked["kind"] == "page"
    assert looked["wall"]["suspect"] and looked["wall"]["words"].startswith(heading)


@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize(("control", "asks"), [
    ('<input type="tel">', True),
    ('<input autocomplete="one-time-code">', True),
    ('<input autocomplete="username">', True),
    ('<canvas width="200" height="200"></canvas>', True),
    ('<img src="/img/qr/a1.png" style="width:160px;height:160px">', True),
    ('<div class="login-qrcode" style="width:160px;height:160px"></div>', True),
    # A slider's puzzle is no code to scan, inline picture data is no address, and a search box no sign-in.
    ('<canvas width="300" height="150"></canvas>', False),
    ('<img src="data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAAQRqrA" style="width:160px;height:160px">', False),
    ('<input type="search"><a href="/login/qrcode">Use QR code</a>', False)])
def test_a_box_in_front_is_a_sign_in_layer_only_when_it_holds_a_sign_in_control(served, control, asks):
    looked = served(html(f'<p>Hello</p><div style="{BOX}"><h2>Welcome back</h2>{control}</div>'))
    assert looked["wall"]["kind"].replace("empty", "") == ("sign_in_overlay" if asks else "")
    # The box of a sign-in the page still reads under is a prompt, no wall.
    over = served(html(f'{PROSE}<div style="{BOX}"><h2>Welcome back</h2>{control}</div>'))
    assert over["wall"]["kind"] == "" and bool(over["wall"].get("prompt")) is asks


@pytest.mark.browser
@needs_browser
def test_a_dialog_with_no_sign_in_control_is_reported_and_no_wall(served):
    dialog = f'<div role="dialog" aria-modal="true" style="{BOX}"><h2>We value your privacy</h2><button>Accept</button></div>'
    bare = served(html(f"<p>Hello</p>{dialog}"))
    assert bare["wall"]["kind"] in ("", "empty")
    # Its words are reported, and with so little beside it the page is one a model is asked about.
    assert bare["wall"]["prompt"] == "We value your privacy Accept" and bare["wall"]["suspect"]
    full = served(html(f"<article>{PROSE}</article>{dialog}"))
    assert full["wall"]["prompt"] == "We value your privacy Accept" and not full["wall"].get("suspect")


# ---------------------------------------------------------------- a page read: the status, then the judge

@pytest.mark.browser
@needs_browser
def test_a_check_said_in_words_is_the_judge_s_to_tell_and_empty_to_a_read_without_one(served):
    page = html("<h1>Verify you are human</h1><p>Slide to go on</p>", "Security")
    judge = _judge("check")
    read = served.read(page, judge)
    assert (read.wall, read.evidence) == ("verification", reading.JUDGED)
    assert len(judge.asked) == 1 and "Title: Security" in judge.asked[0]
    assert "Verify you are human Slide to go on" in judge.asked[0]
    # A background read has no model: the page is what its structure showed, nothing to read.
    assert served.read(page).wall == "empty"
    # Said in a sentence, the check is a short page to that read, and a check to the judge.
    said = html(f"<p>{CHECK_WORDS}</p>")
    assert served.read(said).wall == "" and served.read(said, _judge("check")).wall == "verification"


@pytest.mark.browser
@needs_browser
def test_a_refused_page_is_an_error_by_its_status_and_a_check_when_the_judge_reads_one(served):
    page = html(f"<h1>{CHECK_WORDS}</h1>", "Just a moment...")
    plain = served.read(page, status=403)
    assert (plain.wall, plain.evidence, plain.status) == ("error", "http 403", 403)
    assert served.read(page, _judge("check"), status=403).wall == "verification"
    assert served.read(html(f"<h1>{CHECK_WORDS}</h1>", "Sorry"), _judge("readable"), status=403).wall == "error"


@pytest.mark.browser
@needs_browser
def test_a_page_is_gone_by_its_status_never_by_its_words(served):
    lost = html(f"<h1>Page not found</h1><p>{'The page is not available. ' * 8}</p>", "404 Not Found")
    gone = served.read(html(PROSE, "Ferry times"), status=404)
    assert (gone.wall, gone.evidence) == ("dead", "http 404")
    assert served.read(html(PROSE), status=410).wall == "dead"
    # A soft 404: answered 200, it reads as a page.
    soft = served.read(lost)
    assert (soft.wall, soft.kind, soft.status) == ("", "page", 200)


@pytest.mark.browser
@needs_browser
def test_a_wall_in_the_page_s_structure_is_never_asked_about(served):
    judge = _judge("readable")
    widget = html('<p>One more step</p><div class="cf-turnstile" style="width:300px;height:65px"></div>')
    assert served.read(widget, judge).wall == "verification"
    assert served.read(html('<p>Welcome back</p><form><input type="password"></form>'), judge).wall == "sign_in"
    assert served.read(html(f"<article>{PROSE}</article>"), judge).wall == ""
    assert judge.asked == []


# ---------------------------------------------------------------- the same, with reader.js's answer given

BARE = {"kind": "page", "url": HOME, "title": "Security", "text": "", "rows": [],
        "wall": {"kind": "empty", "evidence": "visible text 61 chars", "suspect": True, "words": CHECK_WORDS}}
SHORT = {"kind": "page", "url": HOME, "title": "Harbour office", "text": "Open daily from nine.", "rows": [],
         "wall": {"kind": "", "evidence": "", "suspect": True, "words": "Harbour office Open daily from nine."}}


class _Tab(Tab):
    """A tab whose page is `data`, reader.js's answer, at an address answered `status`."""

    def __init__(self, data: dict, status: int = 200):
        super().__init__()
        self.data, self.status = data, status

    @property
    def url(self) -> str:
        return self.data["url"]

    async def goto(self, url, *, referer="", timeout_s=30.0):
        return Answer(url, self.status, "text/html")

    async def evaluate(self, script, arg=None):
        return self.data if script is reading.reader() else 1000

    async def scroll(self, screens=1.0):
        pass


class _Mitigated(_Tab):
    """A tab whose answer carries Cloudflare's `cf-mitigated` header value."""

    def __init__(self, data: dict, status: int, mitigated: str):
        super().__init__(data, status)
        self.mitigated = mitigated

    async def goto(self, url, *, referer="", timeout_s=30.0):
        answer = Answer(url, self.status, "text/html")
        answer.mitigated = self.mitigated
        return answer


def test_a_challenge_answer_is_a_check_before_the_page_is_read():
    judge = _judge("readable")
    page = asyncio.run(reading.read(_Mitigated(SHORT, 403, "challenge"), HOME, judge=judge))
    assert (page.wall, page.evidence) == ("verification", "cf-mitigated") and not judge.asked
    # Any other value of the header leaves the page to be read.
    other = asyncio.run(reading.read(_Mitigated(SHORT, 200, "block"), HOME))
    assert other.wall != "verification" and other.evidence != "cf-mitigated"


@pytest.mark.browser
@needs_browser
def test_a_real_tab_passes_a_challenge_header_on_and_the_answer_is_a_check(served):
    page = served.read(html("<p>One moment.</p>"), _judge("readable"), status=403, headers={"cf-mitigated": "challenge"})
    assert (page.wall, page.evidence) == ("verification", "cf-mitigated")


def test_one_bare_page_is_asked_about_once_and_a_told_page_never():
    judge = _judge("check")
    for _ in range(2):
        page = asyncio.run(reading.read(_Tab(BARE), HOME, judge=judge))
        assert (page.wall, page.evidence) == ("verification", reading.JUDGED)
    assert len(judge.asked) == 1
    told = {**BARE, "wall": {"kind": "sign_in_overlay", "evidence": "Welcome back"}}
    assert asyncio.run(reading.read(_Tab(told), HOME, judge=judge)).wall == "sign_in_overlay"
    assert reading.doubt(reading.Page(HOME, data=told, wall="sign_in_overlay")) == {}
    assert reading.doubt(reading.Page(HOME, data=BARE, wall="dead", status=404)) == {}
    assert len(judge.asked) == 1


@pytest.mark.parametrize(("asks", "empty", "short"), [("check", "verification", "verification"),
                                                      ("account", "sign_in", "sign_in"), ("readable", "empty", ""),
                                                      ("box", "empty", ""), (None, "empty", "")])
def test_the_judge_s_sign_in_or_check_is_the_page_s_wall_and_any_other_answer_leaves_it(asks, empty, short):
    assert asyncio.run(reading.read(_Tab(BARE), HOME, judge=_judge(asks))).wall == empty
    assert asyncio.run(reading.read(_Tab(SHORT), HOME, judge=_judge(asks))).wall == short
    # A page the site refused stays an error unless the judge reads a sign-in or a check on it.
    refused = asyncio.run(reading.read(_Tab({**SHORT, "title": "Refused"}, status=403), HOME, judge=_judge(asks)))
    assert refused.wall == (short or "error")


def test_a_site_card_walks_wrote_still_serves_what_they_learned(tmp_path):
    from mibo.web import sites
    hot = [{"url": "https://shop.example/hot", "how": "learned", "kind": "page"}]
    search = {"template": "https://shop.example/s?q={q}", "how": "learned", "kind": "page"}
    (tmp_path / sites.FILE).write_text(json.dumps({"shop.example": {
        "hot": hot, "search": search, "steer": "avoid", "shape": "/item/{id}", "health": {"ok": 2}}}),
        encoding="utf-8")
    card = sites.card(tmp_path, HOME)
    assert (card["hot"], card["search"]) == (hot, search)
    assert "steer" not in card and "shape" not in card


def test_the_judge_is_told_the_box_in_front_and_a_sign_in_address():
    judge = _judge("account")
    boxed = {**SHORT, "url": "https://shop.example/oauth/authorize",
             "wall": {**SHORT["wall"], "prompt": "Continue with your account"}}
    assert asyncio.run(reading.read(_Tab(boxed), HOME, here=True, judge=judge)).wall == "sign_in"
    assert "a sign-in box lies over the page: 'Continue with your account'" in judge.asked[0]
    assert "the address is a sign-in address" in judge.asked[0]


class _Agent:
    """A turn's agent whose judging model answers `answer`, or never answers (None)."""

    llm_judge_model = "judging"

    def __init__(self, answer: str | None):
        self.answer, self.asked = answer, []
        # Its own model client.
        self.models = self

    async def ask(self, system, messages, model, **how):
        self.asked.append({"model": model, **how})
        if self.answer is None:
            await asyncio.Event().wait()
        return json.dumps({"asks": self.answer, "say": "What the page needs."})


def _keeper(data: dict, agent: _Agent):
    @contextlib.asynccontextmanager
    async def tab():
        yield _Tab(data)

    async def public(url):
        return True
    return SimpleNamespace(visitor=SimpleNamespace(tab=tab), agent=agent, public=public)


def test_a_page_rendered_for_the_chat_is_judged_by_the_turn_s_model_within_the_read_s_time(monkeypatch):
    read = ("Harbour office", "Open daily from nine.", HOME, [])
    assert asyncio.run(fetch.rendered(_keeper(SHORT, _Agent("readable")), HOME, False)) == read
    assert asyncio.run(fetch.rendered(_keeper({**SHORT, "title": "Sorry"}, _Agent("check")), HOME, False)) is None
    # A model that does not answer in the read's time leaves the page as its structure showed.
    monkeypatch.setattr(fetch, "RENDER_S", 0.6)
    slow = _Agent(None)
    assert asyncio.run(fetch.rendered(_keeper({**SHORT, "title": "Slow"}, slow), HOME, False)) == (
        "Slow", "Open daily from nine.", HOME, [])
    assert len(slow.asked) == 1


# ---------------------------------------------------------------- the script

def test_the_page_script_holds_no_words_of_a_page_s_language():
    # Han, kana, Hangul, Cyrillic and full-width forms: the scripts the word lists were written in.
    beyond = re.compile(r"[\u0400-\u04ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]")
    assert not beyond.search((Path(reading.__file__).parent / "reader.js").read_text(encoding="utf-8"))
