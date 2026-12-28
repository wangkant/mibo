"""The pet's page (pet.html and its scripts) with a stand-in for its window's bridge: the dial's buttons sit wholly
inside the part of the window that takes the pointer and answer a press, and a find the pet brings shows on its
card, where a like reaches the server; finds kept for the person are a still mark beside it and no card, until the
mark is pressed. What it brings lies under its feet: the figure steps up onto it and down again, and the window is
told of the room it takes."""
from __future__ import annotations

import base64
import functools
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from harness import characters as made
from harness.clock import Clock
from harness.model import text
from harness.page import measured
from harness.reader import FindReader
from harness.wait import until
from PIL import Image, ImageChops, ImageStat

from mibo.feed import profile
from mibo.feed import reactions as feed
from mibo.panels import look, packs
from mibo.panels.feedpage import Feed
from mibo.recall import chatlog, person
from mibo.skills import characters, market
from mibo.store import situation
from mibo.store.library import KEPT, Item, Library
from mibo.text import i18n, langs
from mibo.window import pet, petchat

pytestmark = pytest.mark.browser

# Midday where the character lives.
NOON = datetime(2026, 11, 20, 12, tzinfo=timezone.utc).timestamp()
# A 1 px picture, as a cover kept in the library.
COVER = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==")


@pytest.fixture
def awake(app, monkeypatch):
    """The app past its first run at midday on the character's clock, its model measured."""
    monkeypatch.setenv("PERSONA_TZ_OFFSET_HOURS", "0")
    Clock(monkeypatch, NOON)
    app.post("/api/look/toured")
    measured(app)
    return app


def _dial(browser, app):
    """The pet's page with its dial out, as the pointer resting on the figure brings it."""
    page = browser.open(app, "/pet", bridge=True, width=560, height=420)
    # The pointer is noticed once the figure is drawn and nothing is being acted out.
    page.page.wait_for_function("""() => document.getElementById('figure').dataset.figure
        && document.getAnimations().every((motion) => motion.playState !== 'running')""")
    figure = page.page.locator("#figure").bounding_box()
    page.page.mouse.move(figure["x"] + figure["width"] / 2, figure["y"] + figure["height"] / 2)
    page.page.locator("#quick.on").wait_for()
    # The bar fades in (petux.css).
    page.page.wait_for_function("() => document.getAnimations().every((motion) => motion.playState !== 'running')")
    return page


def test_the_dials_buttons_lie_inside_the_window_part_that_takes_the_pointer_and_answer_a_press(awake, browser):
    page = _dial(browser, awake)
    (box,) = [call[1] for call in page.calls() if call[0] == "spots"][-1]
    x, y, wide, high = box[:4]
    buttons = page.page.evaluate("""[...document.querySelectorAll('#quick button')].map((button) => {
        const [x, y, w, h] = petUx.boxOf(button);
        const r = button.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return {name: button.className, box: [x, y, w, h], hit: button.contains(hit)};
    })""")
    assert len(buttons) == 5
    outside = [b["name"] for b in buttons
               if b["box"][0] < x or b["box"][1] < y or b["box"][0] + b["box"][2] > x + wide or b["box"][1] + b["box"][3] > y + high]
    assert outside == [] and all(b["hit"] for b in buttons)
    # The name of the one pointed at is whole within the figure's cell, however long, its box no wider than its words.
    named = page.page.evaluate("""() => { const button = document.querySelector("#quick .quick-shot"), pill = document.querySelector(".dial-name");
      const cell = pet.getBoundingClientRect(), out = [];
      for (const name of ["Settings", "Poser une question sur une capture"]) {
        button.setAttribute("aria-label", name);
        button.dispatchEvent(new PointerEvent("pointerenter"));
        const words = document.createRange(), r = pill.getBoundingClientRect();
        words.selectNodeContents(pill);
        out.push([r.left >= cell.left && r.right <= cell.right, r.height <= 40, r.width - words.getBoundingClientRect().width < 20]);
      }
      return out; }""")
    assert named == [[True, True, True]] * 2
    page.page.locator(".quick-settings").click()
    assert ["open_at", "settings"] in page.calls()
    assert page.errors == [] and page.refused == []


def test_a_find_the_pet_brings_shows_on_its_card_and_a_like_reaches_the_server(awake, model, browser):
    # What the character is asked about the find while the test runs (its line for the card): answered empty.
    model.script(*[text("")] * 6)
    runtime = awake.home / "runtime"
    situation.set_value(runtime, "readable", ["en"])
    shelf = Library(runtime)
    found = shelf.add(Item(url="https://shore.example/article/1", site="shore.example", kind="article",
                           title="How tide pools fill", description="What lives in a pool between two tides.",
                           picture=shelf.save_picture("cover", COVER, ".png"), seen_at=int(NOON - 3600)))
    page = _dial(browser, awake)
    page.page.locator(".quick-find").click()
    page.page.locator("#card").get_by_text("How tide pools fill").wait_for()
    page.page.locator("#card .card-like").click()
    page.page.locator("#card .card-like[aria-pressed='true']").wait_for()
    page.settle()
    assert [item.id for item in Library(runtime).items() if item.state == KEPT] == [found.id]
    assert page.errors == [] and page.refused == []


def test_a_find_with_no_picture_shows_on_the_pet_card_as_the_text_card(awake, model, browser):
    model.script(*[text("")] * 6)
    runtime = awake.home / "runtime"
    situation.set_value(runtime, "readable", ["en"])
    Library(runtime).add(Item(url="https://shore.example/article/2", site="shore.example", kind="article",
                              title="Tide pools without a picture", description="What lives in a pool between two tides.",
                              seen_at=int(NOON - 3600)))
    page = _dial(browser, awake)
    page.page.locator(".quick-find").click()
    card = page.page.locator("#card .card-plain")
    card.get_by_text("What lives in a pool").wait_for()
    assert page.page.locator("#card .card-media").count() == 0
    assert page.errors == [] and page.refused == []


GAME, COFFEE = "黑神话悟空通关心得", "手冲咖啡入门"


@pytest.fixture
def kept(awake, monkeypatch):
    """Two finds kept for the person: one on a word of theirs in the chat, one on a like they said, as a
    stand-in for the model reads them (harness.reader)."""
    runtime = awake.home / "runtime"
    situation.set_value(runtime, "readable", ["zh"])
    library = Library(runtime)
    for n, (title, site) in enumerate(((GAME, "games.example"), (COFFEE, "brew.example"))):
        library.add(Item(url=f"https://{site}/story/{n}", site=site, kind="article", title=title,
                         description="一段说明。", picture=library.save_picture(f"cover{n}", COVER, ".png"),
                         seen_at=int(NOON - 3600)))
    chatlog.ChatLog(runtime).take("private:browser:main", [
        {"seq": 1, "t": NOON - 1800, "user_id": "browser:main", "name": "Kim", "text": "最近在玩黑神话", "self": False}])
    # A line is a find's reason only once the fold has read it.
    store = person.Person(runtime / person.FILE)
    store.data["fold"].setdefault("upto", {})["private:browser:main"] = 1
    store.save()
    profile.like(runtime, "咖啡", NOON - 1800)
    FindReader(monkeypatch).reads.update({GAME: "黑神话", COFFEE: "咖啡"})
    assert awake.post("/api/foryou", {"on": True}).json() == {"on": True, "count": 2}
    return awake


def waiting(app) -> list[dict]:
    """The finds kept for the person, oldest first, each with the sentence of why that the pet's card says."""
    return [{"id": row["id"], "title": row["item"].title, "reason": line or told["reason"]}
            for row, told, line, _more, _topic in Feed(app.workspace)._waiting()]


def test_finds_kept_for_them_are_a_still_mark_and_no_card_and_a_press_brings_each_under_its_reason(kept, browser):
    first, second = waiting(kept)
    # The press is a look: the sentence of the find after this one is asked for, and here none passes.
    kept.model.script(text(json.dumps({"lines": []})))
    page = browser.open(kept, "/pet", lang="zh", bridge=True, width=560, height=420)
    page.page.wait_for_function("""() => document.getElementById('figure').dataset.figure
        && document.getAnimations().every((motion) => motion.playState !== 'running')""")
    mark = page.page.locator("#kept")
    mark.wait_for()
    assert mark.get_attribute("aria-label") == "已保存 2 条"
    # Nothing is brought: no card, and nothing asked of the feed.
    assert page.page.locator("#card").is_hidden()
    # The window takes the pointer on the mark.
    box = page.page.evaluate("() => petUx.boxOf(document.getElementById('kept'), 13)")
    assert box in [call[1] for call in page.calls() if call[0] == "spots"][-1]
    mark.click()
    card = page.page.locator("#card")
    card.get_by_text(first["title"]).wait_for()
    assert card.locator(".card-line").inner_text() == first["reason"]
    assert mark.is_hidden()
    card.locator(".card-like").click()
    card.locator(".card-like[aria-pressed='true']").wait_for()
    page.settle()
    # Shown on the card, it has left the list of what waits, and its showing keeps the reason about them.
    assert kept.get("/api/foryou").json() == {"on": True, "count": 1}
    runtime = kept.home / "runtime"
    (seen,) = [event for event in feed.events(runtime) if event[1] == first["id"] and event[2] == "seen"]
    assert seen[5]["why"]["k"] == "kept"
    assert [item.id for item in Library(runtime).items() if item.state == KEPT] == [first["id"]]
    # Another: the other kept find, and after it there is none; the ranking's own are not brought here.
    card.locator(".card-next").click()
    card.get_by_text(second["title"]).wait_for()
    assert card.locator(".card-line").inner_text() == second["reason"]
    page.settle()
    card.locator(".card-next").click()
    card.get_by_text("暂无更多").wait_for()
    page.settle()
    assert kept.get("/api/foryou").json() == {"on": True, "count": 0}
    assert page.errors == [] and page.refused == []


def test_a_find_asked_for_from_the_dial_is_one_kept_for_them_first(kept, model, browser):
    first = waiting(kept)[0]
    model.script(*[text(json.dumps({"lines": []}))] * 2)
    page = _dial(browser, kept)
    page.page.locator(".quick-find").click()
    card = page.page.locator("#card")
    card.get_by_text(first["title"]).wait_for()
    assert card.locator(".card-line").inner_text() == first["reason"]
    page.settle()
    assert kept.get("/api/foryou").json() == {"on": True, "count": 1}
    assert page.errors == [] and page.refused == []


def _standing(browser, app):
    """The pet's page with the figure drawn and at rest."""
    page = browser.open(app, "/pet", bridge=True, width=560, height=420)
    page.page.wait_for_function("""() => document.getElementById('figure').dataset.figure
        && document.getAnimations().every((motion) => motion.playState !== 'running')""")
    return page


# Something dropped on the pet, as the drop event hands it over: files by name, contents and type. The contents are
# text, {base64} for bytes, or {size} for that many zero bytes.
DROP = """(files) => {
  const data = new DataTransfer();
  const bytes = (body) => typeof body === "string" ? body
    : body.base64 ? Uint8Array.from(atob(body.base64), (c) => c.charCodeAt(0)) : new Uint8Array(body.size);
  for (const [name, body, type] of files) data.items.add(new File([bytes(body)], name, { type }));
  return take(data);
}"""


def test_a_file_dropped_on_the_pet_is_offered_and_goes_to_the_chat_with_its_bytes(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    words = p.evaluate("paI18n.words('petbox')")
    p.evaluate(DROP, [["notes.md", "# Tide\n", "text/markdown"]])
    box = p.locator("#card .box")
    box.locator(".box-what").get_by_text("notes.md").wait_for()
    shut = box.locator(".card-close")
    assert shut.get_attribute("aria-label") == shut.get_attribute("title") == words["shut"]
    assert p.evaluate("() => { const s = document.querySelector('#card .box .card-close svg'); "
                      "return [s.getAttribute('class'), [...s.children].map((c) => c.getAttribute('d'))]; }") == [
        None, ["M18 6 6 18M6 6l12 12"]]
    box.locator(".box-act").first.click()
    (take,) = [call for call in page.calls() if call[:2] == ["chat", "take"]]
    assert take[2]["files"] == [{"kind": "file", "name": "notes.md", "type": "text/markdown",
                                 "data": base64.b64encode(b"# Tide\n").decode()}]
    # A document goes as it is; a kind the chat cannot carry is said so, and nothing goes.
    p.evaluate(DROP, [["offer.pdf", "%PDF-1.7", "application/pdf"]])
    box.locator(".box-what").get_by_text("offer.pdf").wait_for()
    box.locator(".box-act").first.click()
    assert [call[2]["files"][0]["name"] for call in page.calls() if call[:2] == ["chat", "take"]] == ["notes.md", "offer.pdf"]
    p.evaluate(DROP, [["setup.exe", "MZ", "application/octet-stream"]])
    p.locator("#card .card-one").get_by_text(words["cannot"]).wait_for()
    assert len([call for call in page.calls() if call[:2] == ["chat", "take"]]) == 2
    assert page.errors == [] and page.refused == []


def test_a_picture_dropped_on_the_pet_goes_with_its_bytes_and_one_past_the_limit_is_said_too_big(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    words = p.evaluate("paI18n.words('petbox')")
    p.evaluate(DROP, [["tide.png", {"base64": base64.b64encode(COVER).decode()}, "image/png"]])
    box = p.locator("#card .box")
    box.locator(".box-what").get_by_text(p.evaluate("paI18n.t('petbox.pictures', { count: 1 })")).wait_for()
    box.locator(".box-act").first.click()
    (take,) = [call for call in page.calls() if call[:2] == ["chat", "take"]]
    # Small enough to go as picked.
    assert take[2]["files"] == [{"kind": "picture", "name": "tide.png", "type": "image/png",
                                 "data": base64.b64encode(COVER).decode()}]
    over = p.evaluate("paKit.files.LIMITS.picked") + 1
    p.evaluate(DROP, [["huge.png", {"size": over}, "image/png"]])
    p.locator("#card .card-one").get_by_text(words["tooBig"]).wait_for()
    assert len([call for call in page.calls() if call[:2] == ["chat", "take"]]) == 1
    assert page.errors == [] and page.refused == []


# Where the figure is drawn (its cell's bottom over the window's), its soles in that cell, and the box of `selector`
# from the window's bottom right corner: right, bottom, left, top.
PLACED = """(selector) => {
  const r = document.querySelector(selector).getBoundingClientRect();
  return {up: innerHeight - pet.getBoundingClientRect().bottom, soles: 214 - rig.soles,
          box: [innerWidth - r.right, innerHeight - r.bottom, innerWidth - r.left, innerHeight - r.top].map(Math.round)};
}"""
FIND = {"id": "tide", "url": "https://shore.example/1", "site": "shore.example", "kind": "article",
        "title": "How tide pools fill", "text": "What lives in a pool between two tides.", "line": "You asked about tides.",
        "picture": "", "slot": "", "liked": False, "topic": {"key": "topic:tides", "name": "tides"}, "source": "shore",
        "why": {"text": "You mentioned tides", "key": "topic:tides", "lean": None}}


def _still(p) -> None:
    """Nothing plays, and nothing moves."""
    p.wait_for_function("() => !scene && document.getAnimations().every((motion) => motion.playState !== 'running')")


def _drawn(p) -> None:
    p.wait_for_function("() => document.getElementById('figure').dataset.figure")
    _still(p)


def _side(side: str, drop: int) -> str:
    """A window that opens a card to `side`, its bottom gone down by `drop` for it."""
    given = json.dumps([side, drop])
    return f"""(() => {{ const api = window.pywebview.api;
      window.pywebview.api = new Proxy({{}}, {{ get: (target, name) => name !== "card" ? api[name] : (wide, ...rest) =>
        (api.card(wide, ...rest), Promise.resolve(wide ? {given} : ["", 0])) }}); }})();"""


def _finds(page, *finds: dict) -> list[dict]:
    """The feed gives these, one after another, then none; what the page tells it, as it comes."""
    told, waiting = [], list(finds)

    def heard(name: str, route) -> None:
        told.append({"to": name, **route.request.post_data_json})
        route.fulfill(json={"ok": True})
    page.page.route("**/api/feed/next*", lambda route: route.fulfill(json={"item": waiting.pop(0) if waiting else None}))
    for name in ("react", "lean", "undo"):
        page.page.route(f"**/api/feed/{name}", functools.partial(heard, name))
    return told


@pytest.mark.parametrize(("side", "drop"), [("left", 0), ("right", 0), ("left", 60), ("left", 900)])
def test_the_figure_steps_up_onto_what_it_brings_and_down_again(awake, browser, side, drop):
    page = browser.open(awake, "/pet", bridge=True, width=620, height=420, before=_side(side, drop))
    p = page.page
    _drawn(p)
    _finds(page, FIND)
    p.evaluate("() => { petBring(); }")
    p.locator("#card .card-title").wait_for()
    _still(p)
    placed = p.evaluate(PLACED, "#card")
    right, bottom, left, top = placed["box"]
    # Its soles on the surface's top edge, which lies where the window takes the pointer for it (window/pet.py).
    assert 0 <= top - (placed["up"] + placed["soles"]) < 1
    assert bottom == pet.CARD_EDGE and (right if side == "left" else 620 - left) == pet.CARD_SIDE
    assert ["card", left - right, top - bottom, placed["up"]] in page.calls()
    # The page is drawn at the figure's old place before its window shows, and the window told so.
    names = [call[0] for call in page.calls()]
    assert names.index("drawn") > names.index("card")
    p.locator("#card .card-close").click()
    p.wait_for_function("() => cardBox.hidden && !card.open")
    _still(p)
    assert p.evaluate("[pet.style.translate, lift, fall, document.body.className]") == ["", 0, 0, ""]
    assert ["card", 0, 0, 0] in page.calls()
    assert page.errors == [] and page.refused == []


def test_put_down_from_a_card_the_figure_steps_onto_the_line_of_what_it_does(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    _finds(page, FIND)
    p.evaluate("() => { petBring(); }")
    p.locator("#card .card-title").wait_for()
    p.route("**/api/chat/doing", lambda route: route.fulfill(
        json={"busy": True, "doing": {"tool": "search", "what": "tides"}, "last": 0}))
    p.evaluate("() => petActivity('searching')")
    page.settle()
    line = p.locator(".pet-line")
    assert "on" not in line.get_attribute("class").split()
    # The lowest the figure goes from here on.
    p.evaluate("""() => { window.__low = lift; pet.addEventListener("lift", () => (window.__low = Math.min(window.__low, lift))); }""")
    p.locator("#card .card-close").click()
    p.locator(".pet-line.on").wait_for()
    p.wait_for_function("() => document.querySelector('.pet-line.on .act-live-what') && !card.open")
    placed = p.evaluate(PLACED, ".pet-line")
    assert p.evaluate("() => window.__low") == p.evaluate("() => lift") == placed["up"] > 0
    assert 0 <= placed["box"][3] - (placed["up"] + placed["soles"]) < 1
    assert ["lifted", placed["up"]] in page.calls()
    assert page.errors == [] and page.refused == []


# The page's timers of ten seconds and more, still to go off: how long each was set for.
LONG_TIMERS = """
(() => {
  const set = window.setTimeout, clear = window.clearTimeout, on = new Map();
  window.setTimeout = (run, ms, ...rest) => { const id = set(run, ms, ...rest); if (ms >= 5000) on.set(id, ms); return id; };
  window.clearTimeout = (id) => { on.delete(id); clear(id); };
  window.__long = () => [...on.values()].filter((ms) => [5000, 8000, 15000, 20000, 45000].includes(ms));
})();
"""


def test_what_it_brings_does_not_go_while_the_pointer_is_on_it(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=620, height=420, before=LONG_TIMERS)
    p = page.page
    _drawn(p)
    p.evaluate("() => liveOff()")
    _finds(page, FIND)
    away, on = lambda: p.mouse.move(1, 1), lambda: p.locator("#card").hover(position={"x": 20, "y": 20})
    away()
    for bring, ms in (("petBring()", 45000), ("card.say({ text: 'Low tide at 06:12.' })", 15000)):
        p.evaluate(f"async () => {{ await card.close('seen'); {bring}; }}")
        p.wait_for_function("(ms) => window.__long().includes(ms)", arg=ms)
        on()
        assert p.evaluate("window.__long()") == []
        away()
        # Again from the start.
        assert p.evaluate("window.__long()") == [ms]
    p.evaluate("() => card.close('seen')")
    p.wait_for_function("() => !card.open")
    # The reasons for a no wait their own time, pointed at or not.
    _finds(page, {**FIND, "id": "tide-2"})
    p.evaluate("() => { petBring(); }")
    p.locator("#card .card-nope").click()
    p.locator("#card .card-reasons").wait_for()
    assert p.evaluate("window.__long()") == [8000]
    assert page.errors == [] and page.refused == []


def test_a_no_is_asked_about_and_its_cross_is_a_no_to_this_one_alone(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    told = _finds(page, FIND, {**FIND, "id": "tide-2"})
    p.evaluate("() => { petBring(); }")
    card = p.locator("#card")
    card.locator(".card-nope").click()
    assert card.locator(".card-reasons button").count() == 4
    # As high as what is on it, no longer as the find.
    assert card.bounding_box()["height"] < 168 and card.bounding_box()["width"] <= 432
    card.locator(".card-reasons button").nth(1).click()
    card.locator(".card-undo").click()
    card.locator(".card-title").wait_for()
    card.locator(".card-nope").click()
    card.locator(".card-close").click()
    p.wait_for_function("() => !card.open")
    page.settle()
    said = [(row["to"], row.get("action"), row.get("said")) for row in told]
    assert ("react", "skip", {"about": "topic", "key": "topic:tides"}) in said and ("undo", None, None) in said
    assert said[-1] == ("react", "skip", {"about": "thing"})
    assert page.errors == [] and page.refused == []


def test_a_video_plays_across_the_whole_surface(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    p.route("https://video.example/**", lambda route: route.fulfill(body="<title>player</title>", content_type="text/html"))
    _finds(page, {**FIND, "kind": "video", "player": "https://video.example/embed/1"})
    p.evaluate("() => { petBring(); }")
    card = p.locator("#card")
    # With no cover its play button is under where it is from.
    card.locator(".card-playpill").click()
    frame = card.locator(".card-media iframe")
    frame.wait_for()
    assert [round(frame.bounding_box()[side]) for side in ("width", "height")] == [416, 234]
    # The words give way to it; its title, the cross and the three controls stay.
    assert [card.locator(name).is_visible() for name in (
        ".card-line", ".card-head", ".card-title", ".card-close", ".card-foot")] == [False, False, True, True, True]
    _still(p)
    placed = p.evaluate(PLACED, "#card")
    assert ["card", 432, placed["box"][3] - placed["box"][1], placed["up"]] in page.calls()
    assert page.errors == []


def test_a_video_playing_has_room_for_all_three_names(awake, browser):
    page = browser.open(awake, "/pet", lang="de", bridge=True, width=620, height=420)
    p = page.page
    _drawn(p)
    p.route("**/tide.png", lambda route: route.fulfill(body=COVER, content_type="image/png"))
    p.route("https://video.example/**", lambda route: route.fulfill(body="<title>player</title>", content_type="text/html"))
    _finds(page, {**FIND, "kind": "video", "picture": "/tide.png", "player": "https://video.example/embed/1"})
    p.evaluate("() => { petBring(); }")
    names = p.locator("#card .card-foot button span")
    p.locator("#card .card-play").wait_for()
    # Beside the picture the row is too narrow for them, in Windows' own font.
    assert not names.first.is_visible() or sys.platform != "win32"
    p.locator("#card .card-play").click()
    p.locator("#card.playing iframe").wait_for()
    assert [names.nth(n).is_visible() for n in range(3)] == [True] * 3
    foot = p.locator("#card .card-foot")
    assert foot.evaluate("(node) => node.scrollWidth <= node.clientWidth")


def test_no_word_is_so_long_that_it_runs_off_the_card(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=620, height=700)
    p = page.page
    _drawn(p)
    word = "https://shore.example/" + "tidepools" * 9
    p.route("**/tide.png", lambda route: route.fulfill(body=COVER, content_type="image/png"))
    for n, picture in enumerate(("/tide.png", "")):
        _finds(page, {**FIND, "id": f"long-{n}", "title": word, "line": word, "text": word, "picture": picture,
                      "why": {**FIND["why"], "text": word}})
        p.evaluate("() => petBring()")
        p.locator("#card .card-line").wait_for()
        past = p.evaluate("""() => { const right = cardBox.getBoundingClientRect().right - 8, words = document.createRange();
          return [...cardBox.querySelectorAll(".card-line, .card-title, .card-gist, .card-site")].filter((node) => {
            words.selectNodeContents(node);
            return getComputedStyle(node).textOverflow !== "ellipsis" && words.getBoundingClientRect().right > right;
          }).map((node) => node.className); }""")
        assert past == [], picture


@pytest.mark.parametrize(("line", "why", "said"), [
    ("A pool you could reach by foot.", FIND["why"], "A pool you could reach by foot."), ("", FIND["why"], "You mentioned tides"),
    ("", {"text": "New", "key": "", "lean": None}, "")])
def test_a_find_says_its_reason_once_on_top_and_asks_one_pair_of_things(awake, browser, line, why, said):
    page = _standing(browser, awake)
    p = page.page
    _finds(page, {**FIND, "line": line, "why": why})
    p.evaluate("() => petBring()")
    p.locator("#card .card-title").wait_for()
    assert p.locator("#card .card-line").all_inner_texts() == ([said] if said else [])
    assert p.locator("#card").inner_text().count(why["text"]) == (said == why["text"])
    assert [cls.split()[0] for cls in p.locator("#card button").evaluate_all("(all) => all.map((one) => one.className)")] == [
        "card-close", "card-like", "card-nope", "card-next"]
    assert page.errors == []


def test_the_shortest_line_is_wide_enough_for_the_figure_to_stand_on(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    p.evaluate("() => sayOne('No')")
    p.locator("#card .card-one").wait_for()
    _still(p)
    under, line = (p.evaluate("(node) => { const r = document.querySelector(node).getBoundingClientRect(); return [r.left, r.right]; }", node)
                   for node in ("#figure .shadow", "#card"))
    assert line[0] <= under[0] and under[1] <= line[1]


def test_turned_off_or_on_with_a_card_out_the_card_goes_and_the_figure_is_whole(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    told = _finds(page, FIND, {**FIND, "id": "tide-2"})
    p.evaluate("() => petBring()")
    p.locator("#card .card-title").wait_for()
    p.evaluate("() => petOff(true)")
    p.wait_for_function("() => cardBox.hidden && !card.open")
    assert not p.locator("#figure").is_visible()
    p.evaluate("() => petOff(false)")
    assert p.locator("#figure").is_visible() and p.evaluate("() => [lift, raised()]") == [0, 0]
    p.evaluate("() => petBring()")
    p.locator("#card .card-title").wait_for()
    p.evaluate("() => petOff(true)")
    p.wait_for_function("() => cardBox.hidden && !card.open")
    page.settle()
    assert [row["id"] for row in told if row.get("action") == "end"] == ["tide", "tide-2"]
    assert page.errors == [] and page.refused == []


def test_turned_off_it_plays_nothing_so_its_window_takes_no_press(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    rooms = lambda: [on for name, *on in page.calls() if name == "room"]  # noqa: E731
    p.evaluate("() => { play('cheer'); petOff(true); }")
    p.wait_for_function("() => window.__bridge.filter(([name]) => name === 'room').at(-1)?.[1] === false")
    told = rooms()
    assert [call for call in page.calls() if call[0] == "spots"][-1] == ["spots", [], True]
    # The app window opened and closed again, and a reply on its way: a figure in sight would move for each.
    p.evaluate("""async () => { for (const name of ["leaving", "peek", "returning", "standing"]) petPose(name);
      petActivity("reading"); await wait(RISE_MS + 200); }""")
    assert rooms() == told
    # Turned on in the middle of the reply, it is at it.
    p.evaluate("() => petOff(false)")
    p.wait_for_function("() => scene?.name === 'busy'")
    p.evaluate("() => petActivity('')")
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize(("away", "back"), [("petQuiet(true)", "petQuiet(false)"), ("petOff(true)", "petOff(false)")])
def test_put_away_as_a_card_comes_its_window_is_the_figure_s_again(awake, browser, away, back):
    # Grown for a card that never shows, the window would take the presses beside the figure.
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420, before=f"""(() => {{ const api = window.pywebview.api;
      let once = true;
      window.pywebview.api = new Proxy({{}}, {{ get: (target, name) => (...args) => {{
        if (name === "drawn" && once) {{ once = false; {away}; }}
        return api[name](...args); }} }}); }})();""")
    p = page.page
    _drawn(p)
    _finds(page, FIND, FIND)
    p.evaluate("() => bringNews()")
    assert [call for call in page.calls() if call[0] == "card"][-1] == ["card", 0, 0, 0]
    assert p.evaluate("() => [cardBox.hidden, card.open, lift]") == [True, False, 0]
    p.evaluate(back)
    p.wait_for_function("() => !document.getElementById('pet').classList.contains('away')")
    p.evaluate("() => petBring()")
    p.locator("#card").get_by_text(FIND["title"]).wait_for()
    assert page.errors == [] and page.refused == []


def test_mibo_s_face_in_the_menu_is_the_one_the_app_shows(awake, browser):
    p = browser.open(awake).page
    # The app's own, larger and square, as mibo-face.png is kept; the menu cuts its circle.
    p.evaluate("""() => { const face = document.querySelector('.pa-face[data-figure="mibo"]').cloneNode(true);
      face.id = "large"; face.style.cssText = "position:fixed;inset:0 auto auto 0;width:128px;height:128px;border-radius:0;z-index:9999";
      document.body.append(face); }""")
    p.locator("#large img.ready").wait_for()
    p.wait_for_function("() => document.querySelector('#large img').complete")
    with (Image.open(io.BytesIO(p.locator("#large").screenshot())) as shown,
          Image.open(look.face(awake.home, "mibo")) as kept):
        middle = (16, 16, 112, 112)
        apart = ImageChops.difference(shown.convert("L").crop(middle),
                                      kept.convert("L").resize(shown.size, Image.Resampling.LANCZOS).crop(middle))
        assert ImageStat.Stat(apart).mean[0] < 6


@pytest.mark.parametrize("kind", ["remind", "task", "watch"])
def test_a_line_a_scheduled_task_says_stands_under_the_tasks_name(awake, browser, kind):
    page = _standing(browser, awake)
    p = page.page
    # As a due task leaves it for the pet (panels/schedule.py), taken over the route the pet asks.
    awake.workspace.schedule._tell("Time to leave for the shore. " * 6, {"title": "Shore", "kind": kind})
    p.evaluate("() => { petLook(); }")
    card = p.locator("#card.bubble")
    card.get_by_text("Shore", exact=True).wait_for()
    said = card.locator(".card-words")
    assert said.inner_text().startswith("Time to leave") and card.bounding_box()["width"] <= 300
    said.click()
    p.wait_for_function("() => window.__bridge.some((call) => call[0] === 'open_at')")
    assert ["open_at", "chat"] in page.calls()
    # A line of its own has no such name, and a long one takes five lines at most: the rest is in the chat.
    p.wait_for_function("() => !card.open")
    p.evaluate("() => card.say({ text: 'Low tide is at 06:12. '.repeat(40) })")
    p.locator("#card.bubble").wait_for()
    assert p.locator("#card .card-kind").count() == 0 and round(said.bounding_box()["height"]) == 5 * 20
    assert page.errors == [] and page.refused == []


def test_the_line_under_its_feet_names_the_step_and_its_stop_ends_the_turn(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    stopped = []
    p.on("request", lambda request: stopped.append(request.post_data_json) if "/api/chat/stop" in request.url else None)
    p.route("**/api/chat/doing", lambda route: route.fulfill(
        json={"busy": not stopped, "doing": {"tool": "search", "what": "tide tables " * 9}, "last": 0}))
    p.evaluate("() => petActivity('searching')")
    line = p.locator(".pet-line.on")
    line.wait_for()
    # Within the figure's width, however long what it works on is.
    assert line.bounding_box()["width"] <= 186
    assert line.locator(".act-live-head").inner_text() == p.evaluate("paI18n.words('activity').live.search")
    # The dial comes out over it as the pointer rests on the figure at work: neither gives way to the other.
    assert p.evaluate("() => scene.name") == "busy"
    figure = p.locator("#figure").bounding_box()
    p.mouse.move(figure["x"] + figure["width"] / 2, figure["y"] + figure["height"] / 2)
    p.locator("#quick.on").wait_for()
    assert line.is_visible()
    p.wait_for_function("() => pet.getAnimations().length === 0")
    dial = p.evaluate(PLACED, "#quick")
    assert dial["box"][3] < pet.PET_SIZE[1]
    line.locator(".line-stop").click()
    p.wait_for_function("() => !document.querySelector('.pet-line').classList.contains('on')")
    page.settle()
    assert stopped == [{"why": "stopped"}]
    p.wait_for_function("() => lift === 0")
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize("lang", langs.CODES)
def test_a_question_that_waits_is_told_with_its_mark_and_answered_only_in_the_chat(awake, browser, lang):
    page = browser.open(awake, "/pet", lang=lang, bridge=True, width=560, height=420)
    p = page.page
    _drawn(p)
    doing = [{"busy": True, "asked": True, "last": 0}]
    p.route("**/api/chat/doing", lambda route: route.fulfill(json=doing[0]))
    posted = []
    p.on("request", lambda request: posted.append(request.url) if request.method == "POST" else None)
    p.evaluate("""() => { const real = play; window.__played = []; play = (name, ...rest) => (__played.push(name), real(name, ...rest)); }""")
    p.evaluate("() => petActivity('thinking')")
    line = p.locator(".pet-line.on.asked")
    line.wait_for()
    head = line.locator(".act-live-head")
    assert head.inner_text() == p.evaluate("paI18n.words('petline').asked")
    # Its mark in every language, within the figure's width; and all of its words in Windows' own font, where the pet is.
    assert line.locator(".line-mark svg").is_visible() and line.bounding_box()["width"] <= 186
    cut = p.evaluate("""() => { const head = document.querySelector('.pet-line .act-live-head'), words = document.createRange();
      words.selectNodeContents(head);
      return words.getBoundingClientRect().width - head.getBoundingClientRect().width; }""")
    assert cut <= 0.01 or sys.platform != "win32"
    p.wait_for_function("() => window.__played.includes('wave')")
    # Nothing is answered or stopped from here: the one press opens the chat, where the question is.
    assert [button.get_attribute("class") for button in line.locator("button:visible").all()] == ["line-open"]
    line.locator(".line-open").click()
    assert ["chat", "show"] in page.calls() and posted == []
    # Answered there, the line is a step's again.
    doing[0] = {"busy": True, "doing": {"tool": "read", "what": "tides"}, "last": 0}
    p.locator(".pet-line.on:not(.asked) .act-live-icon").wait_for()
    assert p.locator(".line-mark, .line-to").count() == 0
    assert page.errors == [] and page.refused == []


def test_a_recommendation_asked_for_where_no_card_can_show_is_brought_into_the_chat(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    asked = []
    p.route("**/api/feed/next*", lambda route: (asked.append(route.request.url), route.fulfill(json={"item": FIND})))
    opened = lambda: page.calls().count(["open_at", "find"])  # noqa: E731
    # Over the app window; tucked at a side of the screen; a reply on its way.
    for n, (into, out) in enumerate((("petPose('peek')", "petPose('standing')"),
                                     ("pet.dataset.edge = 'right'", "delete pet.dataset.edge"),
                                     ("activity = 'thinking'", "activity = ''")), 1):
        p.evaluate(f"async () => {{ {into}; await petBring(); }}")
        assert opened() == n and asked == [], into
        p.evaluate(f"() => {{ {out}; }}")
    p.evaluate("() => petBring()")
    p.locator("#card .card-title").wait_for()
    assert opened() == 3 and len(asked) == 1
    assert page.errors == [] and page.refused == []


def test_a_recommendation_asked_for_with_one_out_puts_the_next_in_its_place(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    told = _finds(page, FIND, {**FIND, "id": "tide-2", "title": "Where the crabs go"})
    p.evaluate("() => petBring()")
    p.locator("#card").get_by_text(FIND["title"]).wait_for()
    p.evaluate("() => petBring()")
    p.locator("#card").get_by_text("Where the crabs go").wait_for()
    assert [row["id"] for row in told if row.get("action") == "end"] == ["tide"]
    # None left: it shakes its head and says so in words.
    p.evaluate("""() => { const real = play; window.__played = []; play = (name, ...rest) => (__played.push(name), real(name, ...rest)); }""")
    p.evaluate("() => petBring()")
    p.locator("#card .card-one").get_by_text(i18n.t("plus.noFind", "en")).wait_for()
    assert "shakeHead" in p.evaluate("window.__played")
    assert page.errors == [] and page.refused == []


def test_a_find_the_pet_was_called_away_from_is_brought_the_next_time(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    _finds(page, FIND, FIND)
    # The app window comes up while the card is on its way: the pet goes with it, and nothing was shown.
    p.evaluate("() => { const real = card.show; card.show = () => (card.show = real, Promise.resolve(false)); }")
    p.evaluate("() => bringNews()")
    assert p.evaluate("() => card.open") is False
    p.evaluate("() => petBring()")
    p.locator("#card").get_by_text(FIND["title"]).wait_for()
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize("lang", ["en", "de"])
def test_the_character_s_own_lines_are_turned_off_from_the_first_and_that_is_taken_back(awake, browser, lang):
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420, lang=lang)
    p, words = page.page, i18n.words("card", lang)
    _drawn(p)
    on = lambda: awake.get("/api/remarks/settings").json()["on"]  # noqa: E731
    p.route("**/api/remark/next", lambda route: route.fulfill(json={"wait": False, "remark": {
        "id": "1", "text": "Still at it, I see.", "activity": "coding", "at": int(NOON)}}))
    p.evaluate("() => { petLook(); }")
    bubble = p.locator("#card.bubble")
    bubble.wait_for()
    bubble.get_by_role("button", name=words["mute"]).click()
    p.locator("#card").get_by_text(words["muted"]).wait_for()
    _still(p)
    # The words are whole on the surface.
    assert p.evaluate("() => cardBox.scrollWidth <= cardBox.clientWidth") and not on()
    p.get_by_role("button", name=words["undo"]).click()
    p.wait_for_function("() => cardBox.hidden && !card.open")
    assert on() and page.missing_words(lang) == []
    # A reminder and a reply say nothing of the kind: they were asked for.
    for asked_for in ({"text": "Time to leave.", "kind": "remind"}, {"text": "Done.", "reply": True}):
        p.evaluate("(remark) => card.say(remark)", asked_for)
        bubble.wait_for()
        assert bubble.locator(".card-mute").count() == 0
        p.evaluate("() => card.close('seen')")
        p.wait_for_function("() => cardBox.hidden && !card.open")
    assert page.errors == [] and page.refused == []


def test_not_to_be_disturbed_is_told_to_its_window_and_ends_by_itself(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    p.clock.install()
    p.evaluate("() => petSnooze(true)")
    assert [call for call in page.calls() if call[0] == "snooze"] == [["snooze", 3_600_000]]
    p.clock.run_for(3_600_000)
    assert page.calls().count(["snooze", 0]) == 1 and p.evaluate("() => petSnoozed()") is False
    assert page.errors == [] and page.refused == []


def test_the_window_asked_to_find_gets_one_as_the_plus_menu_does(awake, browser):
    found, sent = [], ["find"]

    def answers(p) -> None:
        p.route("**/api/compose/recommend", lambda route: (found.append(1), route.fulfill(json={"count": 1})))
        p.route("**/api/window", lambda route: route.fulfill(json={
            "frameless": False, "maximized": False, "front": True, "figure": "mibo", "goto": sent.pop() if sent else ""})
            if route.request.method == "GET" else route.fallback())
    page = browser.open(awake, first=answers)
    p = page.page
    until(lambda: (page.settle(), found)[1], what="the recommendation asked for")
    assert found == [1] and p.locator("#chat-view").is_visible()
    assert page.errors == []


def test_with_animations_off_it_stays_in_place_and_only_blinks_nods_and_looks(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    p = page.page
    p.wait_for_function("() => document.getElementById('figure').dataset.figure")
    picks = """() => { const seen = new Set();
      for (const kind of ["mibo", "painted", "whole"]) for (let i = 0; i < 400; i += 1) {
        const real = rig.kind; rig.kind = kind; stretchedOn = ""; seen.add(idlePick()); rig.kind = real; }
      for (const name of Object.keys(calmer(IDLE.peek))) seen.add(name);
      return [...seen].sort(); }"""
    assert {"walk", "hop", "peekDuck"} <= set(p.evaluate(picks))
    p.emulate_media(reduced_motion="reduce")
    assert p.evaluate(picks) == ["breathe", "doubleBlink", "lookAround", "nod", "tiltHead"]
    # Brought back to the ground it is simply there, and a card has it at its place at once.
    p.evaluate("() => { liveOff(); window.__played = []; play = async (name) => { __played.push(name); }; petPose('peek'); petPose('standing'); }")
    p.wait_for_function("() => !pet.classList.contains('rise')")
    assert p.evaluate("() => window.__played") == []
    _finds(page, FIND)
    p.evaluate("() => { window.__moved = 0; const real = pet.animate; pet.animate = (...how) => (__moved += 1, real.apply(pet, how)); }")
    p.evaluate("() => petBring()")
    p.locator("#card .card-title").wait_for()
    p.wait_for_function("() => lift > 0")
    assert p.evaluate("() => [window.__moved, raised() === lift]") == [0, True]
    assert page.errors == [] and page.refused == []


def test_the_page_tells_its_window_the_scale_it_is_drawn_at(awake, browser):
    page = _standing(browser, awake)
    assert [call for call in page.calls() if call[0] == "scaled"] == [["scaled", 1]]
    session = page.context.new_cdp_session(page.page)
    # The person's text size goes to 125 %: the same window holds fewer of the page's px.
    session.send("Emulation.setDeviceMetricsOverride", {"width": 448, "height": 336, "deviceScaleFactor": 1.25, "mobile": False})
    page.page.wait_for_function("() => window.__bridge.filter((call) => call[0] === 'scaled').length > 1")
    # A window that only grows says nothing more.
    session.send("Emulation.setDeviceMetricsOverride", {"width": 520, "height": 336, "deviceScaleFactor": 1.25, "mobile": False})
    page.page.wait_for_function("() => innerWidth === 520")
    assert [call for call in page.calls() if call[0] == "scaled"] == [["scaled", 1], ["scaled", 1.25]]


# What its window holds as its page loads: every window's page loads anew in another language (i18n.js).
WHERE = """() => { const body = figureBox.querySelector('.figure').getBoundingClientRect();
  return { pose, peek: pet.classList.contains('peek'), away: pet.classList.contains('away'), hushed, off: 'off' in pet.dataset,
    top: body.top, eyes: figureBox.querySelector('.eyes').getBoundingClientRect().bottom, high: innerHeight }; }"""


def test_a_page_loaded_anew_over_the_app_window_peeks_from_above_its_head_to_under_its_eyes(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=pet.PET_SIZE[0], height=pet.PEEK_HEAD,
                        before="window.__state = { pose: 'peek', quiet: false, off: false };")
    p = page.page
    p.wait_for_function("() => document.getElementById('figure').dataset.figure")
    p.wait_for_function("() => document.getAnimations().every((motion) => motion.playState !== 'running')")
    seen = p.evaluate(WHERE)
    # Standing in the strip, the figure would show from its eyes to its feet.
    assert seen["pose"] == "peek" and seen["peek"] and not seen["away"], seen
    assert 0 <= seen["top"] <= p.evaluate("PEEK_ROOM") + 1 and seen["eyes"] < seen["high"], seen
    assert page.errors == []


@pytest.mark.parametrize(("state", "held"), [({"pose": "standing", "quiet": True, "off": False}, "hushed && pet.classList.contains('away')"),
                                             ({"pose": "standing", "quiet": False, "off": True}, "'off' in pet.dataset")])
def test_a_page_loaded_anew_while_put_away_or_turned_off_stays_so(awake, browser, state, held):
    page = browser.open(awake, "/pet", bridge=True, width=pet.PET_SIZE[0], height=pet.PET_SIZE[1],
                        before=f"window.__state = {json.dumps(state)};")
    page.page.wait_for_function(f"() => {held}", timeout=10000)
    assert page.errors == []


def test_where_its_window_says_the_figure_is_while_the_page_asks_holds(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=pet.PET_SIZE[0], height=pet.PEEK_HEAD,
                        before="window.__state = new Promise((resolve) => (window.__answer = resolve));")
    p = page.page
    p.wait_for_function("() => window.__bridge.some(([name]) => name === 'state')")
    p.evaluate("() => { petPose('peek'); __answer({ pose: 'standing', quiet: false, off: false }); }")
    p.wait_for_function("() => document.getElementById('figure').dataset.figure")
    p.wait_for_function("() => document.getAnimations().every((motion) => motion.playState !== 'running')")
    assert p.evaluate("[pose, pet.classList.contains('peek')]") == ["peek", True]


def test_put_away_while_the_page_asks_it_still_hears_where_the_figure_is(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=pet.PET_SIZE[0], height=pet.PEEK_HEAD,
                        before="window.__state = new Promise((resolve) => (window.__answer = resolve));")
    p = page.page
    p.wait_for_function("() => window.__bridge.some(([name]) => name === 'state')")
    # Work on the screen begins, and the figure is turned on, as the page loads: hushed and on, it must still know it peeks,
    # to come back over the window so.
    p.evaluate("() => { petQuiet(true); petOff(false); __answer({ pose: 'peek', quiet: false, off: true }); }")
    p.wait_for_function("() => pose === 'peek'", timeout=10000)
    assert p.evaluate("[hushed, pet.classList.contains('peek'), 'off' in pet.dataset]") == [True, True, False]
    assert page.errors == []


@pytest.mark.parametrize("figure", ["mibo", "bailong", "dafeiyu", "daxiaojie", "wick"])
def test_each_figure_is_measured_to_its_head_and_its_soles(awake, browser, figure):
    if figure == "wick":
        # A pack with one picture and no poses.
        wick = Path(__file__).resolve().parents[3] / "docs" / "character-kit" / "example" / "wick"
        found = packs.ready(market.zip_of("wick", {path.name: path.read_bytes() for path in wick.iterdir()}))
        characters.keep(awake.home, "wick", found.files, "wick.zip")
    elif figure != "mibo":
        made.pack(awake.home, figure)
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420, before=f"window.__figure = {figure!r};")
    p = page.page
    p.wait_for_function("(key) => document.getElementById('figure').dataset.figure === key", arg=figure)
    p.evaluate("() => liveOff()")
    p.wait_for_function("() => document.getAnimations().every((motion) => motion.playState !== 'running')")
    head, soles = p.evaluate("[rig.head, rig.soles]")
    with Image.open(io.BytesIO(p.screenshot(omit_background=True))) as shot:
        alpha = shot.convert("RGBA").getchannel("A").crop((360, 206, 560, 420))
        rows = [max(alpha.crop((0, y, 200, y + 1)).tobytes()) for y in range(214)]
    solid = [y for y, most in enumerate(rows) if most > 160]
    # As it is drawn, not a number for one of them typed in.
    assert abs(solid[0] - head) <= 1.5 and abs(solid[-1] + 1 - soles) <= 1.5


@pytest.mark.parametrize("lang", ["zh", "de", "ru"])
def test_the_small_chat_opens_with_the_box_where_it_stays_and_three_things_to_ask_for_over_it(awake, model, browser, lang):
    # As big as window/petchat.py opens it.
    page = browser.open(awake, "/compact", lang=lang, bridge=True, width=petchat.SIZE[0], height=petchat.SIZE[1])
    p = page.page
    p.locator(".chat-empty .chat-idea").nth(2).wait_for()
    edges = """(selector) => { const r = document.querySelector(selector).getBoundingClientRect();
      return [r.left, r.top, r.right, r.bottom].map(Math.round); }"""
    box, ideas, hello = (p.evaluate(edges, name) for name in (".chat-composer", ".chat-ideas", ".chat-hello h1"))
    # The character stands beside the window. The box is in sight, whatever is above it, and in Windows' own fonts,
    # where the pet is, all of it is at once.
    assert p.locator(".chat-figure").is_hidden()
    assert petchat.SIZE[1] > box[3] and ideas[1] > hello[3] > hello[1] > 40
    over = p.evaluate("() => { const e = document.querySelector('.chat-empty'); return e.scrollHeight - e.clientHeight; }")
    assert (over <= 0 and box[1] > ideas[3]) or sys.platform != "win32"
    # A hint of two lines is read whole.
    lines = p.evaluate("""() => { const input = document.querySelector(".chat-input"), before = input.clientHeight;
      input.placeholder = "word ".repeat(16);
      return [input.clientHeight > before, input.scrollHeight - input.clientHeight]; }""")
    assert lines == [True, 0]
    # The first message moves nothing: the box is where it was.
    model.script(text("Low tide is at 06:12."))
    page.type("When is low tide?")
    p.locator(".ai").get_by_text("Low tide is at 06:12.").wait_for()
    page.settle()
    assert p.evaluate(edges, ".chat-dock .chat-composer") == box
    assert page.errors == [] and page.refused == []


# The page's own clock for the walk, stepped by the test: performance.now and requestAnimationFrame answer to
# `__tick(ms)`, and the window is where the page last placed it.
CLOCK = """
(() => {
  let now = 1000;
  let queue = [];
  performance.now = () => now;
  window.requestAnimationFrame = (frame) => queue.push(frame);
  window.__tick = (ms) => {
    now += ms;
    const due = queue;
    queue = [];
    due.forEach((frame) => frame(now));
  };
  let x = 0;
  Object.defineProperty(window, "screenX", { get: () => x });
  const api = window.pywebview.api;
  window.pywebview.api = new Proxy({}, {
    get: (target, name) => (name === "place" ? (at, from) => ((x = at), api.place(at, from)) : api[name]),
  });
})();
"""
# Where each foot's pivot (pet.css) is on the screen, and which foot is down while the other swings.
FEET = """() => {
  const at = (el, x) => new DOMPoint(x, 450).matrixTransform(el.getScreenCTM()).x + screenX;
  return {L: at(rig.parts.footL, 158), R: at(rig.parts.footR, 222), down: going?.phase === 'go' && !going.closing
          ? `${going.step}${going.swing === 'L' ? 'R' : 'L'}` : null};
}"""


def test_mibo_walking_keeps_the_foot_it_stands_on_still_and_comes_to_rest_facing_the_person(awake, browser):
    page = browser.open(awake, "/pet", bridge=True, width=200, height=326)
    page.context.add_init_script(CLOCK)
    # Reloaded without the harness's settle, which reads the clock held here. The waits below look again on a
    # timer: the frames they would wait on by default are held too.
    page.page.reload()
    page.page.wait_for_function("() => document.getElementById('figure').dataset.figure && rig?.kind === 'mibo'",
                                polling=50)
    # Nothing of its own while it walks: no blink, no idle clip.
    page.page.evaluate("() => { window.idleLater = window.blinkLater = () => {}; liveOff(); }")
    page.page.wait_for_function("() => !scene && document.getAnimations().every((motion) => motion.playState !== 'running')",
                                polling=50)
    page.page.evaluate("() => { window.__walked = false; play('walk', 1600).then(() => (window.__walked = true)); }")
    page.page.wait_for_function("() => going", polling=50)
    held: dict[str, list[float]] = {}
    for _ in range(600):
        page.page.evaluate("() => __tick(1000 / 60)")
        feet = page.page.evaluate(FEET)
        if feet["down"]:
            held.setdefault(feet["down"], []).append(feet[feet["down"][-1]])
        if page.page.evaluate("() => window.__walked"):
            break
    assert page.page.evaluate("() => window.__walked")
    assert len(held) >= 3 and max(max(xs) - min(xs) for xs in held.values()) < 0.05
    assert [call[0] for call in page.calls() if call[0] in ("place", "rest")][-1] == "rest"
    parts = page.page.evaluate("() => Object.entries(rig.parts).filter(([, el]) => el?.style.transform).map(([n]) => n)")
    assert parts == [] and not page.page.evaluate("() => document.getElementById('pet').classList.contains('left')")
    assert page.errors == [] and page.refused == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_pet_s_smallest_buttons_take_a_press_from_24_pixels(awake, browser, scheme):
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    page.page.emulate_media(color_scheme=scheme)
    sizes = page.page.evaluate("""() => {
      const box = document.querySelector(".pet").appendChild(document.createElement("div"));
      const seen = {};
      for (const [holder, name] of [["pet-line on", "line-stop"], ["card bubble", "card-close"], ["card", "card-close"],
                                    ["", "kept-mark"]]) {
        const parent = box.appendChild(document.createElement("div"));
        parent.className = holder;
        const button = parent.appendChild(document.createElement("button"));
        button.className = name;
        const reach = getComputedStyle(button);
        seen[`${holder} ${name}`] = Math.min(parseFloat(reach.width), parseFloat(reach.height));
      }
      return seen; }""")
    assert len(sizes) == 4 and {name: size for name, size in sizes.items() if not size >= 24} == {}
    assert page.errors == []
