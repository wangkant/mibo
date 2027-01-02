"""What the sidebar holds under the character and the agents (sidetasks.js, sidechats.js): the scheduled tasks, each with
when it comes next or what it is at, a press that opens the chat at the newest message about it and the menu it has in the
chat; and the conversations held in the main chat, by day, each opening the chat where it began, renamed in place and
deleted after one question with a moment to take it back, a new one begun from the chat's box. Neither list is there while
there is nothing in it, and the character's card says what it does only while it does something. In the chat, a table wider
than the column takes the room beside it."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.text import i18n

pytestmark = pytest.mark.browser

PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "rule": {"repeat": "daily", "time": "08:00"}}


def _said(role: str, text: str, days: int, **more) -> dict:
    at = datetime.now().astimezone() - timedelta(days=days)
    return {"role": role, "text": text, "at": at.isoformat(timespec="seconds"), **more}


def _page(app, browser, **opened):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", **opened)
    page.page.locator("#side-agent-new").wait_for(state="attached")
    return page


def _tasks(app) -> dict:
    return {row["title"]: row for row in app.get("/api/chats").json()["tasks"]}


def _title(page) -> list[str]:
    return page.page.locator(".side-group:has(.side-task) .side-chat-title").all_text_contents()


@pytest.fixture
def pill(app):
    """A daily reminder the main chat has told of once, days of other talk ago."""
    app.post("/api/schedule", {"action": "create", "fields": PILL})
    ident = _tasks(app)["Pill"]["id"]
    app.workspace.main_chat.append([
        _said("assistant", "Take the pill now", 20, task={"id": ident, "title": "Pill", "kind": "remind", "due": 1}),
        *[_said("user" if n % 2 else "assistant", f"Line {n}\n" * 4, 10) for n in range(40)]])
    return ident


def test_a_conversation_opens_the_chat_where_it_began(app, browser):
    app.workspace.main_chat.append([
        _said("user", "Compare the two leases", 30), _said("assistant", "The second is cheaper.\n" * 30, 30),
        _said("user", "Draft the weekly report", 3), _said("assistant", "Here it is.\n" * 60, 3),
        _said("user", "Find a train to Porto", 0), _said("assistant", "At 9:14.\n" * 60, 0)])
    page = _page(app, browser)
    p = page.page
    assert p.locator(".side-group:has(.side-talk)").evaluate_all(
        "all => all.map((one) => [...one.querySelectorAll('h2, .side-chat-title')].map((node) => node.textContent))") == [
        [i18n.t("app.today", "en"), "Find a train to Porto"], [i18n.t("app.week", "en"), "Draft the weekly report"],
        [i18n.t("app.earlier", "en"), "Compare the two leases"]]
    p.locator(".side-talk", has_text="Draft the weekly report").locator(".side-chat-open").click()
    begun = p.locator(".me", has_text="Draft the weekly report")
    expect(begun).to_be_in_viewport()
    p.wait_for_function("""() => {
      const day = [...document.querySelectorAll(".chat-messages > .day")][1].getBoundingClientRect();
      const top = document.querySelector(".chat-scroll").getBoundingClientRect().top;
      return day.top >= top - 1 && day.top < top + 120; }""")
    # The card is the character's name alone.
    assert p.locator("#side-main-sub").text_content() == ""
    assert p.locator("#side-main-badge").is_hidden() and p.locator(".side-tasks").count() == 0
    assert page.errors == [] and page.missing_words("en") == []


def _talks(app) -> list[str]:
    return [row["title"] for row in app.get("/api/chats").json()["talks"]]


def test_a_conversations_menu_renames_it_and_deletes_it_after_one_question_and_takes_the_deletion_back(app, browser):
    app.workspace.main_chat.append([
        _said("user", "Compare the two leases", 3), _said("assistant", "The second is cheaper.", 3),
        _said("user", "Find a train to Porto", 0), _said("assistant", "At 9:14.", 0)])
    page = _page(app, browser)
    p = page.page
    words = i18n.catalog("en")["app"]

    def menu(row, entry: str) -> None:
        row.hover()
        row.locator(".side-chat-more").click()
        p.locator(entry).click()
    menu(p.locator(".side-talk", has_text="Compare the two leases"), "#side-rename")
    name = p.locator(".side-talk input")
    name.fill("Leases")
    name.press("Enter")
    row = p.locator(".side-talk", has_text="Leases")
    row.wait_for()
    assert _talks(app) == ["Find a train to Porto", "Leases"]
    menu(row, "#side-delete")
    asked = p.locator("dialog.confirm")
    expect(asked.locator(".confirm-text")).to_have_text(words["deleteTalkNote"])
    asked.locator(".confirm-ok").click()
    row.locator(".side-when", has_text=words["deleted"]).wait_for()
    assert _talks(app) == ["Find a train to Porto"]
    expect(p.locator(".chat-main .me", has_text="Compare the two leases")).to_have_count(0)
    expect(row.locator(".pa-btn")).to_be_focused()
    p.keyboard.press("Enter")
    expect(row.locator(".side-chat-open")).to_be_focused()
    expect(p.locator(".chat-main .me", has_text="Compare the two leases")).to_have_count(1)
    assert _talks(app) == ["Find a train to Porto", "Leases"] and row.locator(".pa-btn").count() == 0
    assert page.errors == [] and page.missing_words("en") == []


def test_new_topic_in_the_chats_box_begins_a_conversation_the_sidebar_lists_at_once(app, browser):
    app.workspace.main_chat.append([_said("user", "Find a train to Porto", 0), _said("assistant", "At 9:14.", 0)])
    page = _page(app, browser)
    p = page.page
    words = i18n.catalog("en")["app"]
    p.locator(".chat-main .chat-new-talk").click()
    p.locator(".chat-main .chat-talk", has_text=words["newTalk"]).wait_for()
    expect(p.locator(".side-talk .side-chat-title").first).to_have_text(words["newTalk"])
    expect(p.locator(".chat-input:visible")).to_be_focused()
    # The line says it alone: no second one for the cleared context.
    assert p.locator(".chat-main .chat-compacted").count() == 1 and _talks(app) == ["", "Find a train to Porto"]
    assert page.errors == [] and page.missing_words("en") == []


def test_a_new_home_has_no_empty_lists(app, browser):
    page = _page(app, browser)
    group = page.page.locator(".side-group")
    assert group.count() == 1 and group.locator("li:visible").all_inner_texts() == [
        i18n.t("agents.new", "en"), i18n.t("agents.import", "en")]
    assert page.errors == []


def test_a_task_shows_when_it_comes_and_opens_the_chat_at_what_it_said_last(app, browser, pill):
    page = _page(app, browser)
    p = page.page
    row = p.locator(".side-task")
    assert row.locator(".side-when").text_content().endswith("08:00")
    row.locator(".side-chat-open").click()
    expect(p.locator(".chat-main .line", has_text="Take the pill now").first).to_be_in_viewport()
    assert page.errors == [] and page.missing_words("en") == []


def test_a_tasks_menu_pauses_and_deletes_it_there_and_takes_the_deletion_back(app, browser, pill):
    page = _page(app, browser)
    p = page.page
    row, words = p.locator(".side-task"), i18n.catalog("en")["schedulechat"]

    def press(key: str) -> None:
        row.hover()
        row.locator(".side-chat-more").click()
        p.locator(f"#task-menu [data-key={key}]").click()
    press("pause")
    row.locator(".side-when", has_text=words["notice"]).wait_for()
    p.locator('.side-task[data-state="paused"]').wait_for()
    press("change")
    expect(p.locator(".chat-input:visible")).to_have_value(words["menu"]["changeText"].replace("{title}", "Pill"))
    press("delete")
    row.locator(".side-when", has_text=words["menu"]["deleted"]).wait_for()
    assert _tasks(app) == {}
    expect(row.locator(".pa-btn")).to_be_focused()
    p.keyboard.press("Enter")
    row.locator(".side-when", has_text=words["undone"]).wait_for()
    expect(row.locator(".side-chat-open")).to_be_focused()
    assert "Pill" in _tasks(app)
    expect(row.locator(".side-chat-open")).to_be_enabled()
    assert row.locator(".pa-btn").count() == 0 and page.errors == []


def test_the_folded_sidebar_has_a_mark_for_each_list_which_opens_it_there(app, browser, pill):
    states = {}

    def route(r) -> None:
        value = r.fetch().json()
        value["tasks"][0].update(states)
        r.fulfill(json=value)
    page = _page(app, browser, first=lambda p: p.route("**/api/chats", route))
    p = page.page
    marks = p.locator(".side-place")
    assert not marks.first.is_visible(), "the lists themselves are there"
    p.locator("#side-toggle").click()
    search = p.locator("#side-search")
    assert search.is_visible() and marks.count() == 2
    centres = p.locator("#side-toggle, #side-search, .who-face, #side-agent-new svg, .side-place svg.i, #side-settings svg").evaluate_all(
        "all => all.map((one) => one.getBoundingClientRect()).map((at) => at.left + at.width / 2)")
    assert centres == [27.0] * 7, "one column"
    tip = p.locator(".side-tip")
    for mark, name in ((search, "app.search"), (marks.first, "app.tasks"), (marks.last, "app.nav")):
        mark.hover()
        expect(tip.locator("span")).to_have_text(i18n.t(name, "en"))
    # A sign only while something happens there.
    badge = marks.first.locator(".run-badge")
    assert badge.is_hidden()
    states.update(state="asking")
    p.evaluate("window.paChats()")
    badge.wait_for()
    marks.first.hover()
    expect(tip.locator("small")).to_have_text(i18n.t("activity.status.asked", "en"))
    marks.last.click()
    expect(p.locator(".side-talk .side-chat-open").first).to_be_focused()
    p.keyboard.press("Escape")
    marks.first.click()
    expect(p.locator(".side-task .side-chat-open")).to_be_focused()
    assert page.errors == [] and page.missing_words("en") == []


def test_many_tasks_show_the_next_ones_and_the_rest_when_asked(app, browser):
    for hour in range(8, 14):
        app.post("/api/schedule", {"action": "create", "fields": {**PILL, "title": f"Pill {hour} with breakfast and some water",
                                                                  "rule": {"repeat": "daily", "time": f"{hour:02}:00"}}})
    page = _page(app, browser)
    more = page.page.locator(".side-more")
    order = [row["title"] for row in app.get("/api/chats").json()["tasks"]]
    assert _title(page) == order[:4] and more.text_content() == i18n.t("app.all", "en", n=6)
    more.click()
    assert _title(page) == order and more.text_content() == i18n.t("app.fewer", "en")
    # A task the chat holds nothing about has its menu.
    page.page.locator(".side-task .side-chat-open").first.click()
    page.page.locator("#task-menu").wait_for()
    # Deleted with the keys alone, it stands in its place with its undo, which has them until they go elsewhere.
    page.page.keyboard.press("Escape")
    page.page.locator(".side-task .side-chat-more").nth(2).focus()
    page.page.keyboard.press("Enter")
    page.page.locator("#task-menu").wait_for()
    page.page.keyboard.press("End")
    page.page.keyboard.press("Enter")
    undo = page.page.locator(".side-task .pa-btn")
    expect(undo).to_be_focused()
    page.settle()
    assert _title(page) == order and len(_tasks(app)) == 5
    edge = "(one) => one.getBoundingClientRect().right"
    assert undo.evaluate(edge) <= page.page.locator("#side-main").evaluate(edge)
    assert page.errors == []


def test_a_wide_table_takes_the_room_beside_the_column(app, browser):
    cells = " | ".join(f"A longer heading {n}" for n in range(9))
    app.workspace.main_chat.append([_said("user", "Compare them", 0),
                                    _said("assistant", f"| {cells} |\n|{'---|' * 9}\n| {cells} |", 0)])
    page = _page(app, browser, width=1600, height=900)
    size = """() => { const box = (one) => document.querySelector(one).getBoundingClientRect();
      const [table, column, chat] = [".say-table", ".chat-thread", ".chat-scroll"].map(box);
      return [table.right - column.right, chat.right - table.right, table.left - column.left]; }"""
    past, spare, start = page.page.evaluate(size)
    assert past > 150 and spare >= 24 and start >= 0
    # In a narrow window it keeps to the column and scrolls in its own box.
    page.page.set_viewport_size({"width": 760, "height": 900})
    assert page.page.evaluate(size)[0] <= 0
    assert page.page.evaluate("() => { const one = document.querySelector('.chat-scroll'); return one.scrollWidth <= one.clientWidth; }")
    assert page.errors == []
