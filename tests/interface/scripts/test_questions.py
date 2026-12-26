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
import re
import threading
from urllib.parse import parse_qs, urlsplit

import pytest
from harness.app import TOKEN
from harness.folders import Profile, granted
from harness.model import call, reading, say, text, written
from harness.page import measured
from harness.wait import until

from mibo.safety import asked
from mibo.safety.acting import Modes
from mibo.shell import checkpoint, panel
from mibo.shell import read as shell_read
from mibo.shell import run as shell_run
from mibo.shell.acts import Act
from mibo.text import i18n

pytestmark = pytest.mark.browser

# The thread as the person reads it, in order: their messages, the questions and the character's other lines.
THREAD = """() => [...document.querySelectorAll(".chat-messages > .me, .chat-messages .line:not(.typing)")].map((n) =>
  n.classList.contains("me") ? ["me", n.querySelector(".bubble-text")?.textContent || ""]
    : [n.dataset.ask ? "ask" : "ai", (n.querySelector(".say, :scope > .run-step .run-said, :scope > .cv .run-said")?.textContent || "").trim()])"""
# The question at the box, and how it stands there: what is in the box, what a screen reader is told of it, and what
# stands of it in the thread.
ASKED = ".asking .asklead h2"
AT_BOX = """() => { const box = document.querySelector(".chat-input"), body = document.querySelector(".askbody");
  const named = (node, name) => (node.getAttribute(name) || "").split(" ").map((id) => document.getElementById(id)?.textContent);
  return { said: named(box, "aria-describedby"), group: [body.getAttribute("role"), ...named(body, "aria-labelledby")],
    live: document.querySelector(".asklead").getAttribute("aria-live"),
    row: document.querySelector(".chat-messages .ai").getClientRects().length, box: body.innerText }; }"""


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


def _act(asked: str) -> str:
    """What a question asked about, as the thread keeps it once it is over: without its marks."""
    return asked.strip().rstrip("?. ")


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
    # An ordinary question is the character's plain words at the box: no yes or no to press, and nothing of it, nor the
    # character's name, in the thread meanwhile.
    assert page.page.locator(".ask-buttons button, .chat-messages button").count() == 0
    asked = question.inner_text()
    assert asked.endswith("?")
    stands = page.page.evaluate(AT_BOX)
    assert stands["said"] == [asked] and stands["group"] == ["group", asked] and stands["live"] == "polite"
    assert stands["row"] == 0
    page.type("确定")
    page.page.get_by_text("Here is what I found.").wait_for()
    _ended(page)
    # Nothing of it is left at the box, for the eye or for a screen reader.
    assert page.page.locator(".asking, .askbody:visible, .asklead > *").count() == 0
    assert page.page.locator(".chat-input").get_attribute("aria-describedby") is None
    thread = [["me", "What is on my desktop?"], ["ask", _act(asked)], ["ai", "Here is what I found."]]
    assert page.page.evaluate(THREAD) == thread
    # The question's line says the yes: the reply goes on under it, in the same run under the one name.
    assert page.page.locator(".chat-messages .ai").count() == 1
    assert _listed(model) and len(model.asked()) == 2
    # A reload draws the same conversation from what the chat kept.
    assert _again(page) == thread and page.page.locator(".chat-messages .ai").count() == 1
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
    assert at_once.json_value() == i18n.t("agents.running", "en")
    p.locator(".line.typing > .say").wait_for()
    assert line.inner_text() == i18n.t("agents.running", "en")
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
    page.page.locator(".chat-messages .me").get_by_text("确定").wait_for(state="attached")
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
    assert card.locator("button").all_inner_texts() == [decline, act]
    # What it costs is under the question; the act that loses something is told by its colour too.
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
    # The press is told by the question's line, not once more as a message.
    assert [kind for kind, _ in thread] == ["me", "ask", "ai"] and thread[1] == ["ask", _act(question)]
    # Answered: what was decided and when, and what on, one press away and never a button; also after a reload.
    for _ in range(2):
        answered = page.page.locator(".chat-messages .line[data-ask]")
        assert answered.count() == 1 and answered.locator("button").count() == 0
        assert answered.locator("time.run-took").inner_text() and answered.locator(".act-status").count() == 0
        assert answered.locator(".cv-body").is_hidden()
        answered.locator("summary").click()
        assert answered.locator(".cv-body").inner_text().startswith(cost)
        again = _again(page)
    assert again == thread
    assert page.errors == [] and page.refused == []


def test_declining_a_card_leaves_the_step_undone(app, model, browser, notes):
    model.script(_read(notes), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)),
                 say("Left it."))
    page = _chat(browser, app)
    page.type("Rewrite notes.txt")
    page.page.locator(".askbody .ask-buttons button:not(.pa-btn-primary)").click()
    page.page.get_by_text("Left it.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "old\n"
    assert [kind for kind, _ in page.page.evaluate(THREAD)] == ["me", "ask", "ai"]
    assert page.page.locator(".line[data-ask] .act-status").inner_text() == i18n.t("activity.status.declined", "en")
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
    assert [kind for kind, _ in page.page.evaluate(THREAD)] == ["me", "ask", "ai"]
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
    assert _listed(model) and [kind for kind, _ in page.page.evaluate(THREAD)] == ["me", "ask", "ai"]
    # Its key is no window's: the page draws no window bar.
    assert page.page.evaluate("[paKit.frame(), document.body.classList.contains('frameless')]") == ["", False]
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


# Fifty lines, and one with no space in it that is wider than the chat.
LONG = "\n".join([f"echo 'line {n} of what they are asked about' >> kept.txt" for n in range(49)] + ["echo " + "x" * 400])


@pytest.fixture
def ran(monkeypatch) -> list[str]:
    """Commands as macOS and Linux judge them, on any system, each kept here in place of being run. One that says
    install is read as an install."""
    commands: list[str] = []

    def read(command, cwd):
        kind = "install" if "install" in command else "change"
        return shell_read.Reading(command, cwd, [Act(kind, kind, "does it", name="it"), Act("command", "command", "is not plain")], [])

    def run(command, cwd, **how):
        commands.append(command)
        return {"code": 0, "out": "done", "err": "", "native": "", "clipped": False, "timed_out": False, "unready": False,
                "stopped": False, "seconds": 0.1, "recycled": [], "unbinned": []}

    monkeypatch.setattr(shell_read, "read", read)
    monkeypatch.setattr(shell_run, "run", run)
    monkeypatch.setattr(panel, "_in_bash", lambda job: job is None)
    monkeypatch.setattr(panel.wall, "holds_work", lambda: False)
    return commands


def test_names_written_from_right_to_left_turn_no_part_of_a_command_around(app, model, browser, ran):
    command = "cat \u05d0\u05d1 > \u05d2\u05d3"
    model.script(call("use_computer", command=command), say("Copied."))
    model.script(text("no decision"), text("no decision"), purpose="reviewer")
    page = _chat(browser, app)
    page.type("Copy it")
    shown = page.page.locator(".askfacts .act-ask-command")
    shown.wait_for()
    left = shown.evaluate("""(n) => [...n.children].filter((part) => part.textContent.trim())
        .map((part) => part.getBoundingClientRect().left)""")
    assert len(left) == 4 and left == sorted(left)
    model.script(reading(True), purpose="answer")
    page.type("yes")
    page.page.get_by_text("Copied.").wait_for()
    _ended(page)
    assert ran == [command] and page.errors == []


@pytest.mark.parametrize("command", [LONG, LONG + "\ninstall it"], ids=["plain", "card"])
def test_a_command_they_must_approve_is_in_sight_whole_before_what_answers_it(app, model, browser, ran, command):
    model.script(call("use_computer", command=command), say("Done."))
    # A review with no answer leaves it to them.
    model.script(text("no decision"), text("no decision"), purpose="reviewer")
    page = _chat(browser, app)
    page.type("Write the lines")
    question = page.page.locator(".askbody")
    shown = question.locator(".act-ask-command")
    shown.wait_for()
    # Not folded, not cut inside itself or at its side: the question's facts scroll over its buttons.
    assert shown.evaluate("(n) => n.textContent") == command
    assert shown.evaluate("""(n) => [!n.closest("details"), n.scrollHeight <= n.clientHeight + 1, n.scrollWidth <= n.clientWidth + 1,
        n.getBoundingClientRect().height > 50 * 12]""") == [True] * 4
    # What the app says of it is in sight too, once.
    rights = question.get_by_text(i18n.t(f"steps.card.{'unknown' if command == LONG else 'fullRights'}", "en"))
    assert rights.count() == 1 and rights.is_visible()
    buttons = question.locator(".ask-buttons button")
    if command == LONG:
        assert buttons.count() == 0
        model.script(reading(True), purpose="answer")
        page.type("yes")
    else:
        below = """(n) => n.closest(".askbody").querySelector(".askfacts").getBoundingClientRect().bottom
            <= n.getBoundingClientRect().top"""
        assert buttons.count() == 2 and all(button.evaluate(below) for button in buttons.all())
        buttons.last.click()
    page.page.get_by_text("Done.").wait_for()
    _ended(page)
    assert ran == [command] and page.errors == []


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
    # What the turn did before it asked stays in the thread while it waits.
    line.locator(".cv-past .cv").wait_for()
    assert p.locator(".line.typing").count() == 0
    # Over it, that the turn is at work and for how long; a press folds the steps away.
    head = line.locator(".cv-past > .act-head")
    assert re.fullmatch(rf"{i18n.t('activity.live.other', 'en')}\n?, \d+s", head.inner_text())
    head.click()
    assert line.locator(".cv-past .cv").first.is_hidden()
    # A button says yes here: the box does not ask for the word.
    assert p.locator(".chat-input").get_attribute("placeholder") != i18n.t("chat.confirmAsk", "en")
    press.click()
    p.get_by_text("Rewritten.").wait_for()
    _ended(page)
    assert notes.read_text(encoding="utf-8") == "new\n" and p.locator(".asking").count() == 0
    assert line.locator(".cv-past").count() == 0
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
    assert p.locator(".line[data-ask] .act-status").inner_text() == i18n.t("activity.status.unanswered", "en")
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
    assert plain.locator(".asking, .asklead > *, .askbody > :not(.asklead)").count() == 0
    assert plain.locator(".chat-input").get_attribute("aria-describedby") is None
    p.locator("#side-main").click()
    p.locator(".askbody .pa-btn-primary").click()
    p.get_by_text("Rewritten.").wait_for()
    assert notes.read_text(encoding="utf-8") == "new\n" and page.errors == []


@pytest.fixture
def kept(app, browser):
    """The page on a chat that holds one request and `question` after it: `kept(question, **opened)`. `going`: the
    request's turn is under way."""
    def opened(question: dict, going: bool = False, **more):
        app.post("/api/look/toured")
        measured(app)
        messages = [{"role": "user", "text": "Go on", "seq": 1, "at": "2026-12-22T10:00:00+00:00",
                     **({"pending": True} if going else {})},
                    {"role": "assistant", "seq": 2, "at": "2026-12-22T10:00:01+00:00", **question}]

        def history(route) -> None:
            after = int(parse_qs(urlsplit(route.request.url).query).get("after", ["-1"])[0])
            under_way = {"sent": [{"mark": "m", "seq": 1}]} if going else {}
            route.fulfill(json={"messages": [m for m in messages if m["seq"] > after], "last": messages[-1]["seq"],
                                "chat": "c", **under_way})

        def answers(p) -> None:
            p.route("**/api/chat/history*", history)
            p.route("**/api/chat/answer*", lambda route: None)
            p.route("**/api/chat/picture/*", lambda route: route.fulfill(
                content_type="image/svg+xml", body="<svg xmlns='http://www.w3.org/2000/svg' width='80' height='50'/>"))
        page = browser.open(app, settle=False, first=answers, **more)
        page.kept = messages
        page.page.locator(".line[data-ask]").wait_for(state="attached")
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
    lines = [f"C:\\old\\{n}.zip" for n in range(1, 17)]
    page = kept(_ask("Gone for good. Delete these 16 items?", tier="card", act="Delete 16 items", decline="Cancel", risk="delete",
                     cost="Gone for good.", detail={"lines": lines}))
    p = page.page
    facts = p.locator(".askfacts")
    assert facts.locator(".ask-lines li").all_inner_texts() == lines[:5] and facts.locator(".ask-lines .i").count() == 5
    p.locator(".asklead .ask-more").click()
    assert facts.locator(".act-ask-lines li").all_inner_texts() == lines[5:]
    # Opened it scrolls by itself: the buttons stay under it, in the window.
    foot, row = facts.bounding_box(), p.locator(".ask-buttons").bounding_box()
    assert row["y"] >= foot["y"] + foot["height"] and row["y"] + row["height"] <= p.viewport_size["height"]
    assert facts.evaluate("(node) => node.scrollHeight > node.clientHeight") and page.errors == []


COST = "This stays in memory and goes with every message, also to another provider, until it is taken out again."
# The question is in the box, what it costs under it whole, its buttons are in the window, and so is the box's last one.
_IN_WINDOW = """{ const at = (one) => document.querySelector(one).getBoundingClientRect();
  return at(".chat-send").bottom <= innerHeight && at(".askbody .pa-btn-primary").top >= 0
    && at(".asklead").top >= at(".chat-composer").top && at(".asklead h2").height >= 20
    && at(".asklead p").top >= at(".asklead h2").bottom && at(".asklead p").bottom <= at(".asklead").bottom; }"""


@pytest.mark.parametrize("size", [(1200, 820), (400, 560)])
@pytest.mark.parametrize("what", ["words", "lines"])
def test_a_question_of_any_length_leaves_its_buttons_and_the_box_in_the_window(kept, size, what):
    """The smallest window there is (window/app.py MIN_SIZE) too: what is too long scrolls by itself."""
    words = "Remember this: " + "the tide table hangs by the door and the lamp stands beside it; " * (60 if what == "words" else 1)
    page = kept(_ask(f"{COST} {words}Continue?", cost=COST, tier="card", act="Remember all of it", decline="Do not remember it",
                     detail={"lines": [f"C:\\a folder with a rather long name\\{n}.txt" for n in range(9 if what == "lines" else 0)]}),
                width=size[0], height=size[1])
    p = page.page
    # Once it has come up to its place.
    p.wait_for_function(f"() => {_IN_WINDOW}", timeout=5000)
    long = p.locator(".asklead h2" if what == "words" else ".askfacts")
    end = long if what == "words" else long.locator(".ask-lines li").last
    # Reached with the keys alone, from the box back.
    p.locator(".chat-input").focus()
    for _ in range(12):
        p.keyboard.press("Shift+Tab")
        if long.evaluate("(node) => node === document.activeElement || node.contains(document.activeElement)"):
            break
    # Pressed again while it does not move: the browser drops the scroll of a key that comes with the focus itself.
    seen = """([node, box]) => node === box ? box.scrollTop + box.clientHeight >= box.scrollHeight - 1
      : node.getBoundingClientRect().bottom <= box.getBoundingClientRect().bottom + 1"""
    parts = [end.element_handle(), long.element_handle()]
    until(lambda: p.keyboard.press("End") or p.evaluate(seen, parts), seconds=30, step=0.2, what="the end of it in sight")
    assert page.errors == []


def test_a_payment_on_a_page_is_asked_at_the_box_with_its_act_and_cancel(kept):
    """From the card of the press to the question as it is drawn."""
    card = {"kind": "order", "why": "", "button": "Place order", "site": "shop.example", "url": "https://shop.example/order",
            "page_says": "Place order", "text": "", "target": "", "skippable": False}
    question = asked.question({"type": "page", **card}, "order", "en")
    page = kept(_ask(**question))
    buttons = page.page.locator(".askbody .ask-buttons button")
    buttons.first.wait_for()
    assert buttons.all_inner_texts() == [question["decline"], question["act"]] == ["Cancel", "Pay"]
    assert page.page.locator(ASKED).inner_text() == question["text"].removeprefix(question["cost"]).strip()
    assert page.page.locator(".line[data-ask]").count() == 1 and page.errors == []


def test_the_details_opened_under_long_facts_come_into_sight(kept):
    page = kept(_ask("Send it?", kind="page", tier="card", act="Send", decline="Do not send",
                     detail={"lines": ["To: anna@example.com"], "quote": "Dear Anna,\n" + "it is all here.\n" * 30, "url": "https://mail.example/compose",
                             "review": "Nobody asked for it."}))
    p = page.page
    # The words that go with it stand clear of the lines over them.
    gap = """() => { const at = (one) => document.querySelector(`.askfacts > ${one}`).getBoundingClientRect();
      return at("blockquote").top - at(".ask-lines").bottom; }"""
    assert p.evaluate(gap) == 12
    # Why the review asks stands in sight, under no fold.
    assert p.locator(".askfacts > .act-ask-note").inner_text() == "Nobody asked for it."
    p.locator(".asklead .ask-more").press("Enter")
    p.wait_for_function("""() => document.querySelector(".askfacts .act-more-text").getBoundingClientRect().bottom
      <= document.querySelector(".askfacts").getBoundingClientRect().bottom + 1""")
    assert page.errors == []


def test_the_page_a_question_is_about_is_shown_as_a_picture(kept):
    page = kept(_ask("Submit on tours.example.?", kind="page", detail={"picture": "p"}))
    assert page.page.locator("span.askpic img").count() == 1 and page.page.locator("button.askpic").count() == 0
    assert page.errors == []


def test_a_row_of_a_question_with_nothing_more_to_say_has_no_fold(kept):
    page = kept(_ask("Turn on files?", state="no", at="2026-12-22T10:01:00+00:00"))
    line = page.page.locator(".line[data-ask]")
    assert line.locator(".run-said").inner_text() == "Turn on files" and line.locator("details").count() == 0
    assert page.page.locator(".asking").count() == 0 and page.errors == []


@pytest.mark.parametrize("own", [True, False])
def test_a_question_that_is_over_by_itself_leaves_the_box(kept, own):
    """Nobody answered in time, or it was answered in another window: of this page's own reply, or of a scheduled run."""
    page = kept(_ask("Delete a.txt?", tier="card", act="Delete", decline="Cancel"),
                going=own)
    p = page.page
    p.locator(".askbody .pa-btn-primary").wait_for()
    assert p.locator(".chat-input").get_attribute("aria-describedby")
    page.kept[1]["ask"].update(state="unanswered", at="2026-12-22T10:11:00+00:00")
    p.evaluate("() => document.dispatchEvent(new Event('pa-chats'))")
    p.locator(".asking").wait_for(state="detached")
    assert p.locator(".line[data-ask] .act-status").inner_text() == i18n.t("activity.status.unanswered", "en")
    # The box is for a message again, and a reply of this page goes on.
    assert p.locator(".chat-input").get_attribute("aria-describedby") is None
    assert p.locator(".line.typing").count() == int(own) and page.errors == []
