"""The pet's page (pet.html and its scripts) with a stand-in for its window's bridge: the dial's buttons sit wholly
inside the part of the window that takes the pointer and answer a press, and a find the pet brings shows on its
card, where a like reaches the server; finds kept for the person are a still mark beside it and no card, until the
mark is pressed."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone

import pytest
from harness.clock import Clock
from harness.model import text
from harness.page import measured
from harness.reader import FindReader

from mibo.feed import profile
from mibo.feed import reactions as feed
from mibo.panels.feedpage import Feed
from mibo.recall import chatlog, person
from mibo.store import situation
from mibo.store.library import KEPT, Item, Library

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
    # The buttons grow as they come out (petux.css): measured once they are at their full size.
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
    assert len(buttons) == 6
    outside = [b["name"] for b in buttons
               if b["box"][0] < x or b["box"][1] < y or b["box"][0] + b["box"][2] > x + wide or b["box"][1] + b["box"][3] > y + high]
    assert outside == [] and all(b["hit"] for b in buttons)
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
    box = page.page.evaluate("() => petUx.boxOf(document.getElementById('kept'), 11)")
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
    card.get_by_text("暂无更多内容").wait_for()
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
    shut = box.locator(".box-shut")
    assert shut.get_attribute("aria-label") == shut.get_attribute("title") == words["shut"]
    assert p.evaluate("() => { const s = document.querySelector('#card .box-shut svg'); "
                      "return [s.getAttribute('class'), [...s.children].map((c) => c.getAttribute('d'))]; }") == [
        None, ["M18 6 6 18M6 6l12 12"]]
    box.locator(".box-act").first.click()
    (take,) = [call for call in page.calls() if call[:2] == ["chat", "take"]]
    assert take[2]["files"] == [{"kind": "file", "name": "notes.md", "type": "text/markdown",
                                 "data": base64.b64encode(b"# Tide\n").decode()}]
    # A kind the chat cannot carry is said so, and nothing goes.
    p.evaluate(DROP, [["setup.exe", "MZ", "application/octet-stream"]])
    p.locator("#card .box-text").get_by_text(words["cannot"]).wait_for()
    assert len([call for call in page.calls() if call[:2] == ["chat", "take"]]) == 1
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
    p.locator("#card .box-text").get_by_text(words["tooBig"]).wait_for()
    assert len([call for call in page.calls() if call[:2] == ["chat", "take"]]) == 1
    assert page.errors == [] and page.refused == []


def test_the_line_over_its_head_says_a_question_waits_and_its_stop_ends_the_turn(awake, browser):
    page = _standing(browser, awake)
    p = page.page
    p.route("**/api/chat/doing", lambda route: route.fulfill(json={"busy": True, "asked": True}))
    stopped = []
    p.on("request", lambda request: stopped.append(request.post_data_json) if "/api/chat/stop" in request.url else None)
    p.evaluate("() => petActivity('thinking')")
    line = p.locator(".pet-line.on")
    line.wait_for()
    asked = p.evaluate("paI18n.words('petline').asked")
    assert line.locator(".doing .act-live-head").inner_text() == asked
    line.locator(".line-stop").click()
    p.wait_for_function("() => !document.querySelector('.pet-line').classList.contains('on')")
    page.settle()
    assert stopped == [{"why": "stopped"}]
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
    page = browser.open(awake, "/pet", bridge=True, width=200, height=278)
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
def test_the_pet_s_smallest_buttons_take_a_press_from_24_pixels_and_read_as_the_app_s_quiet_text(awake, browser, scheme):
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    page.page.emulate_media(color_scheme=scheme)
    drawn = page.page.evaluate("""() => {
      const box = document.querySelector(".pet").appendChild(document.createElement("div"));
      const quiet = getComputedStyle(document.documentElement).getPropertyValue("--pa-faint");
      box.style.color = quiet;
      const seen = {};
      for (const [holder, name] of [["pet-line", "line-stop"], ["card", "card-why"], ["card bubble", "card-close"], ["", "kept-mark"]]) {
        const parent = box.appendChild(document.createElement("div"));
        parent.className = holder;
        const button = parent.appendChild(document.createElement("button"));
        button.className = name;
        button.textContent = name === "card-why" ? "Because you read about tides" : "";
        const reach = getComputedStyle(button, "::after");
        seen[name] = [parseFloat(reach.width) >= 24 && parseFloat(reach.height) >= 24, getComputedStyle(button).position !== "static",
                      getComputedStyle(button).color === getComputedStyle(box).color];
      }
      return seen; }""")
    assert drawn == {"line-stop": [True, True, True], "card-why": [True, True, False], "card-close": [True, True, True],
                     "kept-mark": [True, True, False]}
    assert page.errors == []
