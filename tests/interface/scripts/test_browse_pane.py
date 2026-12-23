"""The browser pane's own controls (browse.js and the scripts it mounts), their marks and their requests."""
from __future__ import annotations

import json

import pytest
from harness.app import TOKEN
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser

OPEN = "paBrowse({ open: true, url: 'https://example.org/', title: 'Example' })"
FOCUSED = "() => document.activeElement?.dataset.act || document.activeElement?.className"


def _pane(app, browser, width=1200):
    """The app's page as its own window has it (its window's key kept), the pane open on a page."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, width=width)
    page.page.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    page.reload()
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    # In front before the page opens over the chat, as when the person opens one from it.
    page.in_front()
    page.page.evaluate(OPEN)
    page.page.locator("section.browse").wait_for(state="visible")
    return page


def _asked(p, path):
    """The requests the page makes under /api/`path`, as (method, url, headers, body), as they go."""
    seen = []
    p.on("request", lambda request: seen.append((request.method, request.url, request.headers, request.post_data))
         if f"/api/{path}" in request.url else None)
    return seen


def test_the_arrow_keys_walk_the_menu_from_end_to_end_and_escape_gives_the_focus_back_to_its_button(app, browser):
    page = _pane(app, browser)
    p = page.page
    p.locator(".browse-more").click()
    p.locator(".browse-menu:not([hidden])").wait_for()
    shown = p.evaluate("[...document.querySelectorAll('.browse-menu button:not(:disabled)')].map((b) => b.dataset.act)")
    assert p.evaluate(FOCUSED) == shown[0], "the menu opens on its first button"
    p.keyboard.press("ArrowUp")
    assert p.evaluate(FOCUSED) == shown[-1], "up from the first goes round to the last"
    p.keyboard.press("ArrowDown")
    assert p.evaluate(FOCUSED) == shown[0], "down from the last goes round to the first"
    p.keyboard.press("ArrowDown")
    assert p.evaluate(FOCUSED) == shown[1]
    p.keyboard.press("Escape")
    assert p.locator(".browse-menu").is_hidden()
    assert p.evaluate("document.activeElement === document.querySelector('.browse-more')")
    assert page.errors == []


def test_every_request_of_the_pane_carries_the_token_and_the_window_s_key(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    p.evaluate("sessionStorage.setItem('mibo-frame', 'stand-in')")
    seen = _asked(p, "browser/")
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    p.evaluate(OPEN)
    p.locator("section.browse").wait_for(state="visible")
    # The suggestions are asked for as the person types in the address.
    p.locator(".browse-address").focus()
    with p.expect_request(lambda request: "/api/browser/suggest" in request.url):
        p.locator(".browse-address").fill("tide")
    asked = {(method, url.split("/api/")[1].split("?")[0]) for method, url, _, _ in seen}
    assert {("GET", "browser/acting"), ("GET", "browser/suggest"), ("POST", "browser/do")} <= asked, asked
    keys = {(h.get("x-mibo-setup-token"), h.get("x-mibo-window"), h.get("content-type")) for _, _, h, _ in seen}
    assert keys == {(TOKEN, "stand-in", "application/json")}
    assert page.errors == []


TABS = """paBrowse({ open: true, url: 'https://example.org/', title: 'Example', tab: 2, tabs: [
  { id: 1, url: 'https://www.shore.example/a', title: '' },
  { id: 2, url: 'https://example.org/', title: 'Example' },
  { id: 3, url: '', title: '', private: true },
], prompt: { kind: 'permission', what: ['camera'], host: 'shore.example', id: 2 } })"""
# Each mark as drawn: the classes of the svg (null for none) and how many shapes it holds.
MARK = "(sel) => [...document.querySelectorAll(sel)].map((s) => [s.getAttribute('class'), s.children.length])"


def test_the_tabs_and_a_site_s_question_draw_their_marks_and_answer_a_press(app, browser):
    page = _pane(app, browser)
    p = page.page
    done = _asked(p, "browser/do")
    p.evaluate(TABS)
    words = p.evaluate("paI18n.words('browse')")
    # A tab behind is its site's mark, its initial until an icon comes, the www. left off; the private one is the struck
    # eye. The one in front has its mark too.
    assert p.locator(".browse-tabs-side .browse-tab-go").all_inner_texts() == ["S", ""]
    assert p.evaluate(MARK, ".browse-tab.private .browse-tab-go svg") == [[None, 3]]
    assert p.locator(".browse-field .browse-site").inner_text() == "E"
    assert p.evaluate(MARK, ".browse-tab-x svg") == [[None, 1]] * 3
    assert [x.get_attribute("aria-label") for x in p.locator(".browse-tab-x").all()] == [words["closeTab"]] * 3
    # The site's question: its icon in the app's icon style, and one press answers it.
    strip = p.locator(".browse-prompt")
    strip.wait_for()
    assert p.evaluate(MARK, ".browse-prompt .browse-ask-icon svg") == [["i", 2]]
    assert [b.get_attribute("data-act") for b in strip.locator("button").all()] == ["no", "always", "once"]
    # In a row of its own over the page: nothing of the site is covered.
    asks, area = (p.locator(one).bounding_box() for one in (".browse-prompt", ".browse-area"))
    assert asks["y"] + asks["height"] <= area["y"] + 1
    # Its words and its buttons stand on one line.
    assert p.evaluate("""() => { const [words, once] = ['.browse-strip-words', '[data-act=once]'].map((s) => {
      const box = document.querySelector(`.browse-prompt ${s}`).getBoundingClientRect(); return box.top + box.bottom; });
      return Math.abs(words - once) <= 2; }""")
    strip.locator("button[data-act='once']").click()
    p.wait_for_function("() => [...document.querySelectorAll('.browse-prompt button')].every((b) => b.disabled)")
    page.settle()
    assert any(body == '{"action":"allow_once","tab":2}' for _, _, _, body in done), done
    assert page.errors == []


RUN = """paBrowse({ operating: { task: 'sign in', steps: [
  { text: 'Opened the page', state: 'done' },
  { text: 'Pressed Sign in', state: 'failed', why: 'Not found' },
], card: { id: 'c1', kind: 'auto_sign_in', site: 'shore.example' } } })"""


def test_the_run_s_sign_in_card_says_when_its_answer_did_not_reach_the_run(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.route("**/api/signins/card", lambda route: route.fulfill(json={"ok": False}))
    p.evaluate(RUN)
    card = p.locator(".browse-run .browse-ask")
    card.wait_for()
    # Each step's mark, drawn bare.
    assert p.evaluate(MARK, ".browse-step .browse-step-mark svg") == [[None, 1], [None, 1]]
    card.locator("button").first.click()
    gone = p.evaluate("paI18n.words('browse').col.signin.gone")
    card.locator(".browse-ask-told").get_by_text(gone).wait_for()
    # Its buttons, which can do nothing more, leave with the line, and the keys are in the message box.
    assert all(b.is_disabled() for b in card.locator(".browse-ask-buttons button").all())
    assert card.locator("button:visible").count() == 0
    assert p.evaluate("() => document.activeElement.matches('.chat-input')")
    assert page.errors == []


def test_the_zoom_tag_shows_as_the_zoom_changes_and_hides_once_it_has_stopped_changing(app, browser):
    page = _pane(app, browser)
    p = page.page
    # Stopped before the first zoom: an installed clock otherwise moves on with real time.
    p.clock.install()
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    tag = p.locator(".browse-zoom")
    p.evaluate("paBrowse({ zoom: 110, zoom_show: true })")
    assert tag.is_visible() and tag.inner_text() == "110%"
    p.clock.run_for(1000)
    p.evaluate("paBrowse({ zoom: 120, zoom_show: true })")
    p.clock.run_for(1499)
    assert tag.is_visible() and tag.inner_text() == "120%"
    p.clock.run_for(1)
    assert tag.is_hidden()
    assert page.errors == []


CHIP = "() => [...document.querySelector('.browse-return').children].map((n) => n.className)"


def test_the_return_chip_draws_the_page_and_its_sound_and_its_presses_carry_the_token_and_the_window_s_key(
        app, browser):
    page = _pane(app, browser)
    p = page.page
    words = p.evaluate("paI18n.words('browse')")
    # Minimized while the page is muted: the page goes on behind the chip.
    p.evaluate("paBrowse({ hidden: true, sound: false, muted: true })")
    p.locator(".browse-return").wait_for()
    # In the title bar: it covers nothing of the chat.
    chip, bar = (p.locator(one).bounding_box() for one in (".browse-return", "#titlebar"))
    assert bar["y"] <= chip["y"] and chip["y"] + chip["height"] <= bar["y"] + bar["height"]
    assert p.evaluate(CHIP) == ["browse-btn browse-sound", "browse-return-go", "browse-btn browse-return-close"]
    go = p.locator(".browse-return-go")
    assert go.evaluate("(n) => [...n.children].map((c) => c.tagName.toLowerCase())") == ["span", "span"]
    assert go.locator("span").last.inner_text() == "Example" and go.get_attribute("title") == f"{words['return']}\nhttps://example.org/"
    mute = p.locator(".browse-return .browse-sound")
    assert mute.get_attribute("aria-pressed") == "true"
    assert mute.get_attribute("aria-label") == mute.get_attribute("title") == words["unmute"]
    assert p.evaluate(MARK, ".browse-return .browse-sound svg") == [[None, 2]]
    close = p.locator(".browse-return-close")
    assert close.get_attribute("aria-label") == words["close"]
    done = _asked(p, "browser/do")
    with p.expect_request(lambda request: "/api/browser/do" in request.url):
        mute.click()
    with p.expect_request(lambda request: "/api/browser/do" in request.url):
        close.click()
    assert p.locator(".browse-return").is_hidden()
    assert [(method, url.split("/api/")[1], body) for method, url, _, body in done] == [
        ("POST", "browser/do", '{"action":"mute"}'), ("POST", "browser/do", '{"action":"close"}')]
    keys = {(h.get("x-mibo-setup-token"), h.get("x-mibo-window"), h.get("content-type")) for _, _, h, _ in done}
    assert keys == {(TOKEN, "stand-in", "application/json")}
    assert page.errors == []


WORKING = """paBrowse({ operating: { task: 'read', steps: [{ text: 'Opened the page', state: 'doing' }] } })"""
# What window/browser.py tells at every load, title and sound of the page.
TOLD = """paBrowse({ url: 'https://example.org/next', title: 'Next', back: true, forward: false, private: false,
  loading: true, sound: true, muted: false,
  operating: { task: 'read', steps: [{ text: 'Opened the page', state: 'done' }, { text: 'Reading', state: 'doing' }] } })"""


@pytest.mark.parametrize("button, action", [(".browse-run-actions [data-act=stop]", "op_stop"),
                                            (".browse-run-actions [data-act=take]", "op_take"),
                                            (".browse-bar .browse-close", "close")])
def test_a_press_the_page_is_told_something_under_still_presses(app, model, browser, button, action):
    page = _pane(app, browser, width=1800)
    p = page.page
    # A chat with words in it: its box stands at the foot, where a step more leaves the buttons.
    model.script(say("Opening it."))
    page.type("Read this page")
    p.get_by_text("Opening it.").wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    p.evaluate(WORKING)
    done = _asked(p, "browser/do")
    at = p.locator(button).bounding_box()
    p.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
    p.mouse.down()
    p.evaluate(TOLD)
    p.mouse.up()
    page.settle()
    assert f'{{"action":"{action}"}}' in [body for _, _, _, body in done]
    assert page.errors == []



def test_a_press_on_a_tab_behind_counts_though_the_page_in_front_goes_on_under_it(app, browser):
    page = _pane(app, browser)
    p = page.page
    p.evaluate(TABS)
    done = _asked(p, "browser/do")
    at = p.locator(".browse-tabs-side .browse-tab-go").first.bounding_box()
    p.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
    p.mouse.down()
    # The page in front says something of itself; the tabs are as they were.
    p.evaluate(TABS.replace("open: true, ", "back: true, sound: true, muted: false, "))
    p.mouse.up()
    page.settle()
    assert '{"action":"tab_select","tab":1}' in [body for _, _, _, body in done]
    # A tab whose title came is drawn with it.
    p.evaluate(TABS.replace("title: '' },\n  { id: 2", "title: 'Shore' },\n  { id: 2"))
    assert p.locator(".browse-tabs-side .browse-tab-go").first.get_attribute("aria-label") == "Shore"
    assert page.errors == []


def test_the_mode_s_list_keeps_its_place_as_the_page_goes_on_and_the_chip_keeps_the_focus(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.evaluate(WORKING)
    mode = p.locator(".browse-mode")
    mode.focus()
    mode.evaluate("(node) => { window.moved = 0; new MutationObserver((all) => { for (const one of all)"
                  " if ([...one.removedNodes].includes(node)) window.moved += 1; })"
                  ".observe(node.parentElement, { childList: true }); }")
    p.evaluate(TOLD)
    p.locator(".browse-context-chip").get_by_text("Next", exact=True).wait_for()
    assert p.evaluate("[window.moved, document.activeElement.className]") == [0, "pa-select browse-mode"]
    p.locator(".browse-context-x").click()
    assert "browse-context-add" in p.evaluate(FOCUSED)
    p.locator(".browse-context-add").click()
    assert "browse-context-x" in p.evaluate(FOCUSED)
    assert page.errors == []


STRIP = r"""() => { const box = document.querySelector('.browse-run-strip'); if (box.hidden) return null;
  const said = (name) => box.querySelector(`.browse-strip-${name}`).textContent;
  return { yours: document.querySelector('.browse').classList.contains('op-yours'), lead: said('lead'), line: said('line'),
    acts: [...box.querySelectorAll('button')].map((b) => [b.dataset.act, (/pa-btn-(\w+)/).exec(b.className)[1]]) }; }"""


def _op(**more) -> str:
    """What window/browser.py tells of a run with one step under way."""
    run = {"task": "read", "held": "", "end": "", "why": "", "note": "", "card": None, "wait": None,
           "steps": [{"text": "Click “Next”", "state": "doing", "note": "Find the table"}], **more}
    return f"paBrowse({{ operating: {json.dumps(run)} }})"


WAIT = {"wall": "sign_in", "site": "shore.example", "to": "", "say": "shore.example wants an account.", "go": "Sign in",
        "pass": "Skip"}
ASKED = {"id": "c1", "kind": "order"}
AUTO = {"id": "a", "kind": "auto_sign_in", "site": "shore.example"}


def test_the_strip_over_the_page_says_whose_turn_it_is_and_offers_one_thing_to_press_first(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    col = p.evaluate("paI18n.words('browse').col")
    name = p.evaluate("paShown.name()")
    stop, take, end = ["stop", "secondary"], ["take", "ghost"], ["end", "secondary"]
    cases = [
        (_op(), (False, f"{name} is working in the browser", "Find the table", [take, ["stop", "primary"]])),
        (_op(held="stopped"), (False, col["modes"]["stopping"], "Find the table", [])),
        (_op(card=ASKED), (True, col["modes"]["waiting"], col["strip"]["inChat"], [take, stop])),
        (_op(wait=WAIT), (True, col["signin"]["modes"]["sign_in"], WAIT["say"], [["skip", "ghost"], stop])),
        (_op(wait={**WAIT, "wall": "verification", "to": "https://shore.example/in"}),
         (True, col["signin"]["modes"]["verification"], WAIT["say"], [["go", "primary"], ["skip", "ghost"], stop])),
        (_op(wait=WAIT, card=AUTO), (True, col["modes"]["waiting"], "Sign in to shore.example automatically?", [stop])),
        (_op(held="paused"), (True, col["strip"]["yours"], "Find the table", [stop])),
        (_op(end="paused"), (True, col["strip"]["yours"], f"Select “Continue” when you are done, and {name} continues.",
                             [["go-on", "primary"], end])),
        (_op(end="waiting", card=ASKED), (True, col["modes"]["waiting"], col["strip"]["inChat"], [])),
        (_op(end="handover", why="secret:card number"),
         (True, col["modes"]["theirs"], "Enter your card number, then select “Done, continue”.", [["go-on", "primary"], end])),
        (_op(end="handover", why="drawn"), (True, col["modes"]["theirs"], col["handover"]["drawn"], [end])),
        (_op(end="cap", note="Two pages are left."),
         (True, col["modes"]["theirs"], f"{col['ends']['cap']}Two pages are left.", [["go-on", "primary"], end])),
        (_op(end="asked", note="Which size?"), (True, col["modes"]["theirs"], f"{col['ends']['asked']}Which size?", [])),
    ]
    for told, (yours, lead, line, acts) in cases:
        p.evaluate(told)
        assert p.evaluate(STRIP) == {"yours": yours, "lead": lead, "line": line, "acts": acts}, told
    # The keys stay on Stop as the question takes the place beside it.
    p.evaluate(_op())
    p.locator("[data-act=stop]").focus()
    p.evaluate(_op(card=ASKED))
    assert p.evaluate(FOCUSED) == "stop"
    p.evaluate(_op(end="done", note="Read."))
    assert p.evaluate(STRIP) is None and p.locator(".browse-run").count() == 0
    assert p.locator(".browse-run-strip .browse-strip-words").get_attribute("role") == "status"
    assert page.errors == []


def test_the_steps_stand_behind_the_message_box_and_step_back_while_a_question_waits_in_the_chat(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    steps = [{"text": "Open the page", "state": "done", "note": "Open the tides"},
             {"text": "Click “Next”", "state": "failed", "note": "Find the table", "why": "Not found"},
             {"text": "Click “More”", "state": "done", "note": "Find the table"},
             {"text": "Read it", "state": "doing", "note": "Read the table"}]
    p.evaluate(_op(steps=steps))
    shown = "() => [...document.querySelectorAll('.browse-step-words')].map((n) => [...n.children].map((c) => c.textContent))"
    # Of what is done its purpose is enough, and what went wrong on the way; of what is under way each act too.
    assert p.evaluate(shown) == [["Open the tides"], ["Find the table", "Click “Next”", "Not found"],
                                 ["Read the table", "Read it"]]
    under = p.evaluate("""() => { const at = (s) => document.querySelector(s).getBoundingClientRect(), box = at('.chat-composer');
      return [at('.browse-run').bottom > box.top, at('.browse-step:last-child').bottom <= box.top]; }""")
    assert under == [True, True], "the sheet goes under the box, no step does"
    p.evaluate(_op(steps=steps, card=ASKED))
    assert p.locator(".browse-run").count() == 0
    p.evaluate(_op(steps=steps, wait=WAIT, card=AUTO))
    assert p.locator(".browse-run .browse-ask-buttons button").count() == 3
    p.evaluate(_op(steps=steps))
    assert p.locator(".browse-run .browse-step").count() == 3 and p.locator(".browse-run .browse-ask").count() == 0
    assert page.errors == []


@pytest.mark.parametrize("act, path, body", [
    ("go", "signins/wait", '{"action":"go"}'), ("skip", "signins/wait", '{"action":"skip"}'),
    ("stop", "browser/do", '{"action":"op_stop"}')])
def test_the_strip_s_sign_in_buttons_say_to_the_app_what_they_are_for(app, browser, act, path, body):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.evaluate(SKIP)
    sent = _asked(p, path)
    p.locator(f".browse-run-actions [data-act={act}]").click()
    page.settle()
    assert body in [one for _, _, _, one in sent]
    # Skipped once; Stop stays there to press.
    assert p.locator(".browse-run-actions button:disabled").count() == (2 if act == "skip" else 0)
    assert p.locator("[data-act=stop]").is_enabled()


def test_what_a_run_left_to_the_person_is_said_over_its_own_page_until_they_go_on_stop_or_close_it(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    strip = p.locator(".browse-run-strip")
    p.evaluate("paBrowse({ tab: 1, url: 'https://shore.example/' })")
    p.evaluate(_op())
    # Another tab taken to the front holds the run (window/browser.py), which then ends.
    p.evaluate(_op(held="paused"))
    p.evaluate("paBrowse({ tab: 2, url: 'https://example.org/' })")
    assert strip.is_visible(), "it has not ended yet"
    p.evaluate(_op(end="paused"))
    assert strip.is_hidden() and p.locator(".browse.op-live, .browse-run").count() == 0
    p.evaluate("paBrowse({ tab: 1, url: 'https://shore.example/' })")
    assert strip.is_visible() and p.locator(".browse-run").count() == 1
    sent = _asked(p, "browser/do")
    strip.locator("[data-act=end]").click()
    page.settle()
    assert [body for _, _, _, body in sent] == ['{"action":"op_stop"}']
    # The pane closed and another page opened: it says nothing of the one before.
    p.evaluate("paBrowse({ open: false })")
    p.evaluate(OPEN)
    assert p.locator("section.browse").is_visible() and strip.is_hidden()
    assert page.errors == []


def test_continue_goes_on_with_the_run_though_the_chat_was_put_away(app, model, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    model.script(say("Going on."))
    p.evaluate(_op(end="paused"))
    p.locator(".browse-beside").click()
    assert not p.evaluate("document.body.classList.contains('beside')")
    with p.expect_request(lambda request: "page_on" in (request.post_data or "")) as sent:
        p.locator("[data-act=go-on]").click()
    # As the person's own message, going on with the run that waits for them in the page.
    assert sent.value.post_data_json["text"] == "Continue"
    p.get_by_text("Going on.").wait_for()
    assert page.errors == []


@pytest.mark.parametrize("contrast", ["none", "active"])
def test_the_address_not_typed_in_shows_the_site_alone_in_a_contrast_theme_too(app, browser, contrast):
    page = _pane(app, browser)
    p = page.page
    p.emulate_media(forced_colors=contrast)
    shown = """() => ["address", "where"].map((part) => { const style = getComputedStyle(document.querySelector(`.browse-${part}`));
      return style.opacity !== "0" && style.visibility === "visible"; })"""
    p.evaluate("document.querySelector('.browse-address').blur()")
    assert p.evaluate(shown) == [False, True]
    p.locator(".browse-field").click()
    assert p.evaluate(shown) == [True, False] and p.locator(".browse-address").input_value() == "https://example.org/"
    p.locator(".browse-address").evaluate("(node) => node.blur()")
    # A tab with no page yet says what the field is for.
    p.evaluate("paBrowse({ open: true, url: '', title: '' })")
    assert p.evaluate(shown)[0] and p.locator(".browse-address").get_attribute("placeholder")
    assert page.errors == []


def test_the_mark_of_a_button_that_is_on_stands_in_its_middle(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.locator(".browse-beside.on").wait_for()
    off = p.locator(".browse-beside").evaluate("""(node) => { const box = node.getBoundingClientRect(),
      mark = node.firstElementChild.getBoundingClientRect(); return box.left + box.right - mark.left - mark.right; }""")
    assert abs(off) <= 1 and page.errors == []


SKIP = """paBrowse({ operating: { task: 'read', steps: [{ text: 'Opened the page', state: 'doing' }],
  wait: { wall: 'sign_in', site: 'shore.example', to: 'https://shore.example/in', say: 'Sign in', go: 'Go', pass: 'Skip' } } })"""


@pytest.mark.parametrize("told, button", [
    (SKIP, ".browse-run-actions [data-act=skip]"), (WORKING, ".browse-run-actions [data-act=stop]"),
    (WORKING, ".browse-run-actions [data-act=take]"), (TABS, ".browse-prompt button[data-act='no']")])
def test_a_press_that_takes_its_own_button_away_leaves_the_keys_in_the_message_box(app, browser, told, button):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.evaluate(told)
    p.locator(button).click()
    assert p.evaluate("() => document.activeElement.matches('.chat-input')") and page.errors == []


@pytest.mark.parametrize("secret", [False, True])
def test_a_new_tab_offers_the_chat_and_the_pages_read_lately_and_a_private_one_nothing_read(app, browser, secret):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.route("**/api/compose/recent", lambda route: route.fulfill(json={"pages": [
        {"url": "https://www.shore.example/pools", "title": "Tide pools <b>", "host": "www.shore.example"}]}))
    p.evaluate("""(secret) => paBrowse({ open: true, url: '', title: '', private: secret, tab: 7, focus: 'address',
      tabs: [{ id: 7, url: '', title: '', private: secret }] })""", secret)
    words = p.evaluate("paI18n.words('browse')")
    own = p.locator(".browse-own")
    own.locator("h1").get_by_text(words["privateTab"] if secret else words["start"]["title"], exact=True).wait_for()
    assert p.evaluate("document.activeElement.className") == "browse-address", "typing at once goes to the address"
    page.settle()
    rows = own.locator("button")
    if secret:
        assert rows.count() == 1 and own.locator(".browse-own-figure").count() == 0
        assert p.locator(".browse-field .browse-site svg").count() == 1, "the struck eye"
    else:
        assert rows.nth(1).locator(".browse-own-title").inner_text() == "Tide pools <b>"
        assert rows.nth(1).locator(".browse-own-host").inner_text() == "shore.example"
        # The empty chat beside shows the figure already: one is enough.
        assert own.locator(".browse-own-figure").is_hidden()
        with p.expect_request("**/api/browser/go") as sent:
            rows.nth(1).click()
        assert sent.value.post_data_json == {"text": "https://www.shore.example/pools"}
    p.locator(".browse-beside").click()
    assert secret or own.locator(".browse-own-figure").is_visible()
    rows.first.click()
    assert p.evaluate("[document.body.classList.contains('beside'), document.activeElement.matches('.chat-input')]") == [
        True, True]
    # Nothing is shared with the chat while there is no page.
    assert p.locator(".browse-context").count() == 0 and p.evaluate("paBeside.take()") == []
    p.evaluate("paBrowse({ url: 'https://example.org/', title: 'Example', private: false })")
    assert own.is_hidden() and (secret or p.evaluate("paBeside.take()") == ["page"])


def test_a_page_that_did_not_open_says_why_over_the_whole_of_its_place(app, browser):
    page = _pane(app, browser)
    p = page.page
    said = p.evaluate("paI18n.words('browse').failed")
    told = []
    p.on("request", lambda request: told.append(request.post_data_json) if "/api/browser/place" in request.url else None)
    for why in ("notFound", "noAnswer", "other"):
        # The window's page takes the keys from the site as it is told.
        p.evaluate("window.dispatchEvent(new Event('focus'))")
        p.evaluate("(why) => paBrowse({ url: 'https://www.shore.example/', title: '', failed: why, focus: 'failed' })", why)
        assert p.locator(".browse-failed h1").inner_text() == said["title"]
        assert p.locator(".browse-failed .browse-own-panel p").inner_text() == said[why].replace("{host}", "shore.example")
    assert p.evaluate("document.activeElement.textContent") == p.evaluate("paI18n.t('browse.reload')"), "the keys are on Reload"
    page.settle()
    # The engine's own page is cut away under it.
    box, [cut] = told[-1]["box"], told[-1]["cuts"]
    assert cut == [-1, -1, box[2] + 2, box[3] + 2, 0]
    done = _asked(p, "browser/do")
    p.locator(".browse-failed .pa-btn-primary").click()
    p.locator(".browse-failed .pa-btn-secondary").click()
    page.settle()
    assert [body for _, _, _, body in done] == ['{"action":"reload"}', '{"action":"system"}']
    page.context.set_offline(True)
    p.evaluate("paBrowse({ url: 'https://shore.example/2', title: '', failed: 'notFound' })")
    assert p.locator(".browse-failed .browse-own-panel p").inner_text() == said["offline"]
    page.context.set_offline(False)
    p.evaluate("paBrowse({ url: 'https://shore.example/2', title: '', failed: '' })")
    assert p.locator(".browse-own").is_hidden()


def test_f6_goes_between_the_app_and_the_site(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    done = _asked(p, "browser/do")
    p.locator(".chat-input:visible").focus()
    p.keyboard.press("F6")
    page.settle()
    assert [body for _, _, _, body in done] == ['{"action":"focus"}']
    # A dialog keeps its keys.
    p.evaluate("""() => { const box = document.createElement('dialog'); box.id = 'asks'; document.body.append(box); box.showModal(); }""")
    p.keyboard.press("F6")
    p.evaluate("document.getElementById('asks').remove()")
    page.settle()
    assert len(done) == 1
    # Back from the site (window/browser.py): the chat's box, or the address with the chat away.
    p.evaluate("document.activeElement.blur()")
    p.evaluate("paBrowse({ focus: 'chat' })")
    assert p.evaluate("document.activeElement.matches('.chat-input')")
    p.locator(".browse-beside").click()
    p.evaluate("paBrowse({ focus: 'chat' })")
    assert p.evaluate("document.activeElement.className") == "browse-address"
    # A new tab has no site: the keys go to what the app offers there.
    p.evaluate("paBrowse({ url: '', title: '' })")
    p.keyboard.press("F6")
    assert p.evaluate("document.activeElement.className") == "browse-own-row"


def test_the_character_stands_on_the_strip_unless_it_is_out_on_the_desktop_or_the_buttons_need_the_room(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    stand = p.locator(".browse-stand")
    page.settle()
    assert stand.is_hidden(), "no run, nobody there"
    p.evaluate(_op())
    stand.wait_for()
    p.evaluate("Promise.all(document.querySelector('.browse-stand').getAnimations().map((motion) => motion.finished))")
    feet = """() => { const [one, strip, acts, bar] = ['.browse-stand', '.browse-run-strip', '.browse-run-actions', '.browse-bar']
      .map((s) => document.querySelector(s).getBoundingClientRect());
      return [Math.abs(one.bottom - strip.bottom) <= 2, one.right <= acts.left, one.left >= bar.right - 1, one.top < strip.top]; }"""
    assert p.evaluate(feet) == [True, True, True, True]
    # The box of the empty chat beside it has had it until then.
    home = "getComputedStyle(document.querySelector('.chat-figure')).opacity"
    assert p.evaluate("document.body.classList.contains('beside')") and p.evaluate(home) == "0"
    assert p.evaluate("""() => { const one = document.querySelector('.browse-stand');
      return [getComputedStyle(one).pointerEvents, one.getAttribute('aria-hidden')]; }""") == ["none", "true"]
    p.evaluate(_op(wait={**WAIT, "to": "https://shore.example/in"}))
    assert stand.is_hidden(), "three buttons"
    assert p.evaluate(home) == "1"
    p.evaluate(_op(end="done"))
    p.route("**/api/pet", lambda route: route.fulfill(json={"available": True, "shown": True}))
    p.evaluate(_op())
    p.wait_for_function("() => document.querySelector('.browse-stand').hidden")
    assert p.evaluate("document.body.style.getPropertyValue('--pa-pet-zone')") == "", "its corner is kept in the bar"
    assert page.errors == []


def test_the_turn_s_card_gives_way_to_the_page_it_pictures(app, browser):
    page = _pane(app, browser, width=1800)
    p = page.page
    p.route("**/api/browser/turn*", lambda route: route.fulfill(json={"ok": True, "title": "", "url": ""}))
    p.evaluate("""() => { const row = document.createElement('div'); row.className = 'line typing';
      document.querySelector('.chat-composer').before(row);
      paBrowseChip.live(row, { turn: 'a'.repeat(16), host: 'example.org' }, 'Mibo'); }""")
    card = p.locator(".line.typing > .browse-cards")
    assert card.is_visible()
    p.evaluate(_op())
    assert card.is_hidden()
    p.evaluate(_op(end="done"))
    assert card.is_visible() and page.errors == []
