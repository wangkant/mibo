"""In the lean set the web does what the full set held back (design 3.4): a site's always-allow goes past sixty acts a day,
and the page judge's model call is not made."""
from __future__ import annotations

import json

from mibo.web import gate, read

SITE = "example.com"


def test_a_sites_always_allow_goes_past_sixty_a_day(tmp_path):
    (tmp_path / gate.ALLOW_FILE).write_text(json.dumps({SITE: ["act"]}), encoding="utf-8")
    allowed = gate.Allowed(tmp_path)
    assert all(allowed.skips(SITE) for _ in range(61))


async def test_the_page_judge_is_not_asked():
    async def ask(system, messages):
        raise AssertionError("the page judge is not asked in the lean set")
    assert await read.judged({"text": "Please sign in to continue", "url": "https://example.com/item"}, ask) == ""
