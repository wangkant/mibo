"""A reply on the page while the model writes it (chatsend.js, chatthread.js, chattext.js): its words stand in the
place of the dots, asking for no page and opening none, and the sidebar says it is answering; the finished reply takes
their place where they stand, or glides from there when a line came above it, read out once; a reader further up is not
pulled down; reasoning they opened stays open; a stop keeps the words and leaves the box empty; and what the words have
begun and not ended (a mark, a link, a table) is not shown half written."""
from __future__ import annotations

import json
import threading

import pytest
from harness.model import call, held, say, think, written
from harness.page import measured
from harness.wait import until

from mibo.text import i18n

pytestmark = pytest.mark.browser

SAID = ".chat-main .line.typing > .say"
# The thread long enough to scroll.
LONG = "".join(f"Paragraph {n} says how a tide pool fills and empties again.\n\n" for n in range(40))


@pytest.fixture
def gate():
    value = threading.Semaphore(0)
    yield value
    value.release(100)


def _page(browser, app):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _top(page, selector: str) -> float:
    return page.page.evaluate("(at) => document.querySelector(at).getBoundingClientRect().top", selector)


def _says(page, words: str) -> None:
    page.page.wait_for_function("([at, words]) => document.querySelector(at)?.textContent === words", arg=[SAID, words])


def _over(page) -> None:
    page.page.locator(".chat-send:not(.stopping)").wait_for()


def test_the_words_stand_where_the_dots_were_and_the_reply_takes_their_place(app, model, browser, gate):
    asked = []
    page = _page(browser, app)
    page.page.on("request", lambda request: asked.append(request.url) if "/api/link/" in request.url else None)
    model.script(written(gate, "Tide pools **fill** at high water, see https://example.com/tides for ", "more."))
    page.type("What are tide pools?")
    _says(page, "Tide pools fill at high water, see example.com for")
    row = page.page.locator(".line.typing")
    assert not row.locator(".dots").is_visible() and row.locator(".say strong").inner_text() == "fill"
    # Read out when it is whole; no link to open and none asked about before.
    assert row.get_attribute("aria-live") == "off" and row.locator(".say").get_attribute("aria-busy") == "true"
    assert row.locator("a").count() == 0 and asked == []
    # What the thread adds from now on, and where the words stand.
    page.page.evaluate("""() => {
      window.came = [];
      new MutationObserver((all) => {
        for (const one of all) for (const node of one.addedNodes)
          if (node.matches?.(".line") && !node.matches(".typing")) window.came.push(node.className);
      }).observe(document.querySelector(".chat-messages"), { childList: true, subtree: true });
    }""")
    top = _top(page, SAID)
    gate.release()
    _over(page)
    # In place, with no fade, and once.
    assert _top(page, ".chat-main .line > .say") == pytest.approx(top, abs=1)
    assert page.page.evaluate("window.came") == ["line"]
    said = page.page.locator(".chat-main .line > .say")
    assert said.count() == 1 and said.locator("a").count() == 1 and said.get_attribute("aria-busy") is None
    assert page.page.locator(".say-coming").count() == 0 and page.errors == []


@pytest.mark.parametrize("stopped", [False, True], ids=["to its end", "stopped elsewhere"])
def test_a_reader_further_up_stays_where_they_are_as_the_words_come_and_as_the_reply_ends(app, model, browser, gate, stopped):
    page = _page(browser, app)
    model.script(written(gate, LONG, LONG, "The end."))
    page.type("Tell me everything")
    page.page.locator(SAID).wait_for()
    page.page.wait_for_function("(at) => document.querySelectorAll(`${at} > p`).length === 40", arg=SAID)
    end = "() => { const b = document.querySelector('.chat-scroll'); return b.scrollHeight - b.scrollTop - b.clientHeight; }"
    # At the end it is followed there.
    assert page.page.evaluate(end) < 2
    # The least move up is enough to stay.
    page.page.evaluate("""() => {
      const box = document.querySelector(".chat-scroll");
      const moved = new Promise((done) => box.addEventListener("scroll", done, { once: true }));
      box.scrollTop -= 40;
      return moved.then(() => true);
    }""")
    paragraph = f"{SAID} > p:nth-child(38)"
    top = _top(page, paragraph)
    gate.release()
    page.page.wait_for_function("(at) => document.querySelectorAll(`${at} > p`).length === 80", arg=SAID)
    assert _top(page, paragraph) == pytest.approx(top, abs=1)
    if stopped:
        app.post("/api/chat/stop", {"chat": "main"})
    else:
        gate.release()
    _over(page)
    assert _top(page, ".chat-main .line > .say > p:nth-child(38)") == pytest.approx(top, abs=1)
    assert page.errors == []


def test_words_that_end_up_lower_as_the_step_done_comes_above_them_glide_there(app, model, browser, gate):
    page = _page(browser, app)
    model.script(call("update_plan", steps=[{"step": "Pick a beach", "status": "in_progress"}]),
                 written(gate, "The beach is picked. ", "Bring a towel."))
    page.type("Plan the weekend")
    _says(page, "The beach is picked.")
    top = _top(page, SAID)
    gate.release()
    _over(page)
    line = page.page.locator(".chat-main .line.moved:not(.arrived)")
    line.evaluate("(node) => Promise.all(node.getAnimations().map((one) => one.finished)).then(() => true)")
    below = _top(page, ".chat-main .line.moved > .say") - top
    assert below > 1 and line.evaluate("(node) => parseFloat(node.style.getPropertyValue('--moved'))") == pytest.approx(
        -below, abs=1)
    assert page.errors == []


def test_an_answer_written_anew_and_shorter_keeps_the_rows_height(app, model, browser):
    ready = threading.Event()
    page = _page(browser, app)
    said = [{"text": "", "s": 0, "going": False, "words": words} for words in ("One.\n\nTwo.\n\nThree.", "Anew.")]
    page.page.route("**/api/chat/thinking*", lambda route: route.fulfill(
        content_type="text/event-stream", body="".join(f"data: {json.dumps(one)}\n\n" for one in said)))
    model.script(held(ready, say("Done.")))
    page.type("Tell me")
    _says(page, "Anew.")
    row, line = page.page.evaluate("(at) => [at, `${at} > p`].map((one) => document.querySelector(one).offsetHeight)", SAID)
    assert row > 2 * line
    ready.set()
    _over(page)
    assert page.errors == []


def test_reasoning_opened_while_the_words_come_stays_open_when_the_reply_ends(app, model, browser, gate):
    page = _page(browser, app)
    model.script([think("The person asks about tides. "), written(gate, "Tide pools fill at high water. ", "They empty.")])
    page.type("What are tide pools?")
    _says(page, "Tide pools fill at high water.")
    page.page.locator(".line.typing > .think > summary").click()
    top = _top(page, SAID)
    gate.release()
    _over(page)
    thought = page.page.locator(".chat-main .line:not(.typing) > .think")
    assert thought.count() == 1 and thought.evaluate("(node) => node.open")
    assert _top(page, ".chat-main .line > .say") == pytest.approx(top, abs=1) and page.errors == []


def test_the_sidebar_says_it_is_answering_until_the_reply_is_there(app, model, browser, gate):
    page = _page(browser, app)
    line = page.page.locator("#side-main-sub")
    model.script(call("update_plan", steps=[{"step": "Pick a beach", "status": "in_progress"}]),
                 written(gate, "The beach is picked. ", "Bring a towel."))
    page.type("Plan the weekend")
    _says(page, "The beach is picked.")
    assert line.inner_text() == i18n.t("agents.running", "en")
    # The slow look at what the character does falls into it: what it read is not said once the reply is there.
    with page.page.expect_response("**/api/home"):
        page.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    # A look finds the model still at it, and that it is no longer thinking: done with by the answer to the one after it.
    for _ in range(2):
        with page.page.expect_response("**/api/chat/history*") as looked:
            pass
    assert looked.value.json()["doing"]["tool"] == "write"
    assert line.inner_text() == i18n.t("agents.running", "en")
    gate.release()
    _over(page)
    page.settle()
    # At rest the character's card is its name alone.
    assert line.text_content() == "" and page.errors == []


@pytest.mark.parametrize("elsewhere", [False, True], ids=["here", "elsewhere"])
def test_a_stop_keeps_the_words_in_place_marked_and_leaves_the_box_empty(app, model, browser, gate, elsewhere):
    page = _page(browser, app)
    model.script(written(gate, "Tide pools fill at **high water. They ", "empty**."))
    page.type("What are tide pools?")
    _says(page, "Tide pools fill at high water. They")
    top = _top(page, SAID)
    if elsewhere:
        app.post("/api/chat/stop", {"chat": "main"})
    else:
        page.page.locator(".chat-send.stopping").click()
    _over(page)
    said = page.page.locator(".chat-main .line:not(.typing)")
    assert said.count() == 1 and said.locator(".say").inner_text() == "Tide pools fill at high water. They"
    assert said.locator(".msg-stopped").inner_text() == i18n.t("chat.stopped", "en")
    assert _top(page, ".chat-main .line > .say") == pytest.approx(top, abs=1)
    assert page.page.locator(".chat-input:visible").input_value() == ""
    assert page.page.locator(".unanswered, .msg-again, .line.typing").count() == 0
    # As kept, too.
    page.reload()
    page.page.locator(".chat-main .msg-stopped").wait_for()
    assert page.errors == []


def test_words_beside_a_call_give_way_to_the_step(app, model, browser, gate):
    ready = threading.Event()
    page = _page(browser, app)
    model.script([written(gate, "I will write a plan first. ", "Then"),
                  call("update_plan", steps=[{"step": "Pick a beach", "status": "in_progress"}])], held(ready, say("Done.")))
    page.type("Plan the weekend")
    _says(page, "I will write a plan first.")
    gate.release()
    page.page.locator(SAID).wait_for(state="detached")
    assert page.page.locator(".line.typing").count() == 1
    ready.set()
    page.page.get_by_text("Done.", exact=True).wait_for()
    assert page.errors == []


def test_the_words_are_there_after_the_chat_was_out_of_view(app, model, browser, gate):
    page = _page(browser, app)
    model.script(written(gate, "Tide pools fill at high water. ", "They empty."))
    page.type("What are tide pools?")
    _says(page, "Tide pools fill at high water.")
    # Not settled as it opens: the stream of the reply stays open.
    page.page.reload(wait_until="load")
    _says(page, "Tide pools fill at high water.")
    gate.release()
    page.page.get_by_text("They empty.").wait_for()
    _over(page)
    assert page.page.locator(".chat-main .line > .say").count() == 1 and page.errors == []


@pytest.mark.parametrize("words, shown", [
    ("It is **very", "It is very"),
    ("It is **", "It is "),
    ("Run `npm i", "Run npm i"),
    ("Run `a ** b` now", "Run a ** b now"),
    ("See [the tide", "See "),
    ("See [the tide](https://exam", "See the tide"),
    ("See https://exam", "See "),
    ("Two things:\n- ", "Two things:"),
    ("Two things:\n- one\n- **two", "Two things:onetwo"),
    ("Prices:\n\n| Day | Price", "Prices:"),
    ("Prices:\n\n| Day | Price |\n|---", "Prices:"),
    ("Prices:\n\n| Day | Price |\n|---|---|\n| Mon | 3", "Prices:DayPriceMon3"),
    ("It is *very", "It is very"),
    ("It is **very*", "It is very"),
    ("It is 2 * 3", "It is 2 * 3"),
    ("One.\n\n--", "One."),
    ("Bring:\n- [x] a towel\n- [ ", "Bring:[x] a towel"),
    ("Code:\n``", "Code:"),
    ("Code:\n```js\nlet a = [1, `", "Code:let a = [1, `"),
])
def test_what_the_words_have_begun_is_not_shown_half_written(app, browser, words, shown):
    page = _page(browser, app)
    read = page.page.evaluate("""(words) => {
      const node = document.createElement("div");
      window.paChatText.write(node, words, (key) => key);
      node.querySelector(".code-head")?.remove();
      return node.textContent;
    }""", words)
    assert read.split() == shown.split()
    assert page.errors == []


@pytest.mark.parametrize("words", ["Code:\n```js\n", "Code:\n```js\nlet a"])
def test_the_mark_that_more_is_coming_stands_in_the_code_and_not_in_its_button(app, browser, words):
    page = _page(browser, app)
    assert page.page.evaluate("""(words) => {
      const node = document.createElement("div");
      paChatText.write(node, words, (key) => key);
      return [...node.querySelectorAll(".say-coming")].map((one) => one.parentNode.tagName);
    }""", words) == ["PRE"]
    assert page.errors == []


def test_a_paragraph_that_stands_as_it_was_keeps_its_node_as_more_words_come(app, browser):
    page = _page(browser, app)
    assert page.page.evaluate("""() => {
      const node = document.createElement("div");
      const say = (key) => key;
      paChatText.write(node, "First one.\\n\\nSecond", say);
      paChatText.write(node, "First one.\\n\\nSecond one.\\n\\nThird", say);
      const [first, second] = node.children;
      paChatText.write(node, "First one.\\n\\nSecond one.\\n\\nThird one.", say);
      return [node.children.length, first === node.children[0], second === node.children[1],
        node.querySelectorAll(".say-coming").length, node.lastElementChild.lastElementChild.className];
    }""") == [3, True, True, 1, "say-coming"]
    assert page.errors == []


def test_a_message_sent_before_the_chat_was_read_stays_with_its_reply_under_what_was_said_before(app, model, browser, gate):
    model.script(say("High water is at noon."), written(gate, "It falls ", "until six."))
    page = _page(browser, app)
    p = page.page
    page.type("When is high water?")
    p.get_by_text("High water is at noon.").wait_for()
    late = []
    p.route("**/api/chat/history?chat=main&most=*", lambda route: late.append(route) if not late else route.continue_())
    p.reload()
    box = p.locator(".chat-input:visible")
    box.fill("And then?")
    box.press("Enter")
    p.locator(".chat-send.stopping").wait_for()
    # The service has the message, and the page not yet what was said before.
    until(lambda: app.workspace._replying is not None)
    while not late:
        p.wait_for_timeout(20)
    late[0].continue_()
    p.get_by_text("High water is at noon.").wait_for()
    _says(page, "It falls")
    assert p.locator(".me .bubble").all_inner_texts() == ["When is high water?", "And then?"]
    gate.release()
    _over(page)
    assert p.locator(".me .bubble").all_inner_texts() == ["When is high water?", "And then?"]
    assert p.locator(".ai .say").all_inner_texts() == ["High water is at noon.", "It falls until six."] and page.errors == []
