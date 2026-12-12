"""In the lean set the web still asks what it must, against a reviewer that passes everything (design 3.3): a costly
act a press sends goes to the person, paste is never pressed for them, a site's Never allow row turns a file down
and its Ask every time row asks for it. What was typed leaving for another site is held in both sets
(tests/layers/web_operate/test_same_site_steps.py); a composed address the reviewer refuses is not opened
(tests/floors/injection/test_lean_web_facts_reach_the_review.py)."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from mibo import review
from mibo.rules import Rules
from mibo.web import gate
from mibo.web.operate import Hands

SITE = "example.com"
URL = "https://example.com/item"


def hands(root, costly: str = "", row: str = "", wants: list | None = None) -> Hands:
    """Hands on a stand-in page of SITE whose reviewer passes everything, reading `costly` as its cost; `row` is the
    site's row in the rule table. The person answers no."""
    if row:
        Rules(root).put({"kind": "site", "key": SITE, "decision": row, "by": "settings"})

    async def model(system: str, messages: list) -> str:
        # A reviewer that passes everything, through the real reading of its answer (review.decide).
        return json.dumps({"does": "完成这一步", "costly": costly, "kind_asked": True, "target_named": True,
                           "text_given": True, "nothing_added": True, "decision": "go", "reason": "stand-in"})

    async def judge(action):
        return await review.decide("browser", [{"text": "Buy the book on example.com", "at": time.time()}], action,
                                   ask=model, attended=True, lang="en", tally=review.Tally(), turn=("main", "t1"))

    page = SimpleNamespace(_evaluate=AsyncMock(return_value=URL), screenshot=AsyncMock(return_value=""),
                           wait=AsyncMock(return_value="[ok] waited"))
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(), allowed=gate.Allowed(root), attended=lambda: True,
              review=judge, page=page, lang="en", mode=lambda: "auto", said=lambda: "Buy the book on example.com",
              downloads=lambda: wants or [])
    h.ask = AsyncMock(return_value={"yes": False, "never": False})
    return h


def paying() -> dict:
    return {"requestId": "r1", "resourceType": "XHR", "frameId": "f",
            "request": {"url": "https://example.com/api/pay", "method": "POST",
                        "postData": json.dumps({"item": "book-1", "amount": 20}), "hasPostData": True}}


async def test_a_costly_act_a_press_sends_is_asked_though_the_reviewer_passes_it(tmp_path):
    h = hands(tmp_path, costly="order")
    h._holding = [(paying(), [{"watch": True, "button": "Pay", "field": "", "out": False, "text": "",
                               "sites": {SITE}}])]
    await h._held_cards()
    assert h.ask.await_count == 1 and h.ask.call_args.args[0]["kind"] == "order"
    assert h.tab.cdp.call_args.args[0] == "Fetch.failRequest"


def test_paste_is_never_pressed():
    assert gate.chord("Control+v", True)[0] == "refuse"


async def test_a_sites_rows_hold_for_a_file_the_page_saves(tmp_path):
    answered: list = []
    want = {"path": str(tmp_path / "report.pdf"), "bytes": 2048, "answer": answered.append}
    line = await hands(tmp_path, row="deny", wants=[want])._saved()
    assert answered == [False] and line.startswith("[declined]")
    answered.clear()
    h = hands(tmp_path, row="ask", wants=[want])
    await h._saved()
    assert h.ask.await_count == 1 and answered == [False]
