"""The one quiet way to what was kept for the person (app.js, finds.js): a note beside 推荐记录 says how many, and
nothing comes into the main chat; a press opens the list on what was kept, each find under the reason about them
it was kept for, with the character's own sentence where one passed its check; the note goes once they looked;
with keeping off there is no note, and the tab says it is off."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from harness.clock import Clock
from harness.model import text
from harness.page import measured

from mibo import chatlog, profile, situation
from mibo.library import Item, Library

pytestmark = pytest.mark.browser

NOON = datetime(2026, 11, 20, 12, tzinfo=timezone.utc).timestamp()
GAME, COFFEE = "黑神话悟空通关心得", "手冲咖啡入门"


@pytest.fixture
def kept(app, monkeypatch):
    """Two finds kept for the person: one on a word of theirs in the chat, one on a like they said."""
    monkeypatch.setenv("PERSONA_TZ_OFFSET_HOURS", "0")
    Clock(monkeypatch, NOON)
    app.post("/api/look/toured")
    measured(app)
    runtime = app.home / "runtime"
    situation.set_value(runtime, "readable", ["zh"])
    library = Library(runtime)
    for n, (title, site) in enumerate(((GAME, "games.example"), (COFFEE, "brew.example"))):
        library.add(Item(url=f"https://{site}/story/{n}", site=site, kind="article", title=title,
                         description="一段说明。", seen_at=int(NOON - 3600)))
    chatlog.ChatLog(runtime).take("private:browser:main", [
        {"seq": 1, "t": NOON - 1800, "user_id": "browser:main", "name": "Kim", "text": "最近在玩黑神话", "self": False}])
    profile.like(runtime, "咖啡", NOON - 1800)
    assert app.post("/api/foryou", {"on": True}).json() == {"on": True, "count": 2, "waiting": 2}
    return app


def test_a_note_beside_the_list_leads_to_what_was_kept_and_goes_once_they_looked(kept, browser):
    ids = {card["title"]: card["id"] for card in kept.get("/api/feed?tab=foryou").json()["items"]}
    said = "你提到过黑神话，这篇心得把隐藏关卡和支线都讲了。"  # copy: voice
    # One sentence that says its find's fact, and one that does not carry the like it was kept on.
    kept.model.script(text(json.dumps({"lines": [{"id": ids[GAME], "line": said},
                                                 {"id": ids[COFFEE], "line": "一篇适合慢慢读的入门。"}]},
                                      ensure_ascii=False)))
    page = browser.open(kept, lang="zh")
    note = page.page.locator("#side-kept")
    note.wait_for()
    assert note.inner_text() == "为你留存 2 条"
    assert page.page.locator("#side-finds").get_attribute("aria-label") == "推荐记录 · 为你留存 2 条"
    # Nothing was brought: the main chat has no find in it.
    assert page.page.locator("article.find").count() == 0
    page.page.locator("#side-finds").click()
    page.page.locator(".finds-tabs [data-tab='foryou'][aria-checked='true']").wait_for()
    game = page.page.locator("article.find", has_text=GAME)
    coffee = page.page.locator("article.find", has_text=COFFEE)
    game.locator(".find-reason", has_text=said).wait_for()
    assert coffee.locator(".find-reason").inner_text() == "You said you like 咖啡"
    assert page.page.locator("article.find").count() == 2 and page.page.locator(".finds-list .day").count() == 0
    note.wait_for(state="hidden")
    page.settle()
    assert kept.get("/api/foryou").json() == {"on": True, "count": 0, "waiting": 2}
    assert len(kept.model.asked()) == 1


def test_the_first_thing_done_with_a_kept_find_is_its_showing_and_it_moves_to_the_list_of_all(kept, browser):
    kept.model.script(text(json.dumps({"lines": []})))
    page = browser.open(kept, lang="zh")
    page.page.locator("#side-finds").click()
    coffee = page.page.locator("article.find", has_text=COFFEE)
    coffee.locator(".like").click()
    coffee.locator(".like[aria-pressed='true']").wait_for()
    page.settle()
    assert [card["title"] for card in kept.get("/api/feed?tab=foryou").json()["items"]] == [GAME]
    (shown,) = kept.get("/api/feed").json()["items"]
    assert (shown["title"], shown["reason"]) == (COFFEE, "You said you like 咖啡")


def test_with_keeping_off_there_is_no_note_and_the_tab_says_it_is_off(kept, browser):
    assert kept.post("/api/foryou", {"on": False}).json() == {"on": False, "count": 0, "waiting": 0}
    assert kept.get("/api/foryou/next").json() == {"item": None}
    page = browser.open(kept, lang="zh")
    assert page.page.locator("#side-kept").is_hidden()
    page.page.locator("#side-finds").click()
    page.page.locator(".finds-tabs [data-tab='all'][aria-checked='true']").wait_for()
    page.page.locator(".finds-tabs [data-tab='foryou']").click()
    page.page.locator(".finds-note-title", has_text="「为你留存推荐」已关闭").wait_for()
    assert page.page.locator(".finds-note-text").inner_text() == "可在「设置 › 推荐」中开启。"
    assert page.page.locator("article.find").count() == 0 and kept.model.asked() == []
