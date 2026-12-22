"""One turn runs at a time in the whole app, and the page says so where a message waits (chatsend.js, chatpoll.js):
its row names the turn it waits for and can stop that one; Stop takes the message back with nothing carried out later;
one whose request was lost on the way is not offered again while it still waits. Chats that wait leave the browser
connections to spare, as the reasoning is followed for the chat in view alone."""
from __future__ import annotations

import json
import threading

import pytest
from harness.folders import Profile
from harness.model import call, held, paused, reading, say, think
from harness.page import measured
from harness.wait import until

from mibo.safety.acting import Modes
from mibo.text import i18n

pytestmark = pytest.mark.browser

FOCUSED = "() => document.activeElement.matches('.chat-input')"


@pytest.fixture
def gate():
    value = threading.Event()
    yield value
    value.set()


def _agent(app, name: str) -> str:
    """An agent of theirs, and the id of its own chat."""
    ident = app.post("/api/agents", {"name": name, "task": "Check the evidence."}, own_page=True).json()["id"]
    return app.post("/api/agents/chat", {"id": ident}).json()["chat"]["id"]


def _working(app, gate, chat: str) -> threading.Thread:
    """A reply under way in `chat`, as an agent's, until the test sets `gate`."""
    before = len(app.model.asked())
    app.model.script(held(gate, say("The evidence holds.")))
    worker = threading.Thread(target=lambda: app.post("/api/chat", {"text": "Review item A", "chat": chat,
                                                                    "attachments": []}), daemon=True)
    worker.start()
    until(lambda: len(app.model.asked()) > before, 30, 0.02, "the agent under way")
    return worker


def _page(browser, app, **found):
    app.post("/api/look/toured")
    measured(app, **found)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _look(page) -> None:
    """The page looks again now, as it does when the window comes back into view, not at its next three seconds."""
    with page.page.expect_response(lambda answer: "/api/chat/history" in answer.url):
        page.page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")


def _waits(page):
    """The waiting row's words, once the page has looked."""
    row = page.page.locator(".chat:visible .line.typing .chat-waits")
    for _ in range(100):
        _look(page)
        if row.count():
            return row
    raise AssertionError("the row never said what the message waits for")


def test_a_waiting_message_says_what_it_waits_for_and_its_button_stops_that_one(app, model, browser, gate):
    chat = _agent(app, "Reviewer")
    page = _page(browser, app)
    worker = _working(app, gate, chat)
    page.type("Hello?")
    assert _waits(page).inner_text() == i18n.t("chat.waitsFor", "en", name="Reviewer") == "Waiting for “Reviewer” to finish"
    stop = page.page.get_by_role("button", name="Stop “Reviewer”", exact=True)
    # The same button through the page's looks, so a press or the focus on it is not lost.
    node = stop.element_handle()
    _look(page)
    _look(page)
    assert node.evaluate("(button) => button.isConnected")
    model.script(say("Hello to you."))
    stop.click()
    page.page.get_by_text("Hello to you.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    worker.join(30)
    (asked, *_) = app.get(f"/api/chat/history?chat={chat}").json()["messages"]
    assert asked["failed"] == "stopped"
    assert page.page.locator(".chat-waits, .chat-waits-stop").count() == 0 and page.page.evaluate(FOCUSED)
    assert page.errors == [] and page.refused == []


def test_in_the_small_chat_a_long_name_leaves_the_words_and_the_button_whole_in_the_row(app, browser, model, gate):
    chat = _agent(app, "Quarterly evidence and compliance check")
    page = _page(browser, app)
    page.page.set_viewport_size({"width": 380, "height": 520})
    worker = _working(app, gate, chat)
    page.type("Hello?")
    _waits(page)
    row, words, stop = (page.page.locator(place).bounding_box() for place in
                        (".line.typing", ".line.typing .chat-waits", ".chat-waits-stop"))
    assert words["width"] > row["width"] / 2 and stop["x"] + stop["width"] <= row["x"] + row["width"] + 1
    assert stop["y"] + stop["height"] <= row["y"] + row["height"] + 1
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    gate.set()
    worker.join(30)
    assert page.errors == []


def test_a_message_sent_while_an_earlier_one_is_still_being_answered_is_followed_apart_from_it(app, model, browser, gate):
    app.post("/api/look/toured")
    measured(app)
    worker = _working(app, gate, "main")
    page = browser.open(app)
    page.page.locator(".line.typing").wait_for()
    page.type("Hello?")
    assert _waits(page).inner_text().startswith("Waiting for")
    streams = []
    page.page.on("request", lambda request: streams.append(request.url) if "/chat/thinking" in request.url else None)
    # What became of the earlier message is asked with no word of the new one, and holds no stream open.
    page.page.wait_for_event("request", predicate=lambda request: request.url.endswith("/history?chat=main&after=0"))
    _look(page)
    assert streams == []
    model.script(say("Hello to you."))
    gate.set()
    page.page.get_by_text("Hello to you.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    worker.join(30)
    said = [m["text"] for m in app.get("/api/chat/history").json()["messages"]]
    assert said == ["Review item A", "The evidence holds.", "Hello?", "Hello to you."]
    assert page.page.locator(".line.typing").count() == 0 and page.errors == []


def test_the_wait_for_a_reply_is_counted_from_its_turn_and_not_while_the_message_waits(app, model, browser, gate):
    chat = _agent(app, "Reviewer")
    page = _page(browser, app)
    _working(app, gate, chat)
    # How often the page arms its wait for a whole turn (test_chat.py `_WAITS`).
    page.page.evaluate("""(turn) => {
      const real = window.setTimeout;
      window.armed = 0;
      window.setTimeout = (run, ms, ...rest) => {
        if (ms === turn) window.armed += 1;
        return real(run, ms, ...rest);
      };
    }""", (app.get("/api/state").json()["turnS"] + 30) * 1000)

    def armed() -> int:
        return page.page.evaluate("window.armed")
    page.type("Hello?")
    _waits(page)
    was = armed()
    _look(page)
    page.page.wait_for_function("(was) => window.armed > was", arg=was)
    turn = threading.Event()
    model.script(held(turn, say("Hello to you.")))
    gate.set()
    page.page.locator(".chat-waits").wait_for(state="detached")
    was = armed()
    _look(page)
    _look(page)
    assert armed() == was
    turn.set()
    page.page.get_by_text("Hello to you.").wait_for()
    assert page.errors == []


def test_stop_on_a_waiting_message_gives_the_words_back_and_nothing_is_carried_out_later(app, model, browser, gate):
    chat = _agent(app, "Reviewer")
    page = _page(browser, app)
    worker = _working(app, gate, chat)
    page.type("Delete the old folder")
    _waits(page)
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    box = page.page.locator(".chat-input:visible")
    assert box.input_value() == "Delete the old folder"
    assert app.get("/api/chat/history").json()["messages"] == []
    # Corrected and sent again, only the corrected words are ever asked.
    model.script(say("Done."))
    page.type("Delete the new folder")
    _waits(page)
    gate.set()
    page.page.get_by_text("Done.").wait_for()
    worker.join(30)
    said = [json.dumps(one["body"]["messages"][-1], ensure_ascii=False) for one in model.asked()]
    assert len(said) == 2 and "Delete the new folder" in said[1]
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize("stop", [True, False], ids=["stopped", "left waiting"])
def test_a_question_of_the_turn_a_message_waits_behind_is_asked_in_the_chat_and_can_be_answered(
        app, model, browser, gate, tmp_path, monkeypatch, stop):
    person = Profile(tmp_path / "profile", monkeypatch)
    Modes(app.workspace.desktop).set("off")
    (task,) = app.post("/api/schedule", {"action": "create", "fields": {
        "title": "Tides", "kind": "task", "request": "Read the tide table on my desktop",
        "rule": {"repeat": "daily", "time": "08:00"}}}).json()["tasks"]
    page = _page(browser, app)
    p = page.page
    model.script(held(gate, call("list_files", path=str(person.root / "Desktop"))), say("High tide at 7."),
                 say("Hello to you."))
    model.script(reading(True), purpose="answer")
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(model.asked, 30, 0.02, "the run under way")
    page.type("Hello?")
    assert _waits(page).inner_text() == i18n.t("chat.waitsFor", "en", name="Tides")
    gate.set()
    until(lambda: any(m.get("ask") for m in app.get("/api/chat/history").json()["messages"]), 30, 0.05, "the question")
    _look(page)
    p.locator(".chat-messages .line[data-ask]").wait_for()
    box = p.locator(".chat-input:visible")
    asks = i18n.t("chat.confirmAsk", "en")
    assert box.get_attribute("placeholder") == asks
    assert p.locator(".chat-messages .me").all_inner_texts()[0].startswith("Hello?")
    if stop:
        # Stop takes the message back; the run's question is still there to answer.
        p.locator(".chat-send.stopping").click()
        p.locator(".chat-send:not(.stopping)").wait_for()
        assert box.input_value() == "Hello?" and box.get_attribute("placeholder") == asks
    page.type("OK")
    if not stop:
        p.get_by_text("Hello to you.").wait_for()
    until(lambda: any(m.get("text") == "High tide at 7." for m in app.get("/api/chat/history").json()["messages"]),
          30, 0.05, "the run")
    p.locator(".chat-send:not(.stopping)").wait_for()
    asked = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user" and not m.get("answers")]
    assert [m["text"] for m in asked] == ([] if stop else ["Hello?"])
    assert page.errors == [] and page.refused == []


def test_a_message_whose_request_was_lost_while_it_waits_is_not_offered_again(app, model, browser, gate):
    chat = _agent(app, "Reviewer")
    page = _page(browser, app)
    _working(app, gate, chat)
    page.page.evaluate("""() => {
      const real = window.fetch;
      window.lose = null;
      window.fetch = (url, init) => url !== "/api/chat" ? real(url, init)
        : new Promise((_, refuse) => {
            real(url, init).catch(() => null);
            window.lose = () => refuse(new TypeError("Failed to fetch"));
          });
    }""")
    page.type("Hello?")
    _waits(page)
    page.page.evaluate("() => window.lose()")
    # What became of it is asked at once: it waits, so it is neither marked nor offered again, and the row still says so.
    _waits(page)
    assert page.page.locator(".unanswered").count() == 0 and page.page.locator(".chat-send.stopping").count() == 1
    model.script(say("Hello to you."))
    gate.set()
    page.page.get_by_text("Hello to you.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".unanswered").count() == 0 and len(model.asked()) == 2 and page.errors == []


def _open(page, name: str) -> None:
    """An agent's empty chat opened by a press of its row, its box ready for the first words."""
    page.page.locator(".side-agent .side-chat-open", has_text=name).click()
    page.page.locator(".chat-agent:visible .chat-empty .chat-input").wait_for()
    page.page.wait_for_function("() => document.activeElement.matches('.chat-input')")


def test_three_chats_with_a_reply_on_the_way_leave_the_page_free_to_ask(app, model, browser, gate):
    for name in ("Reviewer", "Planner"):
        _agent(app, name)
    model.script(held(gate, say("One.")), say("Two."), say("Three."))
    page = _page(browser, app)
    page.type("First")
    page.page.locator(".chat-send.stopping").wait_for()
    for name in ("Reviewer", "Planner"):
        _open(page, name)
        page.type(f"Question for {name}")
        page.page.locator(".chat-send.stopping:visible").wait_for()
        _waits(page)
    # A browser opens six connections to one address: the app still answers the seventh thing the page asks.
    answered = page.page.evaluate("""() => Promise.race([
      fetch("/api/chats", { headers: { "X-Mibo-Setup-Token": sessionStorage.getItem("mibo-setup-token") } }).then((r) => r.ok),
      new Promise((done) => setTimeout(() => done("no answer"), 8000)),
    ])""")
    assert answered is True
    gate.set()
    until(lambda: len(model.asked()) == 3, 30, 0.05, "all three asked")
    page.page.locator(".chat-send:visible:not(.stopping)").wait_for()
    assert page.errors == []


def test_the_reasoning_is_followed_only_while_its_chat_is_in_view_and_again_once_back(app, model, browser, gate):
    _agent(app, "Reviewer")
    page = _page(browser, app, thinking="yes", context=400_000,
                 thinking_detail={"param": "reasoning_effort", "reasons": True})
    opened, closed = [], []
    page.page.on("request", lambda request: opened.append(request.url) if "/chat/thinking" in request.url else None)
    page.page.on("requestfailed", lambda request: closed.append(request.url) if "/chat/thinking" in request.url else None)
    model.script(paused(gate, [think("Seventeen twenties first."), say("It is 391.")]))
    page.type("What is 17 times 23?")
    said = page.page.locator(".chat-main .line.typing .think-said")
    said.get_by_text("Seventeen twenties first.").wait_for()
    assert (len(opened), len(closed)) == (1, 0)
    page.page.locator(".side-agent .side-chat-open").click()
    page.page.locator(".chat-agent:visible .chat-empty .chat-input").wait_for()
    page.page.wait_for_event("requestfailed", predicate=lambda request: "/chat/thinking" in request.url)
    page.page.locator("#side-main").click()
    page.page.wait_for_event("request", predicate=lambda request: "/chat/thinking" in request.url)
    assert said.inner_text() == "Seventeen twenties first."
    gate.set()
    page.page.get_by_text("It is 391.", exact=True).wait_for()
    assert len(opened) == 2 and page.errors == []
