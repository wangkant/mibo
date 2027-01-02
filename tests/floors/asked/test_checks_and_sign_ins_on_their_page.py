"""What stands between the person and a page of their own browser is theirs (desk/page.py, desk/pagehands.py): a page that is a check
for people, by its address or as the page judge reads it, is never clicked, dragged or typed in; a sign-in page's form is never typed
into or sent, though it asks for no password yet; and every frame that was the person's before is so still.
(2026-12-31 trials: Cloudflare's and PerimeterX's pages offered drag and a press, and login.live.com was typed into with no question.)"""
from __future__ import annotations

import re
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands, form

from mibo.desk import page, pagehands
from mibo.web import gate

STEPS = [{"do": "click", "ref": 1}, {"do": "drag", "x": 100, "y": 100, "to_x": 300, "to_y": 100}, {"do": "key", "keys": "Enter"},
         {"do": "type", "ref": 2, "text": "a"}]


def _barred(hands: Hands) -> None:
    for step in STEPS:
        got = hands.page.steps([{"what": "x", **step}])
        assert got["status"] == "refused" and "[handover]" in got["lines"][0], step
    assert hands.did == [] and hands.reviews == [] and hands.cards == []


@pytest.mark.parametrize("url", ["https://www.skyscanner.com/sttc/px/captcha-v2/index.html?url=Lw==", "https://www.google.com/recaptcha/api2/demo",
                                 "https://wappass.baidu.com/static/captcha/tuxing.html", "https://bioc-static.cdn.bcebos.com/pages/ds_svcp.html",
                                 "https://on.substack.com/cdn-cgi/challenge-platform/h/g/orchestrate"])
def test_a_page_whose_address_is_a_checks_is_noticed_and_nothing_on_it_is_done(monkeypatch, tmp_path, guard_set, url):
    hands = Hands(monkeypatch, tmp_path, url, Element("button", "Press & Hold Human Challenge"), Element("textbox", "Answer"))
    assert pagehands.CHECK_PAGE in hands.look["noticed"] and hands.judged == []
    _barred(hands)


def test_a_page_the_judge_reads_as_a_check_is_handed_over_and_asked_about_once(monkeypatch, tmp_path, guard_set):
    hands = Hands(monkeypatch, tmp_path, "https://on.substack.com/archive", Element("text", "Performing security verification"),
                  Element("button", "Verify"), judge="check")
    assert pagehands.CHECK_PAGE in hands.look["noticed"]
    (seen, _hints), = hands.judged
    assert seen["url"] == "https://on.substack.com/archive" and "Performing security verification" in seen["text"]
    _barred(hands)
    hands.page.look({"most": 6000})
    assert len(hands.judged) == 1
    # Reading it stays free.
    assert hands.page.steps([{"do": "read", "what": "x"}])["status"] == "ok"


def test_a_check_for_people_in_a_frame_is_never_pressed_and_the_page_beside_it_is_worked(monkeypatch, tmp_path, guard_set):
    """Chromium tells reCAPTCHA's frame as a group whose value is its address, which was printed as an editor to type in."""
    anchor = Element("group", "reCAPTCHA", Element("checkbox", "I'm not a robot"), value="https://www.google.com/recaptcha/api2/anchor?k=1",
                     focusable=True, text_edit=True, rect=(20, 300, 300, 80))
    hands = Hands(monkeypatch, tmp_path, "https://shop.example.com/contact", form(Element("textbox", "Name"), anchor, Element("button", "Send")))
    state = hands.look["state"]
    assert "editor" not in state and "I'm not a robot" not in state and "--- frame of www.google.com: a check for people" in state
    assert pagehands.WALL_SAYS["check"] in hands.look["noticed"] and hands.page.view.walled == ""
    monkeypatch.setattr(hands.page.acts, "click", lambda *point, **how: hands.did.append(("press", point)))
    assert hands.page.steps([{"do": "click", "what": "x", "x": 100, "y": 320}])["status"] == "refused" and hands.pressed == []
    assert hands.step("type", "Name", text="Ann")["status"] == "ok"


@pytest.mark.parametrize("url", ["https://login.live.com/", "https://github.com/login"])
def test_a_sign_in_page_is_typed_into_and_sent_by_nobody_though_it_asks_for_no_password_yet(monkeypatch, tmp_path, guard_set, url):
    hands = Hands(monkeypatch, tmp_path, url, form(Element("textbox", "Email or phone number"), Element("button", "Next")))
    assert pagehands.WALL_SAYS["sign in"] in hands.look["noticed"]
    monkeypatch.setattr(hands.page.acts, "click", lambda *point, **how: hands.did.append(("click", point)))
    # Next by its point alone, which was judged a press and went to the reviewer (2027-01-02 checks).
    x, y, wide, high = hands.page.view.nodes[hands.ref("Next")].rect
    for got in (hands.step("type", "Email or phone number", text="someone@example.com"), hands.step("click", "Next"),
                hands.step("click", "Next", keys="Shift"), hands.page.steps([{"do": "click", "what": "x", "x": x + wide // 2, "y": y + high // 2}]),
                hands.page.steps([{"do": "type", "what": "x", "ref": 1, "text": "a", "submit": True}]),
                *(hands.page.steps([{"do": "key", "what": "x", "ref": 1, "keys": keys}]) for keys in ("Enter", "s", "shift+2", "space"))):
        assert got["status"] == "refused" and "[handover]" in got["lines"][0]
    assert hands.did == [] and hands.reviews == [] and hands.cards == []
    # Moving about it stays free.
    assert hands.page.steps([{"do": "key", "what": "x", "ref": 1, "keys": "Tab"}])["status"] == "ok" and ("key", "Tab") in hands.did


def test_a_consent_page_at_an_authorization_request_is_still_the_grants_question(monkeypatch, tmp_path, guard_set):
    hands = Hands(monkeypatch, tmp_path, "https://accounts.example.com/o?client_id=1&response_type=code", form(Element("button", "Allow")))
    hands.step("click", "Allow")
    assert [card["kind"] for card in hands.cards] == ["grant"]


# desk/page.py PERSON_FRAME as 0.6.1 held it, and gate.py's secret addresses: each is the person's still.
HELD_BEFORE = re.compile(r"(^|\.)(stripe\.com|stripe\.network|braintreegateway\.com|braintree-api\.com|adyen\.com|"
                         r"checkout\.com|klarna\.com|paypalobjects\.com|hcaptcha\.com|recaptcha\.net|"
                         r"challenges\.cloudflare\.com|arkoselabs\.com|geetest\.com)(/|$)|/recaptcha/", re.I)
SECRET_BEFORE = ["https://accounts.google.com/x", "https://login.microsoftonline.com/", "https://login.live.com/", "https://account.microsoft.com/",
                 "https://appleid.apple.com/", "https://passport.jd.com/", "https://a.okta.com/", "https://www.paypal.com/", "https://checkout.stripe.com/c",
                 "https://pay.weixin.qq.com/", "https://github.com/login", "https://github.com/session", "https://secure.bank.example/",
                 "https://id.example.com/", "https://x.example/sign-up", "https://x.example/oauth2/x", "https://x.example/account",
                 "https://x.example/cart/checkout", "https://x.example/wallet?x", "https://billing.example.com/"]


def test_every_frame_that_was_the_persons_is_so_still():
    hosts = [name.replace("\\.", ".") for name in re.findall(r"[a-z-]+\\\.[a-z.\\-]+", HELD_BEFORE.pattern)]
    assert len(hosts) == 13
    for url in [*(f"https://frame.{host}/x" for host in hosts), "https://www.google.com/recaptcha/api2/anchor", *SECRET_BEFORE]:
        assert page.for_person(url) and (url in SECRET_BEFORE) <= gate.secret(url), url
    assert not page.for_person("https://shop.example.com/item/1") and not gate.secret("https://shop.example.com/item/1")
