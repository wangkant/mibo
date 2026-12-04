"""A page read for the chat and the room its result has in the turn: a page given as "the whole page" reaches the
model whole, and one too long for that room comes as its outline; no page is called whole and then cut where the
turn is fitted (context.Fit), as happened while the page's room and the turn's were counted in different tokens."""
from __future__ import annotations

import pytest
from harness.model import call, say

CUT = "left out to fit the model's window"


def _page(rows: int) -> str:
    body = "".join(f"<p>Row {n}: high water at {n % 24:02d}:{n % 60:02d}, {n * 7 % 500} cm above the mark.</p>"
                   for n in range(rows))
    return f"<html><head><title>Tide table</title></head><body><h1>Tide table</h1>{body}</body></html>"


# About 8,000 to 16,000 estimated tokens of page: under the room, in the band between the two counts, and over both.
@pytest.mark.parametrize("rows", [600, 800, 880, 960, 1200])
def test_a_page_called_whole_is_whole_and_a_longer_one_is_its_outline_never_a_cut(app, site, turn, rows):
    site.put("/tides", _page(rows))
    address = f"{site.url}/tides"
    done = turn(f"What does {address} say?", call("read_page", url=address), say("It lists high water."))
    (result,) = [m["content"] for m in done.asked()[1]["messages"] if m.get("role") == "tool"]
    whole = "(the whole page)" in result
    assert CUT not in result
    assert whole == (f"Row {rows - 1}:" in result and f"Row {rows // 2}:" in result)
    # 12,500 of the endpoint's tokens a result, at its 1.25 tokens per estimated one before any call: 10,000.
    assert whole == (rows == 600)
