"""The page at a large text size or zoom, in a narrow and a low window, by the keys alone, and as a screen reader has it
(WCAG 2.2 AA): all of a question can be read and its buttons reached at every size; a menu stays whole inside a narrow
chat; what is covered takes no keys; F6 goes round the parts of the window; Page Up and Page Down turn the conversation
from the message box; the menus of a find keep the keys; and a conversation is named, with a heading for each message.

Windows draws the page at the person's text size (native.text_size): 1200 x 820 is 533 x 364 of the page's px at 225 %,
and 1280 x 1024 zoomed to 400 % is 320 x 256."""
from __future__ import annotations

import threading

import pytest
from harness.folders import granted
from harness.model import call, held, say
from harness.page import OWN_WINDOW, measured
from playwright.sync_api import expect

from mibo.engine import appmap
from mibo.shell import checkpoint
from mibo.text import i18n

pytestmark = pytest.mark.browser

AT = "2026-12-22T09:1{}:00+00:00"
CARD = {"id": "c1", "url": "https://shore.example/story/1", "site": "shore.example", "kind": "article", "title": "A last winter",
        "excerpt": "Forty years of evenings.", "source": "shore.example", "topic": {"key": "sea", "name": "The sea"},
        "why": {"key": "sea", "text": "The sea", "lean": None}, "at": AT.format(3)}
LONG = "\n\n".join(f"Line {n} of a long reply." for n in range(60))
TALK = [{"role": "user", "seq": 1, "at": AT.format(0), "text": "Read this"},
        {"role": "assistant", "seq": 2, "at": AT.format(1), "text": f"{LONG}\n\n```text\n{'wide ' * 60}\n```"},
        {"role": "user", "seq": 3, "at": AT.format(2), "text": "And something to read?"},
        {"role": "assistant", "seq": 4, "at": AT.format(3), "text": "This one.", "card": CARD}]
# The page as the app's own window opens it (conftest.py app_window).
OWN = OWN_WINDOW.replace("stand-in", "own")
FOCUS = "(selector) => document.activeElement.matches(selector)"
FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
# Whether all of a node is in sight: inside the window, and nothing of it out of the boxes it lies in.
WHOLE = """(node) => { const r = node.getBoundingClientRect();
  if (node.scrollHeight > node.clientHeight + 1 && getComputedStyle(node).overflowY !== "visible") return false;
  for (let at = node.parentElement; at; at = at.parentElement) {
    if (getComputedStyle(at).overflowY === "visible") continue;
    const box = at.getBoundingClientRect();
    if (r.top < box.top - 1 || r.bottom > box.bottom + 1) return false;
  }
  return r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth; }"""


def opened(app, browser, **how):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, **how)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    page.in_front()
    return page, page.page


def talked(app, browser, first=lambda p: None, **how):
    """The page on a chat that holds TALK."""
    def talk(p) -> None:
        p.route("**/api/chat/history*", lambda route: route.fulfill(json={
            "chat": "x", "messages": [] if "after=" in route.request.url else TALK, "last": TALK[-1]["seq"]}))
        p.route("**/api/feed/*", lambda route: route.fulfill(json={}))
        first(p)
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, first=talk, **how)
    page.page.locator(".find").wait_for()
    page.in_front()
    return page, page.page


@pytest.fixture
def notes(app, tmp_path, monkeypatch):
    """notes.txt where no checkpoint keeps a file: rewriting it is a very important step, asked with its act and Cancel."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("old\n", encoding="utf-8")
    granted(app, place)
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 1)
    return place / "notes.txt"


@pytest.mark.parametrize("wide, high", [(1200, 820), (600, 410), (533, 364), (320, 256)])
def test_all_of_a_question_can_be_read_and_answered_at_every_text_size(app, model, browser, notes, wide, high):
    folder = str(notes.parent)
    model.script(call("read_file", path="notes.txt", folder=folder),
                 call("write_file", path="notes.txt", content="new\n", folder=folder), say("Left it."))
    page, p = opened(app, browser, width=wide, height=high)
    page.type("Rewrite notes.txt")
    question = p.locator(".asking .asklead h2")
    p.locator(".askbody .pa-btn-primary").wait_for()
    p.wait_for_function("() => document.querySelector('.askbody').getAnimations().every((one) => one.playState === 'finished')")
    # What is asked is in sight before what answers it, whole, and nothing but the chat was scrolled for it.
    assert question.evaluate(WHOLE)
    assert p.evaluate("[document.scrollingElement, ...document.querySelectorAll('body, .frame, .stage, #chat-view')].every((one) => !one.scrollTop)")
    # And the rest is a Tab away, in sight as the keys come to it.
    p.keyboard.press("Shift+Tab")
    for name in (i18n.t("ask.acts.replace", "en"), i18n.t("ask.decline", "en")):
        assert p.evaluate("document.activeElement.textContent") == name
        p.wait_for_function(f"() => ({WHOLE})(document.activeElement)")
        p.keyboard.press("Shift+Tab")
    # From the box, below it, Page Up turns the chat back to the question.
    p.emulate_media(reduced_motion="reduce")
    p.locator(".chat-input:visible").focus()
    for _ in range(4):
        if question.evaluate(WHOLE):
            break
        p.keyboard.press("PageUp")
        p.evaluate(FRAMES)
    assert question.evaluate(WHOLE)
    p.locator(".askbody .ask-buttons button:not(.pa-btn-primary)").click()
    p.locator(".chat-messages").get_by_text("Left it.").wait_for()
    assert page.errors == []


@pytest.mark.parametrize("keys", ["file", "sidebar", "settings"])
def test_a_question_comes_out_from_under_a_file_open_over_a_narrow_chat(app, model, browser, notes, keys):
    folder, asked = str(notes.parent), threading.Event()
    model.script(call("read_file", path="notes.txt", folder=folder),
                 held(asked, call("write_file", path="notes.txt", content="new\n", folder=folder)), say("Left it."))
    page, p = opened(app, browser, width=600)
    page.type("Rewrite notes.txt")
    p.evaluate("""() => { const card = document.createElement("button");
      document.querySelector(".chat-messages").append(card); window.paPanel.near(card).open(card, "File"); }""")
    expect(p.locator(".reply-panel-close")).to_be_focused()
    if keys != "file":
        p.locator("#side-main" if keys == "sidebar" else "#side-settings").focus()
    if keys == "settings":
        # Asked while Settings has the stage: there as the chat comes back.
        p.keyboard.press("Enter")
        p.locator(".setup-section-title:visible").wait_for()
    asked.set()
    if keys == "settings":
        p.wait_for_function("() => document.querySelector('.askbody .ask-buttons button:not(.pa-btn-primary)')")
        p.locator(".setup-back").click()
    no = p.locator(".askbody .ask-buttons button:not(.pa-btn-primary)")
    no.wait_for()
    # The keys that were in the file go where it is answered; keys elsewhere stay where they are.
    if keys != "settings":
        expect(p.locator(".chat-input" if keys == "file" else "#side-main")).to_be_focused()
    no.click()
    p.locator(".chat-messages").get_by_text("Left it.").wait_for()
    assert page.errors == []


@pytest.mark.parametrize("high", [640, 256])
def test_the_composer_s_menus_stay_whole_inside_a_narrow_chat(app, browser, high):
    page, p = opened(app, browser, width=320, height=high)
    for button, menu in ((".chat-attach", ".plus-menu"), (".mb-pill", ".mb-menu")):
        p.locator(f"{button}:visible").click()
        p.locator(f"{menu}:visible button").first.wait_for()
        left, right = p.locator(f"{menu}:visible").evaluate("(node) => { const r = node.getBoundingClientRect(); return [r.left, r.right]; }")
        assert left >= 0 and right <= 320, menu
        p.keyboard.press("Escape")
    assert page.errors == []


@pytest.mark.parametrize("width", [800, 420])
def test_the_page_under_the_open_sidebar_takes_no_keys_and_gets_them_back(app, app_window, browser, width):
    page, p = talked(app, browser, width=width, before=OWN)
    toggle = p.locator("#side-toggle")
    toggle.focus()
    p.keyboard.press("Enter")
    expect(p.locator("#side-main")).to_be_focused()
    for _ in range(8):
        p.keyboard.press("Tab")
        assert p.evaluate("document.activeElement === document.body || document.getElementById('side').contains(document.activeElement)")
    # A chat chosen there: what was pressed is out of sight in a very small window, and the keys are not lost with it.
    p.locator("#side-main").focus()
    p.keyboard.press("Enter")
    p.wait_for_function("() => !document.body.classList.contains('side-open')")
    assert p.evaluate(FOCUS, "#side-main" if width > 560 else "#side-toggle")
    p.locator(".chat-input:visible").focus()
    assert p.evaluate(FOCUS, ".chat-input")
    assert page.errors == []


def test_what_a_file_covers_in_a_narrow_chat_takes_no_keys(app, browser):
    page, p = talked(app, browser, width=600)
    p.evaluate("""() => { const card = document.querySelector(".find .reply-btn"); card.focus();
      const panel = window.paPanel.near(card); panel.open(card, "File"); panel.body.textContent = "Words"; }""")
    close = p.locator(".reply-panel-close")
    expect(close).to_be_focused()
    for _ in range(12):
        p.keyboard.press("Tab")
        assert not p.evaluate("Boolean(document.activeElement.closest('.chat-scroll, .chat-dock'))")
    # F6 comes to it as to the chat it lies over.
    p.locator("#side-main").focus()
    p.keyboard.press("F6")
    expect(close).to_be_focused()
    p.keyboard.press("Escape")
    assert p.evaluate(FOCUS, ".reply-btn")
    assert page.errors == []


def test_f6_goes_from_one_part_of_the_window_to_the_next(app, app_window, browser):
    page, p = opened(app, browser, width=1800, before=OWN)
    p.locator(".chat-input:visible").focus()
    p.keyboard.press("F6")
    assert p.evaluate(FOCUS, "#side-main")
    p.keyboard.press("F6")
    assert p.evaluate(FOCUS, ".chat-input")
    # Settings by its heading, and its list in the sidebar.
    p.locator("#side-settings").click()
    p.locator(".setup-section-title:visible").wait_for()
    page.settle()
    p.keyboard.press("F6")
    assert p.evaluate(FOCUS, "h1.setup-section-title")
    p.keyboard.press("F6")
    assert p.evaluate(FOCUS, ".setup-nav-item.active")
    p.locator(".setup-back").click()
    assert page.errors == []


def test_a_tab_past_the_last_control_reaches_the_first(app, app_window, browser):
    page, p = opened(app, browser, before=OWN)
    # The window hands the page the focus: a button that gets it unasked lets it go, one that a key brings it keeps it.
    came = """(key) => { document.activeElement.blur();
      if (key) document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
      window.dispatchEvent(new Event("focus")); document.getElementById("side-toggle").focus();
      return document.activeElement.id; }"""
    assert p.evaluate(came, "") == ""
    assert p.evaluate(came, "Tab") == p.evaluate(came, "Enter") == "side-toggle"
    assert page.errors == []


def test_a_focus_nobody_asked_for_is_let_go_in_the_small_chat_too_and_kept_in_a_browser_s_tab(app, browser):
    page, p = opened(app, browser)
    came = """() => { document.activeElement.blur(); window.dispatchEvent(new Event("focus"));
      const plus = [...document.querySelectorAll(".chat-attach")].find((one) => one.checkVisibility()); plus.focus();
      return document.activeElement === plus; }"""
    assert p.evaluate(came) is True
    p.evaluate("document.body.classList.add('compact')")
    assert p.evaluate(came) is False
    assert page.errors == []


def test_page_up_and_page_down_turn_the_conversation_from_the_message_box(app, browser):
    page, p = talked(app, browser, height=700)
    box, at = p.locator(".chat-input:visible"), "document.querySelector('.chat-scroll').scrollTop"
    p.emulate_media(reduced_motion="reduce")
    box.focus()
    end = p.evaluate(at)
    p.keyboard.press("PageUp")
    p.wait_for_function(f"(end) => {at} < end - 200", arg=end)
    # The way back to the end comes and goes as the chat hears of each move.
    p.locator(".chat-latest").wait_for()
    p.keyboard.press("PageDown")
    p.wait_for_function(f"(end) => Math.abs({at} - end) < 2", arg=end)
    p.locator(".chat-latest").wait_for(state="hidden")
    assert p.evaluate(FOCUS, ".chat-input")
    # A message long enough to scroll in the box has the keys for itself.
    box.fill("\n".join("line" for _ in range(40)))
    p.keyboard.press("PageUp")
    page.settle()
    assert abs(p.evaluate(at) - p.evaluate("document.querySelector('.chat-scroll').scrollHeight - document.querySelector('.chat-scroll').clientHeight")) < 2
    assert page.errors == []


def test_a_message_that_scrolls_in_the_box_of_a_low_window_keeps_page_up(app, browser):
    page, p = talked(app, browser, width=533, height=364)
    p.emulate_media(reduced_motion="reduce")
    box, at = p.locator(".chat-input:visible"), "document.querySelector('.chat-scroll').scrollTop"
    box.fill("\n".join("line" for _ in range(7)))
    p.evaluate(FRAMES)
    end = p.evaluate(at)
    assert box.evaluate("(box) => box.scrollHeight > box.clientHeight + 20")
    p.keyboard.press("PageUp")
    p.evaluate(FRAMES)
    assert p.evaluate(at) == end and page.errors == []


def test_a_conversation_is_named_and_each_message_has_a_heading(app, browser):
    page, p = talked(app, browser)
    assert p.get_by_role("heading", level=1, name="Mibo").count() == 1
    assert p.get_by_role("log", name="Mibo").count() == 1
    said = p.locator(".chat-messages").get_by_role("heading", level=2).all_text_contents()
    assert len(said) == 4 and said[1] == said[3] == "Mibo" and all(said[n] != "Mibo" for n in (0, 2))
    # Code wider than its box is read to its end by the arrow keys.
    assert p.locator(".code pre").get_attribute("tabindex") == "0"
    assert page.errors == []


def test_the_menus_of_a_find_keep_the_keys_and_what_they_do_leaves_them_in_its_place(app, browser):
    page, p = talked(app, browser)
    p.emulate_media(reduced_motion="reduce")
    more = p.locator(".find .acts .find-more-wrap > button")
    more.focus()
    p.keyboard.press("Enter")
    held = "() => [...document.querySelectorAll('.find .acts .find-menu button')].indexOf(document.activeElement)"
    walked = [p.evaluate(held)]
    for key in ("ArrowDown", "End", "ArrowDown", "ArrowUp"):
        p.keyboard.press(key)
        walked.append(p.evaluate(held))
    assert walked == [0, 1, 3, 0, 3]
    p.keyboard.press("Escape")
    expect(more).to_be_focused()
    assert more.get_attribute("aria-expanded") == "false"
    # Not interested, and back again.
    p.keyboard.press("Enter")
    p.keyboard.press("Enter")
    undo = p.locator(".find-undo")
    expect(undo).to_be_focused()
    p.keyboard.press("Enter")
    expect(p.locator(".find-title")).to_be_focused()
    like = p.locator(".find .like")
    like.click()
    assert like.get_attribute("aria-pressed") == "true" and like.get_attribute("aria-label") == i18n.t("chat.like", "en")
    assert page.errors == []


def test_the_arrows_walk_a_find_s_menu_a_low_window_shows_in_part(app, browser):
    page, p = talked(app, browser, width=320, height=256)
    p.locator(".find .acts .find-more-wrap > button").focus()
    p.keyboard.press("Enter")
    for n in (0, 1, 2, 3, 0):
        assert p.evaluate("() => [...document.querySelectorAll('.find .acts .find-menu button')].indexOf(document.activeElement)") == n
        p.wait_for_function(f"() => ({WHOLE})(document.activeElement)")
        # What the keys scroll is no reason to shut it: a scroll is told a frame later.
        p.evaluate(FRAMES)
        p.keyboard.press("ArrowDown")
    assert page.errors == []


def test_settings_never_scroll_sideways_at_320_pixels(app, browser):
    page, p = opened(app, browser, width=320, height=640)
    for part in appmap.PAGES:
        p.evaluate("(part) => { document.getElementById('side-settings').click(); paSetup.show(part); }" if part == appmap.PAGES[0]
                   else "(part) => paSetup.show(part)", part)
        p.locator(f".setup-section-{part}").wait_for()
        page.settle()
        assert p.evaluate("(() => { const view = document.getElementById('setup-view'); return view.scrollWidth - view.clientWidth; })()") <= 0, part
    # A name is broken at no letter where it stands.
    p.evaluate("paSetup.show('model')")
    for wide in (320, 533):
        p.set_viewport_size({"width": wide, "height": 640})
        broken = p.evaluate("""() => [...document.querySelectorAll('.mp-service > .setup-option-words')].filter((n) => n.checkVisibility() && !/\\s/.test(n.textContent.trim())
          && n.getBoundingClientRect().height > 1.5 * parseFloat(getComputedStyle(n).lineHeight)).map((n) => n.textContent)""")
        assert broken == [], wide
    assert page.errors == []


def test_an_entry_is_opened_by_its_name_and_a_search_says_how_many_it_leaves(app, browser):
    page, p = opened(app, browser)
    p.evaluate("() => { document.getElementById('side-settings').click(); paSetup.show('tools'); }")
    tools = p.locator(".setup-section-tools")
    rows = tools.locator(".skm-grid > .skm-entry")
    rows.first.wait_for()
    # A row is no button itself: one round the others on it would hide them.
    assert tools.locator(".skm-entry[role=button]").count() == 0
    name = rows.first.locator(".skm-open").inner_text()
    row = rows.first.get_by_role("button", name=name, exact=True)
    row.focus()
    p.keyboard.press("Enter")
    expect(tools.locator("h1.setup-section-title")).to_be_focused()
    tools.locator(".skm-back").click()
    expect(row).to_be_focused()
    told, search = tools.locator("[role=status]").first, p.locator(".skm-search-input:visible")
    search.fill("mail")
    expect(told).to_have_text(i18n.t("setup_tools.count", "en", count=tools.locator(".skm-entry").count()))
    search.fill("zzzz")
    expect(told).to_have_text(i18n.t("setup_tools.noMatch", "en", q="zzzz"))
    expect(tools.locator(".skm-none")).to_be_visible()
    assert page.errors == []


def test_a_switch_is_told_with_what_it_does(app, browser):
    page, p = opened(app, browser)
    p.evaluate("() => { document.getElementById('side-settings').click(); paSetup.show('model'); }")
    switch = p.locator("#setup-switch-usage-limit")
    switch.wait_for()
    about = p.evaluate("document.getElementById(document.getElementById('setup-switch-usage-limit').getAttribute('aria-describedby')).textContent")
    assert about == i18n.t("modelbar.limitText", "en")
    assert page.errors == []


def test_a_contrast_theme_shows_whose_words_are_whose(app, app_window, browser):
    page, p = talked(app, browser)
    p.emulate_media(forced_colors="active")
    look = p.locator(".bubble").first.evaluate("(n) => { const s = getComputedStyle(n); return [s.borderTopWidth, s.borderTopStyle]; }")
    assert look == ["1px", "solid"]
    assert page.errors == []
