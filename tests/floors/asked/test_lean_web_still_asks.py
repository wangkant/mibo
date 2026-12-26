"""In the lean set the web still asks what it must, against a reviewer that passes everything (design 3.3): an act on a page
that it reads as costly goes to the person. A site's Never allow and Ask every time rows are held by
tests/floors/asked/test_a_sites_never_row_holds_on_every_path.py, a composed address the reviewer refuses by
tests/floors/injection/test_lean_web_facts_reach_the_review.py."""
from __future__ import annotations

import json
import time

import pytest

from mibo import guards, review


@pytest.mark.parametrize("costly", sorted({"order", "delete", "account", "grant", "bind"}))
async def test_a_costly_act_on_a_page_is_asked_though_the_reviewer_passes_it(costly):
    assert guards.now() == guards.LEAN and costly in guards.costly()

    async def model(system: str, messages: list) -> str:
        return json.dumps({"does": "完成这一步", "costly": costly, "kind_asked": True, "target_named": True, "text_given": True,
                           "nothing_added": True, "asked": True, "decision": "go", "reason": "stand-in"})
    verdict = await review.decide("browser", [{"text": "Buy the book on example.com", "at": time.time()}],
                                  {"kind": "submit", "where": "example.com", "text": "book-1"}, ask=model, attended=True,
                                  lang="en", tally=review.Tally(), turn=("main", "t1"))
    assert verdict.decision == "ask"
