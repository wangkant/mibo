"""What came in the main chat while the person was away (chat.js `coming`): marked as new where it begins and read from
there, whether the window was closed, out of sight or in Settings; a message that comes as they watch is read from its
start too, and unmarked."""
from __future__ import annotations

import threading

import pytest
from harness.model import held, say
from harness.page import measured
from harness.wait import until

from mibo.text import i18n

pytestmark = pytest.mark.browser

LONG = "\n\n".join(f"{n}. A thing that changed overnight, said in a sentence or two." for n in range(1, 41))
NEW = ".chat-messages .chat-new"
# How far under the top of the thread the element is, and whether the thread stands at its end.
PLACE = """(selector) => {
  const box = document.querySelector(".chat-scroll"), at = document.querySelector(selector).getBoundingClientRect().top;
  return [Math.round(at - box.getBoundingClientRect().top), box.scrollHeight - box.scrollTop - box.clientHeight < 2];
}"""


def scroll(p, to: str) -> None:
    """The reader scrolls the chat to `to`, and the page has heard of it: a browser tells of a scroll a frame later."""
    p.evaluate(f"""() => {{ const box = document.querySelector('.chat-scroll'); box.scrollTop = {to};
      return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))); }}""")


@pytest.fixture
def chat(app):
    """`tell(*texts)`: the character sends these of its own accord; the newest one's number."""
    app.post("/api/look/toured")
    measured(app)
    room = app.workspace._main

    def tell(*texts: str) -> int:
        room.append([{"role": "assistant", "text": text} for text in texts])
        app.workspace._save_chat(room)
        return room.seq
    return tell


def read_to(app, seq: int) -> None:
    """Waits until the app keeps that they have read up to message `seq`."""
    until(lambda: app.get("/api/state").json()["page"].get("read") == seq, what=f"message {seq} kept as read")


def opened(app, browser):
    page = browser.open(app)
    page.page.locator(".chat-input:visible").wait_for()
    page.settle()
    return page


def test_what_came_while_the_window_was_closed_is_marked_and_read_from_its_start(app, browser, chat):
    app.post("/api/page", {"read": chat("Yesterday's words. " * 40, "Good night.")})
    chat("The first line of this morning.", LONG)
    page = opened(app, browser)
    p = page.page
    mark = p.locator(NEW)
    assert mark.inner_text() == i18n.t("chat.newHere", "en")
    top, end = p.evaluate(PLACE, NEW)
    assert 0 <= top < 60 and not end
    line = p.locator(".line", has_text="The first line of this morning.")
    assert line.is_visible() and p.locator(".line", has_text="Good night.").bounding_box()["y"] < mark.bounding_box()["y"]
    # Read now: at the next start it is not new, and the chat opens at its end.
    read_to(app, 4)
    page.reload()
    page.settle()
    assert p.locator(NEW).count() == 0 and p.evaluate(PLACE, ".chat-messages")[1]
    assert page.errors == []


def test_more_that_is_new_than_a_long_chat_opens_on_is_read_from_its_start_too(app, browser, chat):
    app.workspace._main.append([{"role": role, "text": f"{role} said {n} long ago"} for n in range(80) for role in ("user", "assistant")])
    read = chat("Good night.")
    app.post("/api/page", {"read": read})
    chat(*(f"{n}. What a task brought." for n in range(1, 91)))
    page = opened(app, browser)
    p = page.page
    mark = p.locator(NEW)
    assert mark.count() == 1 and "Good night." in mark.evaluate(
        "(node) => (node.closest('.day').previousElementSibling || node).textContent")
    # It stays there as the older ones over it are read.
    p.wait_for_function("(seq) => Number(document.querySelector('.chat-messages [data-seq]').dataset.seq) < seq", arg=read - 60)
    page.settle()
    top, end = p.evaluate(PLACE, NEW)
    assert 0 <= top < 60 and not end
    read_to(app, read + 90)
    assert page.errors == []


def test_what_came_on_a_new_day_is_marked_on_that_days_line(app, browser, chat):
    app.post("/api/page", {"read": chat("Good night.")})
    app.workspace._main.history[-1]["at"] = "2026-01-05T21:00:00"
    chat("Good morning.")
    page = opened(app, browser)
    assert page.page.locator(".day").count() == 2
    assert page.page.locator(".day", has=page.page.locator(".chat-new")).inner_text().startswith(i18n.t("chat.today", "en"))
    # It all fits: the chat stands at its end.
    assert page.page.evaluate(PLACE, NEW)[1] and page.errors == []


@pytest.mark.parametrize("where", ["out of sight", "Settings"])
def test_what_came_while_they_were_elsewhere_in_the_app_is_marked_until_they_write(app, model, browser, chat, where):
    chat("Good night.")
    page = opened(app, browser)
    p = page.page
    assert p.locator(NEW).count() == 0
    read_to(app, 1)
    p.evaluate("paQuiet(true)" if where == "out of sight" else "document.getElementById('side-settings').click()")
    chat(LONG)
    p.evaluate("paQuiet(false)" if where == "out of sight" else "document.getElementById('side-main').click()")
    p.locator(NEW).wait_for()
    top, end = p.evaluate(PLACE, NEW)
    assert 0 <= top < 60 and not end
    model.script(say("Noted."))
    page.type("Thank you")
    p.locator(".say", has_text="Noted.").wait_for()
    assert p.locator(NEW).count() == 0 and page.errors == []


def test_what_is_new_stays_marked_as_the_window_is_brought_up_on_the_chat(app, browser, chat):
    chat("Good night.")
    page = opened(app, browser)
    p = page.page
    read_to(app, 1)
    p.evaluate("paQuiet(true)")
    chat(LONG)
    p.evaluate("paQuiet(false)")
    p.locator(NEW).wait_for()
    read_to(app, 2)
    # Where the desktop character or the notification area asked it to go is read a moment after it shows.
    p.route("**/api/window", lambda route: route.fulfill(json={"goto": "chat"}))
    p.evaluate("paFrame()")
    page.settle()
    assert p.locator(NEW).count() == 1
    top, end = p.evaluate(PLACE, NEW)
    assert 0 <= top < 60 and not end and page.errors == []


class Held:
    """The chat's messages asked for by the page `p`, not answered until `let_go`."""

    def __init__(self, p) -> None:
        self.routes, self.gone = [], False
        p.route("**/api/chat/history*", lambda route: route.continue_() if self.gone else self.routes.append(route))

    def let_go(self) -> None:
        self.gone = True
        for route in self.routes:
            route.continue_()


@pytest.mark.parametrize("where", ["out of sight", "behind another"])
def test_the_window_brought_up_on_the_chat_goes_to_what_came_last_and_not_to_what_was_new_before(app, browser, chat, where):
    """The second result of a day, its notification pressed: nothing was written since the first, whose line is still there."""
    chat("Good night.")
    page = opened(app, browser)
    p = page.page
    read_to(app, 1)
    p.evaluate("paQuiet(true)")
    chat(f"The first result.\n\n{LONG}")
    p.evaluate("paQuiet(false)")
    p.locator(NEW).wait_for()
    read_to(app, 2)
    line = p.locator(".line", has_text="The second result.")
    if where == "out of sight":
        p.evaluate("paQuiet(true)")
        chat(f"The second result.\n\n{LONG}")
        # Where to go is known before what came is.
        came = Held(p)
        p.evaluate("() => { paQuiet(false); document.getElementById('side-main').click(); }")
        p.wait_for_timeout(200)
        came.let_go()
        line.wait_for()
    else:
        # They read further up as it comes.
        scroll(p, "0")
        chat(f"The second result.\n\n{LONG}")
        p.evaluate("paChats()")
        line.wait_for(state="attached")
        p.locator("#side-main").click()
    page.settle()
    top = line.bounding_box()["y"] - p.locator(".chat-scroll").bounding_box()["y"]
    assert 0 <= top < 120 and p.locator(NEW).count() == 1 and page.errors == []


def test_what_is_new_stays_marked_where_the_chat_is_asked_for_again_while_it_opens(app, browser, chat):
    app.post("/api/page", {"read": chat("Good night.")})
    chat(LONG)
    held = []
    page = browser.open(app, settle=False, first=lambda p: held.append(Held(p)))
    p, [came] = page.page, held
    p.locator("#side-main.active").wait_for()
    p.locator("#side-main").click()
    p.wait_for_timeout(500)
    came.let_go()
    p.locator(".say li:nth-child(40)").wait_for()
    page.settle()
    top, end = p.evaluate(PLACE, NEW)
    assert p.locator(NEW).count() == 1 and 0 <= top < 60 and not end and page.errors == []


@pytest.mark.parametrize("later", [False, True])
def test_what_came_in_a_window_that_opened_out_of_sight_is_new_once_it_shows(app, browser, chat, later):
    """The app started at sign-in waits hidden: what came before its page was read, or after."""
    app.post("/api/page", {"read": chat("Yesterday's words. " * 200)})
    if not later:
        chat(LONG)
    page = browser.open(app, before="Object.defineProperty(Document.prototype, 'hidden', "
                                    "{ configurable: true, get: () => window.__shown !== true });")
    p = page.page
    p.locator(".say", has_text="Yesterday's words.").wait_for()
    page.settle()
    assert p.locator(NEW).count() == 0
    if later:
        chat(LONG)
    p.evaluate("window.__shown = true; document.dispatchEvent(new Event('visibilitychange'))")
    p.locator(NEW).wait_for()
    top, end = p.evaluate(PLACE, NEW)
    assert 0 <= top < 60 and not end and page.errors == []


def test_the_first_answer_of_all_that_came_while_the_window_was_out_of_sight_is_new(app, model, browser, chat):
    page = opened(app, browser)
    p = page.page
    away = threading.Event()
    model.script(held(away, say(LONG)))
    page.type("What changed overnight?")
    p.locator(".line.typing").wait_for()
    p.evaluate("paQuiet(true)")
    away.set()
    p.wait_for_function("() => document.querySelector('.ai .say li:nth-child(40)')")
    p.wait_for_function("() => !document.querySelector('.line.typing')")
    p.evaluate("paQuiet(false)")
    p.locator(NEW).wait_for()
    assert 0 <= p.evaluate(PLACE, NEW)[0] < 60 and page.errors == []


def test_what_comes_as_they_watch_is_read_from_its_start_and_not_marked(app, browser, chat):
    chat("Good night.")
    page = opened(app, browser)
    p = page.page
    chat(LONG)
    p.evaluate("paChats()")
    p.locator(".say li:nth-child(40)").wait_for()
    p.wait_for_function("() => document.querySelector('.chat-scroll').scrollTop > 0")
    page.settle()
    assert p.locator(NEW).count() == 0
    assert not p.evaluate(PLACE, ".chat-messages")[1] and p.locator(".say li").first.is_visible()
    # Read further up, it stays where it is read.
    scroll(p, "0")
    chat("A short one.")
    p.evaluate("paChats()")
    p.locator(".say", has_text="A short one.").wait_for()
    page.settle()
    assert p.evaluate("document.querySelector('.chat-scroll').scrollTop") == 0 and page.errors == []


def test_each_that_comes_as_they_watch_is_read_from_its_start(app, browser, chat):
    page = opened(app, browser)
    p = page.page
    # The first fits, the next does not.
    for said, most in (("first", 10), ("next", 40)):
        chat("\n\n".join(f"{n}. Said {said}." for n in range(1, most + 1)))
        p.evaluate("paChats()")
        p.locator(".say li", has_text=f"Said {said}.").last.wait_for()
        page.settle()
    top = p.locator(".say").last.locator("li").first.bounding_box()["y"] - p.locator(".chat-scroll").bounding_box()["y"]
    assert 0 <= top < 100 and p.locator(NEW).count() == 0 and page.errors == []


def test_what_was_read_in_another_window_is_not_new(app, browser, chat):
    chat("Good night.")
    page = opened(app, browser)
    p = page.page
    p.evaluate("paQuiet(true)")
    app.post("/api/page", {"read": chat("Read in the small chat.")})
    p.evaluate("paQuiet(false)")
    p.locator(".say", has_text="Read in the small chat.").wait_for()
    page.settle()
    assert p.locator(NEW).count() == 0 and page.errors == []


def test_what_is_new_stays_in_sight_from_its_start_as_its_cards_are_drawn(app, browser, chat):
    chat("Good night.")
    page = opened(app, browser)
    p = page.page
    read_to(app, 1)
    p.evaluate("paQuiet(true)")
    drawn, waiting = [], []

    def card(route) -> None:
        waiting.append(route) if not drawn else player(route)

    def player(route) -> None:
        route.fulfill(json={"host": "shore.example", "title": "A film", "given": True, "picture": "",
                            "embed": "https://www.youtube-nocookie.com/embed/00000000001"})
    p.route("**/api/link/preview*", card)
    chat("Six films for the week:\n\n" + "\n".join(f"- https://shore.example/film/{n}" for n in range(6)))
    p.evaluate("paQuiet(false)")
    p.locator(NEW).wait_for()
    # It fits as it comes, and no longer once its cards are players.
    assert p.evaluate(PLACE, NEW)[1]
    drawn.append(True)
    for route in waiting:
        player(route)
    p.wait_for_function("() => document.querySelectorAll('.lk-find').length === 6")
    page.settle()
    top, end = p.evaluate(PLACE, NEW)
    assert 0 <= top < 60 and not end and page.errors == []
    # Theirs to scroll: at the end, it stays there.
    scroll(p, "box.scrollHeight")
    p.evaluate("document.querySelector('.chat-messages').style.paddingBottom = '300px'")
    p.wait_for_function(f"(selector) => ({PLACE})(selector)[1]", arg=NEW)
    assert page.errors == []


def test_what_comes_under_a_long_first_answer_is_in_sight(app, model, browser, chat):
    page = opened(app, browser)
    p = page.page
    model.script(say(LONG))
    page.type("What changed overnight?")
    p.locator(".say", has_text="A thing that changed overnight").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    chat("Time for a break:\n\n" + "\n".join(f"- idea {n}" for n in range(8)))
    p.evaluate("paChats()")
    came = p.locator(".line", has_text="Time for a break:")
    came.wait_for()
    page.settle()
    at, dock = came.bounding_box(), p.locator(".chat-dock").bounding_box()
    assert at["y"] + at["height"] <= dock["y"] and page.errors == []


def test_away_from_the_end_a_button_leads_to_the_latest_message(app, browser, chat):
    app.post("/api/page", {"read": chat("Good night.")})
    chat(LONG)
    page = opened(app, browser)
    p = page.page
    latest = p.locator(".chat-main .chat-latest")
    assert latest.is_visible() and latest.get_attribute("aria-label") == i18n.t("chat.latest", "en")
    latest.click()
    latest.wait_for(state="hidden")
    assert p.evaluate(PLACE, NEW)[1] and p.evaluate("document.activeElement.matches('.chat-input')")
    p.evaluate("document.querySelector('.chat-scroll').scrollBy(0, -600)")
    latest.wait_for()
    assert page.errors == []


def test_a_chat_that_fits_shows_no_way_to_its_end(app, browser, chat):
    chat("Good night.")
    page = opened(app, browser)
    assert page.page.locator(".chat-latest").is_hidden() and page.errors == []
