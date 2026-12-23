"""A question a step waits on, in the chat (chatask.js, chatthread.js, safety/cardwait.py): it is asked at the message
box, its sentence over it and what it is decided on in it, while the thread keeps one line that it waits; once
answered, the thread has a row in its place that says how and when and opens to what it was decided on, and the
person's answer is their own message after it, in order, as the chat keeps them. An ordinary question has no button,
except a connector tool's "Always allow" reply (safety/cardwait.py): what the person types decides it, a plain yes runs
the step and anything else is a no that is then answered as the ordinary message it is; whether typed words are a yes is
a model's reading (safety/answered.py), scripted here. A very important step (cardwait.ALONE) has two buttons, its act
named in the app's words; a press or a typed yes answers it."""
from __future__ import annotations

import json
import sys
import threading
from urllib.parse import parse_qs, urlsplit

import pytest
from harness.app import TOKEN
from harness.folders import Profile, granted
from harness.model import call, reading, say, written
from harness.page import measured

from mibo.safety.acting import Modes
from mibo.shell import checkpoint
from mibo.text import i18n

pytestmark = pytest.mark.browser

# The thread as the person reads it, in order: their messages, the questions and the character's other lines.
THREAD = """() => [...document.querySelectorAll(".chat-messages .me, .chat-messages .line:not(.typing)")].map((n) =>
  n.classList.contains("me") ? ["me", n.querySelector(".bubble-text")?.textContent || ""]
    : [n.dataset.ask ? "ask" : "ai", (n.querySelector(".say, .out-name, .asks")?.textContent || "").trim()])"""
# The question at the box, and how it stands there: its sentence and its cost over the box, what is in the box, what a
# screen reader is told of it, and the line the thread keeps.
ASKED = ".asking .asklead h2"
AT_BOX = """() => { const box = document.querySelector(".chat-input"), body = document.querySelector(".askbody");
  const named = (node, name) => (node.getAttribute(name) || "").split(" ").map((id) => document.getElementById(id)?.textContent);
  return { said: named(box, "aria-describedby"), group: [body.getAttribute("role"), ...named(body, "aria-labelledby")],
    live: document.querySelector(".asklead").getAttribute("aria-live"), figures: document.querySelectorAll(".askfig").length,
    row: document.querySelector(".line[data-ask]").innerText, box: !body.hidden && body.innerText }; }"""


def _chat(browser, app):
    """The app's page past its first run, on the main chat."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _again(page) -> list:
    """The conversation as the page draws it after a reload, once its messages are there."""
    page.reload()
    page.page.locator(".chat-messages .line:not(.typing)").first.wait_for()
    return page.page.evaluate(THREAD)


def _ended(page) -> None:
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()


@pytest.fixture
def desktop(app, tmp_path, monkeypatch):
    """A profile whose desktop a turn lists while acting is off: turning it on is an ordinary question."""
    person = Profile(tmp_path / "profile", monkeypatch)
    Modes(app.workspace.desktop).set("off")
    return person.root / "Desktop"


@pytest.fixture
def notes(app, tmp_path, monkeypatch):
    """notes.txt in a granted folder where no checkpoint keeps a file: rewriting it is very important (a card)."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("old\n", encoding="utf-8")
    granted(app, place)
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 1)
    return place / "notes.txt"


def _listed(model) -> bool:
    (result,) = [m["content"] for m in model.asked()[1]["body"]["messages"] if m.get("role") == "tool"]
    return "待办.txt" in result


def test_a_typed_yes_is_the_persons_message_after_the_question_and_the_reply_follows(app, model, browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    page.type("What is on my desktop?")
    question = page.page.locator(ASKED)
    question.wait_for()
    # An ordinary question is the character's plain words at the box: no yes or no to press, and in the thread the one
    # line that it waits.
    assert page.page.locator(".ask-buttons button, .chat-messages button").count() == 0
    asked = question.inner_text()
    assert asked.endswith("?")
    stands = page.page.evaluate(AT_BOX)
    assert stands["said"] == [asked] and stands["group"] == ["group", asked] and stands["live"] == "polite"
    assert stands["row"].strip() == i18n.t("activity.status.asked", "en") and stands["figures"] == 1
    page.type("确定")
    page.page.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    # Nothing of it is left at the box, for the eye or for a screen reader.
    assert page.page.locator(".asking, .askfig, .askbody:visible, .asklead > *").count() == 0
    assert page.page.locator(".chat-input").get_attribute("aria-describedby") is None
    assert page.page.evaluate(THREAD) == [["me", "What is on my desktop?"], ["ask", asked], ["me", "确定"],
                                          ["ai", "Here is what I found."]]
    # The reply after the answer is a new message of the character's, its own run under its name.
    assert page.page.locator(".chat-messages .ai").count() == 2
    assert _listed(model) and len(model.asked()) == 2
    # A reload draws the same conversation from what the chat kept.
    assert _again(page) == [["me", "What is on my desktop?"], ["ask", asked], ["me", "确定"],
                            ["ai", "Here is what I found."]]
    stored = app.get("/api/chat/history").json()["messages"]
    assert [m["role"] for m in stored] == ["user", "assistant", "user", "assistant"]
    assert stored[1]["ask"]["state"] == "yes" and stored[2]["answers"] == stored[1]["ask"]["id"]
    assert page.errors == [] and page.refused == []


def test_the_sidebar_no_longer_says_that_a_question_waits_once_it_is_answered(app, model, browser, desktop):
    gate = threading.Semaphore(0)
    model.script(call("list_files", path=str(desktop)), written(gate, "Here is ", "what I found."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    p, line = page.page, page.page.locator("#side-main-sub")
    page.type("What is on my desktop?")
    p.locator(ASKED).wait_for()
    # The list as read while it waits, and not again before the reply is whole.
    with p.expect_response("**/api/chats"):
        p.evaluate("window.paChats()")
    page.type("确定")
    # With the row of the reply, not at the next look.
    at_once = p.wait_for_function("() => document.querySelector('.line.typing') && document.getElementById('side-main-sub').textContent")
    assert at_once.json_value() == i18n.t("app.now.answering", "en")
    p.locator(".line.typing > .say").wait_for()
    assert line.inner_text() == i18n.t("app.now.answering", "en")
    gate.release()
    _ended(page)
    assert page.errors == []


def test_words_typed_while_a_question_waits_answer_it_and_are_not_queued(app, model, browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    page.type("What is on my desktop?")
    page.page.locator(ASKED).wait_for()
    box = page.page.locator(".chat-input:visible")
    asks = page.page.evaluate("() => paI18n.words('chat').confirmAsk")
    assert box.get_attribute("placeholder") == box.get_attribute("aria-label") == asks
    box.fill("确定")
    assert page.page.locator(".chat-send").get_attribute("aria-label") == "Send"
    box.press("Enter")
    page.page.locator(".chat-messages .me").get_by_text("确定").wait_for()
    assert page.page.locator(".chat-queue").is_hidden()
    page.page.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    assert _listed(model) and len(model.asked()) == 2
    assert page.errors == [] and page.refused == []


def test_anything_else_typed_shows_as_their_message_leaves_the_step_undone_and_is_answered(app, model, browser,
                                                                                         desktop):
    # The turn's reply after the declined step, then the reply to their words as a message of their own.
    model.script(call("list_files", path=str(desktop)), say("I did not look."), say("好的，我先不看。"))
    model.script(reading(False), purpose="answer")
    page = _chat(browser, app)
    page.type("What is on my desktop?")
    page.page.locator(ASKED).wait_for()
    page.type("不用了，我自己看")
    # Their words show at once, before anything comes back.
    page.page.locator(".chat-messages .me").get_by_text("不用了，我自己看").wait_for()
    page.page.get_by_text("好的，我先不看。").wait_for()
    _ended(page)
    thread = page.page.evaluate(THREAD)
    assert [kind for kind, _ in thread] == ["me", "ask", "me", "ai", "ai"]
    assert thread[2] == ["me", "不用了，我自己看"] and thread[-1] == ["ai", "好的，我先不看。"]
    assert not _listed(model) and len(model.asked()) == 3
    # The words are answered where they stand, once: the last request ends with them.
    assert "不用了，我自己看" in json.dumps(model.asked()[2]["body"]["messages"][-1], ensure_ascii=False)
    assert _again(page) == thread
    assert page.errors == [] and page.refused == []


# The waits for a reply as the page arms them, kept so a test can end one as its time running out does.
_WAITS = """(turn) => {
  const real = window.setTimeout;
  const clear = window.clearTimeout;
  window.waits = [];
  window.armed = new Set();
  window.setTimeout = (run, ms, ...rest) => {
    const timer = real(run, ms, ...rest);
    if (ms === turn) {
      window.waits.push(run);
      window.armed.add(timer);
    }
    return timer;
  };
  window.clearTimeout = (timer) => {
    window.armed.delete(timer);
    clear(timer);
  };
}"""


def test_a_question_left_waiting_past_the_wait_ends_the_reply_with_the_step_undone(app, model, browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    page = _chat(browser, app)
    page.page.evaluate(_WAITS, (app.get("/api/state").json()["turnS"] + 30) * 1000)
    page.type("What is on my desktop?")
    page.page.locator(ASKED).wait_for()
    # The wait starts anew with each look while the question waits: the newest is the one that runs out.
    page.page.wait_for_function("() => window.waits.length > 1")
    # One wait runs at a time, and none once the reply has ended: one left behind would stop a later reply.
    assert page.page.evaluate("() => window.armed.size") == 1
    page.page.evaluate("() => window.waits.at(-1)()")
    page.page.locator(".chat-messages .me.unanswered").wait_for()
    _ended(page)
    assert page.page.evaluate("() => window.armed.size") == 0
    stored = app.get("/api/chat/history").json()["messages"]
    assert stored[0].get("failed") == "timeout" and stored[1]["ask"]["state"] != "yes"
    assert len(model.asked()) == 1 and page.page.locator(".chat-input:visible").get_attribute("placeholder") != (
        page.page.evaluate("() => paI18n.words('chat').confirmAsk"))
    assert page.errors == [] and page.refused == []


def _read(notes):
    # A file is read before it is written over (shell/panel.py `_unread`).
    return call("read_file", path="notes.txt", folder=str(notes.parent))


def test_a_very_important_step_has_two_buttons_whose_act_runs_it_and_its_row_opens_to_what_was_allowed(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    card = page.page.locator(".askbody .ask-buttons")
    card.locator(".pa-btn-primary").wait_for()
    act, decline = i18n.t("ask.acts.replace", "en"), i18n.t("ask.decline", "en")
    assert card.locator("button").all_inner_texts() == [act, decline]
    # The question is the heading, what it costs under it; the act that loses something is told by its colour too.
    cost, question = i18n.t("ask.costly.replace", "en"), page.page.locator(ASKED).inner_text()
    stands = page.page.evaluate(AT_BOX)
    assert stands["said"] == [question, cost] and cost not in question and "notes.txt" in question
    assert card.locator(".pa-btn-primary.loses").count() == 1
    card.locator(".pa-btn-primary").click()
    # The keys are in the message box.
    assert page.page.evaluate("() => document.activeElement.matches('.chat-input')")
    page.page.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "new\n"
    thread = page.page.evaluate(THREAD)
    assert [kind for kind, _ in thread] == ["me", "ask", "me", "ai"] and thread[2] == ["me", act]
    assert thread[1] == ["ask", question]
    # Answered: what was decided and when, and what on, one press away and never a button; also after a reload.
    for _ in range(2):
        answered = page.page.locator(".chat-messages .line[data-ask]")
        assert answered.count() == 1 and answered.locator("button").count() == 0
        assert answered.locator(".out-about").inner_text().startswith("Done")
        assert answered.locator(".out-in").is_hidden()
        answered.locator("summary.out-row").click()
        assert answered.locator(".out-in").inner_text().startswith(cost)
        again = _again(page)
    assert again == thread
    assert page.errors == [] and page.refused == []


def test_declining_a_card_leaves_the_step_undone(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)),
                 say("Left it."))
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    page.page.locator(".askbody .pa-btn-ghost").click()
    page.page.get_by_text("Left it.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "old\n"
    assert page.page.evaluate(THREAD)[2] == ["me", i18n.t("ask.decline", "en")]
    assert page.page.locator(".line[data-ask] .out-about").inner_text().startswith("Not done")
    # A press is the answer: nothing is sent on to be answered as a message (read, write, reply).
    assert len(model.asked()) == 3 and model.asked("answer") == []
    assert page.errors == [] and page.refused == []


def test_a_typed_yes_answers_a_card_too(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    page.page.locator(".askbody .pa-btn-primary").wait_for()
    page.type("确定")
    page.page.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "new\n"
    assert page.page.evaluate(THREAD)[2] == ["me", "确定"]
    assert page.page.locator(".line[data-ask] button, .askbody button").count() == 0
    assert page.errors == [] and page.refused == []


def _small_chat(browser, app, key: str):
    """The pet's small chat (compact.js) as its window loads it, with its own key, or with none as a tab has it."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, bridge=True)
    page.page.goto(f"{app.url}/compact#token={TOKEN}{key and '&press=' + key}")
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def test_a_yes_typed_in_the_pets_small_chat_runs_the_step(app, app_window, model, browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _small_chat(browser, app, app_window.compact_key)
    page.type("What is on my desktop?")
    page.page.locator(ASKED).wait_for()
    page.type("yes")
    page.page.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    assert _listed(model) and [kind for kind, _ in page.page.evaluate(THREAD)] == ["me", "ask", "me", "ai"]
    # Its key is no window's: the page draws no window bar and mounts no browser.
    assert page.page.evaluate("[paKit.frame(), typeof paBrowse, document.body.classList.contains('frameless')]") == [
        "", "undefined", False]
    assert page.errors == []


def test_an_answer_the_app_refuses_leaves_the_question_waiting_and_the_words_in_the_box(app, app_window, model,
                                                                                         browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _small_chat(browser, app, "")
    p = page.page
    page.type("What is on my desktop?")
    p.locator(ASKED).wait_for()
    box = p.locator(".chat-input:visible")
    asks = box.get_attribute("placeholder")
    page.type("yes")
    p.locator(".chat-refused").get_by_text(i18n.t("setup.errors.local_only", "en")).wait_for()
    # Nothing is queued as a message of its own, and the same words can be sent again.
    assert box.input_value() == "yes" and box.get_attribute("placeholder") == asks
    assert box.evaluate("(node) => document.activeElement === node")
    assert [kind for kind, _ in p.evaluate(THREAD)] == ["me", "ask"]
    p.evaluate("(key) => sessionStorage.setItem('mibo-press', key)", app_window.compact_key)
    box.press("Enter")
    p.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    assert p.locator(".chat-refused").is_hidden()
    assert _listed(model) and page.errors == []


def test_a_press_that_does_not_reach_the_app_leaves_the_card_to_be_pressed_again(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    page = _chat(browser, app)
    p = page.page
    page.type("Rewrite notes.txt")
    press = p.locator(".askbody .pa-btn-primary")
    press.wait_for()
    p.route("**/api/confirm", lambda route: route.abort())
    press.click()
    said = p.locator(".chat-refused:visible")
    said.get_by_text(i18n.t("chat.network", "en")).wait_for()
    # The person said nothing, so nothing is put in the box; and nothing was done.
    assert press.is_enabled() and p.locator(".chat-input:visible").input_value() == ""
    assert [kind for kind, _ in p.evaluate(THREAD)] == ["me", "ask"] and notes.read_text(encoding="utf-8") == "old\n"
    p.unroute("**/api/confirm")
    press.click()
    p.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert said.count() == 0 and notes.read_text(encoding="utf-8") == "new\n"


def test_a_refused_answer_keeps_what_was_typed_meanwhile_and_its_reason_goes_with_the_question(app, app_window, model,
                                                                                                browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _small_chat(browser, app, "")
    p = page.page
    page.type("What is on my desktop?")
    p.locator(ASKED).wait_for()
    out = []
    p.route("**/api/confirm", lambda route: out.append(route), times=1)
    box = p.locator(".chat-input:visible")
    with p.expect_request("**/api/confirm"):
        page.type("yes")
    box.fill("and the pictures")
    out[0].continue_()
    why = p.locator(".chat-refused:visible").get_by_text(i18n.t("setup.errors.local_only", "en"))
    why.wait_for()
    assert box.input_value() == "yes\nand the pictures"
    # Answered in the app's window: the question is over here too.
    box.fill("")
    p.evaluate("""async ([id, key]) => fetch("/api/confirm", { method: "POST", body: JSON.stringify({ id, text: "yes" }),
      headers: { ...paKit.pressHeaders(), "X-Mibo-Window": key } })""",
               [p.locator(".chat-messages .line[data-ask]").get_attribute("data-ask"), app_window.frame_key])
    p.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    assert why.count() == 0 and page.errors == []


def test_a_question_waits_again_at_the_box_after_a_reload_with_the_steps_done_and_is_answered_there(app, model, browser,
                                                                                                    notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    page = _chat(browser, app)
    p = page.page
    page.type("Rewrite notes.txt")
    press = p.locator(".askbody .pa-btn-primary")
    press.wait_for()
    asked = p.locator(ASKED).inner_text()
    # Its answer is waited for all the while, so the page never comes to rest.
    p.reload()
    press.wait_for()
    assert p.locator(ASKED).inner_text() == asked and p.locator(".chat-input").get_attribute("aria-describedby")
    line = p.locator(".line[data-ask]")
    # What the turn did before it asked stays over the line that it waits.
    line.locator(".cv-past .cv").wait_for()
    assert line.locator(".asks").count() == 1 and p.locator(".line.typing").count() == 0
    press.click()
    p.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "new\n" and p.locator(".asking").count() == 0
    assert line.locator(".cv-past, .asks").count() == 0
    assert page.errors == [] and page.refused == []


def test_stopping_the_reply_takes_the_question_from_the_box_and_leaves_the_step_undone(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)))
    page = _chat(browser, app)
    p = page.page
    page.type("Rewrite notes.txt")
    p.locator(".askbody .pa-btn-primary").wait_for()
    p.locator(".chat-send.stopping").click()
    _ended(page)
    p.locator(".asking").wait_for(state="detached")
    assert p.locator(".line[data-ask] .out-about").inner_text() == i18n.t("ask.unanswered", "en")
    assert p.locator(".askbody button, .line[data-ask] button").count() == 0
    assert notes.read_text(encoding="utf-8") == "old\n" and page.errors == []


def test_a_question_stands_in_its_own_chat_alone(app, model, browser, notes):
    other = app.post("/api/chats", {}).json()["id"]
    model.script(say("Twice a week."), _read(notes),
                 call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    app.post("/api/chat", {"text": "Water the plants", "chat": other})
    page = _chat(browser, app)
    p = page.page
    page.type("Rewrite notes.txt")
    p.locator(".askbody .pa-btn-primary").wait_for()
    p.locator("#side-chats .side-chat-open[title='Water the plants']").click()
    plain = p.locator(".chat-plain:visible")
    plain.get_by_text("Twice a week.").wait_for()
    assert plain.locator(".asking, .askbody:not([hidden]), .asklead > *").count() == 0
    assert plain.locator(".chat-input").get_attribute("aria-describedby") is None
    p.locator("#side-main").click()
    p.locator(".askbody .pa-btn-primary").click()
    p.get_by_text("Rewritten.").wait_for()
    assert notes.read_text(encoding="utf-8") == "new\n" and page.errors == []


@pytest.fixture
def kept(app, browser):
    """The page on a chat that holds one request and `question` after it: `kept(question, **opened)`. `browsing`: the
    request's turn is under way in that page of the app's browser ({}: in none yet), as `page.browsing` has it from then on."""
    def opened(question: dict, browsing: dict | None = None, **more):
        app.post("/api/look/toured")
        measured(app)
        # Settled first: a reload sent as the first page commits can find no active page in Chromium.
        page = browser.open(app, **more)
        messages = [{"role": "user", "text": "Go on", "seq": 1, "at": "2026-12-22T10:00:00+00:00",
                     **({"pending": True} if browsing is not None else {})},
                    {"role": "assistant", "seq": 2, "at": "2026-12-22T10:00:01+00:00", **question}]
        page.kept, page.browsing = messages, browsing

        def history(route) -> None:
            after = int(parse_qs(urlsplit(route.request.url).query).get("after", ["-1"])[0])
            under_way = {} if browsing is None else {"sent": [{"mark": "m", "seq": 1}], "browsing": page.browsing or None}
            route.fulfill(json={"messages": [m for m in messages if m["seq"] > after], "last": messages[-1]["seq"],
                                "chat": "c", **under_way})
        page.page.route("**/api/chat/history*", history)
        page.page.route("**/api/chat/answer*", lambda route: None)
        page.page.route("**/api/chat/picture/*", lambda route: route.fulfill(
            content_type="image/svg+xml", body="<svg xmlns='http://www.w3.org/2000/svg' width='80' height='50'/>"))
        page.page.reload()
        page.page.locator(".line[data-ask]").wait_for()
        return page
    return opened


def _ask(text: str, **more) -> dict:
    return {"text": text, "ask": {"id": "q", "kind": "command", "tier": "plain", "detail": {}, "state": "waiting", **more}}


def test_a_question_kept_before_the_cost_stood_apart_shows_its_words_whole(kept):
    page = kept(_ask("It cannot be undone. Delete a.txt?", tier="card", act="Delete", decline="Cancel"))
    p = page.page
    assert p.locator(ASKED).inner_text() == "It cannot be undone. Delete a.txt?"
    assert p.locator(".asklead p").count() == 0 and p.locator(".loses").count() == 0 and page.errors == []


def test_the_first_lines_stand_in_sight_the_rest_under_the_fold_and_the_buttons_under_any_length(kept):
    lines = [f"C:\\old\\{n}.zip" for n in range(1, 9)]
    page = kept(_ask("Gone for good. Delete these 8 items?", tier="card", act="Delete 8 items", decline="Cancel", risk="delete",
                     cost="Gone for good.", detail={"lines": lines}))
    p = page.page
    facts = p.locator(".askfacts")
    assert facts.locator(".ask-lines li").all_inner_texts() == lines[:5] and facts.locator(".ask-lines .i").count() == 5
    facts.locator(".act-more-head").click()
    assert facts.locator(".act-ask-lines li").all_inner_texts() == lines[5:]
    # Opened it scrolls by itself: the buttons stay under it, in the window.
    foot, row = facts.bounding_box(), p.locator(".ask-buttons").bounding_box()
    assert row["y"] >= foot["y"] + foot["height"] and row["y"] + row["height"] <= p.viewport_size["height"]
    assert facts.evaluate("(node) => node.scrollHeight > node.clientHeight") and page.errors == []


def test_a_long_question_steps_down_in_size_and_follows_the_width_it_is_given(kept):
    said = "Create the scheduled task Tides, every day at eight. Each run: read the tide table and write down low water. Create it?"
    page = kept(_ask(said, tier="card", act="Create", decline="Cancel"), width=1200)
    size = "() => parseFloat(getComputedStyle(document.querySelector('.asklead h2')).fontSize)"
    p = page.page
    assert p.evaluate(size) == 17
    # Measured anew when the box is given another width: here for words that fit two lines.
    p.evaluate("() => { document.querySelector('.asklead h2').textContent = 'Create it?'; }")
    p.set_viewport_size({"width": 700, "height": 900})
    p.wait_for_function(f"() => ({size})() === 24")
    assert page.errors == []


COST = "This stays in memory and goes with every message, also to another provider, until it is taken out again."
# The question ends at the box, what it costs under it whole, its buttons are in the window, and so is the box's last one.
_IN_WINDOW = """{ const at = (one) => document.querySelector(one).getBoundingClientRect();
  return at(".chat-send").bottom <= innerHeight && at(".askbody .pa-btn-primary").top >= 0
    && at(".asklead").bottom <= at(".chat-composer").top + 1 && at(".asklead h2").height >= 24
    && at(".asklead p").top >= at(".asklead h2").bottom && at(".asklead p").bottom < at(".asklead").bottom; }"""


@pytest.mark.parametrize("size", [(1200, 820), (400, 560)])
@pytest.mark.parametrize("what", ["words", "lines"])
def test_a_question_of_any_length_leaves_its_buttons_and_the_box_in_the_window(kept, size, what):
    """The smallest window there is (window/app.py MIN_SIZE) too: what is too long scrolls by itself."""
    words = "Remember this: " + "the tide table hangs by the door and the lamp stands beside it; " * (60 if what == "words" else 1)
    page = kept(_ask(f"{COST} {words}Go ahead?", cost=COST, tier="card", act="Remember all of it", decline="Do not remember it",
                     detail={"lines": [f"C:\\a folder with a rather long name\\{n}.txt" for n in range(9 if what == "lines" else 0)]}),
                width=size[0], height=size[1])
    p = page.page
    # Once it has come up to its place.
    p.wait_for_function(f"() => {_IN_WINDOW}", timeout=5000)
    long = p.locator(".asklead h2" if what == "words" else ".askfacts")
    end = long.locator(".ask-sentence" if what == "words" else ".act-more-head").last
    # Reached with the keys alone, from the box back.
    p.locator(".chat-input").focus()
    for _ in range(12):
        p.keyboard.press("Shift+Tab")
        if long.evaluate("(node) => node === document.activeElement || node.contains(document.activeElement)"):
            break
    p.keyboard.press("End")
    p.wait_for_function("([node, box]) => node.getBoundingClientRect().bottom <= box.getBoundingClientRect().bottom + 1",
                        arg=[end.element_handle(), long.element_handle()])
    assert page.errors == []


def test_over_a_page_in_the_smallest_window_the_question_is_read_whole_over_its_buttons(kept):
    # German is the longest of the ten that stands in two lines, in Windows' own fonts, where the browser is.
    cost, words, act, no, press = (
        ("Damit wird bezahlt; das lässt sich nicht rückgängig machen.", "Bestellung aufgeben (379,00 €) in shop.example. Fortfahren?",
         "379,00 € bezahlen", "Abbrechen", "Bestellung abschicken") if sys.platform == "win32" else
        ("This pays money and cannot be undone.", "Place the order ($379.00) in shop.example. Go ahead?", "Pay $379.00", "Cancel", "Place order"))
    page = kept(_ask(f"{cost} {words}", cost=cost, kind="page", tier="card", act=act, decline=no, detail={"button": press}),
                width=400, height=560, lang="de" if sys.platform == "win32" else "en")
    p = page.page
    # The window's own buttons take the title bar's end.
    p.route("**/api/window", lambda route: route.fulfill(json={"frameless": True, "maximized": False, "front": True, "figure": "mibo", "goto": ""})
            if route.request.method == "GET" else route.fallback())
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    p.reload()
    p.locator(".asking .pa-btn-primary").wait_for()
    p.evaluate("""paBrowse({ open: true, url: 'https://shop.example/', title: 'Order', operating: { task: 'buy', held: '', end: '',
      steps: [{ text: 'Place the order', state: 'waiting' }], card: { id: 'q', kind: 'order' } } })""")
    p.locator("body.beside-over.bar-below").wait_for()
    p.wait_for_function(f"() => {_IN_WINDOW}", timeout=5000)
    title, strip = p.locator(".asklead h2"), p.locator(".browse-run-strip").bounding_box()
    assert title.evaluate("(node) => node.scrollHeight <= node.clientHeight + 1"), "a line of it is out of sight"
    assert title.bounding_box()["y"] >= strip["y"] + strip["height"] - 1 and page.errors == []


def test_the_details_opened_under_long_facts_come_into_sight(kept):
    page = kept(_ask("Send it?", kind="page", tier="card", act="Send", decline="Do not send",
                     detail={"lines": ["To: anna@example.com"], "quote": "Dear Anna,\n" + "it is all here.\n" * 30, "review": "Nobody asked for it."}))
    p = page.page
    # The words that go with it stand clear of the lines over them.
    gap = """() => { const at = (one) => document.querySelector(`.askfacts > ${one}`).getBoundingClientRect();
      return at("blockquote").top - at(".ask-lines").bottom; }"""
    assert p.evaluate(gap) == 12
    p.locator(".askfacts .act-more-head").press("Enter")
    p.wait_for_function("""() => document.querySelector(".act-ask-note").getBoundingClientRect().bottom
      <= document.querySelector(".askfacts").getBoundingClientRect().bottom + 1""")
    assert page.errors == []


def test_the_page_of_a_question_in_the_small_chat_is_shown_by_the_whole_window(kept):
    """The small chat has no browser of its own to bring the page up in (compact.js)."""
    page = kept(_ask("Submit in tours.example. Go ahead?", kind="page", detail={"picture": "p"}),
                browsing={"turn": "t7", "host": "tours.example"}, path="/compact", bridge=True)
    picture = page.page.locator("button.askpic")
    picture.click()
    page.page.wait_for_function("() => window.__bridge.some(([name]) => name === 'full')")
    assert page.errors == []


def test_a_question_about_a_page_shows_it_and_a_press_brings_it_up_unless_it_is_in_sight(kept):
    question = _ask("Submit in tours.example. Go ahead?", kind="page", detail={"picture": "p", "quote": "People: 2"})
    page = kept(question, browsing={})
    p = page.page
    pressed = []
    p.route("**/api/browser/turn", lambda route: (pressed.append(route.request.post_data_json), route.fulfill(json={"ok": True})))
    assert p.locator(".askpage blockquote").inner_text() == "People: 2"
    # Found a look after the question was drawn: the question itself is not drawn, or told, a second time.
    assert p.locator("span.askpic").count() == 1
    p.evaluate("() => document.querySelector('.asklead h2').classList.add('first')")
    page.browsing = {"turn": "t7", "host": "tours.example"}
    picture = p.locator("button.askpic")
    picture.wait_for()
    assert p.locator(".asklead h2.first").count() == 1
    assert picture.get_attribute("title") == i18n.t("browse.chip.show", "en")
    with p.expect_response("**/api/browser/turn"):
        picture.click()
    assert pressed == [{"turn": "t7"}]
    # Beside the page itself neither its picture nor the character is drawn a second time.
    p.evaluate("() => document.body.classList.add('beside')")
    assert picture.is_hidden() and p.locator(".askfig").is_hidden() and p.locator(".askpage blockquote").is_visible()
    assert page.errors == []


def test_the_page_of_a_turn_that_is_over_is_a_picture_alone(kept):
    page = kept(_ask("Submit in tours.example. Go ahead?", kind="page", detail={"picture": "p"}))
    assert page.page.locator("span.askpic img").count() == 1 and page.page.locator("button.askpic").count() == 0
    assert page.errors == []


def test_a_row_of_a_question_with_nothing_more_to_say_has_no_fold(kept):
    page = kept(_ask("Turn on files. Go ahead?", state="no", at="2026-12-22T10:01:00+00:00"))
    line = page.page.locator(".line[data-ask]")
    assert line.locator(".out-name").inner_text() == "Turn on files. Go ahead?" and line.locator("details").count() == 0
    assert page.page.locator(".asking").count() == 0 and page.errors == []


@pytest.mark.parametrize("own", [True, False])
def test_a_question_that_is_over_by_itself_leaves_the_box(kept, own):
    """Nobody answered in time, or it was answered in another window: of this page's own reply, or of a scheduled run."""
    page = kept(_ask("Delete a.txt?", tier="card", act="Delete", decline="Cancel"),
                browsing={"turn": "t7", "host": "tours.example"} if own else None)
    p = page.page
    p.locator(".askbody .pa-btn-primary").wait_for()
    asks = p.locator(".chat-input").get_attribute("placeholder")
    page.kept[1]["ask"].update(state="unanswered", at="2026-12-22T10:11:00+00:00")
    p.evaluate("() => document.dispatchEvent(new Event('pa-chats'))")
    p.locator(".asking").wait_for(state="detached")
    assert p.locator(".line[data-ask] .out-about").inner_text() == i18n.t("ask.unanswered", "en")
    # The box is for a message again, and a reply of this page goes on.
    assert p.locator(".chat-input").get_attribute("placeholder") != asks
    assert p.locator(".line.typing").count() == int(own) and page.errors == []
