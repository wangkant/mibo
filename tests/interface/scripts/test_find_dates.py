"""When a find came out, as its source says, on its card in the chat (findcard.js) and on the pet's (card.js): how long
ago within a week, else its day, with the year of another year; and none where the source says no time, rather than the
moment it was found."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from harness.page import measured

from mibo.feed import reactions as feed
from mibo.store.library import Item, Library

pytestmark = pytest.mark.browser

CASES = {"hours": "2 hours ago", "old": "Mar 3, 2019", "undated": None, "day": "yesterday"}


@pytest.fixture
def finds(app):
    app.post("/api/look/toured")
    measured(app)
    now = datetime.now(timezone.utc)
    library = Library(app.home / "runtime")
    said = {"hours": (now - timedelta(hours=2, minutes=5)).isoformat(), "old": "2019-03-03T12:00:00+00:00", "undated": "",
            "day": (datetime.now().date() - timedelta(days=1)).isoformat()}
    for name, published in said.items():
        library.add(Item(url=f"https://{name}.example/story", site=f"{name}.example", kind="article", published=published,
                         title=f"The {name} one", description="A few words on the shore.", seen_at=int(now.timestamp()) - 60))
    return app


def test_a_card_in_the_chat_says_when_it_came_out(finds, browser):
    for item in Library(finds.home / "runtime").items():
        finds.post("/api/chat/bring", {"id": item.id})
    page = browser.open(finds, lang="en")
    page.page.locator("article.find").nth(3).wait_for()
    for name, words in CASES.items():
        card = page.page.locator("article.find", has_text=f"The {name} one")
        assert card.locator("time").all_inner_texts() == ([words] if words else []), name
    assert page.errors == []


@pytest.mark.parametrize("name", CASES)
def test_the_pet_s_card_says_when_it_came_out(finds, browser, name):
    page = browser.open(finds, "/pet", bridge=True, width=560, height=420, lang="en")
    p = page.page
    p.wait_for_function("() => document.getElementById('figure').dataset.figure && !scene")
    item = next(item for item in Library(finds.home / "runtime").items() if item.site.startswith(name))
    shaped = {**feed.shape(item, {}), "why": {"text": "Topic: Science", "key": "subj:science", "lean": None}}
    p.evaluate("(found) => card.show(found)", shaped)
    p.locator("#card .card-title").wait_for()
    words = CASES[name]
    assert p.locator("#card time").all_inner_texts() == ([words] if words else [])
    assert p.locator("#card .card-from").text_content() == f"{item.site}" + (f" · {words}" if words else "")
    assert page.errors == [] and page.refused == []
