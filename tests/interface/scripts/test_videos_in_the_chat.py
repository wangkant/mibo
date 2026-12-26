"""A video playing in the chat (findcard.js): it stops where nobody can see it, plays on in view, and its site's player
cannot take the window off the app."""
from __future__ import annotations

import time

import pytest
from harness.page import measured

from mibo.feed import reactions as feed
from mibo.store.library import Item, Library

pytestmark = pytest.mark.browser

# A stand-in for a site's player: it tells the test each command the page sends it, as YouTube's player hears them.
PLAYER = """<!doctype html><script>
addEventListener("message", (event) => {
  try { const said = JSON.parse(event.data); if (said.func) window.heardInFrame(said.func); } catch {}
});
</script>"""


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


def test_a_video_stops_when_the_window_is_put_away(videos, browser):
    page, cards, heard = _playing(videos, browser)
    p = page.page
    # YouTube's player answers "listening" once its page has loaded: the frame is ready for commands by then.
    p.wait_for_function("() => document.querySelector('article.find.is-playing iframe')?.contentWindow !== undefined")
    p.wait_for_timeout(600)
    heard.clear()
    # To the notification area, or something full screen in front (window.py's paQuiet).
    p.evaluate("paQuiet(true)")
    p.wait_for_function("() => document.querySelectorAll('article.find .player').length === 1")
    deadline = time.time() + 5
    while "pauseVideo" not in heard and time.time() < deadline:
        p.wait_for_timeout(50)
    assert heard == ["pauseVideo"], "YouTube's player is paused where it is"
    assert cards["tube"].locator(".player iframe").count() == 1
    assert cards["other"].locator(".player").count() == 0, "a player that takes no command is folded away"
    assert "is-playing" not in (cards["other"].get_attribute("class") or "")
    assert page.errors == []


def test_a_press_inside_a_sites_player_cannot_take_the_window_off_the_app(videos, browser):
    page = browser.open(videos)
    p = page.page
    p.route("https://www.youtube-nocookie.com/**", lambda route: route.fulfill(content_type="text/html", body=(
        "<button onclick=\"document.title = 'pressed'; top.location = 'https://elsewhere.example/'\">Go</button>")))
    p.route("https://elsewhere.example/**", lambda route: route.fulfill(content_type="text/html", body="Elsewhere"))
    for item in Library(videos.home / "runtime").items(newest_first=False):
        videos.post("/api/chat/bring", {"id": item.id})
    card = p.locator("article.find", has_text="tube")
    card.locator(".find-play, .play").first.click()
    card.frame_locator(".player iframe").locator("button").click()
    p.wait_for_timeout(500)
    assert p.url == f"{videos.url}/" and card.locator(".player iframe").count() == 1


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
