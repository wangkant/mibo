"""The menu of a scheduled task in the chat (schedulechat.js), on a message it brought and on its row where a reply listed
the tasks: it holds what the task can do now, a press does it with no form and no model, what came of it is said in
place, a deletion with its undo, and a change is begun in the message box in front of what is written there. Such a row says
the task's last result and its use of the model this month, and that of a new task its likely use."""
from __future__ import annotations

import pytest
from harness.model import call, say
from harness.page import measured
from harness.phones import TOPIC
from harness.wait import until

from mibo.feed import life
from mibo.model import spend
from mibo.panels.schedule import Board
from mibo.system import phone
from mibo.text import i18n

pytestmark = pytest.mark.browser

PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "rule": {"repeat": "daily", "time": "08:00"}}
FARES = {"title": "Fares", "kind": "task", "request": "Look up the fares", "rule": {"repeat": "weekdays", "time": "09:00"}}


def _words(key: str, **slots) -> str:
    return i18n.t(f"schedulechat.{key}", "en", **slots)


def _tasks(app) -> dict:
    return {t["title"]: t for t in app.get("/api/schedule").json()["tasks"]}


def _made(app, *fields) -> None:
    for one in fields:
        app.post("/api/schedule", {"action": "create", "fields": one})


def _page(app, browser, **opened):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", **opened)
    page.in_front()
    return page


@pytest.fixture
def told(app, browser):
    """The main chat with what the pill reminder said in it; its mark."""
    _made(app, PILL)
    task = _tasks(app)["Pill"]
    app.workspace.main_chat.append([{"role": "assistant", "text": "Take the pill", "task": {
        "id": task["id"], "title": "Pill", "kind": "remind", "due": 1796600000}}])
    page = _page(app, browser)
    page.page.locator(".task-mark").wait_for()
    yield page
    assert page.errors == []


def _open(page, within: str = ".task-mark") -> list[str]:
    page.page.locator(f"{within} .task-more").click()
    page.page.locator("#task-menu").wait_for()
    return page.page.locator("#task-menu [role=menuitem]").evaluate_all("all => all.map((one) => one.dataset.key)")


def _press(page, key: str) -> None:
    page.page.locator(f"#task-menu [data-key={key}]").click()


def test_a_reminder_is_told_again_paused_resumed_deleted_and_undone_from_its_message(app, told):
    p, kind = told.page, told.page.locator(".task-mark-state")
    assert _open(told) == ["later10", "later60", "change", "pause", "delete"]
    _press(told, "later10")
    kind.get_by_text(_words("next", next=until(lambda: _tasks(app)["Pill"]["retry"], 10, 0.05, "the time to come again"))).wait_for()
    assert _open(told)[3] == "pause"
    _press(told, "pause")
    kind.get_by_text(_words("notice"), exact=True).wait_for()
    assert not _tasks(app)["Pill"]["active"] and _open(told)[3] == "resume"
    _press(told, "resume")
    kind.get_by_text(_words("menu.resumed")).wait_for()
    assert _tasks(app)["Pill"]["active"]
    _open(told)
    _press(told, "delete")
    kind.get_by_text(_words("menu.deleted")).wait_for()
    assert _tasks(app) == {}
    # Gone meanwhile: the menu says so and offers nothing.
    p.locator(".task-more").click()
    kind.get_by_text(_words("menu.missing")).wait_for()
    assert p.locator("#task-menu").count() == 0


def test_a_deletion_is_undone_where_it_is_said(app, told):
    _open(told)
    _press(told, "delete")
    told.page.locator(".task-mark-state button").click()
    told.page.locator(".task-mark-state").get_by_text(_words("undone")).wait_for()
    assert _tasks(app)["Pill"]["active"]


def test_two_quick_presses_leave_one_menu_and_a_list_that_cannot_be_read_is_not_a_task_gone(told):
    p = told.page
    p.locator(".task-more").evaluate("""(more) => {
      window.menus = 0;
      new MutationObserver((changes) => changes.forEach(({ addedNodes }) => addedNodes.forEach((node) => {
        if (node.id === "task-menu") window.menus += 1;
      }))).observe(document.body, { childList: true });
      more.click();
      more.click();
    }""")
    until(lambda: p.evaluate("() => window.menus") == 2, 10, 0.05, "both presses answered")
    assert p.locator("#task-menu").count() == 1
    p.keyboard.press("Escape")
    assert p.locator("#task-menu").count() == 0
    p.route("**/api/schedule", lambda route: route.fulfill(status=500, json={}))
    p.locator(".task-more").click()
    p.locator(".task-mark-state").get_by_text(_words("menu.failed")).wait_for()


def test_a_task_is_sent_to_the_phone_or_no_longer_where_one_is_set(app, told):
    phone.keep(app.home, {"service": "ntfy", "address": TOPIC})
    kind = told.page.locator(".task-mark-state")
    for on, entry, outcome in ((True, "phone", "phoneAdded"), (False, "phoneOff", "phoneDropped")):
        assert _open(told) == ["later10", "later60", "change", "pause", "phone", "delete"]
        told.page.locator("#task-menu [data-key=phone]").get_by_text(_words(f"menu.{entry}"), exact=True).wait_for()
        _press(told, "phone")
        kind.get_by_text(_words(f"menu.{outcome}"), exact=True).wait_for()
        assert _tasks(app)["Pill"]["phone"] is on


def test_a_change_begins_in_the_message_box_before_what_is_written_there(app, told):
    box = told.page.locator(".chat-input")
    box.fill("9 in the evening")
    _open(told)
    _press(told, "change")
    assert box.input_value() == _words("menu.changeText", title="Pill") + "9 in the evening"
    assert told.page.evaluate("() => document.activeElement.matches('.chat-input')")


def test_the_menu_is_walked_and_left_by_keys(told):
    p = told.page
    p.locator(".task-more").focus()
    p.keyboard.press("Enter")
    p.locator("#task-menu").wait_for()
    key = "() => document.activeElement.dataset.key"
    assert p.evaluate(key) == "later10"
    p.keyboard.press("ArrowUp")
    assert p.evaluate(key) == "delete"
    p.keyboard.press("Escape")
    assert p.locator("#task-menu").count() == 0 and p.evaluate("() => document.activeElement.matches('.task-more')")


@pytest.mark.parametrize("width", [1200, 420])
def test_the_tasks_a_reply_lists_are_rows_each_with_its_time_and_menu(app, turn, browser, width):
    _made(app, {**PILL, "rule": {"repeat": "weekly", "days": [0, 1, 3, 4, 5], "time": "08:00"}}, FARES)
    app.post("/api/schedule", {"action": "pause", "id": _tasks(app)["Fares"]["id"]}, own_page=True)
    turn("What tasks do I have?", call("schedule_list"), say("You have two."))
    page = _page(app, browser, width=width)
    rows = page.page.locator(".task-note")
    rows.first.wait_for()
    assert rows.locator(".out-name").all_inner_texts() == ["Pill", "Fares"]
    about = rows.locator(".out-about").all_inner_texts()
    assert about[0].startswith("Mon, Tue, Thu, Fri, Sat 08:00 · ") and about[1] == "Weekdays 09:00 · " + _words("notice")
    # The next time comes last: it is never what a narrow window cuts off.
    assert rows.locator(".out-about").evaluate_all("all => all.every((one) => one.scrollWidth <= one.clientWidth)")
    assert _open(page, ".task-note:nth-child(2)") == ["run", "change", "resume", "delete"]
    box = page.page.locator("#task-menu").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
    _press(page, "resume")
    rows.nth(1).get_by_text(_words("menu.resumed")).wait_for()
    assert _tasks(app)["Fares"]["active"] and page.errors == []
    assert page.page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [1200, 420])
def test_a_listed_task_shows_its_last_result_and_its_use_this_month_and_a_new_one_its_rhythm_alone(app, turn, browser, monkeypatch, width):
    monkeypatch.setattr(Board, "_each", lambda self, task: (12000, 0.002))
    _made(app, FARES)
    kept = app.workspace.schedule.store.tasks[0]
    now = life.clock()
    kept.update(runs=[{"at": now, "due": now, "state": "done", "text": "**Lisbon** from 89 EUR on Friday", "tokens": 9, "cost": 0.1}],
                use={"month": spend.month_of(now), "tokens": 90000, "cost": 0.21})
    turn("Sum up the week every Monday at 9", call("schedule_create", title="Week", kind="task", request="Sum up the week", when="Mondays at 9",
                                                  rule={"repeat": "weekly", "days": [0], "time": "09:00"}), say("Every Monday at 9."))
    turn("What tasks do I have?", call("schedule_list"), say("You have two."))
    page = _page(app, browser, width=width)
    made = page.page.locator(".task-note").first
    assert made.locator(".out-words").inner_text() == "Week\nMon 09:00"
    last = page.page.locator(".task-note:has(.task-more) .out-about").first.inner_text()
    assert " · Last result (" in last and last.endswith("): Lisbon from 89 EUR on Friday · Used this month: $0.21")
    assert page.page.evaluate("() => document.documentElement.scrollWidth <= innerWidth") and page.errors == []
    page.page.locator(".task-note .out-act").first.click()
    page.page.locator(".out-about").get_by_text(_words("undone")).wait_for()
