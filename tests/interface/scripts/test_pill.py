"""The pill at the top of the screen (pill.js) with a stand-in for its window's bridge: the words, the line to type in, the
bubble and Stop as a run goes on, is paused, asks and ends; that what is typed on it reaches the run or the chat; and that a
question is the chat's own, answered once, whose buttons Enter does not press."""
from __future__ import annotations

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured
from harness.wait import until

from mibo.shell import checkpoint
from mibo.text import i18n, langs

pytestmark = pytest.mark.browser

RUN = {"on": "work", "doing": "Filling in form", "halted": "", "rests": False, "busy": False, "reply": [0, ""], "chat": "main",
       "mark": True, "low": False, "came": 1}
OPEN = "paPill.open({ mark: true, low: false, came: 1, lang: paI18n.lang })"
WORDS = "#words"
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="


@pytest.fixture
def pill(app, app_window, browser):
    app.post("/api/look/toured")
    measured(app)
    app_window.pill_key = "pill"

    def opened(lang: str = "en", **size):
        page = browser.open(app, "/pill", lang=lang, bridge=True, before="sessionStorage.setItem('mibo-press', 'pill');",
                            **(size or {"width": 480, "height": 520}))
        page.page.locator("#mark svg").wait_for()
        page.told = 0

        def at(**change) -> None:
            page.told += 1
            page.page.evaluate("(now) => paPill.at(now)", {**RUN, "lang": lang, **change, "n": page.told})
        page.at = at
        page.asked = lambda name: [args for one, *args in page.page.evaluate("__bridge") if one == name]
        page.say = lambda key, **values: i18n.t(f"pill.{key}", lang, **values)
        return page
    return opened


def _box(page, name: str) -> dict:
    page.page.wait_for_function("() => !document.getElementById('pill').getAnimations().some((one) => one.playState === 'running')")
    page.page.wait_for_timeout(60)
    return page.page.locator(name).bounding_box()


@pytest.mark.parametrize("lang", langs.CODES)
def test_at_work_it_is_a_few_words_and_stop_and_a_pause_says_whether_it_goes_on_by_itself(pill, lang):
    page = pill(lang)
    page.at()
    words, go, stop = (page.page.locator(name) for name in (WORDS, "#go", "#stop"))
    assert words.inner_text() == "Filling in form" and stop.is_visible() and go.is_hidden() and page.page.locator("#input").is_hidden()
    assert _box(page, "#pill")["height"] == 36
    page.at(doing="")
    assert words.inner_text() == page.say("working")
    for change, why in (({"rests": True}, "changed"), ({"rests": True, "busy": True}, "busy")):
        page.at(halted="paused", **change)
        assert words.inner_text() == page.say("rests") and why and page.say(why) in words.get_attribute("title")
        assert go.is_hidden() and stop.is_visible(), "it goes on by itself: nothing to press but Stop"
    page.at(halted="paused")
    assert words.inner_text() == page.say("paused") and words.get_attribute("title") == page.say("changed")
    assert go.is_visible() and stop.is_visible(), "it waits for Continue, and Stop stays"
    go.click()
    assert page.asked("go") == [[]]
    page.at(halted="stopped")
    assert words.inner_text() == i18n.t("using.stopping", lang) and go.is_hidden()
    assert page.errors == [] and page.missing_words(lang) == []


@pytest.mark.parametrize("lang", langs.CODES)
def test_on_their_turn_it_says_what_is_theirs_to_do_and_continue_stands(pill, lang):
    """A part handed to the person (desk/strip.py YOURS): it goes on by itself once the page moved on, and on Continue."""
    page = pill(lang)
    page.at(halted="paused", yours=True, doing="Sign in to GitHub")
    words, go, stop = (page.page.locator(name) for name in (WORDS, "#go", "#stop"))
    shown = page.say("yours", what="Sign in to GitHub")
    assert words.inner_text() == shown and page.say("yoursWhy") in words.get_attribute("title")
    assert go.is_visible() and go.inner_text() == i18n.t("using.go", lang) and stop.is_visible()
    assert [said for (said,) in page.asked("speak")][-1] == f"{shown}\n{page.say('yoursWhy')}"
    assert _box(page, "#pill")["width"] <= 300
    go.click()
    assert page.asked("go") == [[]]
    page.at()
    assert words.inner_text() == "Filling in form" and go.is_hidden()
    assert page.errors == [] and page.missing_words(lang) == []


@pytest.mark.parametrize("lang", langs.CODES)
def test_its_own_words_are_read_whole_and_it_stays_small(pill, lang):
    page = pill(lang)
    cut = "(node) => node.scrollWidth - node.clientWidth"
    for change in ({"doing": ""}, {"halted": "paused"}, {"halted": "paused", "rests": True}, {"halted": "stopped"}):
        page.at(**change)
        assert _box(page, "#pill")["width"] <= 300 and page.page.locator(WORDS).evaluate(cut) <= 1, change
    page.at(doing="")
    fixed = _box(page, "#pill")["width"]
    page.at(doing="A very long description of the step under way")
    # One width at work, as wide as its own pause words need in this language and font (220 where they fit the least).
    assert _box(page, "#pill")["width"] == fixed and (fixed == 220 or lang != "en") and page.page.locator(WORDS).evaluate(cut) > 0
    page.page.locator(WORDS).click()
    hint = """() => { const pen = document.createElement('canvas').getContext('2d'), box = document.getElementById('input'), style = getComputedStyle(box);
      pen.font = style.font; return [pen.measureText(box.placeholder).width, box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)]; }"""
    wide, room = page.page.evaluate(hint)
    assert wide <= room + 1 and _box(page, "#pill")["width"] == 240 and page.page.locator("#stop").is_visible()


@pytest.mark.parametrize("lang", langs.CODES)
def test_while_it_shows_them_a_place_one_key_hands_the_rest_over_and_a_drawing_has_one_that_wipes_it(pill, lang):
    page = pill(lang)
    words, go, stop = (page.page.locator(name) for name in (WORDS, "#go", "#stop"))
    page.at(on="show", drawing=False, doing="Open the calendar")
    assert words.inner_text() == "" and go.inner_text() == page.say("finish") and stop.is_visible()
    face, key = _box(page, "#mark"), _box(page, "#go")
    assert key["x"] - face["x"] - face["width"] <= 8 and _box(page, "#pill")["width"] <= 260
    assert [said for (said,) in page.asked("speak")] == ["Open the calendar"], "a screen reader hears what the note says"
    go.click()
    stop.click()
    assert page.asked("go") == [[]] and page.asked("stop") == [[]]
    page.at(on="show", drawing=True, doing="")
    assert go.inner_text() == page.say("wipe") and stop.is_hidden(), "nothing is under way that could be stopped"
    # The turn it was drawn in is over: the drawing stands, and the key with it.
    page.at(on="over", status="done")
    page.at(on="show", drawing=True, doing="")
    page.page.wait_for_timeout(3600)
    assert go.is_visible() and not page.asked("away")
    page.at(on="over", status="wiped", drawing=True)
    until(lambda: page.asked("away"))
    assert page.errors == [] and page.missing_words(lang) == []


def test_it_grows_with_what_is_typed_and_then_the_text_scrolls(pill):
    page = pill()
    page.page.evaluate(OPEN)
    first = _box(page, "#pill")
    page.page.keyboard.type("Compare the prices of the three courses")
    second = _box(page, "#pill")
    page.page.keyboard.type(" and tell me which of them still has two places on Friday")
    third = _box(page, "#pill")
    assert first["width"] == 240 < second["width"] < third["width"] == 420 and first["height"] == third["height"] == 36
    assert page.page.locator("#input").evaluate("(node) => node.scrollLeft + node.clientWidth >= node.scrollWidth - 1")


def test_what_is_typed_reaches_the_run_which_goes_on_and_its_answer_is_a_bubble_that_goes(pill):
    page, sent = pill(), []
    page.page.route("**/api/programs/say", lambda route: (sent.append(route.request.post_data_json), route.fulfill(json={"ok": True, "seq": 3})))
    page.at()
    # Typed at, it is the line, and the first letter is in it.
    page.page.keyboard.type("Make it Friday")
    assert page.page.locator(WORDS).is_hidden() and page.page.locator("#stop").is_visible()
    page.page.keyboard.press("Enter")
    # Its requests are answered while the page is asked something, never while the test only waits.
    until(lambda: page.asked("back") and sent)
    assert sent == [{"text": "Make it Friday", "pasted": []}] and page.asked("stop") == []
    assert page.page.locator("#input").input_value() == "" and page.asked("back") == [[]]
    bubble = page.page.locator("#bubble")
    assert bubble.inner_text() == page.say("got")
    page.at(reply=[1, "The date is now Friday, 8 January."])
    assert bubble.inner_text() == "The date is now Friday, 8 January." and page.page.locator(WORDS).inner_text() == "Filling in form"
    bubble.hover()
    page.page.wait_for_timeout(4500)
    assert bubble.is_visible(), "the pointer on it holds it"
    page.page.mouse.move(5, 500)
    bubble.wait_for(state="hidden", timeout=8000)


def test_a_screen_reader_hears_each_state_once_and_no_step(pill):
    """The window has seldom the focus: it says them itself (window/pill.py speak)."""
    page = pill()
    page.at()
    page.at(doing="Typing the title")
    page.at(halted="paused", rests=True)
    page.at(halted="paused", rests=True, doing="Checking")
    page.at(reply=[1, "The date is now Friday."])
    assert [said for (said,) in page.asked("speak")] == [
        page.say("working"), f"{page.say('rests')}\n{page.say('changed')}", page.say("working"), "The date is now Friday."]


def test_stop_and_esc_twice_stop_the_run_and_one_esc_gives_the_keys_back(pill):
    page = pill()
    page.at()
    page.page.locator("#stop").click()
    assert page.asked("stop") == [[]]
    page.page.locator(WORDS).click()
    page.page.keyboard.press("Escape")
    assert page.asked("stop") == [[]] and page.page.locator(WORDS).is_visible()
    page.page.wait_for_timeout(1100)
    page.page.locator(WORDS).click()
    page.page.keyboard.press("Escape")
    page.page.keyboard.press("Escape")
    assert page.asked("stop") == [[], []]


@pytest.mark.parametrize("lang", langs.CODES)
def test_stop_does_not_move_away_from_the_pointer_nor_from_a_hand_on_its_way(pill, lang):
    """The words changed a second after the asking and Stop went 50 px to the right: ten of eighteen clicks missed it (2026-12-26).
    A hand on its way to Stop pauses the run, so the pause's words fit where the work's did in every language."""
    page = pill(lang)
    page.at(doing="Filling in the whole form")
    before = _box(page, "#stop")
    for hovers in (False, True):
        if hovers:
            page.page.locator("#stop").hover()
        for change in ({"doing": "Checking"}, {"doing": ""}, {"halted": "paused"}, {"halted": "paused", "rests": True}, {"on": "turn"},
                       {"halted": "stopped"}, {"doing": "Filling in the whole form"}):
            page.at(**change)
            assert _box(page, "#stop") == before, change


def test_a_line_opened_at_work_and_left_empty_gives_the_words_their_place_again(pill):
    page = pill()
    page.at()
    page.page.locator(WORDS).click()
    for n in range(12):
        page.page.wait_for_timeout(500)
        # What it is told meanwhile keeps it open no longer.
        page.at(doing=f"Step {n}")
    assert page.asked("back") == [[]] and page.page.locator(WORDS).is_visible()


def test_what_they_are_writing_on_it_as_the_work_begins_stays_and_is_written_on(pill):
    """(2026-12-25: brought up over the app's own window it lost the rest of the sentence, Enter included.)"""
    page = pill()
    p = page.page
    p.evaluate(OPEN)
    p.keyboard.type("please also tell ")
    page.at()
    p.keyboard.type("Zhou")
    assert p.locator("#input").input_value() == "please also tell Zhou" and p.locator("#input").is_visible() and page.asked("back") == []
    p.evaluate("document.getElementById('input').value = ''")
    page.at(on="over", status="ended")
    page.at()
    p.keyboard.type("and")
    assert p.locator("#input").input_value() == "and" and page.errors == []


def test_a_turn_that_ended_is_not_said_to_be_done(pill, app):
    """Whether what was asked came of it stands in the reply."""
    page = pill()
    app.workspace.main_chat.append([{"role": "user", "text": "Pick the 15th"}, {"role": "assistant", "text": "The day was not found."}])
    page.at()
    page.at(on="turn", status="ended", note="")
    page.at(on="over", status="ended")
    page.page.locator(WORDS).get_by_text(page.say("ended"), exact=True).wait_for()
    assert page.page.evaluate("document.body.dataset.eyes") == "words"


def test_dragged_it_is_not_pressed_and_its_menu_does_what_it_says(pill):
    page = pill()
    page.at()
    box = _box(page, WORDS)
    x, y = box["x"] + 20, box["y"] + 18
    page.page.mouse.move(x, y)
    page.page.mouse.down()
    page.page.mouse.move(x + 12, y)
    page.page.mouse.up()
    assert page.asked("drag") == [[]] and page.page.locator("#input").is_hidden()
    menu = page.page.locator("#menu")

    def choose(words: str) -> None:
        page.page.locator(WORDS).click(button="right")
        menu.get_by_text(words, exact=True).click()
    choose(page.say("hideMark"))
    assert page.asked("mark") == [[False]] and page.page.locator("#mark").is_hidden() and menu.is_hidden()
    choose(page.say("showMark"))
    choose(page.say("middle"))
    choose(i18n.t("using.stop", "en"))
    assert page.asked("mark")[-1] == [True] and page.asked("middle") == [[]] and page.asked("stop") == [[]]
    page.page.locator(WORDS).click(button="right")
    page.page.keyboard.press("Escape")
    assert menu.is_hidden() and len(page.asked("stop")) == 1


@pytest.mark.parametrize("low", [False, True])
def test_the_window_takes_the_pointer_where_the_page_draws_and_nowhere_when_it_is_away(pill, low):
    page = pill()
    page.at(reply=[1, "The date is now Friday."], low=low)
    box, bubble = _box(page, "#pill"), _box(page, "#bubble")
    assert box["y"] == (520 - 16 - 36 if low else 16) and (bubble["y"] < box["y"]) is low
    parts = page.asked("shape")[-1][0]
    assert len(parts) == 2
    for part, drawn in zip(parts, (box, bubble)):
        assert part[0] < drawn["x"] and part[0] + part[2] > drawn["x"] + drawn["width"] and part[2] < drawn["width"] + 20
    page.page.evaluate("paPill.close()")
    page.page.wait_for_function("() => __bridge.some(([name]) => name === 'away')")
    assert page.asked("shape")[-1][0] == []


def test_opened_by_the_keys_it_is_a_line_alone_and_the_answer_is_read_under_it(pill, model):
    page = pill()
    p, read = page.page, []
    p.route("**/api/compose", lambda route: route.fulfill(json={"window": True, "clipboard": "text"}))
    p.route("**/api/compose/window", lambda route: (read.append("window"), route.fulfill(json={"picture": PNG})))
    p.evaluate(OPEN)
    assert [one for one in ("#words", "#go", "#stop", "#picture", "#bubble", "#menu") if p.locator(one).is_visible()] == []
    assert p.evaluate("document.activeElement.id") == "input" and read == []
    # The window in front goes along when it is asked for: the menu by the arrow down, and Enter there.
    offer = p.locator("#menu").get_by_text(i18n.t("plus.offer", "en", what=i18n.t("plus.window", "en")), exact=True)
    until(lambda: (p.keyboard.press("Escape") if p.locator("#menu").is_visible() else None, p.keyboard.press("ArrowDown"), offer.is_visible())[-1])
    p.keyboard.press("Enter")
    p.locator("#picture").wait_for()
    assert read == ["window"]
    p.locator("#picture").click()
    assert p.locator("#picture").is_hidden()
    model.script(say("It is at **six**.\n\nThe next one is at nineteen."))
    p.keyboard.type("When is low tide?")
    p.keyboard.press("Enter")
    p.locator("#bubble").get_by_text("The next one is at nineteen.").wait_for()
    assert page.app.get("/api/chat/history").json()["messages"][0]["text"] == "When is low tide?"
    # The run the turn had tells its end too: the words stay.
    page.at(on="over", status="done")
    p.wait_for_timeout(400)
    assert p.locator("#bubble .say strong").inner_text() == "six" and p.locator("#input").is_visible()
    p.locator("#bubble .pill-more").click()
    assert page.asked("full")[-1][0]["goto"] == "chat" and page.errors == []


def test_pressed_as_it_goes_it_stays_and_says_which_time_it_went(pill):
    page = pill()
    page.page.evaluate(OPEN)
    page.page.evaluate("paPill.close(); paPill.press({ mark: true, low: false, came: 2, lang: 'en' })")
    page.page.wait_for_timeout(400)
    assert page.asked("away") == [] and page.page.evaluate("document.body.className") == "line"
    page.page.evaluate("paPill.press({ mark: true, low: false, came: 3, lang: 'en' })")
    page.page.wait_for_function("() => __bridge.some(([name]) => name === 'away')")
    assert page.asked("away") == [[3]]


@pytest.mark.parametrize("told", ["at", "open", "another window"])
def test_it_follows_a_change_of_language_without_starting_again(pill, told):
    """Changed while its page was at rest it hears so as it is opened: starting again would lose that."""
    page = pill()
    page.page.evaluate("window.kept = true")
    if told == "at":
        page.at(halted="paused")
        page.at(halted="paused", lang="fr")
    elif told == "open":
        page.page.evaluate(OPEN)
        page.page.evaluate(OPEN.replace("paI18n.lang", "'fr'"))
    else:
        page.at(halted="paused")
        page.page.evaluate("new BroadcastChannel('mibo-language').postMessage('fr')")
    if told == "open":
        page.page.locator(f'#input[placeholder="{i18n.t("pill.ask", "fr")}"]').wait_for()
    else:
        page.page.locator(WORDS).get_by_text(i18n.t("pill.paused", "fr"), exact=True).wait_for()
        assert page.page.locator("#go").inner_text() == i18n.t("using.go", "fr")
    assert page.page.evaluate("window.kept") and page.errors == []


def test_with_nothing_to_say_it_goes_as_another_window_comes_and_an_answer_stays_to_be_read(pill, model):
    page = pill()
    page.page.evaluate(OPEN)
    page.page.keyboard.type("What day is it")
    page.page.evaluate("paPill.left()")
    page.page.wait_for_function("() => __bridge.some(([name]) => name === 'away')")
    assert page.page.locator("#input").input_value() == "What day is it"
    model.script(say("Friday."))
    page.page.evaluate(OPEN)
    page.page.keyboard.press("Enter")
    page.page.locator("#bubble").get_by_text("Friday.").wait_for()
    page.page.evaluate("paPill.left()")
    page.page.wait_for_timeout(400)
    assert len(page.asked("away")) == 1 and page.page.locator(WORDS).inner_text() == page.say("done")
    page.page.wait_for_function("() => __bridge.filter(([name]) => name === 'away').length === 2", timeout=9000)


@pytest.fixture
def notes(app, tmp_path, monkeypatch):
    """notes.txt in a granted folder where no checkpoint keeps a file: rewriting it is asked on a card."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("old\n", encoding="utf-8")
    granted(app, place)
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 1)
    return place / "notes.txt"


def test_the_chats_question_hangs_under_it_enter_presses_nothing_and_a_press_answers_it_in_both(pill, app, model, notes):
    page = pill()
    model.script(call("read_file", path="notes.txt", folder=str(notes.parent)), call("write_file", path="notes.txt", content="new\n", folder=str(notes.parent)), say("Rewritten."))
    p = page.page
    p.evaluate(OPEN)
    p.keyboard.type("Rewrite notes.txt")
    p.keyboard.press("Enter")
    p.locator("#bubble.asking .pill-choice").nth(1).wait_for()
    asked = next(m for m in app.get("/api/chat/history").json()["messages"] if m.get("ask"))
    assert asked["text"] == f"{p.locator('.pill-why').inner_text()} {p.locator('#bubble strong').inner_text()}".strip()
    assert p.locator(".pill-choice").count() == 2 and p.locator("#stop").is_visible()
    before = notes.read_text(encoding="utf-8")
    p.keyboard.press("Enter")
    p.locator(WORDS).click()
    p.keyboard.press("Enter")
    p.wait_for_timeout(300)
    assert notes.read_text(encoding="utf-8") == before and p.locator(".pill-choice").count() == 2
    p.wait_for_timeout(500)
    p.locator(".pill-choice").last.click()
    p.locator("#bubble").get_by_text("Rewritten.").wait_for()
    kept = next(m for m in app.get("/api/chat/history").json()["messages"] if m.get("ask"))
    assert kept["ask"]["state"] == "yes" and page.errors == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_nothing_behind_it_shows_through(pill, scheme):
    """A question is read before it is paid: no words of the page behind the window stand between its own."""
    page = pill()
    page.page.emulate_media(color_scheme=scheme)
    grounds = page.page.evaluate("""() => ["#pill", "#bubble", "#menu"].map((one) => {
      const style = getComputedStyle(document.querySelector(one)); return [style.backgroundColor, style.opacity]; })""")
    assert grounds == [["rgb(30, 32, 38)", "1"]] * 3


def test_where_they_are_in_the_apps_window_the_question_is_asked_there_alone(pill, app):
    page = pill()
    room = app.workspace.main_chat
    room.append([{"role": "assistant", "text": "Delete a.txt?", "ask": {"id": "q", "state": "waiting", "tier": "card", "act": "Delete", "decline": "Cancel",
                                                                        "kind": "command", "detail": {}}}])
    page.at()
    bubble = page.page.locator("#bubble.asking")
    bubble.wait_for()
    page.at(home=True)
    bubble.wait_for(state="detached")
    assert page.page.locator("#bubble").is_hidden() and page.page.locator(WORDS).inner_text()
    page.at(home=False)
    bubble.wait_for()
    assert page.errors == []


@pytest.mark.parametrize("yes", [True, False])
def test_an_ordinary_question_takes_the_word_of_its_button_as_typed_and_a_no_as_pressed(pill, app, yes):
    page, sent = pill(), []
    app.workspace.main_chat.append([{"role": "user", "text": "Send it"}, {"role": "assistant", "text": "Send this message in Chat. Continue?", "ask": {
        "id": "q1", "state": "waiting", "kind": "desk_action", "tier": "plain", "detail": {"quote": "Friday at three."}}}])
    page.page.route("**/api/confirm", lambda route: (sent.append(route.request.post_data_json), route.fulfill(json={"ok": True, "yes": yes})))
    page.at()
    page.page.locator("#bubble.asking").wait_for()
    assert page.page.locator("#bubble blockquote").inner_text() == "Friday at three."
    if yes:
        page.page.wait_for_timeout(800)
    page.page.locator(".pill-choice").nth(int(yes)).click()
    until(lambda: page.page.wait_for_timeout(20) or sent)
    assert sent == [{"id": "q1", "text": i18n.t("using.go", "en"), "pasted": []} if yes else {"id": "q1", "choice": "no"}]


def test_a_click_meant_for_the_program_under_it_is_no_yes(pill, app):
    """The question came up under a resting mouse, and its paying button took the first click (2026-12-26)."""
    page, sent = pill(), []
    app.workspace.main_chat.append([{"role": "user", "text": "Pay"}, {"role": "assistant", "text": "Pay 48?", "ask": {
        "id": "q1", "state": "waiting", "kind": "desk_action", "tier": "card", "act": "Pay 48", "decline": "Cancel"}}])
    page.page.route("**/api/confirm", lambda route: (sent.append(route.request.post_data_json), route.fulfill(json={"ok": True, "yes": True})))
    page.at()
    yes = page.page.locator(".pill-choice.yes")
    yes.wait_for()
    box = yes.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.at(home=True)
    page.page.mouse.move(x, y)
    page.at()
    yes.wait_for()
    # Chromium tells of the resting mouse as the button comes under it.
    page.page.mouse.move(x, y)
    for _ in range(4):
        page.page.mouse.click(x, y)
        page.page.wait_for_timeout(350)
    assert sent == []
    page.page.mouse.move(x + 8, y)
    page.page.mouse.click(x + 8, y)
    until(lambda: page.page.wait_for_timeout(20) or sent)
    assert sent == [{"id": "q1", "choice": "yes"}]


def test_how_a_run_ended_stands_a_moment_and_what_waits_on_the_person_stays(pill, app):
    page = pill()
    app.workspace.main_chat.append([{"role": "user", "text": "Book it"}, {"role": "assistant", "text": "Booked for **Friday**. The receipt is in your mail."}])
    page.at()
    page.at(on="turn", status="done", note="")
    page.at(on="over", status="done")
    words, bubble = page.page.locator(WORDS), page.page.locator("#bubble")
    words.get_by_text(page.say("done")).wait_for()
    # Asked in the app's window, which is behind the page now: the answer's first sentence, and the way to the rest.
    assert bubble.inner_text() == f"Booked for Friday.\n{i18n.t('compact.full', 'en')}" and page.page.locator("#stop").is_hidden()
    assert page.page.evaluate("document.body.dataset.eyes") == "glad"
    page.page.mouse.move(5, 500)
    page.page.wait_for_timeout(3600)
    assert bubble.is_visible() and page.asked("away") == [], "it stands long enough to be read"
    page.page.wait_for_function("() => __bridge.some(([name]) => name === 'away')", timeout=9000)
    page.at()
    page.at(on="over", status="done")
    bubble.locator(".pill-more").click()
    assert page.asked("full")[-1][0]["goto"] == "chat"
    page.page.wait_for_function("() => __bridge.filter(([name]) => name === 'away').length > 1", timeout=9000)
    page.page.evaluate(OPEN)
    page.page.wait_for_timeout(3600)
    assert page.page.locator("#input").is_visible() and len(page.asked("away")) == 2, "opened again meanwhile it stays"
    # The hand on it before the run ends, as for a press: on a busy machine the words may still be moving when their
    # four seconds are up, and under the pointer they stay.
    page.page.locator("#pill").hover()
    page.at()
    page.at(on="over", status="done")
    words.get_by_text(page.say("done")).wait_for()
    words.click()
    assert page.asked("full")[-1][0]["goto"] == "chat"
    page.page.wait_for_function("() => __bridge.filter(([name]) => name === 'away').length > 2", timeout=9000)
    # Whatever it did on the screen, the answer reads the same.
    page.at()
    page.at(on="over", status="looked")
    bubble.wait_for()
    assert bubble.inner_text().startswith("Booked for Friday.\n") and words.inner_text() == page.say("done")
    page.at()
    page.at(on="over", status="asked")
    words.get_by_text(page.say("unfinished")).wait_for()
    page.page.mouse.move(5, 500)
    gone = len(page.asked("away"))
    page.page.wait_for_timeout(5500)
    assert bubble.is_visible() and len(page.asked("away")) == gone
    page.at()
    page.at(on="over", status="stopped")
    words.get_by_text(page.say("stopped")).wait_for()
    page.page.wait_for_function("(n) => __bridge.filter(([name]) => name === 'away').length > n", arg=gone, timeout=9000)
