"""The chat page while a web page is in front of it or the chat is out of sight (browse.js, chat.js, findcard.js):
Settings opened by anything takes the stage from the web page, the chat set beside a page stays on its newest message,
and a video playing where nobody can see it stops."""
from __future__ import annotations

import time

import pytest
from harness.model import say
from harness.page import measured

from mibo.feed import reactions as feed
from mibo.store.library import Item, Library

pytestmark = pytest.mark.browser

GAP = "(() => { const b = document.querySelector('#chat-view .chat-scroll'); return b.scrollHeight - b.scrollTop - b.clientHeight; })()"
# A stand-in for a site's player: it tells the test each command the page sends it, as YouTube's player hears them.
PLAYER = """<!doctype html><script>
addEventListener("message", (event) => {
  try { const said = JSON.parse(event.data); if (said.func) window.heardInFrame(said.func); } catch {}
});
</script>"""


def _app_window(browser, app):
    """The app's page as its own window loads it, so the browser's bar is in it; past the first run."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def test_settings_opened_from_anywhere_takes_the_stage_from_the_web_page(app, browser):
    # The site's own view is drawn over everything in the page: Settings opened under it (from the pet's menu, a link
    # in a chat) looked like nothing happened.
    page = _app_window(browser, app)
    p = page.page
    done = []
    p.on("request", lambda request: done.append(request.post_data or "") if "/api/browser/do" in request.url else None)
    p.evaluate("paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })")
    p.locator("section.browse").wait_for(state="visible")
    # Not a press on the sidebar's own button, which always moved the page aside.
    p.evaluate("document.getElementById('side-settings').click()")
    p.locator("#setup-view").wait_for(state="visible")
    p.locator("section.browse").wait_for(state="hidden")
    assert any('"hide"' in body for body in done), done
    assert p.locator(".browse-return").is_visible(), "the page waits behind its chip"
    assert page.errors == []


RECTS = """() => Object.fromEntries(['#chat-view', '.browse-area', '.browse-bar', '#page-title', '.stage'].map((s) => {
  const node = document.querySelector(s);
  const r = node.getBoundingClientRect();
  // The stage inside its hairline.
  const left = r.left + (s === '.stage' ? node.clientLeft : 0);
  return [s, [Math.round(left), Math.round(r.right)]];
}))"""


def _places(p) -> list:
    """Where the page tells the window to lay the site's view, as it tells it."""
    told = []
    p.on("request", lambda request: told.append(request.post_data_json) if "/api/browser/place" in request.url else None)
    return told


def test_the_chat_keeps_the_middle_and_the_page_comes_at_its_right(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=1800)
    p = page.page
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    told = _places(p)
    p.evaluate("paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })")
    p.wait_for_function("() => document.body.classList.contains('beside')")
    at = p.evaluate(RECTS)
    stage, chat, area = at[".stage"], at["#chat-view"], at[".browse-area"]
    assert chat[0] == stage[0] and chat[1] - chat[0] == 480, "the chat stands next to the sidebar, at its widest"
    assert area == [chat[1], stage[1]], "the page has the rest, to the window's right edge"
    assert abs(at[".browse-bar"][0] - chat[1]) <= 1, "the page's bar is over the page"
    assert at["#page-title"][1] <= chat[1]
    p.wait_for_timeout(300)
    assert told and told[-1]["box"][0] == area[0] and told[-1]["cuts"] == []
    assert page.errors == []


def _page_at(app, browser, width, *, frameless=False):
    """The app's page in a window `width` px wide, past the first run; `frameless`: as the app's own window has it,
    the title bar's right end kept for the pet and the window's buttons."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=width)
    p = page.page
    if frameless:
        p.route("**/api/window", lambda route: route.fulfill(json={
            "frameless": True, "maximized": False, "front": True, "figure": "mibo", "goto": ""}) if route.request.method == "GET"
            else route.fallback())
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    return page


OPEN = "paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })"


# The page has a desktop layout's 1024 px before the chat takes more than its least, and the rest past the chat's most.
@pytest.mark.parametrize("width, chat", [(1280, 380), (1500, 380), (1700, 412), (1760, 472), (1800, 480), (2560, 480)])
def test_the_chat_beside_a_page_widens_once_the_page_has_a_desktop_s_width(app, browser, width, chat):
    page = _page_at(app, browser, width)
    p = page.page
    p.evaluate(OPEN)
    p.wait_for_function("() => document.body.classList.contains('beside')")
    at = p.evaluate(RECTS)
    wide = at[".browse-area"][1] - at[".browse-area"][0]
    assert at["#chat-view"][1] - at["#chat-view"][0] == chat
    assert at[".browse-area"] == [at["#chat-view"][1], at[".stage"][1]]
    assert wide >= 600 and (wide >= 1024 or chat == 380), "the page keeps its least, and comes first"
    # The bar over the page, or over the chat too where the page alone leaves it too little.
    tight = p.evaluate("document.body.classList.contains('beside-tight')")
    assert abs(at[".browse-bar"][0] - (at[".stage"][0] if tight else at["#chat-view"][1])) <= 1
    assert tight == (at[".browse-bar"][1] - at["#chat-view"][1] < 480)
    assert page.errors == []


def _asked(p, act) -> dict:
    """What the page asks of the window (/api/browser/room) when `act` is done."""
    with p.expect_request("**/api/browser/room") as asked:
        p.evaluate(act)
    return asked.value.post_data_json


def test_a_page_in_front_asks_for_a_window_that_holds_the_chat_beside_it(app, browser):
    page = _page_at(app, browser, 1200)
    p = page.page
    room = _asked(p, OPEN)
    assert not p.evaluate("document.body.classList.contains('beside')"), "1200 px hold no chat beside the page"
    # In a window as wide as it asks, the site has a desktop layout's width and the chat its most.
    p.set_viewport_size({"width": room["wide"], "height": 820})
    p.wait_for_function("() => document.body.classList.contains('beside')")
    at = p.evaluate(RECTS)
    assert at[".browse-area"][1] - at[".browse-area"][0] == 1024 and at["#chat-view"][1] - at["#chat-view"][0] == 480
    # The least it asks is the narrowest window with the two side by side.
    p.set_viewport_size({"width": room["least"], "height": 820})
    p.wait_for_function("() => getComputedStyle(document.body).getPropertyValue('--pa-beside') === '380px'")
    at = p.evaluate(RECTS)
    assert p.evaluate("document.body.matches('.beside:not(.beside-over)')")
    assert at[".browse-area"][1] - at[".browse-area"][0] == 600
    p.set_viewport_size({"width": room["least"] - 1, "height": 820})
    p.wait_for_function("() => !document.body.classList.contains('beside')")
    assert _asked(p, "paBrowse({ open: false })") == {"wide": 0, "least": 0, "scale": 1}
    assert page.errors == []


def test_the_room_asked_counts_the_sidebar_the_grown_window_will_have(app, browser):
    whole = _asked(_page_at(app, browser, 1200).page, OPEN)
    # Under 1000 px the sidebar is a rail only for want of room: a wider window has all of it again.
    assert _asked(_page_at(app, browser, 900).page, OPEN) == whole
    # Folded by the person, it stays folded.
    app.post("/api/page", {"side": "collapsed"})
    folded = _asked(_page_at(app, browser, 1200).page, OPEN)
    assert (folded["wide"], folded["least"]) == (whole["wide"] - 196, whole["least"] - 196)
    # The person put the chat away: the site's width alone, and no least.
    app.post("/api/page", {"side": "open", "beside": "closed"})
    alone = _asked(_page_at(app, browser, 1200).page, OPEN)
    assert alone == {"wide": whole["wide"] - 480, "least": 0, "scale": 1}


def test_the_page_s_bar_lies_over_the_chat_too_where_the_page_alone_leaves_it_no_room(app, browser):
    # The app's own window keeps the title bar's right end for the pet and its buttons: at the least width that holds
    # the chat beside the page, the bar over the page alone had 223 px for 320 px of buttons.
    page = _page_at(app, browser, 1244, frameless=True)
    p = page.page
    p.evaluate(OPEN)
    p.wait_for_function("() => document.body.classList.contains('beside-tight')")
    at = p.evaluate(RECTS)
    assert at[".browse-area"][0] == at["#chat-view"][1], "the chat is still beside the page"
    assert abs(at[".browse-bar"][0] - at[".stage"][0]) <= 1, "the bar starts over the chat"
    assert p.evaluate("(() => { const b = document.querySelector('.browse-bar'); return b.scrollWidth <= b.clientWidth; })()")
    assert p.locator(".browse-bar .browse-address, .browse-bar input").first.bounding_box()["width"] >= 200
    # With room over the page, the bar is over the page and the chat's title over the chat.
    p.set_viewport_size({"width": 1800, "height": 820})
    p.wait_for_function("() => !document.body.classList.contains('beside-tight')")
    at = p.evaluate(RECTS)
    assert abs(at[".browse-bar"][0] - at["#chat-view"][1]) <= 1
    assert page.errors == []


def test_in_a_narrow_window_the_chat_lies_over_the_page_s_left_side(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=1000)
    p = page.page
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    told = _places(p)
    p.evaluate("paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })")
    p.locator("section.browse").wait_for(state="visible")
    assert not p.evaluate("document.body.classList.contains('beside')"), "no room for both: the page alone"
    p.locator(".browse-beside").click()
    p.wait_for_function("() => document.body.classList.contains('beside-over')")
    at = p.evaluate(RECTS)
    stage, chat, area = at[".stage"], at["#chat-view"], at[".browse-area"]
    assert area == stage and chat == [stage[0], stage[0] + 380]
    p.wait_for_timeout(300)
    box, cuts = told[-1]["box"], told[-1]["cuts"]
    assert cuts == [[0, 0, 380, box[3], 0]], "the site's view is cut where the chat lies"
    assert page.errors == []


def test_the_chat_set_beside_a_page_stays_on_its_newest_message(app, model, browser):
    page = _app_window(browser, app)
    p = page.page
    model.script(say("Tide pools fill at high water."))
    box = p.locator(".chat-input:visible")
    box.fill("What are tide pools?")
    box.press("Enter")
    p.locator(".line:not(.typing)").get_by_text("Tide pools fill at high water.").wait_for()
    p.evaluate("""() => {
      const log = document.querySelector('#chat-view .chat-messages');
      for (let n = 0; n < 40; n++) {
        const line = document.createElement('p');
        line.textContent = `${n}: ` + 'The pools fill as the tide comes in and empty slowly as it leaves. '.repeat(12);
        log.append(line);
      }
      const scroll = document.querySelector('#chat-view .chat-scroll');
      scroll.scrollTop = scroll.scrollHeight;
    }""")
    p.wait_for_function(f"() => {GAP} < 2")
    # As browse.js lays the chat beside a page: the column narrows, its text wraps taller, and the layout is read
    # at once, so the browser's own scroll (anchoring) comes before the chat's resize is seen.
    p.evaluate("""() => {
      document.body.classList.add('beside');
      document.querySelector('#chat-view').getBoundingClientRect();
    }""")
    p.wait_for_timeout(400)
    assert p.evaluate(GAP) < 80, "the newest message is still in sight"
    # The person scrolling up leaves the end: what arrives after that does not pull them back down.
    p.evaluate("document.querySelector('#chat-view .chat-scroll').scrollBy(0, -600)")
    p.wait_for_timeout(200)
    p.evaluate("""() => {
      const line = document.createElement('p');
      line.textContent = 'One more. '.repeat(200);
      document.querySelector('#chat-view .chat-messages').append(line);
    }""")
    p.wait_for_timeout(400)
    assert p.evaluate(GAP) > 600
    assert page.errors == []


def test_the_chat_goes_to_its_newest_message_when_a_page_opens_beside_it(app, model, browser):
    # A link pressed in the chat is brought to the middle of the view to be confirmed; the narrow column then opened
    # on what stood above it, far from the newest message.
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=1800)
    p = page.page
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    model.script(say("Tide pools fill at high water."))
    box = p.locator(".chat-input:visible")
    box.fill("What are tide pools?")
    box.press("Enter")
    p.get_by_text("Tide pools fill at high water.").wait_for()
    p.evaluate("""() => {
      const log = document.querySelector('#chat-view .chat-messages');
      for (let n = 0; n < 40; n++) {
        const line = document.createElement('p');
        line.textContent = `${n}: ` + 'The pools fill as the tide comes in and empty slowly as it leaves. '.repeat(12);
        log.append(line);
      }
      const scroll = document.querySelector('#chat-view .chat-scroll');
      scroll.scrollTop = scroll.scrollHeight;
    }""")
    # The chat follows what arrives while it stands at its end: the link is brought to the middle once that has
    # settled, as a press on it comes after the reply is drawn.
    p.wait_for_timeout(300)
    p.evaluate("""() => [...document.querySelectorAll('#chat-view .chat-messages p')].at(-4)
        .scrollIntoView({ block: 'center' })""")
    p.wait_for_function(f"() => {GAP} > 80")
    p.evaluate("paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })")
    p.wait_for_function("() => document.body.classList.contains('beside')")
    p.wait_for_timeout(400)
    assert p.evaluate(GAP) < 80
    # Something in the thread that grows after it was drawn (a picture, a card) keeps the newest message in sight.
    p.evaluate("""() => {
      const first = document.querySelector('#chat-view .chat-messages p');
      first.textContent += ' More.'.repeat(400);
    }""")
    p.wait_for_timeout(400)
    assert p.evaluate(GAP) < 80
    assert page.errors == []


@pytest.fixture
def videos(app):
    """Two videos on the shelf: one on YouTube's player, one on a player that takes no commands."""
    app.post("/api/look/toured")
    measured(app)
    runtime = app.home / "runtime"
    library = Library(runtime)
    now = time.time()
    for n, (title, embed) in enumerate((
            ("tube", "https://www.youtube-nocookie.com/embed/00000000001"),
            ("other", "https://player.bilibili.com/player.html?bvid=BV1xx411c7mD"))):
        item = library.add(Item(url=f"https://shore.example/video/{n}", site="shore.example", kind="video",
                                title=title, description="A clip.", seen_at=int(now - 60 * n), embed=embed))
        feed.remember(runtime, item, "seen", now - 60 * n, surface="card")
    return app


def _playing(videos, browser):
    """The main chat with both videos playing in place, and what the stand-in players were told."""
    heard: list[str] = []
    page = browser.open(videos)
    p = page.page
    p.expose_function("heardInFrame", lambda command: heard.append(command))
    for host in ("www.youtube-nocookie.com", "player.bilibili.com"):
        p.route(f"https://{host}/**", lambda route: route.fulfill(body=PLAYER, content_type="text/html"))
    for item in Library(videos.home / "runtime").items(newest_first=False):
        videos.post("/api/chat/bring", {"id": item.id})
    cards = {name: p.locator("article.find", has_text=name) for name in ("tube", "other")}
    for card in cards.values():
        card.locator(".find-play, .play").first.click()
        card.locator(".player iframe").wait_for()
    p.wait_for_function("() => document.querySelectorAll('article.find.is-playing').length === 2")
    return page, cards, heard


def test_a_video_stops_when_a_web_page_covers_it_or_the_window_is_put_away(videos, browser):
    page, cards, heard = _playing(videos, browser)
    p = page.page
    # YouTube's player answers "listening" once its page has loaded: the frame is ready for commands by then.
    p.wait_for_function("() => document.querySelector('article.find.is-playing iframe')?.contentWindow !== undefined")
    p.wait_for_timeout(600)
    heard.clear()
    p.evaluate("paPlayers.covered(true)")
    p.wait_for_function("() => document.querySelectorAll('article.find .player').length === 1")
    deadline = time.time() + 5
    while "pauseVideo" not in heard and time.time() < deadline:
        p.wait_for_timeout(50)
    assert heard == ["pauseVideo"], "YouTube's player is paused where it is"
    assert cards["tube"].locator(".player iframe").count() == 1
    assert cards["other"].locator(".player").count() == 0, "a player that takes no command is folded away"
    assert "is-playing" not in (cards["other"].get_attribute("class") or "")
    # The window to the notification area, or something full screen in front (window.py's paQuiet).
    heard.clear()
    p.evaluate("paQuiet(true)")
    deadline = time.time() + 5
    while "pauseVideo" not in heard and time.time() < deadline:
        p.wait_for_timeout(50)
    assert heard == ["pauseVideo"]
    assert page.errors == []


def test_a_video_out_of_view_for_a_while_stops_and_one_scrolled_back_in_time_plays_on(videos, browser):
    page, cards, heard = _playing(videos, browser)
    p = page.page
    away_ms = 10000
    started = time.time()
    # Out of view, as when the list is scrolled far past it.
    p.evaluate("""() => {
      const card = [...document.querySelectorAll('article.find')].find((node) => node.textContent.includes('other'));
      card.style.display = 'none';
    }""")
    p.wait_for_timeout(1500)
    assert cards["other"].locator(".player").count() == 1, "not at once"
    p.wait_for_function("""() => ![...document.querySelectorAll('article.find')]
        .find((node) => node.textContent.includes('other')).querySelector('.player')""", timeout=away_ms + 8000)
    assert time.time() - started >= away_ms / 1000 - 0.5
    assert cards["tube"].locator(".player iframe").count() == 1 and "pauseVideo" not in heard, "in view, it plays on"
    assert page.errors == []


def test_a_dialog_and_a_menu_over_a_web_page_are_cut_out_of_it(app, browser):
    app.post("/api/agents", {"name": "Reviewer", "task": "Read it."}, own_page=True)
    page = _page_at(app, browser, 1300)
    p = page.page
    p.evaluate(OPEN)
    p.wait_for_function("() => document.body.classList.contains('beside')")
    page.settle()
    told = _places(p)

    def cut(act) -> list:
        """The one place told when `act` is done, in the window's own pixels."""
        before = len(told)
        with p.expect_request("**/api/browser/place"):
            act()
        assert len(told) == before + 1
        box = told[-1]["box"]
        return [[box[0] + x, box[1] + y, w, h] for x, y, w, h, _ in told[-1]["cuts"]]

    def covers(cuts, node) -> bool:
        """All of `node` that lies over the page is cut out of it."""
        (x, y, w, h), at = cuts[0], node.bounding_box()
        return len(cuts) == 1 and x <= at["x"] and x + w >= at["x"] + at["width"] and y <= at["y"] and y + h >= at["y"] + at["height"]

    form = p.locator("#agent-form")
    assert covers(cut(lambda: p.locator("#side-agent-new").click()), form)
    assert cut(lambda: p.keyboard.press("Escape")) == []
    row = p.locator(".side-agent")
    row.hover()
    row.locator(".side-chat-more").click()
    assert covers(cut(lambda: p.locator("#agent-delete").click()), p.locator("dialog.confirm"))
    assert cut(lambda: p.locator(".confirm-btn:not(.confirm-ok)").click()) == []
    assert page.errors == []


def test_escape_that_closes_something_leaves_the_run_in_the_page_going(app, browser):
    app.post("/api/agents", {"name": "Reviewer", "task": "Read it."}, own_page=True)
    page = _page_at(app, browser, 1300)
    p = page.page
    p.evaluate(OPEN)
    p.evaluate("paBrowse({ operating: { task: 'read', steps: [{ text: 'Reading', state: 'doing' }] } })")
    page.in_front()
    done = []
    p.on("request", lambda request: done.append(request.post_data_json) if "/api/browser/do" in request.url else None)
    row = p.locator(".side-agent")

    def menu() -> None:
        row.hover()
        row.locator(".side-chat-more").click()

    menu()
    p.keyboard.press("Escape")
    assert p.locator("#agent-menu").is_hidden()
    menu()
    p.locator("#agent-delete").click()
    p.locator("dialog.confirm").wait_for()
    p.keyboard.press("Escape")
    p.locator("dialog.confirm").wait_for(state="detached")
    p.locator(".mb-pill:visible").click()
    p.keyboard.press("Escape")
    assert p.locator(".mb-menu:visible").count() == 0
    # The sidebar over the page of a narrower window.
    p.set_viewport_size({"width": 980, "height": 820})
    p.locator("body.side-rail").wait_for()
    p.locator("#side-toggle").click()
    p.keyboard.press("Escape")
    p.locator("body:not(.side-open)").wait_for()
    page.settle()
    assert done == []
    # With nothing open it stops the run.
    p.locator("#side-toggle").focus()
    with p.expect_request("**/api/browser/do") as stopped:
        p.keyboard.press("Escape")
    assert stopped.value.post_data_json == {"action": "op_stop"} and page.errors == []


ASKS = """paBrowse({ operating: { task: 'buy', end: '%s', steps: [{ text: 'Place the order', state: 'waiting' }],
  card: { id: 'c1', kind: 'order' } } })"""
RUNS = "paBrowse({ operating: { task: 'buy', end: '%s', steps: [{ text: 'Click “Place order”', state: 'doing' }], card: null } })"
LAID = "() => ['beside', 'beside-over'].map((name) => document.body.classList.contains(name))"


def test_a_question_about_the_page_stands_beside_it_until_the_run_ends_in_a_window_too_narrow_for_both(app, browser):
    page = _page_at(app, browser, 1200, frameless=True)
    p = page.page
    p.evaluate(OPEN)
    p.evaluate(RUNS % "")
    assert p.evaluate(LAID) == [False, False], "the page alone while the character works"
    p.evaluate(ASKS % "")
    assert p.evaluate(LAID) == [True, False], "the chat lay over the very button it asks about"
    asked = p.evaluate(RECTS)
    assert 512 <= asked[".browse-area"][1] - asked[".browse-area"][0] < 600
    assert asked[".browse-area"][0] >= asked["#chat-view"][1]
    # The page keeps that width through the yes and the press, and while the question is still open after the turn.
    p.evaluate(RUNS % "")
    assert p.evaluate(LAID) == [True, False] and p.evaluate(RECTS)[".browse-area"] == asked[".browse-area"]
    p.evaluate(ASKS % "waiting")
    assert p.evaluate(LAID) == [True, False] and p.evaluate(RECTS)[".browse-area"] == asked[".browse-area"]
    p.evaluate(RUNS % "done")
    assert p.evaluate(LAID) == [True, True], "ended, the chat lies over the page as it did"
    assert page.errors == []


def test_under_the_width_for_both_the_question_lies_under_the_strip_which_puts_it_away_and_brings_it_back(app, browser):
    page = _page_at(app, browser, 900, frameless=True)
    p = page.page
    told = _places(p)
    p.evaluate(OPEN)
    p.evaluate(ASKS % "")
    strip, chat = (p.locator(one).bounding_box() for one in (".browse-run-strip", "#chat-view"))
    assert abs(chat["y"] - strip["y"] - strip["height"]) <= 1, "Stop and Take over stay in sight"
    page.settle()
    box, [cut] = told[-1]["box"], told[-1]["cuts"]
    assert box[1] >= strip["y"] + strip["height"] - 1 and cut[:2] == [0, 0] and cut[3] == box[3]
    words = p.evaluate("paI18n.words('browse')")
    toggle = p.locator(".browse-run-actions [data-act=chat]")
    assert toggle.inner_text() == words["besideOn"]
    toggle.click()
    assert p.evaluate(LAID) == [False, False] and toggle.inner_text() == words["col"]["open"]
    toggle.click()
    assert p.evaluate(LAID) == [True, True]
    # A sign-in is done in the page: the chat goes out of its way.
    p.evaluate("""paBrowse({ operating: { task: 'buy', end: '', steps: [{ text: 'Waiting', state: 'doing' }], card: null,
      wait: { wall: 'sign_in', site: 'example.org', to: '', say: 'Sign in', go: '', pass: 'Skip' } } })""")
    assert p.evaluate(LAID) == [False, False] and page.errors == []


INSIDE = """() => { const controls = document.getElementById('window-controls').getBoundingClientRect();
  const bar = document.querySelector('.browse-bar');
  const seen = [...document.querySelectorAll('.browse-bar button, .browse-strip button, .browse-field')]
    .filter((node) => node.checkVisibility()).map((node) => [node.className, node.getBoundingClientRect()]);
  return { beyond: seen.filter(([, r]) => r.right > innerWidth + 1 || r.width < 16).map(([name]) => name),
    under: seen.filter(([, r]) => r.top < controls.bottom - 1 && r.right > controls.left + 1).map(([name]) => name),
    bar: bar.scrollWidth <= bar.clientWidth + 1, field: document.querySelector('.browse-field').offsetWidth >= 80 }; }"""


@pytest.mark.parametrize("width", [400, 500, 700, 900, 1200, 1920])
def test_the_bar_and_the_strips_stay_in_the_window_at_every_width(app, browser, width):
    page = _page_at(app, browser, width, frameless=True)
    p = page.page
    p.evaluate(OPEN)
    p.evaluate(ASKS % "")
    p.evaluate("paBrowse({ prompt: { id: 1, kind: 'permission', what: ['camera', 'microphone'], host: 'meet.example' } })")
    page.settle()
    assert p.evaluate(INSIDE) == {"beyond": [], "under": [], "bar": True, "field": True} and page.errors == []


def test_in_the_smallest_window_the_sidebar_is_reached_over_the_page_and_says_that_the_chat_under_it_waits(app, browser):
    page = _page_at(app, browser, 400, frameless=True)
    p = page.page
    told = _places(p)

    def asking(route) -> None:
        value = route.fetch().json()
        value["main"]["asking"] = True
        route.fulfill(json=value)
    p.route("**/api/chats", asking)
    p.evaluate("window.paChats()")
    sign = p.locator("#side-toggle-badge[data-run='asking']")
    page.settle()
    assert sign.count() == 0, "the question is on screen"
    p.evaluate(OPEN)
    sign.wait_for()
    # Nothing of the page lies over the button; the sidebar it opens lies over the site.
    toggle = p.locator("#side-toggle")
    x, y, w, h = (toggle.bounding_box()[key] for key in ("x", "y", "width", "height"))
    assert p.evaluate("([x, y]) => document.elementFromPoint(x, y).closest('button')?.id", [x + w / 2, y + h / 2]) == "side-toggle"
    page.settle()
    assert told[-1]["cuts"] == []
    toggle.click()
    page.settle()
    p.wait_for_function("() => !document.getElementById('side').getAnimations().length")
    side, (left, _, _, _) = p.locator("#side").bounding_box(), told[-1]["box"]
    [cut] = told[-1]["cuts"]
    assert cut[0] + left <= side["x"] and cut[0] + left + cut[2] >= side["x"] + side["width"] and sign.count() == 0
    p.keyboard.press("Escape")
    page.settle()
    assert told[-1]["cuts"] == [] and page.errors == []
