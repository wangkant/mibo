"""A site's Never allow row (rules.py) turns down every act there before any question, on the paths that never
reach the reviewer too: a file the page saves, a file the page asks for, a press in another site's frame, and an
answer kept from earlier in the turn. Its Ask every time row puts each of those to the person, with no reviewer."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from mibo.rules import Rules
from mibo.web import gate
from mibo.web.operate import Hands

SITE = "example.com"
URL = f"https://{SITE}/item"


def hands(root, decision: str, wants: list | None = None) -> Hands:
    """Hands on a stand-in page of SITE, whose row in the rule table is `decision`; `wants` are the files the page
    began to save. The reviewer fails the test when asked."""
    Rules(root).put({"kind": "site", "key": SITE, "decision": decision, "by": "settings"})
    page = SimpleNamespace(_evaluate=AsyncMock(return_value=URL), screenshot=AsyncMock(return_value=""),
                           facts=AsyncMock(return_value={}), cdp=AsyncMock(), last={})
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(), allowed=gate.Allowed(root), attended=lambda: True,
              review=AsyncMock(side_effect=AssertionError("the reviewer is not asked")), page=page, lang="en",
              mode=lambda: "auto", downloads=lambda: wants or [])
    h.ask = AsyncMock(return_value={"yes": True})
    return h


def saving(tmp_path, answered: list) -> dict:
    return {"path": str(tmp_path / "report.pdf"), "bytes": 2048, "answer": answered.append}


async def test_a_file_the_page_saves_is_dropped_with_no_question(tmp_path):
    answered: list = []
    h = hands(tmp_path, "deny", [saving(tmp_path, answered)])
    line = await h._saved()
    assert answered == [False] and h.ask.await_count == 0 and not h.confirmed
    assert line.startswith("[declined]") and "rule never allows" in line
    # Ask every time: the person's own answer, each time.
    answered.clear()
    h = hands(tmp_path, "ask", [saving(tmp_path, answered)])
    assert "[download]" in await h._saved()
    assert answered == [True] and h.ask.await_count == 1


async def test_a_file_the_page_asks_for_is_never_given(tmp_path):
    named = tmp_path / "cv.pdf"
    named.write_text("x", encoding="utf-8")
    for action in ({}, {"file": str(named)}):
        h = hands(tmp_path, "deny")
        h._file = {"backendNodeId": 5, "mode": "selectSingle"}
        result = await h._upload(action)
        assert result["status"] == "declined" and "rule never allows" in result["line"], action
        assert h.ask.await_count == 0 and h.page.cdp.await_count == 0 and not h.confirmed


async def test_a_press_in_another_sites_frame_is_turned_down_before_its_card(tmp_path):
    h = hands(tmp_path, "deny")
    card, typed = h._outside_card("outward", gate.FRAME_WHY, "Pay", {}, URL, "")
    skipped, decision, line = await h._decide_outside(card, None, gate.FRAME_WHY, {}, typed)
    assert (skipped, decision) == (False, "turned") and "rule never allows" in line
    # Ask every time: the card, as before.
    h = hands(tmp_path, "ask")
    assert (await h._decide_outside(card, None, gate.FRAME_WHY, {}, typed))[:2] == (False, "ask")


async def test_a_yes_from_before_the_row_carries_nothing_past_it(tmp_path):
    h = hands(tmp_path, "ask")
    got = await h._card("dialog", "", "", "Leave the page?", "the page's own confirm")
    assert got == {"yes": True} and h.ask.await_count == 1
    Rules(tmp_path).put({"kind": "site", "key": SITE, "decision": "deny", "by": "settings"})
    again = await h._card("dialog", "", "", "Leave the page?", "the page's own confirm")
    assert "rule never allows" in again["turned"] and h.ask.await_count == 1
    card, typed = h._outside_card("outward", "it sends", "Send", {"said": "hello"}, URL, "")
    decided = await h._decide_outside(card, {"yes": True}, "it sends", {"said": "hello"}, typed)
    assert decided[:2] == (False, "turned")
