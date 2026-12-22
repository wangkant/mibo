"""A question a step waits on, in the chat (chatask.js, chatthread.js, safety/cardwait.py): the app's question is the
character's message and the person's answer is their own message, in order, as the chat keeps them. An ordinary
question has no card and no button, except a connector tool's "Always allow" reply (safety/cardwait.py): what the person
types decides it, a plain yes runs the step and anything else is
a no that is then answered as the ordinary message it is; whether typed words are a yes is a model's reading
(safety/answered.py), scripted here. A very important step (cardwait.ALONE) is one card in the
conversation, its act's button named in the app's words; a press or a typed yes answers it, and it stays answered."""
from __future__ import annotations

import json

import pytest
from harness.app import TOKEN
from harness.folders import Profile, granted
from harness.model import call, reading, say
from harness.page import measured

from mibo.safety.acting import Modes
from mibo.shell import checkpoint
from mibo.text import i18n

pytestmark = pytest.mark.browser

# The thread as the person reads it, in order: their messages, the questions and the character's other lines.
THREAD = """() => [...document.querySelectorAll(".chat-messages .me, .chat-messages .line:not(.typing)")].map((n) =>
  n.classList.contains("me") ? ["me", n.querySelector(".bubble-text")?.textContent || ""]
    : [n.dataset.ask ? "ask" : "ai", (n.querySelector(".say, .ask-card-text")?.textContent || "").trim()])"""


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
    question = page.page.locator(".chat-messages .line[data-ask]")
    question.wait_for()
    # An ordinary question is the character's plain words: no card and no button anywhere in the chat.
    assert page.page.locator(".chat-messages .ask-card").count() == 0
    assert page.page.locator(".chat-messages button").count() == 0
    asked = question.locator(".say").inner_text()
    assert asked.endswith("?")
    page.type("确定")
    page.page.get_by_text("Here is what I found.").wait_for()
    _ended(page)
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


def test_words_typed_while_a_question_waits_answer_it_and_are_not_queued(app, model, browser, desktop):
    model.script(call("list_files", path=str(desktop)), say("Here is what I found."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    page.type("What is on my desktop?")
    page.page.locator(".chat-messages .line[data-ask]").wait_for()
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
    page.page.locator(".chat-messages .line[data-ask]").wait_for()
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
    page.page.locator(".chat-messages .line[data-ask]").wait_for()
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


def test_a_very_important_step_is_one_card_whose_act_button_runs_it_and_stays_answered(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    card = page.page.locator(".chat-messages .ask-card")
    card.locator(".pa-btn-primary").wait_for()
    assert card.count() == 1 and page.page.locator(".chat-messages .line[data-ask]").count() == 1
    act, decline = i18n.t("ask.acts.replace", "en"), i18n.t("ask.decline", "en")
    assert card.locator("button").all_inner_texts() == [act, decline]
    # The decisive fact is in the card's own sentence.
    assert card.locator(".ask-card-text").inner_text().startswith(i18n.t("ask.costly.replace", "en"))
    card.locator(".pa-btn-primary").click()
    # Its buttons go with the press; the keys are in the message box.
    assert page.page.evaluate("() => document.activeElement.matches('.chat-input')")
    page.page.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "new\n"
    thread = page.page.evaluate(THREAD)
    assert [kind for kind, _ in thread] == ["me", "ask", "me", "ai"] and thread[2] == ["me", act]
    # Answered: what was decided and when, and no buttons, also after a reload.
    for _ in range(2):
        answered = page.page.locator(".chat-messages .ask-card.answered")
        assert answered.count() == 1 and answered.locator("button").count() == 0
        assert answered.locator(".ask-card-told").inner_text().startswith("Done")
        again = _again(page)
    assert again == thread
    assert page.errors == [] and page.refused == []


def test_declining_a_card_leaves_the_step_undone(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)),
                 say("Left it."))
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    card = page.page.locator(".chat-messages .ask-card")
    card.locator(".pa-btn-secondary").click()
    page.page.get_by_text("Left it.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "old\n"
    assert page.page.evaluate(THREAD)[2] == ["me", i18n.t("ask.decline", "en")]
    assert card.locator(".ask-card-told").inner_text().startswith("Not done")
    # A press is the answer: nothing is sent on to be answered as a message (read, write, reply).
    assert len(model.asked()) == 3 and model.asked("answer") == []
    assert page.errors == [] and page.refused == []


def test_a_typed_yes_answers_a_card_too(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    model.script(reading(True), purpose="answer")
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    page.page.locator(".chat-messages .ask-card .pa-btn-primary").wait_for()
    page.type("确定")
    page.page.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "new\n"
    assert page.page.evaluate(THREAD)[2] == ["me", "确定"]
    assert page.page.locator(".chat-messages .ask-card.answered button").count() == 0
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
    page.page.locator(".chat-messages .line[data-ask]").wait_for()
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
    p.locator(".chat-messages .line[data-ask]").wait_for()
    box = p.locator(".chat-input:visible")
    asks = box.get_attribute("placeholder")
    page.type("yes")
    p.locator(".chat-messages .notice").get_by_text(i18n.t("setup.errors.local_only", "en")).wait_for()
    # Nothing is queued as a message of its own, and the same words can be sent again.
    assert box.input_value() == "yes" and box.get_attribute("placeholder") == asks
    assert box.evaluate("(node) => document.activeElement === node")
    assert [kind for kind, _ in p.evaluate(THREAD)] == ["me", "ask"]
    p.evaluate("(key) => sessionStorage.setItem('mibo-press', key)", app_window.compact_key)
    box.press("Enter")
    p.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    assert p.locator(".chat-messages .notice").count() == 0
    assert _listed(model) and page.errors == []


def test_a_press_that_does_not_reach_the_app_leaves_the_card_to_be_pressed_again(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    page = _chat(browser, app)
    p = page.page
    page.type("Rewrite notes.txt")
    press = p.locator(".chat-messages .ask-card .pa-btn-primary")
    press.wait_for()
    p.route("**/api/confirm", lambda route: route.abort())
    press.click()
    said = p.locator(".chat-messages .notice")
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
    p.locator(".chat-messages .line[data-ask]").wait_for()
    out = []
    p.route("**/api/confirm", lambda route: out.append(route), times=1)
    box = p.locator(".chat-input:visible")
    with p.expect_request("**/api/confirm"):
        page.type("yes")
    box.fill("and the pictures")
    out[0].continue_()
    why = p.locator(".chat-messages .notice").get_by_text(i18n.t("setup.errors.local_only", "en"))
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
