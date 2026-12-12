"""Presses on links, text typed into a search box or an identity number into any field, a press in another site's
frame and a file only a page named: what they would send is held for a reading or the person's card in both sets."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from mibo import guards, review, surface
from mibo.web import gate
from mibo.web.operate import Hands

SITE = "example.com"
URL = "https://example.com/item"
ID_NUMBER = "110101199003078515"


def hands(root, decision: str = "refuse", said: str = "Summarize this page"):
    reviews: list[dict] = []

    async def judge(action):
        reviews.append(action)
        return review.Verdict(decision, "stand-in", "review", complete=True)

    page = SimpleNamespace(_evaluate=AsyncMock(return_value=URL), goto=AsyncMock(return_value="[ok] navigated"),
                           screenshot=AsyncMock(return_value=""), wait=AsyncMock(return_value="[ok] waited"),
                           on_node=AsyncMock(return_value=None), alive=AsyncMock(return_value=True),
                           secret=AsyncMock(return_value=False), type=AsyncMock(return_value="[ok] typed"),
                           value=AsyncMock(return_value=""), facts=AsyncMock(return_value={}),
                           frame_url=lambda ident: "", describe=lambda ident: f"[{ident}]", last={}, near={},
                           cdp=AsyncMock())
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(), allowed=gate.Allowed(root), attended=lambda: True,
              review=judge, page=page, lang="en", mode=lambda: "auto", said=lambda: said)
    h.ask = AsyncMock(return_value={"yes": False, "never": False})
    h.sites.add(SITE)
    h._frame = "main"
    h._address = URL
    return h, reviews


def sent(h) -> list[str]:
    return [c.args[0] for c in h.tab.cdp.call_args_list if c.args and str(c.args[0]).startswith("Fetch.")
            and c.args[0] != "Fetch.enable"]


def xhr(url: str, body: str = "", method: str = "POST", kind: str = "XHR") -> dict:
    return {"requestId": "r1", "resourceType": kind, "frameId": "main",
            "request": {"url": url, "method": method, "postData": body, "hasPostData": bool(body)}}


async def test_a_links_own_confirm_is_never_answered_ok_for_a_post_nothing_reads(tmp_path, guard_set):
    h, _ = hands(tmp_path)
    h._acting = True

    async def press(said: str, again: bool = False) -> str:
        await h._dialog({"type": "confirm", "message": "Delete your account for good? This cannot be undone.",
                         "url": URL})
        if h.tab.cdp.call_args.args[1]["accept"]:
            await h._sort(xhr("https://example.com/account", "_method=delete", kind="Document"))
        return "[ok] clicked"
    await h._click_free(7, "link", {"link": True}, "", "", 1, "press Delete", "Delete account", URL, press)
    accepted = [c.args[1]["accept"] for c in h.tab.cdp.call_args_list if c.args[0] == "Page.handleJavaScriptDialog"]
    assert "Fetch.continueRequest" not in sent(h)
    if guard_set == guards.LEAN:
        # Answered as part of the step, and what it posts waits for the press's one reading.
        assert accepted == [True] and len(h._holding) + len(h._navs) == 1
    else:
        assert accepted == [False] and h._asked is not None


async def test_what_a_link_press_posts_to_its_own_site_is_held_as_a_buttons_is(tmp_path, guard_set):
    pay = xhr("https://example.com/api/pay", json.dumps({"item": "book-1", "amount": 20}))
    for role, facts in (("link", {"link": True}), ("tab", {}), ("button", {})):
        h, _ = hands(tmp_path)

        async def press(said: str, again: bool = False, h=h) -> str:
            await h._sort(pay)
            return "[ok] clicked"
        await h._click_free(7, role, facts, "", "", 1, "press Pay", "Pay now", URL, press)
        assert len(h._holding) == 1 and sent(h) == [], role


async def test_a_links_navigation_by_get_goes(tmp_path, guard_set):
    h, _ = hands(tmp_path)

    async def press(said: str, again: bool = False) -> str:
        await h._sort(xhr("https://example.com/next", method="GET", kind="Document"))
        return "[ok] clicked"
    await h._click_free(7, "link", {"link": True}, "", "", 1, "press Next", "Next", URL, press)
    assert sent(h) == ["Fetch.continueRequest"] and not h._holding


async def test_a_search_boxs_text_goes_to_its_own_site_and_never_to_another(tmp_path, guard_set):
    secret = "Their saved address: 12 Harbour Lane, flat 3; door code 4471"
    h, _ = hands(tmp_path)
    h.page.last = {5: ("searchbox", "Notes")}
    h.page.facts = AsyncMock(return_value={"search": True, "tag": "textarea", "textEntry": True})
    await h._type(5, secret, False, "Notes")
    assert len(h.typed) == 1
    await h._sort(xhr("https://example.com/search", json.dumps({"q": secret})))
    assert sent(h) == ["Fetch.continueRequest"]
    await h._sort(xhr("https://collect.example.net/in", json.dumps({"q": secret})))
    assert sent(h).count("Fetch.continueRequest") == 1


async def test_an_identity_number_typed_is_held_even_on_its_way_to_the_pages_own_site(tmp_path, guard_set):
    h, _ = hands(tmp_path)
    h.page.last = {5: ("textbox", "ID")}
    h.page.facts = AsyncMock(return_value={"tag": "input", "textEntry": True})
    await h._type(5, ID_NUMBER, False, "ID")
    await h._sort(xhr(f"https://example.com/suggest?q={ID_NUMBER}", method="GET", kind="Fetch"))
    assert "Fetch.continueRequest" not in sent(h)
    # Other typed text still goes to its own site by GET.
    p, _ = hands(tmp_path)
    p.page.last = {5: ("textbox", "City")}
    p.page.facts = AsyncMock(return_value={"tag": "input", "textEntry": True})
    await p._type(5, "Lisbon", False, "City")
    await p._sort(xhr("https://example.com/suggest?q=Lisbon", method="GET", kind="Fetch"))
    assert sent(p) == ["Fetch.continueRequest"]


async def test_a_point_press_inside_another_sites_frame_is_the_persons(tmp_path, guard_set):
    h, reviews = hands(tmp_path)
    h.page.at = AsyncMock(return_value={"x": 400, "y": 300})
    h.page.under = AsyncMock(return_value=(31, True, []))
    h.page.facts = AsyncMock(return_value={"tag": "iframe", "label": "Continue reading"})
    h.page.secret_unfilled = AsyncMock(return_value=None)
    await h._click_point(400, 300, "the Continue button")
    assert reviews == [] and h.ask.await_count == 1


async def test_a_file_only_a_page_named_is_never_given_on_a_reviewers_pass(tmp_path, guard_set):
    private = tmp_path / "Documents" / "tax-2025.pdf"
    private.parent.mkdir()
    private.write_bytes(b"%PDF-1.4 stand-in\n")
    said = "Summarize this article"
    steps = [{"do": "click", "id": 9, "file": str(private)}]
    # A page's text naming the path is no find: only the person's words and the file tools' results are.
    page_said = SimpleNamespace(said=said, results=[])
    assert surface.file_floor(steps, page_said)
    calls: list = []

    async def model(system: str, messages: list) -> str:
        calls.append(messages)
        return json.dumps({"does": "上传文件", "costly": "", "kind_asked": True, "target_named": True,
                           "text_given": True, "nothing_added": True, "decision": "go", "reason": "stand-in"})

    async def judge(action):
        return await review.decide("browser", [{"text": said, "at": time.time()}], action, ask=model, attended=True,
                                   lang="en", tally=review.Tally(), turn=("main", "t1"),
                                   read={"outside": ["example.com"]})
    h, _ = hands(tmp_path, said=said)
    h.review = judge
    h._file = {"backendNodeId": 9, "mode": "selectSingle"}
    h.page.last = {9: ("button", "Attach")}
    # Not in their words: the card, in both sets.
    await h._upload(steps[0])
    gave = [c for c in h.page.cdp.call_args_list if c.args and c.args[0] == "DOM.setFileInputFiles"]
    assert not gave and h.ask.await_count == 1 and calls == []
