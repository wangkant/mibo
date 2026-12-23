"""What a screen reader is told of a chat (chat.js, chatthread.js, chatask.js), and where the keyboard stays: a reply under
way is told step by step in one status line, never by the row whose clock runs nor word by word as it is written, and
is read out once it is there, or as far as it came when it is stopped; a history drawn is not news; whose
words are whose is in the text; a question is told once, at the message box; what could not be done stays until it is
closed; and the message box takes the keys back only when nothing else in the chat has them."""
from __future__ import annotations

import json
import threading
import time

import pytest
from harness.model import hang, held, say, written
from harness.page import measured
from harness.wait import until

from mibo.text import i18n

pytestmark = pytest.mark.browser

# Everything put into a live region from here on, as a screen reader hears it: [the region, the words]. A region is the
# nearest one round the change; one turned off is silent (WAI-ARIA 1.2, aria-live).
HEAR = """() => {
  window.heard = [];
  const live = { log: "polite", status: "polite", alert: "assertive" };
  const region = (node) => (node instanceof Element ? node : node.parentElement)?.closest("[aria-live], [role=log], [role=status], [role=alert]");
  new MutationObserver((changes) => {
    for (const change of changes)
      for (const node of change.type === "characterData" ? [change.target] : change.addedNodes) {
        const at = node.isConnected && region(change.type === "characterData" ? node.parentElement : change.target);
        const words = node.textContent.trim();
        if (at && words && (at.getAttribute("aria-live") || live[at.getAttribute("role")]) !== "off")
          window.heard.push([at.getAttribute("role") || at.className, words]);
      }
  }).observe(document.querySelector("#chat-view"), { subtree: true, childList: true, characterData: true });
}"""


@pytest.fixture
def chat(app, browser):
    """The app's page past its first run, on the main chat."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    yield page
    assert page.errors == []


def _step(app, model, **step) -> None:
    """The step the reply under way is on, as lookups.ChatLookups writes it."""
    record = app.workspace.desktop / "chat-doing.json"
    until(lambda: model.asked() and record.exists(), seconds=30, step=0.05, what="the step record")
    turn = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps({"conversation": turn["conversation"], "turn": turn["turn"], "at": time.time(),
                                  "entries": [], "read": {}, **step}), encoding="utf-8")


def test_a_step_under_way_is_told_once_in_words_and_its_clock_never(chat, app, model):
    p = chat.page
    # The pause kept between two steps told is not what is held here.
    model.script(hang())
    p.evaluate(HEAR)
    chat.type("Convert the videos")
    p.locator(".line.typing").wait_for()
    _step(app, model, tool="shell", what="Converting the videos", seconds=7, last="frame 270")
    clock = p.locator(".line.typing .act-live-time")
    clock.wait_for()
    was = clock.inner_text()
    p.wait_for_function("(was) => document.querySelector('.line.typing .act-live-time')?.textContent !== was", arg=was)
    p.wait_for_function("() => window.heard.some(([, words]) => words === 'Converting the videos')")
    told = p.evaluate("() => window.heard")
    # Their own message as the log has it, that it is typing, and the step: no clock, no printed line, nothing twice.
    assert [words for _, words in told if "Convert the videos" not in words] == [
        p.evaluate("() => paI18n.t('chat.typing', { name: document.querySelector('.ai-name').textContent })"), "Converting the videos"]
    p.locator(".chat-send.stopping").click()
    p.locator(".chat-send:not(.stopping)").wait_for()
    assert p.locator(".chat > [role=status]").text_content() == ""


def test_a_history_is_not_read_out_as_it_is_drawn_and_what_comes_after_is(app, model, browser):
    app.post("/api/look/toured")
    measured(app)
    app.workspace.main_chat.append([{"role": role, "text": f"Line {n}"} for n in range(6) for role in ("user", "assistant")])
    # Settled first: a reload sent as the first page commits can find no active page in Chromium.
    page = browser.open(app)
    p = page.page
    p.add_init_script(f"""addEventListener("DOMContentLoaded", () => {{ ({HEAR})(); }});""")
    page.reload()
    p.get_by_text("Line 5").last.wait_for()
    log = p.locator(".chat-messages")
    p.wait_for_function("() => !document.querySelector('.chat-messages').hasAttribute('aria-live')")
    assert log.get_attribute("role") == "log"
    assert [words for at, words in p.evaluate("() => window.heard") if at == "log"] == []
    model.script(say("At six."))
    page.type("When is low tide?")
    p.get_by_text("At six.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    assert any("At six." in words for at, words in p.evaluate("() => window.heard") if at == "log")
    assert page.errors == []


@pytest.mark.parametrize("lang", ["en", "zh", "de"])
def test_the_persons_words_say_whose_they_are_and_when(app, browser, lang):
    app.post("/api/look/toured")
    measured(app)
    app.workspace.main_chat.append([{"role": "user", "text": "Six?"}, {"role": "assistant", "text": "Six."}])
    page = browser.open(app, lang=lang)
    mine = page.page.locator(".chat-messages .me")
    mine.wait_for()
    first = mine.evaluate("(node) => [node.firstElementChild.textContent, node.firstElementChild.className, node.lastElementChild.innerText]")
    clock = page.page.locator(".ai-time").inner_text()
    assert first == [i18n.t("chat.youSaid", lang, time=clock), "chat-sr", "Six?"]
    # Drawn for no eye, and it makes the page no larger.
    assert page.page.evaluate("() => document.documentElement.scrollHeight <= innerHeight") and page.errors == []


HELD = "() => { const one = document.activeElement; return one.className || one.tagName; }"


def test_the_end_of_a_reply_leaves_the_keys_in_a_menu_or_on_a_row_of_the_chat(chat, model):
    p = chat.page
    chat.in_front()
    for n, opened in enumerate((".mb-pill", ".me")):
        gate = threading.Event()
        model.script(held(gate, say(f"Reply {n}.")))
        chat.type("When is low tide?")
        p.locator(".line.typing").wait_for()
        if opened == ".mb-pill":
            p.locator(".mb-pill:visible").press("ArrowDown")
            p.locator(".mb-menu:visible .mb-item").first.wait_for()
            p.wait_for_function("() => document.activeElement.closest('[role=menu]')")
        else:
            # A line of the thread being read.
            p.evaluate("() => { const line = document.querySelector('.me'); line.tabIndex = -1; line.focus(); }")
        was = p.evaluate(HELD)
        gate.set()
        p.get_by_text(f"Reply {n}.").wait_for()
        p.locator(".chat-send:not(.stopping)").wait_for()
        chat.settle()
        assert p.evaluate(HELD) == was != "chat-input"
        p.keyboard.press("Escape")
    # With nothing else in use the box has them for the next message.
    model.script(say("Reply 2."))
    chat.type("And high tide?")
    p.evaluate("() => document.activeElement.blur()")
    p.get_by_text("Reply 2.").wait_for()
    p.wait_for_function("() => document.activeElement.matches('.chat-input')")


def test_a_passing_word_under_the_box_is_told_and_stays_long_enough_to_read(chat):
    p = chat.page
    p.route("**/api/compose/recommend", lambda route: route.fulfill(json={"count": 0}))
    timers = """() => { const real = window.setTimeout; window.waits = [];
      window.setTimeout = (run, ms, ...rest) => (window.waits.push(ms), real(run, ms, ...rest)); }"""
    p.evaluate(timers)
    p.locator(".chat-attach:visible").click()
    words = p.evaluate("() => paI18n.words('plus')")
    p.locator(".plus-menu:visible .plus-item").get_by_text(words["find"], exact=True).click()
    hint = p.locator(".chat-hint.flash:visible")
    hint.wait_for()
    assert hint.inner_text() == words["noFind"] and hint.get_attribute("role") == "status"
    assert max(p.evaluate("() => window.waits")) >= 6000


@pytest.mark.parametrize("stopped", [False, True], ids=["to its end", "stopped"])
def test_a_reply_shown_as_it_is_written_is_read_out_once_when_it_is_over(chat, model, stopped):
    p, gate = chat.page, threading.Semaphore(0)
    model.script(written(gate, "Tide pools fill at high water. They ", "empty again."))
    # Past the moment the thread says nothing after a history was drawn.
    p.locator(".chat-messages:not([aria-live])").wait_for(state="attached")
    p.evaluate(HEAR)
    chat.type("What are tide pools?")
    p.locator(".line.typing > .say").get_by_text("Tide pools fill at high water. They").wait_for()
    assert not p.evaluate("() => window.heard.some(([, words]) => words.includes('Tide pools fill'))")
    if stopped:
        p.locator(".chat-send.stopping").click()
    else:
        gate.release()
    p.locator(".chat-send:not(.stopping)").wait_for()
    gate.release()
    # In one piece: the line of the reply, with nothing of it told before or again (its run, come with it, holds it too).
    heard = p.evaluate("() => window.heard.map(([, words]) => words).filter((words) => words.startsWith('Tide pools fill'))")
    assert len(heard) == 1 and ("empty again." in heard[0]) is not stopped
