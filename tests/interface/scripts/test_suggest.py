"""The message the person would likely send next (suggest.js) on the page: once a reply has come, the guess shows faded
in the empty box in place of its placeholder, in a copy of the box laid over it, with the Tab mark, and is told to a
screen reader. Tab or Right Arrow puts it in the box, undoably, and Enter on the empty box never sends it; Esc puts it
away until the next reply; typing what it begins with keeps the rest showing and anything else hides it. Nothing shows
or is taken while an input method composes; typing or leaving the chat cancels a guess under way; with the switch in
Settings off none is asked for; in the pet's small chat Esc puts the suggestion away before the window."""
from __future__ import annotations

import pytest
from harness.model import guessed, hang, say
from harness.page import measured
from harness.wait import until

pytestmark = pytest.mark.browser

GHOST = ".suggest-ghost:visible"
CAFE = ("Find a quiet café near the office", "Café Lumen is two streets away. Want its opening hours?")
SUNDAY = "What time does it open on Sunday?"


def _page(browser, app, *, path: str = "/", bridge: bool = False, lang: str = ""):
    """The app's page and its chat box."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, path, bridge=bridge, lang=lang)
    box = page.page.locator(".chat-input:visible")
    box.wait_for()
    return page, box


def _replied(page, box, said: str, reply: str, guess) -> None:
    """`said` sent from the box and answered `reply`; the guess the page then asks for answered by round `guess`."""
    model = page.app.model
    model.script(say(reply))
    model.script(guess, purpose="suggest")
    with page.page.expect_response(lambda answer: "/api/chat/suggest" in answer.url):
        box.click()
        box.fill(said)
        box.press("Enter")
    page.page.get_by_text(reply).wait_for()


def _shown(page) -> str:
    page.page.locator(GHOST).wait_for()
    return page.page.locator(GHOST).inner_text()


def _ended(model, within: float = 10.0) -> bool:
    return until(lambda: model.asked("suggest") and model.asked("suggest")[-1].get("ended"), seconds=within,
                 step=0.05, what="the guess let go")


def test_after_a_reply_the_guess_fills_the_empty_box_and_tab_puts_it_there(app, browser):
    page, box = _page(browser, app)
    _replied(page, box, *CAFE, guessed(SUNDAY))
    assert _shown(page) == SUNDAY and box.input_value() == ""
    # Laid on the box with its metrics, not read as its text, with the placeholder out of its way; told once.
    laid = box.evaluate("""(node) => {
      const copy = node.nextElementSibling, a = node.getBoundingClientRect(), b = copy.getBoundingClientRect();
      const [s, c] = [getComputedStyle(node), getComputedStyle(copy)];
      return [Math.max(...[a.left - b.left, a.top - b.top, a.width - b.width, a.height - b.height].map(Math.abs)),
              s.font === c.font && s.lineHeight === c.lineHeight && s.paddingLeft === c.paddingLeft,
              copy.getAttribute("aria-hidden"), getComputedStyle(node, "::placeholder").color,
              document.querySelector(".suggest-sr").textContent];
    }""")
    assert laid[0] < 0.5 and laid[1:4] == [True, "true", "rgba(0, 0, 0, 0)"] and SUNDAY in laid[4]
    # Enter on the empty box sends nothing.
    box.press("Enter")
    page.page.wait_for_timeout(300)
    assert page.page.locator(".me").count() == 1 and len(app.model.asked()) == 1 and _shown(page) == SUNDAY
    box.press("Tab")
    assert box.input_value() == SUNDAY and page.page.locator(GHOST).count() == 0
    assert box.evaluate("(node) => document.activeElement === node")
    # Taken as typed: the box's undo takes it back, and the suggestion shows again until the next message.
    box.press("ControlOrMeta+z")
    assert box.input_value() == "" and _shown(page) == SUNDAY
    assert page.errors == [] and page.refused == []


def test_right_arrow_takes_it_and_typing_what_it_begins_with_keeps_the_rest(app, browser):
    page, box = _page(browser, app)
    _replied(page, box, *CAFE, guessed(SUNDAY))
    assert _shown(page) == SUNDAY
    box.press_sequentially("What t")
    assert _shown(page) == "ime does it open on Sunday?"
    box.press("ArrowRight")
    assert box.input_value() == SUNDAY
    box.fill("")
    box.press_sequentially("Is it")
    page.page.wait_for_timeout(200)
    assert page.page.locator(GHOST).count() == 0
    # Away from the end, nothing shows and Right Arrow only moves the caret.
    box.fill("")
    box.press_sequentially("what")
    assert _shown(page) == " time does it open on Sunday?"
    box.press("ArrowLeft")
    assert page.page.locator(GHOST).count() == 0
    box.press("ArrowRight")
    assert box.input_value() == "what" and _shown(page) == " time does it open on Sunday?"
    assert page.errors == []


def test_esc_puts_it_away_until_the_next_reply_and_a_long_one_fits_in_the_box(app, browser):
    long = "Write a short note to the building manager about the broken lift on the third floor and ask when " * 2
    page, box = _page(browser, app)
    _replied(page, box, *CAFE, guessed(long.strip()))
    assert _shown(page) == long.strip()
    # The box grows to hold the suggestion whole.
    assert box.evaluate("""(node) => node.nextElementSibling.querySelector('.suggest-key').getBoundingClientRect()
      .bottom <= node.getBoundingClientRect().bottom + 0.5""")
    box.press("Escape")
    assert page.page.locator(GHOST).count() == 0
    box.press_sequentially("Write")
    box.fill("")
    page.page.wait_for_timeout(200)
    assert page.page.locator(GHOST).count() == 0
    _replied(page, box, "Thank you", "You are welcome.", guessed("Remind me tomorrow"))
    assert _shown(page) == "Remind me tomorrow"
    assert page.errors == []


def test_nothing_shows_or_is_taken_while_an_input_method_composes(app, browser):
    page, box = _page(browser, app)
    _replied(page, box, "近くの寿司屋を探して", "駅前に一軒あります。", guessed("すし屋を予約して"))  # copy: voice
    assert _shown(page) == "すし屋を予約して"  # copy: voice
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


def test_typing_or_leaving_the_chat_cancels_a_guess_under_way(app, model, browser):
    page, box = _page(browser, app)
    model.script(say(CAFE[1]), say("Booked."))
    model.script(hang(), hang(), purpose="suggest")
    box.click()
    box.fill(CAFE[0])
    box.press("Enter")
    until(lambda: len(model.asked("suggest")) >= 1, step=0.05, what="the first guess asked")
    box.press_sequentially("B")
    assert _ended(model)
    box.fill("Book a table there")
    box.press("Enter")
    until(lambda: len(model.asked("suggest")) >= 2, step=0.05, what="the second guess asked")
    page.page.locator("#side-settings").click()
    assert _ended(model)
    assert page.page.locator(GHOST).count() == 0 and page.errors == []


def test_a_guess_is_let_go_in_the_page_though_its_stop_did_not_reach_the_service(app, model, browser):
    page, box = _page(browser, app)
    page.page.route("**/api/chat/suggest/stop", lambda route: route.abort())
    model.script(say(CAFE[1]))
    model.script(hang(), purpose="suggest")
    box.click()
    box.fill(CAFE[0])
    box.press("Enter")
    until(lambda: len(model.asked("suggest")) >= 1, step=0.05, what="the guess asked")
    with page.page.expect_event("requestfailed", lambda request: request.url.endswith("/api/chat/suggest/stop")):
        box.press_sequentially("B")
    page.settle()
    assert page.page.locator(GHOST).count() == 0 and box.input_value() == "B" and page.errors == []
    # The model call the page could not end is ended here, as the stop would have.
    assert app.post("/api/chat/suggest/stop", {"chat": "main"}).status_code == 200
    assert _ended(model)


def test_switched_off_in_settings_none_is_asked_for(app, model, browser):
    page, box = _page(browser, app)
    page.page.locator("#side-settings").click()
    page.page.locator(".setup-nav-item[data-part=device]").click()
    switch = page.page.get_by_role("switch", name="Suggest your next message")
    page.page.wait_for_function("() => document.querySelector('#setup-switch-suggest')?.disabled === false")
    assert switch.is_checked()
    with page.page.expect_response(lambda answer: answer.url.endswith("/api/suggest/settings")
                                   and answer.request.method == "POST"):
        switch.click()
    assert not switch.is_checked() and app.get("/api/suggest/settings").json() == {"on": False}
    page.reload()
    page.page.locator("#side-settings").click()
    page.page.locator(".setup-nav-item[data-part=device]").click()
    switch = page.page.get_by_role("switch", name="Suggest your next message")
    page.page.wait_for_function("() => document.querySelector('#setup-switch-suggest')?.disabled === false")
    assert not switch.is_checked()
    page.page.locator("#side-main").click()
    box = page.page.locator(".chat-input:visible")
    model.script(say(CAFE[1]))
    with page.page.expect_response(lambda answer: "/api/chat/suggest" in answer.url) as asked:
        box.fill(CAFE[0])
        box.press("Enter")
    assert asked.value.json() == {"text": ""} and model.asked("suggest") == []
    assert page.page.locator(GHOST).count() == 0 and page.errors == []


def test_in_a_contrast_theme_the_suggestion_still_differs_from_what_is_typed(app, browser):
    page, box = _page(browser, app)
    page.page.emulate_media(forced_colors="active")
    _replied(page, box, *CAFE, guessed(SUNDAY))
    assert _shown(page) == SUNDAY
    box.press_sequentially("What t")
    assert _shown(page) == "ime does it open on Sunday?"
    typed, copy, ghost = box.evaluate("""(node) => [node, node.nextElementSibling.firstChild,
      node.nextElementSibling.querySelector(".suggest-ghost")].map((one) => getComputedStyle(one).color)""")
    # The copy's own text stays clear, so what is typed is drawn once; the suggestion is the theme's dimmed text.
    assert copy == "rgba(0, 0, 0, 0)" and ghost not in (typed, copy)
    box.fill("")
    assert _shown(page) == SUNDAY
    assert box.evaluate("(node) => getComputedStyle(node, '::placeholder').color") == "rgba(0, 0, 0, 0)"
    assert page.errors == []


def test_the_copy_keeps_the_boxs_exact_place_and_width_at_any_fraction_of_a_pixel(app, browser):
    # Whole-pixel widths wrap a line's last word early or late; the copy follows the box to a fraction of a pixel.
    page, box = _page(browser, app)
    _replied(page, box, *CAFE, guessed("Write a short note to the building manager about the broken lift " * 2))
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


def test_in_the_pets_small_chat_esc_puts_the_suggestion_away_before_the_window(app, browser):
    page, box = _page(browser, app, path="/compact", bridge=True)
    _replied(page, box, *CAFE, guessed(SUNDAY))
    assert _shown(page) == SUNDAY
    box.press("Escape")
    assert page.page.locator(GHOST).count() == 0
    assert "away" not in [call[0] for call in page.calls()]
    box.press("Escape")
    assert "away" in [call[0] for call in page.calls()]
    assert page.errors == []
