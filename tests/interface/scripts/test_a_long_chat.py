"""A chat of hundreds of messages on the page (chat.js, chatthread.js): it opens on its newest, the older ones come as the
reader nears them with what is read staying where it is, every message and every day once; the line of a checkpoint, a
find far back and a message that went unanswered are where they belong among them; and a chat left open moves nothing by
itself."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from harness.model import say
from harness.page import measured

from mibo.store.library import Item, Library

pytestmark = pytest.mark.browser

ASKED = 120
BEGAN = datetime(2026, 3, 2, 8, 30).astimezone()
TEXTS = "() => [...document.querySelectorAll('.chat-messages > .me .bubble-text')].map((node) => node.textContent)"
# The first message in view, and how far from the top it stands.
READ = """() => {
  const box = document.querySelector(".chat-scroll").getBoundingClientRect();
  const node = [...document.querySelectorAll(".chat-messages > .me")].find((one) => one.getBoundingClientRect().top >= box.top);
  return [node.dataset.seq, node.getBoundingClientRect().top];
}"""
# A web view that does not keep the reader's place itself, as WebKit's does not.
PLACELESS = """(() => {
  const supports = CSS.supports.bind(CSS);
  CSS.supports = (...asked) => !String(asked[0]).startsWith("overflow-anchor") && supports(...asked);
})()"""
TOP_OF = "(seq) => document.querySelector(`.chat-messages > .me[data-seq='${seq}']`).getBoundingClientRect().top"


def _at(n: int) -> datetime:
    return BEGAN + timedelta(minutes=50 * n)


def _fill(app, count: int = ASKED, start: int = 0, answer: str = "") -> None:
    """`count` questions, 50 minutes apart, each with an answer in two messages."""
    chat = app.workspace.main_chat
    for n in range(start, start + count):
        at = _at(n).isoformat(timespec="seconds")
        chat.append([{"role": "user", "text": f"Question {n}", "at": at},
                     {"role": "assistant", "text": f"Answer {n}. {answer or 'The tide pools fill at high water. ' * 6}", "at": at},
                     {"role": "assistant", "text": f"And {n} more.", "at": at}])
    chat.save()


def _open(browser, app, **how):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, **how)
    page.page.locator(".chat-messages > .me").last.wait_for()
    return page


def _up(page, to: int) -> list:
    """The reader scrolled to `to` px from the top, once older messages are there: the first in view, before and after."""
    drawn = len(page.page.evaluate(TEXTS))
    page.page.evaluate("(to) => (document.querySelector('.chat-scroll').scrollTop = to)", to)
    seq, was = page.page.evaluate(READ)
    page.page.wait_for_function(f"(drawn) => ({TEXTS})().length > drawn", arg=drawn)
    # Drawn: the browser has put the reader back by then.
    page.page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    return [was, page.page.evaluate(TOP_OF, seq)]


@pytest.mark.parametrize("before", ["", PLACELESS], ids=["keeps the place", "does not"])
def test_it_opens_on_its_end_and_the_older_messages_come_as_the_reader_goes_up(app, browser, before):
    _fill(app)
    page = _open(browser, app, before=before)
    if before:
        page.page.evaluate("() => (document.querySelector('.chat-scroll').style.overflowAnchor = 'none')")
    drawn = page.page.evaluate(TEXTS)
    assert drawn[-1] == f"Question {ASKED - 1}" and len(drawn) < ASKED / 4
    assert page.page.evaluate("() => { const b = document.querySelector('.chat-scroll'); return b.scrollHeight - b.scrollTop - b.clientHeight; }") < 2
    # Where the reader is stays as they come, also at the very top.
    for to in (400, 0):
        was, now = _up(page, to)
        assert now == pytest.approx(was, abs=1)
    while len(page.page.evaluate(TEXTS)) < ASKED:
        _up(page, 0)
    assert page.page.evaluate(TEXTS) == [f"Question {n}" for n in range(ASKED)]
    # Each day once, in order, and an answer in two messages under one name.
    days = page.page.evaluate("() => [...document.querySelectorAll('.chat-messages > .day')].map((node) => node.dataset.day)")
    assert days == list(dict.fromkeys(f"{at.year}-{at.month - 1}-{at.day}" for at in map(_at, range(ASKED))))
    assert page.page.locator(".chat-messages > .ai").count() == ASKED
    assert page.errors == []


def test_the_line_of_a_checkpoint_stands_where_the_model_reads_on_once_its_messages_are_there(app, browser):
    _fill(app)
    with app.workspace.db.write() as conn:
        conn.execute("INSERT INTO page_messages(chat, seq, kind, body) VALUES ('main', 0, 'summary', ?)",
                     (json.dumps({"text": "They like tide pools.", "from": _at(30).timestamp(), "at": _at(90).timestamp()}),))
    page = _open(browser, app)
    line = page.page.locator(".chat-compacted")
    assert "Question 30" not in page.page.evaluate(TEXTS) and line.count() == 0
    while line.count() == 0:
        _up(page, 0)
    assert line.count() == 1 and "Question 30" in line.evaluate("(node) => node.nextElementSibling.textContent")
    assert page.errors == []


def test_a_find_far_back_is_brought_into_view_where_it_was_said(app, browser):
    item = Library(app.home / "runtime").add(Item(url="https://shore.example/story", site="shore.example", kind="article",
                                                  title="A story of the shore", description="Told once.", seen_at=int(BEGAN.timestamp())))
    app.post("/api/chat/bring", {"id": item.id})
    _fill(app)
    page = _open(browser, app)
    assert page.page.locator("article.find").count() == 0
    sent = [f"feed/{item.id}"]
    page.page.route("**/api/window", lambda route: route.fulfill(json={
        "frameless": False, "maximized": False, "front": True, "figure": "mibo", "goto": sent.pop() if sent else ""})
        if route.request.method == "GET" else route.fallback())
    page.page.evaluate("paFrame()")
    found = page.page.locator(".line.msg-flash article.find", has_text="A story of the shore")
    found.wait_for()
    page.page.wait_for_function("""() => {
      const [box, card] = [".chat-scroll", "article.find"].map((at) => document.querySelector(at).getBoundingClientRect());
      return card.top >= box.top && card.bottom <= box.bottom;
    }""")
    assert page.page.locator("article.find").count() == 1 and page.page.evaluate(TEXTS)[0] == "Question 0"
    assert page.errors == []


@pytest.mark.parametrize("before", ["", PLACELESS], ids=["keeps the place", "does not"])
def test_a_message_found_far_back_is_come_to_while_older_ones_are_read(app, browser, before):
    _fill(app)
    page = _open(browser, app, before=before)
    p = page.page
    if before:
        p.evaluate("() => (document.querySelector('.chat-scroll').style.overflowAnchor = 'none')")
    (seq,) = [m["seq"] for m in app.workspace.main_chat.history if m["text"] == "Question 60"]
    p.locator("#side-search").click()
    p.locator(".chat-search-field").fill("Question 60")
    p.locator(".chat-search-row", has_text="Question 60").wait_for()
    p.locator(".chat-search-field").press("Enter")
    p.wait_for_function(f"() => ({TEXTS})().includes('Question 40')")
    page.settle()
    assert p.evaluate("""(seq) => {
      const [box, found] = [".chat-scroll", `.me[data-seq="${seq}"]`].map((at) => document.querySelector(at).getBoundingClientRect());
      return found.top >= box.top && found.bottom <= box.bottom;
    }""", seq)
    assert page.errors == []


def test_the_place_the_small_chat_was_at_is_found_far_back_too(app, browser):
    _fill(app)
    page = _open(browser, app)
    (seq,) = [m["seq"] for m in app.workspace.main_chat.history if m["text"] == "Question 20"]
    page.page.evaluate("(seq) => window.paCompact.arrive({ seq, bottom: false, draft: 'And low water?' })", seq)
    page.page.wait_for_function(f"(seq) => Math.abs(({TOP_OF})(seq) - document.querySelector('.chat-scroll').getBoundingClientRect().top) < 2",
                                arg=seq)
    assert page.page.locator(".chat-input:visible").input_value() == "And low water?"
    # Where it is stays, the messages before it read too.
    page.settle()
    assert page.page.evaluate(READ)[0] == str(seq)
    assert page.errors == []


def test_a_message_far_back_that_went_unanswered_can_still_be_sent_again(app, browser):
    app.workspace.main_chat.append([{"role": "user", "text": "Never answered", "at": BEGAN.isoformat(), "failed": "chat_failed"}])
    _fill(app, 30)
    page = _open(browser, app)
    while "Never answered" not in page.page.evaluate(TEXTS):
        _up(page, 0)
    lost = page.page.locator(".chat-messages > .me.unanswered")
    assert lost.count() == 1 and lost.locator("xpath=following-sibling::*[1]").locator(".msg-again").is_enabled()
    assert page.errors == []


def test_a_no_far_back_answered_as_a_message_is_not_said_unanswered_when_its_answer_is_lost_on_the_way(app, model, browser):
    app.workspace.main_chat.append([{"role": "user", "text": "Use the other folder", "answers": "q1", "at": BEGAN.isoformat(),
                                     "failed": "interrupted"}])
    _fill(app, 40)
    page = _open(browser, app)
    while "Use the other folder" not in page.page.evaluate(TEXTS):
        _up(page, 0)
    model.script(say("The other folder, then."))

    def lost(route) -> None:
        route.fetch()
        route.abort()
    page.page.route("**/api/chat", lost)
    page.page.locator(".msg-again").click()
    page.page.get_by_text("The other folder, then.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".unanswered, .msg-again").count() == 0
    assert page.errors == []


def test_a_chat_left_open_moves_nothing_by_itself(app, browser):
    _fill(app, 20, answer="Read https://shore.example/tides/{0} too. " + "The tide pools fill at high water. " * 30)
    page = _open(browser, app)
    assert page.page.locator(".lk-inline").count() > 10
    page.settle()
    moving = "() => document.getAnimations().filter((one) => one.playState === 'running').map((one) => one.animationName || one.transitionProperty)"
    page.page.wait_for_function(f"() => ({moving})().length === 0", timeout=10000)
    assert page.errors == []


def test_the_chat_is_asked_for_beside_the_state_and_not_after_it(app, browser):
    _fill(app, 2)
    page = _open(browser, app)
    asked = page.page.evaluate("""() => performance.getEntriesByType("resource")
      .map((one) => [new URL(one.name), one]).filter(([url]) => ["/api/state", "/api/chat/history"].includes(url.pathname))
      .map(([url, one]) => [url.pathname, url.searchParams.has("most"), one.startTime, one.responseEnd])""")
    ((_, _, began, _),) = [one for one in asked if one[1]]
    # The shell's own look at the state comes first, the chat's beside its messages.
    assert began < [one for one in asked if one[0] == "/api/state"][1][3]
    assert page.errors == []
