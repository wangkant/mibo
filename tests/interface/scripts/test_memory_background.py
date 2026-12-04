"""Settings › 记忆 (setup/memory.js) against the app: what still holds and has moved out of every reply's reach is
under its own heading, folded, with its count; each row can be moved back, rewritten or forgotten, and one moved
back is among the kept items again."""
from __future__ import annotations

import time

import pytest
from harness.page import measured

from mibo import person

pytestmark = pytest.mark.browser

SECTION = ".setup-section-memory"


def test_background_items_are_under_a_folded_heading_with_their_count_and_move_back(app, browser):
    app.post("/api/look/toured")
    measured(app)
    for fact in ("住在杭州", "在学吉他", "养了一只橘猫"):  # copy: voice
        assert app.post("/api/person/add", {"text": fact}).status_code == 200
    store = app.workspace.character.agent.person_store
    for f in store.facts():
        if f["text"] != "住在杭州":  # copy: voice
            f.update(status=person.BACKGROUND, moved=time.time())
    app.workspace.character.agent._save_person()
    page = browser.open(app, lang="zh")
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part='memory']").click()
    fold = p.locator(f"{SECTION} .setup-memory-background")
    fold.wait_for()
    # Closed until opened, its count in the heading.
    assert fold.get_attribute("open") is None and fold.locator("summary").inner_text().strip() == "后台记忆（2）"
    assert p.locator(f"{SECTION} .setup-memory-groups .setup-memory-text").all_inner_texts() == ["住在杭州"]
    fold.locator("summary").click()
    assert fold.locator(".setup-help").first.inner_text().startswith("这些内容仍然成立")
    rows = fold.locator(".setup-memory-item")
    assert rows.count() == 2
    rows.filter(has_text="在学吉他").get_by_role("button", name="移回").click()
    p.locator(f"{SECTION} .setup-memory-groups .setup-memory-text", has_text="在学吉他").wait_for()
    assert fold.locator("summary").inner_text().strip() == "后台记忆（1）"
    assert [f["text"] for f in app.get("/api/person").json()["background"]] == ["养了一只橘猫"]
    assert page.errors == [] and page.refused == []
