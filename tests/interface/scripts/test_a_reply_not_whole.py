"""What the chat shows of a reply that did not come or is not whole (chatthread.js reason): why, in one sentence that says when
requests are taken again, the provider's own sentence on a press, what there is to do at the latest one alone, and Continue under
the latest reply, which has it go on."""
from __future__ import annotations

import os
import threading
import time

import pytest
from harness.folders import granted
from harness.home import restarted
from harness.model import call, cut, fail, hang, say
from harness.page import measured
from harness.wait import until

from mibo.engine import loop
from mibo.text import i18n

pytestmark = pytest.mark.browser

NOTICE = ".notice .why"
MARK = ".line .msg-stopped .why"
GO_ON = ".act-go-on .pa-btn:visible"
PLAN = call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}])


def _page(browser, app, asked: bool = False):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.locator(MARK if asked else ".chat-empty .chat-input:visible").wait_for()
    return page


def _t(key: str, **values) -> str:
    return i18n.t(key, "en", **values)


def test_why_a_reply_did_not_come_opens_to_the_providers_own_sentence(app, model, browser):
    page = _page(browser, app)
    model.script(fail(503, {"error": {"message": "The <b>server</b> is overloaded, please try again later"}}))
    page.type("What are tide pools?")
    notice = page.page.locator(NOTICE)
    notice.wait_for()
    said, more = page.page.locator(".notice .why-said"), page.page.locator(".notice .why-more")
    assert notice.inner_text() == f"{_t('chat.model_down')} {_t('activity.more')}" and said.is_hidden()
    more.click()
    assert said.inner_text() == _t("chat.providerSaid", said="The <b>server</b> is overloaded, please try again later")
    assert more.get_attribute("aria-expanded") == "true"
    more.click()
    assert said.is_hidden()
    # Kept with the message: there after the page is loaded again.
    page.reload()
    page.page.locator(NOTICE).wait_for()
    assert _t("chat.model_down") in page.page.locator(NOTICE).inner_text() and page.refused == []


def test_a_limit_says_when_it_ends_while_it_lasts(app, model, browser):
    page = _page(browser, app)
    limited = fail(429, {"error": {"message": "Rate limit exceeded: free-models-per-day"}}, {"Retry-After": "7200"})
    model.script(limited)
    page.type("What are tide pools?")
    page.page.locator(NOTICE).wait_for()
    until = app.get("/api/chat/history").json()["messages"][-1]["why"]["until"]
    said = page.page.evaluate("""(at) => {
      const time = new Date(at * 1000);
      const today = time.toDateString() === new Date().toDateString();
      return time.toLocaleString(paI18n.locale, { ...(today ? {} : { month: "short", day: "numeric" }),
        hour: "numeric", minute: "2-digit" });
    }""", until)
    assert page.page.locator(NOTICE).inner_text() == f"{_t('chat.limitedUntil', time=said)} {_t('activity.more')}"
    # Once it is over nothing speaks of it.
    page.page.clock.install(time=time.time() + 7300)
    page.reload()
    page.page.locator(NOTICE).wait_for()
    assert said not in page.page.locator(NOTICE).inner_text() and page.errors == []


def test_what_to_do_about_a_failure_stands_at_the_latest_alone_and_no_line_parts_it_from_its_message(app, browser):
    app.workspace._main.append([{"role": "user", "text": f"Question {n}", "failed": "key_rejected"}
                                for n in range(3)])
    app.workspace._save_chat(app.workspace._main)
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    notices = page.page.locator(".notice")
    notices.nth(2).wait_for()
    assert [notices.nth(n).locator("button:visible").count() for n in range(3)] == [0, 0, 2]
    lines = "(rows) => rows.map((row) => [getComputedStyle(row, '::before').content, getComputedStyle(row).borderTopWidth])"
    assert notices.evaluate_all(lines) == [["none", "0px"]] * 3 and page.errors == []


def test_a_reply_cut_at_the_models_limit_is_marked_and_continues_on_a_press(app, model, browser):
    page = _page(browser, app)
    model.script(*[cut(f"Part {n} of the tide tables. ") for n in range(4)], say("Part 4, and that is all."))
    page.type("Write out the tide tables")
    page.page.locator(MARK).wait_for()
    assert page.page.locator(MARK).inner_text() == _t("chat.short")
    page.page.locator(GO_ON).click()
    page.page.get_by_text("Part 4, and that is all.").wait_for()
    # The words it sends are theirs in the thread, and only the latest reply offers it.
    assert page.page.locator(".me .bubble").last.inner_text() == _t("activity.goOnSaid")
    assert page.page.locator(GO_ON).count() == 0 and page.errors == []


def test_a_task_that_could_not_be_finished_says_why_and_continues_on_a_press(app, model, browser, monkeypatch):
    # A service that failed mid-turn is not waited for.
    monkeypatch.setattr(loop, "UNREACHED_S", 0.0)
    page = _page(browser, app)
    model.script(PLAN, fail(503, {"error": {"message": "Server Overloaded"}}), fail(503, {"error": {"message": "Server Overloaded"}}))
    page.type("Plan the weekend")
    mark = page.page.locator(MARK)
    mark.wait_for()
    assert mark.inner_text() == f"{_t('chat.model_down')} {_t('activity.more')}"
    mark.locator(".why-more").click()
    assert mark.locator(".why-said").inner_text() == _t("chat.providerSaid", said="Server Overloaded")
    model.script(say("The beach is picked."))
    page.page.locator(GO_ON).click()
    page.page.get_by_text("The beach is picked.").wait_for()
    assert page.errors == []


def test_a_reply_the_app_closed_on_shows_what_it_did_with_its_undo_and_goes_on_from_there(app, model, browser, tmp_path):
    (tmp_path / "notes").mkdir()
    folder = granted(app, tmp_path / "notes")
    model.script(call("write_file", path="tides.txt", content="High water at 7.", folder=str(folder)), hang())
    threading.Thread(target=app.post, args=("/api/chat", {"text": "Write the tide note, then look at it"}), daemon=True).start()
    until(lambda: len(model.asked()) == 2, 60, 0.05, "the note written")
    again = restarted(app)
    try:
        page = _page(browser, again, asked=True)
        assert page.page.locator(MARK).inner_text() == _t("chat.interrupted")
        # What it did is told, so nothing offers to do it again.
        assert page.page.locator(".msg-again, .unanswered").count() == 0
        page.page.locator(".act-head").first.click()
        page.page.get_by_text("tides.txt").first.wait_for()
        if place := os.environ.get("OUT"):
            for width in (1200, 400):
                page.page.set_viewport_size({"width": width, "height": 800})
                page.page.screenshot(path=f"{place}/cut-off-{width}.png")
        page.page.get_by_role("button", name=_t("activity.undoTurn")).click()
        until(lambda: not (folder / "tides.txt").exists(), 20, 0.05, "the note taken back")
        model.script(say("The note is as you wanted it."))
        page.page.locator(GO_ON).click()
        page.page.get_by_text("The note is as you wanted it.").wait_for()
        assert page.errors == []
    finally:
        again.close()


def test_in_a_narrow_window_each_action_of_a_notice_starts_where_its_words_do(app, model, browser):
    page = _page(browser, app)
    model.script(fail(429, {"error": {"message": "Too many requests"}}))
    page.type("What are tide pools?")
    page.page.locator(NOTICE).wait_for()
    page.page.set_viewport_size({"width": 340, "height": 800})
    # As long as the Russian ones, so that one stands under the other.
    page.page.evaluate("""() => {
      for (const one of document.querySelectorAll(".notice .pa-btn")) one.textContent += " and more";
    }""")
    page.page.wait_for_function("""() => {
      const words = document.querySelector(".notice .why").getBoundingClientRect();
      const acts = [...document.querySelectorAll(".notice .pa-btn")].map((one) => one.getBoundingClientRect());
      return acts.length === 2 && acts[0].bottom < acts[1].top && acts.every((one) => Math.abs(one.left - words.left) < 2);
    }""")
