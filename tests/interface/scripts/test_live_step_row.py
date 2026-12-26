"""The waiting row's step under way and the finished reply's steps (activity.js, chat.css) against the app: a long
round of the model says "Thinking" with the time it has run; a skill read, a helper at work and a search of past
chats are named in the page's words, a helper's own step with its name, and a wait for the model service to answer
again as that; the time stays whole beside a step whose
sentence is longer than the row; and a plan of the task is titled by the step it is on, its list in the fold."""
from __future__ import annotations

import json
import re
import time

import pytest
from harness.model import call, hang, say
from harness.page import measured
from harness.wait import until

from mibo.text import i18n

pytestmark = pytest.mark.browser


def _chat(browser, app, **size):
    """The app's page past its first run, on the main chat."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, **size)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _under_way(page, app, model, step: dict) -> None:
    """A reply that never comes, and `step` written as lookups.ChatLookups writes the step it is on."""
    model.script(hang())
    box = page.page.locator(".chat-input:visible")
    box.fill("What is in my folder?")
    box.press("Enter")
    page.page.locator(".chat-send.stopping").wait_for()
    record = app.workspace.desktop / "chat-doing.json"
    until(lambda: model.asked() and record.exists(), seconds=30, step=0.05, what="the step record")
    turn = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps({"conversation": turn["conversation"], "turn": turn["turn"], "at": time.time(),
                                  "entries": [], "read": {}, **step}, ensure_ascii=False), encoding="utf-8")


def _row(page, head: str):
    """The waiting row once it says `head`: the step before may still stand there."""
    row = page.page.locator(".line.typing .doing")
    row.locator(".act-live-head").filter(has_text=head).wait_for()
    return row


def _stop(page) -> None:
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()


def test_a_long_wait_on_the_model_says_thinking_with_the_time_it_has_run(app, model, browser):
    page = _chat(browser, app)
    # The reply began before the round did: as far back as the round is written to have begun.
    began = time.time() - 150
    _under_way(page, app, model, {"tool": "write", "what": "", "since": began, "at": began})
    app.workspace._replying_at = began - 5
    doing = app.get("/api/chat/doing").json()["doing"]
    assert doing["tool"] == "write" and 150 <= doing["seconds"] <= 210 and "last" not in doing
    row = page.page.locator(".line.typing .doing")
    clock = row.locator(".act-live-time")
    clock.wait_for()
    # The first round of a reply, with no step before it: its words where the bare dots were.
    assert row.locator(".act-live-head").inner_text() == i18n.t("activity.live.write", "en") == "Thinking"
    assert re.fullmatch(r"2m \d+s", clock.inner_text())
    assert row.locator(".act-live-what").count() == 0
    _stop(page)
    assert page.errors == [] and page.missing_words("en") == []


@pytest.mark.parametrize("kind", ["skill", "helper", "chats"])
def test_a_skill_a_helper_and_a_search_of_past_chats_are_named_while_under_way(app, model, browser, kind):
    page = _chat(browser, app)
    _under_way(page, app, model, {"tool": kind, "what": "tide tables"})
    assert app.get("/api/chat/doing").json()["doing"] == {"tool": kind, "what": "tide tables"}
    row = _row(page, i18n.t(f"activity.live.{kind}", "en"))
    assert row.locator(".act-live-what").inner_text() == "tide tables"
    _stop(page)
    assert page.errors == [] and page.missing_words("en") == []


@pytest.mark.parametrize("wait", ["reconnect", "limited"])
def test_a_wait_for_the_model_service_to_answer_again_is_said(app, model, browser, wait):
    page = _chat(browser, app)
    _under_way(page, app, model, {"tool": wait, "what": ""})
    _row(page, i18n.t(f"activity.live.{wait}", "en"))
    assert page.page.locator(".line.typing .act-live-icon path").count() == 1
    _stop(page)
    assert page.errors == [] and page.missing_words("en") == []


def test_a_step_a_helper_takes_says_whose_it_is(app, model, browser):
    page = _chat(browser, app)
    _under_way(page, app, model, {"tool": "search", "what": "tide tables", "helper": "Researcher"})
    assert app.get("/api/chat/doing").json()["doing"]["helper"] == "Researcher"
    row = _row(page, i18n.t("activity.live.search", "en"))
    assert row.locator(".act-live-what").inner_text() == "Researcher · tide tables"
    _stop(page)
    assert page.errors == []


def test_the_time_stays_whole_beside_a_step_whose_sentence_is_longer_than_the_row(app, model, browser):
    page = _chat(browser, app, width=760)
    # A file step said by a long name: history keeps 120 characters of it, far wider than the chat's column.
    _under_way(page, app, model, {"tool": "shell", "what": "正在写入" + "季度报告汇总" * 30, "seconds": 75,
                                  "last": "第 3 页"})
    row = page.page.locator(".line.typing .doing")
    clock = row.locator(".act-live-time")
    clock.wait_for()
    box, time_box, head = row.bounding_box(), clock.bounding_box(), row.locator(".act-live-head").bounding_box()
    assert time_box["width"] > 0 and re.fullmatch(r"1m \d+s", clock.inner_text())
    assert box["x"] <= time_box["x"] and time_box["x"] + time_box["width"] <= box["x"] + box["width"] + 0.5
    # The sentence is what gives way, cut short before the time.
    assert head["width"] > 0 and head["x"] + head["width"] <= time_box["x"] + 0.5
    assert row.locator(".act-live-head").evaluate("(n) => n.scrollWidth > n.clientWidth")
    # Its words still carry the light.
    assert row.locator(".act-live-head").evaluate("(n) => getComputedStyle(n).animationName") == "act-shine"
    _stop(page)
    assert page.errors == []


def test_a_plan_of_the_task_is_titled_by_the_step_it_is_on_and_its_line_opens_to_every_step(app, model, browser):
    page = _chat(browser, app)
    model.script(call("update_plan", steps=[{"step": "Read the notes", "status": "completed"},
                                            {"step": "Write the summary", "status": "in_progress"},
                                            {"step": "Send it to Kim", "status": "pending"}]), say("Done."))
    box = page.page.locator(".chat-input:visible")
    box.fill("Summarise my notes")
    box.press("Enter")
    page.page.get_by_text("Done.", exact=True).wait_for()
    # With nothing else done, the sentence over the reply is that step too.
    assert page.page.locator(".act-sentence").inner_text() == "Write the summary"
    page.page.locator(".act-head").click()
    step = page.page.locator(".act-step")
    assert step.locator(".run-said").inner_text() == "Write the summary"
    assert step.locator(".act-detail").count() == 0
    step.locator("summary").click()
    assert step.locator(".act-text").inner_text().splitlines() == [
        "✓ Read the notes", "→ Write the summary", "· Send it to Kim"]
    assert page.errors == [] and page.refused == [] and page.missing_words("en") == []
