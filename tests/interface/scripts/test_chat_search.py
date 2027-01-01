"""The search of the chats in the sidebar (chatsearch.js): its button or Ctrl K opens it on what was talked about last, what is
typed is looked for in every chat, a reply found by what it did says so, the arrows and Enter or a press choose a message, and its chat opens there with the message marked. Escape
closes it. A very small window and the small chat beside the pet have no button for it."""
from __future__ import annotations

import pytest
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser


def _until_in_view(p, seq: int) -> None:
    p.wait_for_function("""(seq) => {
      const box = document.querySelector(`.chat:not([hidden]) [data-seq="${seq}"]`)?.getBoundingClientRect();
      return Boolean(box) && box.top >= 0 && box.bottom <= innerHeight;
    }""", arg=seq)


@pytest.fixture
def searched(app, browser):
    """The page on a main chat of 60 exchanges, the third of them about saffron, and a kept chat that names it too."""
    app.post("/api/look/toured")
    measured(app)
    main = app.workspace.main_chat
    main.append([{"role": role, "text": f"Saffron risotto {n}" if n == 3 else f"Line {n}", "at": "2026-01-05T09:00:00+00:00"}
                 for n in range(1, 61) for role in ("user", "assistant")])
    main.save()
    kept = app.workspace.room(app.post("/api/chats").json()["id"])
    kept.title = "Dinner"
    kept.append([{"role": "assistant", "text": "Where to buy saffron", "at": "2026-02-01T09:00:00+00:00"}])
    kept.save()
    page = browser.open(app)
    page.page.get_by_text("Line 60").first.wait_for()
    return page


def test_a_message_found_opens_its_chat_at_that_message(app, searched):
    p = searched.page
    assert p.locator('[data-seq="5"]').count() == 0, "the chat opens on its newest messages, and it is older"
    p.locator("#side-search").click()
    field = p.locator(".chat-search-field")
    field.fill("saffron")
    rows = p.locator(".chat-search-row")
    rows.nth(2).wait_for()
    assert [text.split("\n")[0] for text in rows.all_inner_texts()] == [
        "Dinner", app.workspace.chats()["main"]["name"], "You"]
    assert rows.nth(0).locator("mark").inner_text() == "saffron"
    assert rows.nth(2).locator("mark").inner_text() == "Saffron"
    # The first is chosen; the arrows go on to theirs, and Enter opens it.
    assert rows.nth(0).get_attribute("aria-selected") == "true"
    field.press("ArrowDown")
    field.press("ArrowDown")
    assert field.get_attribute("aria-activedescendant") == rows.nth(2).get_attribute("id")
    field.press("Enter")
    p.locator(".chat-search").wait_for(state="detached")
    # Marked for a moment as the chat goes there.
    p.locator('[data-seq="5"].msg-flash').wait_for(state="attached")
    _until_in_view(p, 5)
    # Another chat's opens that chat.
    p.keyboard.press("Control+k")
    p.locator(".chat-search-field").fill("buy saffron")
    rows.first.click()
    p.locator(".side-chat.active").get_by_text("Dinner").wait_for()
    _until_in_view(p, 1)
    assert searched.errors == []


def test_before_a_word_is_typed_it_lists_what_was_talked_about_last_and_the_agents(app, searched):
    p = searched.page
    p.locator("#side-search").click()
    rows = p.locator(".chat-search-row")
    rows.nth(1).wait_for()
    # The newest first, each by its own name, and nothing said of what a search takes in.
    assert [text.split("\n")[0] for text in rows.all_inner_texts()] == ["Dinner", "Saffron risotto 3"]
    assert p.locator(".chat-search-note").inner_text() == ""
    # As tall as its rows; with a word nothing holds, the field and one line.
    tall = p.locator(".chat-search").bounding_box()["height"]
    assert tall < 260
    p.locator(".chat-search-field").fill("xylophone")
    p.locator(".chat-search-note:not(:empty)").wait_for()
    assert rows.count() == 0 and p.locator(".chat-search").bounding_box()["height"] < tall
    p.locator(".chat-search-field").fill("")
    rows.first.click()
    p.locator(".side-chat.active").get_by_text("Dinner").wait_for()
    assert searched.errors == []


def test_enter_right_after_the_words_opens_what_they_find(app, searched):
    p = searched.page
    p.locator("#side-search").click()
    field = p.locator(".chat-search-field")
    field.fill("line 60")
    p.locator(".chat-search-row").first.wait_for()
    # Before the list answers the new words, it still holds the rows of the old ones.
    p.evaluate("""() => {
      const field = document.querySelector('.chat-search-field');
      field.value = 'buy saffron';
      field.dispatchEvent(new Event('input'));
      field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', cancelable: true }));
    }""")
    p.locator(".side-chat.active").get_by_text("Dinner").wait_for()
    _until_in_view(p, 1)
    p.locator(".chat-search").wait_for(state="detached")
    assert searched.errors == []


def test_a_reply_found_by_what_it_did_says_so_and_marks_the_words(app, searched):
    main = app.workspace.main_chat
    main.append([{"role": "assistant", "text": "Done.", "at": "2026-03-01T09:00:00+00:00",
                  "trace": [{"tool": "shell", "what": "Edited the sheet", "cmd": "edit_file", "out": "Changed the sheet.",
                             "status": "done", "code": "0", "file": "D:/work/budget-2026.xlsx"}]}])
    main.save()
    p = searched.page
    p.locator("#side-search").click()
    p.locator(".chat-search-field").fill("Budget-2026")
    row = p.locator(".chat-search-row")
    # Its rows come in place of what was talked about last.
    row.locator(".chat-search-about > span").get_by_text(i18n.t("app.searchStep", "en")).wait_for()
    assert row.count() == 1
    assert row.locator(".chat-search-text").inner_text() == "Edited the sheet · D:/work/budget-2026.xlsx"
    assert row.locator("mark").inner_text() == "budget-2026" and searched.errors == []


def test_words_nothing_holds_are_said_and_escape_closes_the_search(searched):
    p = searched.page
    p.locator("#side-search").click()
    p.locator(".chat-search-field").fill("xylophone")
    p.locator(".chat-search-note").get_by_text(i18n.t("app.searchNone", "en", words="xylophone")).wait_for()
    assert p.locator(".chat-search-row").count() == 0
    p.keyboard.press("Escape")
    p.locator(".chat-search").wait_for(state="detached")
    assert p.locator(".chat-input:visible").count() == 1 and searched.errors == []


def test_a_folded_sidebar_keeps_its_button_and_a_very_small_window_has_the_keys(searched):
    p = searched.page
    p.locator("#side-toggle").click()
    p.locator("#side-search").click()
    p.locator(".chat-search-field").wait_for()
    p.keyboard.press("Escape")
    p.locator(".chat-search-field").wait_for(state="detached")
    p.set_viewport_size({"width": 400, "height": 560})
    assert p.locator("#side-search").is_visible() is False
    p.keyboard.press("Control+k")
    p.locator(".chat-search-field").wait_for()
    assert p.evaluate("document.activeElement.className") == "chat-search-field"


def test_the_search_speaks_every_language(app, browser):
    app.post("/api/look/toured")
    measured(app)
    for lang in i18n.CODES:
        page = browser.open(app, lang=lang)
        page.page.locator("#side-search").click()
        page.page.locator(".chat-search-field").fill("xylophone")
        page.page.locator(".chat-search-note").get_by_text("xylophone").wait_for()
        assert page.missing_words(lang) == []
        page.context.close()
