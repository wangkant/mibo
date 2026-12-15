"""The chat page while a web page is in front of it or the chat is out of sight (browse.js, chat.js, findcard.js):
Settings opened by anything takes the stage from the web page, the chat set beside a page stays on its newest message,
and a video playing where nobody can see it stops."""
from __future__ import annotations

import time

import pytest
from harness.model import say
from harness.page import measured

from mibo.library import Item, Library
from mibo.panels import feed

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
    p.wait_for_function("document.body.classList.contains('beside')")
    at = p.evaluate(RECTS)
    stage, chat, area = at[".stage"], at["#chat-view"], at[".browse-area"]
    assert chat[0] == stage[0] and chat[1] - chat[0] == 380, "the chat stands next to the sidebar"
    assert area == [chat[1], stage[1]], "the page has the rest, to the window's right edge"
    assert abs(at[".browse-bar"][0] - chat[1]) <= 1, "the page's bar is over the page"
    assert at["#page-title"][1] <= chat[1]
    p.wait_for_timeout(300)
    assert told and told[-1]["box"][0] == area[0] and told[-1]["cuts"] == []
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
    p.wait_for_function("document.body.classList.contains('beside-over')")
    at = p.evaluate(RECTS)
    stage, chat, area = at[".stage"], at["#chat-view"], at[".browse-area"]
    assert area == stage and chat == [stage[0], stage[0] + 380]
    p.wait_for_timeout(300)
    box, cuts = told[-1]["box"], told[-1]["cuts"]
    assert cuts == [[0, 0, 380, box[3]]], "the site's view is cut where the chat lies"
    assert page.errors == []


def test_the_chat_set_beside_a_page_stays_on_its_newest_message(app, model, browser):
    page = _app_window(browser, app)
    p = page.page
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
    p.wait_for_function(f"{GAP} < 2")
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
    p.wait_for_function("document.body.classList.contains('beside')")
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
    p.wait_for_function("document.querySelectorAll('article.find.is-playing').length === 2")
    return page, cards, heard


def test_a_video_stops_when_a_web_page_covers_it_or_the_window_is_put_away(videos, browser):
    page, cards, heard = _playing(videos, browser)
    p = page.page
    # YouTube's player answers "listening" once its page has loaded: the frame is ready for commands by then.
    p.wait_for_function("document.querySelector('article.find.is-playing iframe')?.contentWindow !== undefined")
    p.wait_for_timeout(600)
    heard.clear()
    p.evaluate("paPlayers.covered(true)")
    p.wait_for_function("document.querySelectorAll('article.find .player').length === 1")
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
