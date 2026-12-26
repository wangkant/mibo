"""While an ordinary question waits on the person (chatask.js, safety/cardwait.py), the page says so where they look: the
sidebar's line under the character's name reads as waiting for their approval rather than going blank, and the box
they answer in takes the keys, unless they are typing somewhere else. Once answered, the line says the step again."""
from __future__ import annotations

import pytest
from harness.folders import Profile
from harness.model import call, reading, say
from harness.page import measured
from harness.wait import until

from mibo.safety.acting import Modes
from mibo.text import i18n

pytestmark = pytest.mark.browser

FOCUSED = "() => document.activeElement?.classList.contains('chat-input') || false"


def _chat(browser, app, lang: str = ""):
    """The app's page past its first run, on the main chat."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


@pytest.fixture
def desktop(app, tmp_path, monkeypatch):
    """A profile whose desktop a turn lists while acting is off: turning it on is an ordinary question."""
    person = Profile(tmp_path / "profile", monkeypatch)
    Modes(app.workspace.desktop).set("off")
    return person.root / "Desktop"


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_a_waiting_question_is_said_under_the_characters_name_and_the_box_takes_the_keys(app, model, browser, desktop,
                                                                                         lang):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app, lang)
    page.type("What is on my desktop?")
    # Focus left the box, as after a press elsewhere on the page.
    page.page.evaluate("() => document.activeElement?.blur()")
    page.page.locator(".asking .asklead h2").wait_for()
    waiting = i18n.t("activity.status.asked", lang)
    line = page.page.locator("#side-main-sub")
    page.page.wait_for_function("(words) => document.getElementById('side-main-sub')?.textContent === words",
                                arg=waiting)
    assert page.page.evaluate(FOCUSED)
    # The question stands at the box, so the thread does not say it once more.
    assert page.page.locator(".chat-messages").get_by_text(waiting).count() == 0
    page.type("确定")
    page.page.get_by_text("Here is what I found.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    assert line.inner_text() != waiting
    assert page.errors == [] and page.refused == [] and page.missing_words(lang) == []


def test_a_waiting_question_leaves_the_keys_where_the_person_is_typing(app, model, browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    # A field of another part of the page, where they went on typing after sending.
    page.page.evaluate("""() => {
        const field = Object.assign(document.createElement("input"), { id: "elsewhere" });
        document.body.append(field);
    }""")
    page.type("What is on my desktop?")
    page.page.locator("#elsewhere").focus()
    page.page.locator(".asking .asklead h2").wait_for()
    page.page.wait_for_function("(words) => document.getElementById('side-main-sub')?.textContent === words",
                                arg=i18n.t("activity.status.asked", "en"))
    assert page.page.evaluate("() => document.activeElement?.id") == "elsewhere"
    page.type("确定")
    page.page.get_by_text("Here is what I found.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.errors == [] and page.refused == []


def test_a_question_of_a_scheduled_run_is_said_under_the_characters_name_until_it_is_answered(app, model, browser,
                                                                                               desktop):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Read the tide table on my desktop",
        "rule": {"repeat": "daily", "time": "08:00"}}}).json()["tasks"]
    page = _chat(browser, app)
    model.script(call("list_files", path=str(desktop)), say("High tide at 7."))
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    (question,) = until(lambda: [m for m in app.get("/api/chat/history").json()["messages"] if m.get("ask")], 30, 0.05,
                        "the question")
    line = page.page.locator("#side-main-sub")
    waiting = i18n.t("petline.asked", "en")
    page.page.evaluate("window.paChats()")
    line.get_by_text(waiting, exact=True).wait_for()
    model.script(reading(True), purpose="answer")
    assert app.post("/api/confirm", {"id": question["ask"]["id"], "text": "OK"}, own_page=True).json()["yes"]
    page.page.evaluate("window.paChats()")
    line.get_by_text(waiting, exact=True).wait_for(state="detached")
    until(lambda: app.get("/api/chat/history").json()["messages"][-1].get("text") == "High tide at 7.", 30, 0.05, "the run")
    assert page.errors == []
