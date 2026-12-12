"""The chat box's inline completion (typeahead.js) on the page: the rest of an earlier message shows faded after the
caret, in a copy of the box laid over it; Tab or Right Arrow at the end takes it, Esc puts it away and typing on
narrows it. A message just sent is offered at once, and in every chat's box. Nothing shows or is taken while an input
method composes, Tab with nothing shown moves the focus, a “Temporary chat” is offered nothing, a message holding a
secret is never offered, and in the pet's small chat Esc puts the suggestion away before the window."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured
from harness.turn import run_turn

pytestmark = pytest.mark.browser

GHOST = ".typeahead-ghost:visible"


def _page(browser, app, *said, path: str = "/", bridge: bool = False):
    """The app's page once each of `said` was sent in the main chat, and its box."""
    app.post("/api/look/toured")
    measured(app)
    for words in said:
        run_turn(app, words, say("Done."))
    page = browser.open(app, path, bridge=bridge)
    box = page.page.locator(".chat-input:visible")
    box.wait_for()
    return page, box


def _shown(page) -> str:
    page.page.locator(GHOST).wait_for()
    return page.page.locator(GHOST).inner_text()


def test_an_earlier_message_shows_faded_after_the_caret_and_tab_takes_it(app, browser):
    page, box = _page(browser, app, "Summarize the news about Lisbon")
    box.click()
    box.press_sequentially("Summ")
    assert _shown(page) == "arize the news about Lisbon"
    # The copy lies on the box with the box's own text metrics, and is not read as the box's text.
    laid = box.evaluate("""(node) => {
      const copy = node.nextElementSibling, a = node.getBoundingClientRect(), b = copy.getBoundingClientRect();
      const [s, c] = [getComputedStyle(node), getComputedStyle(copy)];
      return [Math.max(...[a.left - b.left, a.top - b.top, a.width - b.width, a.height - b.height].map(Math.abs)),
              s.font === c.font && s.lineHeight === c.lineHeight && s.paddingLeft === c.paddingLeft,
              copy.getAttribute("aria-hidden")];
    }""")
    assert laid[0] < 0.5 and laid[1:] == [True, "true"]
    box.press("Tab")
    assert box.input_value() == "Summarize the news about Lisbon"
    assert page.page.locator(GHOST).count() == 0
    assert box.evaluate("(node) => document.activeElement === node")
    # Taken as typed: the box's undo takes it back.
    box.press("Control+z")
    assert box.input_value() == "Summ"
    assert page.errors == [] and page.refused == []


def test_in_a_contrast_theme_the_suggestion_still_differs_from_what_is_typed(app, browser):
    page, box = _page(browser, app, "Summarize the news about Lisbon")
    page.page.emulate_media(forced_colors="active")
    box.click()
    box.press_sequentially("Summ")
    assert _shown(page) == "arize the news about Lisbon"
    typed, copy, ghost = box.evaluate("""(node) => [node, node.nextElementSibling.firstChild,
      node.nextElementSibling.querySelector(".typeahead-ghost")].map((one) => getComputedStyle(one).color)""")
    # The copy's own text stays clear, so what is typed is drawn once; the suggestion is the theme's dimmed text.
    assert copy == "rgba(0, 0, 0, 0)" and ghost not in (typed, copy)
    assert page.errors == []


def test_right_arrow_at_the_end_takes_it_and_typing_on_narrows_it(app, browser):
    page, box = _page(browser, app, "Plan a week of dinners")
    box.click()
    box.press_sequentially("Pl")
    assert _shown(page) == "an a week of dinners"
    box.press_sequentially("an a w")
    assert _shown(page) == "eek of dinners"
    # Away from the end, nothing shows and Right Arrow only moves the caret.
    box.press("ArrowLeft")
    assert page.page.locator(GHOST).count() == 0
    box.press("ArrowRight")
    assert box.input_value() == "Plan a w"
    assert _shown(page) == "eek of dinners"
    box.press("ArrowRight")
    assert box.input_value() == "Plan a week of dinners"
    assert page.errors == []


def test_esc_puts_it_away_until_the_text_changes_and_a_long_one_fits_in_the_box(app, browser):
    long = "Write a short note to the building manager about the broken lift on the third floor, " * 3
    page, box = _page(browser, app, long.strip())
    box.click()
    box.press_sequentially("Write")
    assert _shown(page) == long.strip()[5:]
    # The box grows to hold the suggestion whole.
    assert box.evaluate("""(node) => node.nextElementSibling.querySelector('.typeahead-key').getBoundingClientRect()
      .bottom <= node.getBoundingClientRect().bottom + 0.5""")
    box.press("Escape")
    assert page.page.locator(GHOST).count() == 0 and box.input_value() == "Write"
    box.press_sequentially(" a")
    assert _shown(page) == long.strip()[7:]
    assert page.errors == []


def test_nothing_shows_or_is_taken_while_an_input_method_composes(app, browser):
    page, box = _page(browser, app, "すし屋を予約して")  # copy: voice
    box.click()
    ime = page.context.new_cdp_session(page.page)
    ime.send("Input.imeSetComposition", {"text": "すし", "selectionStart": 2, "selectionEnd": 2})  # copy: voice
    assert box.input_value() == "すし"  # copy: voice
    page.page.wait_for_timeout(300)
    assert page.page.locator(GHOST).count() == 0
    ime.send("Input.insertText", {"text": "すし"})  # copy: voice
    assert _shown(page) == "屋を予約して"  # copy: voice
    # A key the input method still holds is its own, whatever shows: as Chromium marks it (isComposing), and as WebKit
    # sends the key that ends a composition just after compositionend (keyCode 229).
    held = box.evaluate("""(node) => ["isComposing", "keyCode"].flatMap((mark) => ["Tab", "ArrowRight"].map((name) => {
      const key = new KeyboardEvent("keydown", { key: name, isComposing: mark === "isComposing", bubbles: true,
                                                  cancelable: true });
      if (mark === "keyCode") Object.defineProperty(key, "keyCode", { value: 229 });
      node.dispatchEvent(key);
      return key.defaultPrevented;
    }))""")
    assert held == [False] * 4 and box.input_value() == "すし"  # copy: voice
    assert page.errors == []


def test_the_copy_keeps_the_boxs_exact_place_and_width_at_any_fraction_of_a_pixel(app, browser):
    # Whole-pixel widths wrap a line's last word early or late; the copy follows the box to a fraction of a pixel.
    page, box = _page(browser, app, "Write a short note to the building manager about the broken lift " * 2)
    box.click()
    box.press_sequentially("Write")
    _shown(page)
    apart = []
    for step in range(12):
        box.evaluate("(node, width) => { node.closest('.chat-composer').style.width = `${width}px`; }",
                     560 + step * 0.37)
        page.page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
        apart.append(box.evaluate("""(node) => {
          const [a, b] = [node.getBoundingClientRect(), node.nextElementSibling.getBoundingClientRect()];
          return Math.max(...[a.left - b.left, a.top - b.top, a.width - b.width, a.height - b.height].map(Math.abs));
        }"""))
    assert max(apart) < 0.02, apart
    assert page.errors == []


def test_a_message_just_sent_is_offered_at_once_and_in_a_side_chat_too(app, model, browser):
    run_turn(app, "Plan a week of dinners", say("Done."), conversation=app.post("/api/chats").json()["id"])
    page, box = _page(browser, app, "Summarize the news about Lisbon")
    model.script(say("Booked."))
    box.click()
    box.fill("Book a table for two")
    box.press("Enter")
    page.page.get_by_text("Booked.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert box.evaluate("(node) => document.activeElement === node")
    box.press_sequentially("Bo")
    assert _shown(page) == "ok a table for two"
    box.fill("")
    page.page.locator(".side-chat-open", has_text="Plan a week of dinners").click()
    side = page.page.locator(".chat-plain:not([hidden]) .chat-input:visible")
    side.click()
    side.press_sequentially("Summ")
    assert _shown(page) == "arize the news about Lisbon"
    assert page.errors == []


def test_tab_with_nothing_shown_moves_the_focus_as_it_always_does(app, browser):
    page, box = _page(browser, app, "Summarize the news about Lisbon")
    box.click()
    box.press_sequentially("Weather")
    box.press("Tab")
    assert box.input_value() == "Weather"
    assert box.evaluate("(node) => document.activeElement !== node && document.activeElement !== document.body")
    assert page.errors == []


def test_a_temporary_chat_is_offered_nothing(app, browser):
    page, box = _page(browser, app, "Book a table for two")
    box.click()
    box.press_sequentially("Bo")
    assert _shown(page) == "ok a table for two"
    box.fill("")
    page.page.locator(".chat-attach:visible").click()
    page.page.get_by_role("menuitemcheckbox", name="Temporary chat").click()
    page.page.locator(".chat-empty .chat-private:visible").wait_for()
    box = page.page.locator(".chat-input:visible")
    box.evaluate("(node) => node.blur()")
    with page.page.expect_response(lambda answer: "/api/chat/typeahead" in answer.url) as read:
        box.focus()
    assert read.value.json() == {"lines": [], "words": []}
    box.press_sequentially("Book a")
    assert page.page.locator(GHOST).count() == 0
    assert page.errors == []


def test_a_message_holding_a_secret_is_never_offered(app, browser):
    page, box = _page(browser, app, "我邮箱的地址改了，记一下",  # copy: voice
                      "我邮箱的密码是 Qx7mibo2291，周末要用")  # copy: voice
    box.click()
    box.press_sequentially("我邮箱")  # copy: voice
    assert _shown(page) == "的地址改了，记一下"  # copy: voice
    box.fill("")
    box.press_sequentially("my Qx7m")
    page.page.wait_for_timeout(300)
    assert page.page.locator(GHOST).count() == 0
    drawn = page.page.locator(".typeahead").evaluate_all("(nodes) => nodes.map((node) => node.textContent).join()")
    assert "Qx7mibo2291" not in drawn
    assert page.errors == []


def test_in_the_pets_small_chat_esc_puts_the_suggestion_away_before_the_window(app, browser):
    page, box = _page(browser, app, "Summarize the news about Lisbon", path="/compact", bridge=True)
    box.click()
    box.press_sequentially("Summ")
    assert _shown(page) == "arize the news about Lisbon"
    box.press("Escape")
    assert page.page.locator(GHOST).count() == 0
    assert "away" not in [call[0] for call in page.calls()]
    box.press("Escape")
    assert "away" in [call[0] for call in page.calls()]
    assert page.errors == []
