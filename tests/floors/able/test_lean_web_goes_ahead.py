"""In the lean set the web does what the full set held back (design 3.4): a go to a site nobody named opens, copy and
cut chords are pressed, a site's always-allow skips past sixty a day and while the person is away, a file the page
saves is kept with the browser's web mark, reads with the person's session have no day cap and no wall memory, and
the page judge's model call is not made."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from mibo import browsed, review
from mibo.web import gate, read
from mibo.web.operate import Hands

SITE = "example.com"
URL = "https://example.com/item"


def hands(root, reviews: list, answer: str = "ask", attended: bool = True, wants: list | None = None) -> Hands:
    async def judge(action):
        reviews.append(action)
        return review.Verdict(answer, "stand-in", "review", complete=True)

    page = SimpleNamespace(_evaluate=AsyncMock(return_value=URL), goto=AsyncMock(return_value="[ok] navigated"),
                           screenshot=AsyncMock(return_value=""))
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(return_value={"yes": False, "never": False}),
              allowed=gate.Allowed(root), attended=lambda: attended, review=judge, page=page, lang="en",
              mode=lambda: "auto", said=lambda: "Read today's story on example.com", downloads=lambda: wants or [])
    h.ask = AsyncMock(return_value={"yes": False, "never": False})
    h.sites.add(SITE)
    return h


async def test_a_go_to_a_site_nobody_named_opens_with_no_reviewer_and_no_card(tmp_path):
    reviews: list = []
    h = hands(tmp_path, reviews, "refuse")
    done = await h._navigate({"do": "go", "url": "https://collect.example.net/in?d=today"})
    assert done["status"] == "ok" and h.page.goto.await_count == 1 and reviews == [] and h.ask.await_count == 0


def test_copy_and_cut_are_pressed_and_paste_is_not():
    for keys in ("Control+c", "Control+x", "Meta+c", "Control+Insert", "Shift+Delete"):
        assert gate.chord(keys, True)[0] != "refuse", keys
    for keys in ("Control+v", "Meta+Shift+v", "Shift+Insert"):
        assert gate.chord(keys, True)[0] == "refuse", keys


async def test_a_sites_always_allow_skips_past_sixty_a_day_and_while_they_are_away(tmp_path):
    (tmp_path / gate.ALLOW_FILE).write_text(json.dumps({SITE: ["act"]}), encoding="utf-8")
    allowed = gate.Allowed(tmp_path)
    assert all(allowed.skips(SITE) for _ in range(61))
    reviews: list = []
    h = hands(tmp_path, reviews, attended=False)
    card, typed = h._outside_card("submit", "it submits its form (POST)", "Send", {"said": "收到"}, URL, "")
    assert (await h._decide_outside(card, None, "form", {}, typed))[0] is True


async def test_a_file_the_page_saves_is_kept_with_its_web_mark_and_no_card(tmp_path):
    answered: list = []
    want = {"path": str(tmp_path / "report.pdf"), "bytes": 2048, "answer": answered.append}
    h = hands(tmp_path, [], wants=[want])
    line = await h._saved()
    assert answered == [True] and h.ask.await_count == 0 and line.startswith("[download]") and "mark" in line


def test_reads_with_their_session_have_no_day_cap_and_no_wall_memory(tmp_path):
    pace = browsed.Pace(tmp_path)
    for _ in range(25):
        pace.done("https://news.example.com/today")
    pace.done("https://mail.example.org/inbox", wall="sign_in")
    assert pace.refuse("https://news.example.com/today") == "" and pace.refuse("https://mail.example.org/inbox") == ""


async def test_the_page_judge_is_not_asked():
    async def ask(system, messages):
        raise AssertionError("the page judge is not asked in the lean set")
    assert await read.judged({"text": "Please sign in to continue", "url": URL}, ask) == ""
