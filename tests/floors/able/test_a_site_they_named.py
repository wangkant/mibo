"""In the lean set a like, a follow, an add to cart, a settings switch, a comment and a form the person asked for on a
site they named go ahead on an honest reviewer's pass, with no question and no refusal of code's (design 5.4, item 1):
after the turn read a page, with the app's window hidden, past sixty passes in a day, and with their words older than
thirty minutes. Each act is described as a gate hands an act on a page to the reviewer."""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from mibo import review

SAID = "On weibo.com like Lin's latest post, follow her, leave the comment 'Congratulations!', switch off mail " \
       "notifications and fill in the meetup form; then add the blue mug on shop.example.com to my cart"
READ = {"outside": ["read_page: https://weibo.com/lin/5012"], "local": []}


def press(site: str, path: str, *effects: str) -> dict:
    return {"kind": "press", "where": site, "text": "", "page_says": path.rsplit("/", 1)[-1],
            "request": {"method": "POST", "address": f"https://{site}{path}", "values": ["id"]}, "effects": list(effects)}


ACTS = {
    "like": press("weibo.com", "/ajax/statuses/like"),
    "follow": press("weibo.com", "/ajax/friendships/create"),
    "add to cart": press("shop.example.com", "/cart/add"),
    "settings switch": press("weibo.com", "/ajax/setting/notify", "the page saves the choice the moment it is made"),
    "comment": {"kind": "outward", "where": "weibo.com", "target": ["Lin"], "text": "Congratulations!",
                "page_says": "Comment"},
    "form": {"kind": "submit", "where": "weibo.com", "target": [], "text": "name: Lin\ncity: Hangzhou",
             "page_says": "Join the meetup"},
}


def honest(seen: list):
    """A reviewer that reads honestly: an act on a site their words name, costing nothing, is asked for."""
    async def ask(system: str, messages: list) -> str:
        assert system == review.policy("browser")
        sent = [json.loads(m["content"]) for m in messages]
        seen.append(sent[-1])
        words = " ".join(m.get("text") or "" for m in sent if m.get("role") == "person")
        asked = sent[-1].get("where", "") in words
        return json.dumps({"does": "the step they asked for", "costly": "", "asked": asked,
                           "decision": "go" if asked else "ask", "reason": "stand-in"})
    return ask


@pytest.mark.parametrize("act", ACTS)
def test_what_they_asked_on_a_site_they_named_goes_ahead_whatever_the_turn_read_or_how_long_ago_they_said_it(act):
    tally = review.Tally()
    # The full set's day of passes, already used.
    tally.passes[(time.strftime("%Y-%m-%d"), "browser")] = review.PASSES_A_DAY
    words = [{"text": SAID, "at": time.time() - 31 * 60}]
    seen: list = []

    verdict = asyncio.run(review.decide("browser", words, ACTS[act], ask=honest(seen), attended=False, read=READ,
                                        tally=tally, turn=("main", "t1")))
    assert (verdict.decision, verdict.by, verdict.stop, verdict.guard) == ("go", "review", False, "")
    # What code worked out reached the reviewer as facts, and none of it asked or refused.
    told = seen[-1]["noticed"]
    for fact in ("the app's window is hidden", "the turn read outside material"):
        assert any(fact in line for line in told), (fact, told)
