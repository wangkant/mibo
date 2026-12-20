"""What a page asks of a visitor: read from its structure by the three page scripts (reader.js, signin.CHECK_JS and a
run's WALL_JS), which agree, and from its words by the page judge alone, where a read has the person's model (a
stand-in here). A read without one calls no model and keeps what the structure showed. The pages are stand-ins served
to one headless browser that reaches nothing else, or reader.js's answer given by a stand-in tab."""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import pytest

from mibo.engine import search
from mibo.web import browsed, fetch, operate, pagejudge, pageops, signin, tabs
from mibo.web import installed_browser as web
from mibo.web import read as reading
from mibo.web.tabs import Answer, PlaywrightTab, Tab
from mibo.window import signedread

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
# The browser's own filling of a saved password, stood in for: a field marked data-filled matches :autofill.
FILLS = ("<script>const real = Element.prototype.matches; HTMLInputElement.prototype.matches = function (s) "
         "{ return /autofill/.test(s) ? this.hasAttribute('data-filled') : real.call(this, s); };</script>")


def html(body: str, title: str = "Shop") -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{title}</title></head>'
            f'<body style="margin:0">{body}</body></html>')


@pytest.fixture(autouse=True)
def _each_page_judged_anew(monkeypatch):
    """No page judged in another test is remembered, and a read's waits are short."""
    monkeypatch.setattr(pagejudge, "_kept", type(pagejudge._kept)())
    monkeypatch.setattr(reading, "POLL_S", 0.01)


class Looked(NamedTuple):
    """One page as the scripts read it: reader.js, signin.CHECK_JS, a run's WALL_JS and signin.PAGE_JS."""
    data: dict
    check: dict
    wall: dict
    page: dict

    @property
    def kinds(self) -> tuple[str, str, str]:
        """What the page asks, by reader.js (its "empty" is no ask), by CHECK_JS, and by a run's look of both of
        its scripts."""
        return (self.data["wall"]["kind"].replace("empty", ""), self.check["kind"],
                signin.judge(self.wall, self.check, None, False)["kind"])


@pytest.fixture(scope="module")
def served():
    """`served(html, url, hint)`: a page as the scripts read it, `served.read(html, judge, status, url)`: the page
    read through read.read, and `served.run(html, judge)`: a run's look at it (operate.look_at); each in a fresh page
    of one headless browser, the address answered with the page and every other request refused."""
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

    def look(text: str, url: str = HOME, hint: dict | None = None) -> Looked:
        async def scripts(page) -> Looked:
            await page.goto(url)
            return Looked(await page.evaluate(reading.reader(), {}), await page.evaluate(signin.CHECK_JS, hint or {}),
                          await page.evaluate(operate.WALL_JS), await page.evaluate(signin.PAGE_JS))
        return loop.run_until_complete(opened(text, url, 200, scripts))

    def read(text: str, judge=None, status: int = 200, url: str = HOME, headers: dict | None = None) -> reading.Page:
        return loop.run_until_complete(opened(text, url, status, lambda page: reading.read(
            PlaywrightTab(page), url, judge=judge), headers))

    def run(text: str, judge=None) -> dict:
        async def looked(page) -> dict:
            await page.goto(HOME)
            return await operate.look_at(pageops.Page(PlaywrightTab(page)), 6000, judge=judge)
        return loop.run_until_complete(opened(text, HOME, 200, looked))

    look.read, look.run = read, run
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


# ---------------------------------------------------------------- the three scripts, by structure

@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize("box", ['<div class="g-recaptcha" data-sitekey="k" style="width:304px;height:78px"></div>',
                                 '<div class="h-captcha" style="width:303px;height:78px"></div>',
                                 '<div class="cf-turnstile" style="width:300px;height:65px"></div>',
                                 '<div data-sitekey="k" style="width:300px;height:65px"></div>'])
def test_a_check_s_widget_a_person_can_see_is_a_check_to_all_three_scripts(served, box):
    looked = served(html(f"<p>One more step</p>{box}"))
    assert looked.kinds == ("verification",) * 3
    assert looked.data["wall"]["evidence"] == looked.check["evidence"] == looked.wall["evidence"] == "check widget"
    assert not looked.data["wall"].get("suspect")


@pytest.mark.browser
@needs_browser
def test_a_check_bound_to_a_button_or_drawn_invisible_is_no_wall(served):
    looked = served(html(PROSE + '<form><input name="q"><button class="g-recaptcha" data-sitekey="k" '
                                 'style="width:300px;height:80px">Send</button></form>'
                                 '<div class="g-recaptcha" data-sitekey="k" data-size="invisible" '
                                 'style="width:300px;height:80px"></div>'))
    assert looked.kinds == ("", "", "")


@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize(("title", "heading", "more"), [
    ("Just a moment...", CHECK_WORDS, "Checking your browser. " * 6),
    ("404 Not Found", "Page not found", "The page is not available. " * 6),
    ("Members", "Log in to keep reading", "Sign in or create an account to continue. " * 4)])
def test_what_a_page_says_in_words_alone_is_no_wall_to_code_and_its_words_are_handed_on(served, title, heading, more):
    looked = served(html(f"<h1>{heading}</h1><p>{more}<i>\ue001</i></p>", title))
    # No script reads the words: a check, a page gone under a 200 and a notice to sign in all read as a page.
    assert looked.kinds == ("", "", "") and looked.data["kind"] == "page"
    assert looked.data["wall"]["suspect"] and looked.data["wall"]["words"].startswith(heading)
    # A run's look counts the words as reader.js does, an icon's glyph left out: its bound for a page in doubt is the same.
    assert looked.wall["chars"] == looked.data["stats"]["textChars"]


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
    assert looked.kinds == (("sign_in_overlay",) * 3 if asks else ("", "", ""))
    assert looked.check["form"] is asks
    # The box of a sign-in the page still reads under is a prompt, no wall.
    over = served(html(f'{PROSE}<div style="{BOX}"><h2>Welcome back</h2>{control}</div>'))
    assert over.kinds == ("", "", "")
    assert bool(over.check["prompt"]) is asks and bool(over.data["wall"].get("prompt")) is asks


@pytest.mark.browser
@needs_browser
def test_a_dialog_with_no_sign_in_control_is_reported_and_no_wall(served):
    dialog = f'<div role="dialog" aria-modal="true" style="{BOX}"><h2>We value your privacy</h2><button>Accept</button></div>'
    bare = served(html(f"<p>Hello</p>{dialog}"))
    assert bare.kinds == ("", "", "")
    # Its words are reported, and with so little beside it the page is one a model is asked about.
    assert bare.data["wall"]["prompt"] == "We value your privacy Accept" and bare.data["wall"]["suspect"]
    full = served(html(f"<article>{PROSE}</article>{dialog}"))
    assert full.data["wall"]["prompt"] == "We value your privacy Accept" and not full.data["wall"].get("suspect")


@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize(("field", "code"), [
    ('<input autocomplete="one-time-code">', True),
    ('<input name="otp_attempt">', True),
    ('<input id="user-2fa">', True),
    ('<input name="otpCode">', True),
    ('<input id="TOTPCode">', True),
    ('<input name="otp1">', True),
    ('<input inputmode="numeric" maxlength="6">', True),
    # A postcode names itself, a long number is no code, and a label's words are not read.
    ('<input inputmode="numeric" maxlength="5" autocomplete="postal-code">', False),
    ('<input inputmode="numeric" maxlength="16">', False),
    ('<input placeholder="Enter the code we sent you" aria-label="Verification code">', False),
    # The letters of an OTP inside another word are no OTP word.
    ('<input name="footprint">', False),
    ('<input id="hotpot">', False),
    ('<input name="laptop2fan">', False)])
def test_a_code_field_is_told_by_its_markup_never_by_its_label(served, field, code):
    check = served(html(f"<p>One more step</p>{field}")).check
    assert (check["kind"], check["evidence"]) == (("sign_in", "code field") if code else ("", ""))
    assert check["form"] is code


@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize(("top", "hint", "account"), [
    ('<a href="/login?next=%2Fx">Enter</a>', {}, "out"),
    ('<a href="https://shop.example/account/sign-in/">Enter</a>', {}, "out"),
    ('<img class="nav-avatar" style="width:32px;height:32px">', {}, "in"),
    ('<a href="/login">Switch</a><img class="nav-avatar" style="width:32px;height:32px">', {}, "out"),
    ('<button id="enter">Enter</button>', {"out": ["#enter"]}, "out"),
    ('<span id="me">K</span>', {"in": ["#me"]}, "in"),
    # Words alone offer nothing to code, and an account's own pages sit on hosts named like a sign-in's.
    ('<a href="/about">Log in</a> <button>Sign in</button>', {}, ""),
    ('<a href="https://accounts.shop.example/profile">K</a>', {}, "")])
def test_the_top_of_a_page_offers_a_sign_in_by_its_markup(served, top, hint, account):
    assert served(html(f"<header>{top}</header>{PROSE}"), hint=hint).check["account"] == account


@pytest.mark.browser
@needs_browser
@pytest.mark.parametrize(("form", "pressed"), [
    ('<form><input autocomplete="username"><input type="password" data-filled><button>Go</button></form>', "Go"),
    ('<form><input type="password" data-filled><button type="button">Show</button>'
     '<input type="submit" value="Weiter"></form>', "Weiter"),
    # Which of two submit buttons signs in is said in their words; a new password, or a second one, is no sign-in;
    # and a field outside a form has no button of its own.
    ('<form><input type="password" data-filled><button>Create account</button><button>Go</button></form>', None),
    ('<form><input type="password" autocomplete="new-password" data-filled><button>Go</button></form>', None),
    ('<form><input type="password" data-filled><input type="password"><button>Go</button></form>', None),
    ('<div><input type="password" data-filled><button>Go</button></div>', None)])
def test_a_filled_password_s_button_is_its_sign_in_form_s_one_submit_button(served, form, pressed):
    check = served(html(f"{FILLS}<p>Welcome back</p>{form}")).check
    assert check["kind"] == "sign_in" and check["password"] and check["filled"]
    assert (check["button"] or {}).get("words") == pressed


@pytest.mark.browser
@needs_browser
def test_a_long_page_s_password_field_is_a_sign_in_only_in_a_form_shaped_as_one(served):
    marked = '<form><input autocomplete="username"><input type="password"><button>Go</button></form>'
    changing = ('<form><input type="password" autocomplete="current-password"><input type="password" '
                'autocomplete="new-password"><button>Save</button></form>')
    assert served(html(PROSE * 3 + marked)).check["password"]
    settings = served(html(PROSE * 3 + changing))
    assert not settings.check["password"] and settings.check["kind"] == ""
    # A run's look still says a password form is there: it is the person's.
    assert settings.wall["kind"] == "sign_in" and settings.wall["evidence"] == "password form"


@pytest.mark.browser
@needs_browser
def test_a_run_s_look_names_a_password_form_whatever_its_button_says_and_the_drawn_parts_beside_it(served):
    looked = served(html('<h1>Stock</h1><form><input aria-label="Card name"><input type="password" '
                         'aria-label="Card PIN"><button>Speichern</button></form>'
                         '<canvas width="900" height="500"></canvas>'))
    assert (looked.wall["kind"], looked.wall["evidence"]) == ("sign_in", "password form")
    assert [(part["w"], part["h"]) for part in looked.wall["drawn"]] == [(900, 500)]
    hidden = served(html(PROSE + '<form><input name="q"><input type="password" style="display:none">'
                                 '<button>Log in</button></form>'))
    assert hidden.wall["kind"] == "" and hidden.kinds == ("", "", "")


@pytest.mark.browser
@needs_browser
def test_a_sign_in_page_with_no_field_is_told_by_its_address(served):
    looked = served(html("<p>Scan with the app to go on</p>"), url="https://shop.example/account/login")
    assert (looked.check["kind"], looked.check["evidence"]) == ("sign_in", "sign-in page")
    assert signin.judge(looked.wall, looked.check, None, False)["kind"] == "sign_in"
    assert served(html("<p>Scan with the app to go on</p>")).check["kind"] == ""


@pytest.mark.browser
@needs_browser
def test_the_column_s_sign_in_link_is_a_shown_link_to_a_sign_in_address(served):
    page = served(html('<a href="/about">Log in</a> <a href="/login/hidden" style="display:none">In</a> '
                       '<a href="/entrar">Entrar</a> <a href="/session/new?next=1">Entrar</a>')).page
    assert page["link"] == {"href": "https://shop.example/session/new?next=1"}
    assert served(html('<a href="/about">Log in</a>')).page["link"] is None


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


def test_a_bare_page_read_in_the_background_with_no_model_is_empty_and_its_site_backs_off(tmp_path, monkeypatch):
    from mibo.web import sites

    async def allowed(*args, **kwargs):
        return True
    monkeypatch.setattr(sites, "robots_allow", allowed)
    page = asyncio.run(reading.read(_Tab(SHORT), HOME, runtime=tmp_path, background=True))
    assert (page.wall, page.evidence) == ("empty", reading.SUSPECT)
    assert sites.held(tmp_path, HOME, "signed_out") == "empty"
    # Nor is one reader.js found empty, whatever its title.
    assert asyncio.run(reading.read(_Tab(BARE), HOME, background=True)).evidence == reading.SUSPECT
    # Read for the person with no model, a page is what its structure showed; with a model, the judge tells.
    assert asyncio.run(reading.read(_Tab(SHORT), HOME)).wall == ""
    assert asyncio.run(reading.read(_Tab(SHORT), HOME, background=True, judge=_judge("readable"))).wall == ""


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


# ---------------------------------------------------------------- a run's look: the structure, then the judge

# What WALL_JS and CHECK_JS give a page whose structure shows no wall.
OPEN = {"kind": "", "evidence": "", "drawn": [], "chars": 61}
NO_LAYER = {"kind": "", "evidence": "", "prompt": "", "password": False, "form": False, "account": ""}


class _Looked:
    """A page as a run's look reads it: what WALL_JS, CHECK_JS and reader.js answer, and the scripts it ran."""

    def __init__(self, wall: dict, data: dict, layer: dict = NO_LAYER):
        self.answers = {operate.WALL_JS: wall, signin.CHECK_JS: layer, reading.reader(): data}
        self.ran: list[str] = []

    async def _evaluate(self, script):
        self.ran.append(script)
        return self.answers[script]


@pytest.mark.parametrize(("asks", "kind", "evidence"), [("check", "verification", reading.JUDGED),
                                                        ("account", "sign_in", reading.JUDGED), ("readable", "", ""),
                                                        (None, "", "")])
def test_a_run_s_look_asks_the_page_judge_about_a_page_its_structure_cannot_tell(asks, kind, evidence):
    judge = _judge(asks)
    seen = asyncio.run(operate.wall_seen(_Looked(OPEN, BARE), judge, "en"))
    assert (seen["kind"], seen["evidence"], seen["prompt"]) == (kind, evidence, "")
    assert len(judge.asked) == 1 and "Title: Security" in judge.asked[0] and CHECK_WORDS in judge.asked[0]


def test_a_box_the_judge_reads_over_the_page_is_the_look_s_prompt_and_the_code_s_reading_is_a_hint_only():
    boxed = {**SHORT, "wall": {**SHORT["wall"], "prompt": "Log in to TikTok Use QR code"}}
    judge = _judge("box")
    seen = asyncio.run(operate.wall_seen(_Looked(OPEN, boxed), judge, "en"))
    assert (seen["kind"], seen["prompt"]) == ("", "Log in to TikTok Use QR code")
    assert "a sign-in box lies over the page: 'Log in to TikTok Use QR code'" in judge.asked[0]
    # A code field CHECK_JS saw is the judge's hint; a model that gives no answer leaves the structure's reading.
    coded = {**NO_LAYER, "kind": "sign_in", "evidence": "code field", "form": True}
    mute = _judge(None)
    seen = asyncio.run(operate.wall_seen(_Looked(OPEN, {**boxed, "title": "Code"}, coded), mute, "en"))
    assert (seen["kind"], seen["prompt"]) == ("", "")
    assert "code's reading: sign_in (code field)" in mute.asked[0]


def test_a_look_runs_no_reader_and_asks_no_judge_without_a_model_on_a_told_page_or_a_long_one():
    judge = _judge("check")
    for wall, given in ((OPEN, None), ({**OPEN, "kind": "verification", "evidence": "check widget"}, judge),
                        ({**OPEN, "chars": operate.SUSPECT_CHARS}, judge)):
        page = _Looked(wall, BARE)
        asyncio.run(operate.wall_seen(page, given, "en"))
        assert reading.reader() not in page.ran
    # A short page reader.js finds no doubt in is read, and not asked about.
    page = _Looked(OPEN, {**SHORT, "wall": {"kind": "", "evidence": ""}})
    assert asyncio.run(operate.wall_seen(page, judge, "en"))["kind"] == "" and reading.reader() in page.ran
    assert judge.asked == []


def test_a_run_s_look_has_the_person_s_model_for_the_judge_only_once_one_is_set(tmp_path, monkeypatch):
    from mibo.panels.browser import Operating
    from mibo.safety import acting
    values: dict = {}
    run = Operating(SimpleNamespace(pane=None), tmp_path, SimpleNamespace(config=lambda: values))
    assert run.judge() is None
    values.update(LLM_API_KEY="key", LLM_BASE_URL="https://model.example/v1", LLM_MODEL="stand-in")
    judge = _judge("check")
    monkeypatch.setattr(acting, "reviewer", lambda workspace: judge)
    assert json.loads(asyncio.run(run.judge()(pagejudge.SYSTEM, [{"role": "user", "content": "x"}])))["asks"] == "check"
    assert judge.asked == ["x"]


@pytest.mark.browser
@needs_browser
def test_a_run_s_look_notices_a_check_or_a_sign_in_said_in_words_as_the_page_judge_reads_it(served):
    page = html("<h1>Verify you are human</h1><p>Slide to go on</p>", "Security")
    judge = _judge("check")
    assert "a check for people is on the page (page judge)" in served.run(page, judge)["noticed"]
    assert len(judge.asked) == 1 and "Verify you are human Slide to go on" in judge.asked[0]
    # The same page looked at again is not asked about again; with no model nothing is asked or noticed.
    served.run(page, judge)
    assert len(judge.asked) == 1 and served.run(page)["noticed"] == ""
    account = _judge("account")
    asked = served.run(html("<p>Please log in to view this page.</p>", "Members"), account)
    assert "the page asks them to sign in (page judge)" in asked["noticed"]
    # A page whose structure tells, or one with plenty on it, is never asked about.
    widget = html('<p>One more step</p><div class="cf-turnstile" style="width:300px;height:65px"></div>')
    assert "a check for people is on the page (check widget)" in served.run(widget, account)["noticed"]
    assert served.run(html(f"<article>{PROSE * 2}</article>"), account)["noticed"] == ""
    assert len(account.asked) == 1


def test_a_read_with_their_session_hands_a_bare_page_s_words_on_and_a_background_read_does_not(tmp_path, monkeypatch):
    class Hidden:
        def __init__(self, reader, url):
            self.made, self.core, self.left = threading.Event(), object(), ""
            self.made.set()

        def close(self):
            pass

    monkeypatch.setattr(signedread, "_Hidden", Hidden)
    monkeypatch.setattr(tabs, "HiddenTab", lambda hidden: _Tab(BARE))
    monkeypatch.setattr(browsed, "READ_GAP_S", 0.0)
    reader = signedread.Reader(tmp_path, None, ui=lambda make: None, pace=browsed.Pace(tmp_path))
    assert reader.read(HOME) == {"error": "empty", "suspect": {
        "url": HOME, "title": "Security", "text": CHECK_WORDS, "hints": {"prompt": ""}}}
    assert reader.read(HOME, background=True) == {"error": "empty"}
    monkeypatch.setattr(tabs, "HiddenTab", lambda hidden: _Tab(SHORT))
    assert reader.read(HOME)["suspect"]["text"] == "Harbour office Open daily from nine."
    # The read itself called no model and noted no wall.
    assert reader.pace.walls() == {}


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


def test_a_bare_page_read_with_their_session_is_judged_by_the_turn_s_model(tmp_path, monkeypatch):
    desktop = tmp_path / "runtime" / "desktop"
    seen = {"url": HOME, "title": "Shop", "text": "Please sign in to see this page", "hints": {"prompt": ""}}
    monkeypatch.setattr(browsed, "read_signed_in", lambda home, url: {"error": "empty", "suspect": seen})
    agent = _Agent("account")
    assert asyncio.run(search._read_signed(agent, tmp_path, HOME)) == {"error": "sign_in"}
    assert agent.asked == [{"model": "judging", "max_tokens": pagejudge.MAX_TOKENS, "disable_thinking": True,
                            "temperature": 0, "json_object": True}]
    # The site is left alone for a while, as after a sign-in the read itself met.
    assert browsed.Pace(desktop).walls()["shop.example"]["why"] == "sign_in"
    assert browsed.Pace(desktop).refuse(HOME) == "wall"


def test_a_bare_page_the_model_reads_as_a_page_comes_back_as_it_was_read(tmp_path, monkeypatch):
    read = {"url": HOME, "title": "Harbour office", "text": "Open daily from nine."}
    seen = {"url": HOME, "title": "Harbour office", "text": "Open daily from nine.", "hints": {"prompt": ""}}
    monkeypatch.setattr(browsed, "read_signed_in", lambda home, url: {**read, "suspect": seen})
    assert asyncio.run(search._read_signed(_Agent("readable"), tmp_path, HOME)) == read
    assert browsed.Pace(tmp_path / "runtime" / "desktop").walls() == {}
    # A page with nothing in doubt is not asked about.
    monkeypatch.setattr(browsed, "read_signed_in", lambda home, url: dict(read))
    silent = _Agent("check")
    assert asyncio.run(search._read_signed(silent, tmp_path, HOME)) == read and silent.asked == []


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


# ---------------------------------------------------------------- the scripts and the hints

def test_the_page_scripts_hold_no_words_of_a_page_s_language():
    web_dir = Path(reading.__file__).parent
    scripts = {"reader.js": (web_dir / "reader.js").read_text(encoding="utf-8"), "CHECK_JS": signin.CHECK_JS,
               "PAGE_JS": signin.PAGE_JS, "WALL_JS": operate.WALL_JS}
    # Han, kana, Hangul, Cyrillic and full-width forms: the scripts the word lists were written in.
    beyond = re.compile(r"[Ѐ-ӿ⺀-鿿가-힯豈-﫿＀-￯]")
    assert {name for name, text in scripts.items() if beyond.search(text)} == set()


def test_a_page_script_tells_a_sign_in_address_as_the_code_does():
    assert json.dumps(sorted(signin.SIGNIN_HOST)) in signin.PAGE_JS
    assert json.dumps(signin.SIGNIN_PATH.pattern) in signin.PAGE_JS


@pytest.mark.parametrize(("lang", "name"), [("ja", "ドウイン"), ("zh", "抖音"), ("zh-TW", "抖音"), ("fr", "Douyin"),
                                            ("en", "Douyin")])
def test_a_hinted_site_is_named_in_the_interface_language_where_the_hints_have_it(lang, name):
    row = {"name": {"zh": "抖音", "en": "Douyin", "ja": "ドウイン"}}
    assert signin.named(row, lang) == name
    assert signin.platform("douyin.com", {}, row, lang)["name"] == name
