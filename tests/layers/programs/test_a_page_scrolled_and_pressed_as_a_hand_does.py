"""Moving about a page of their browser and what a step says came of it (desk/pagehands.py, desk/pageacts.py, system/win32.py):
scroll_to says words are in sight only once they are brought there; a page that goes on is loaded for a while, not for minutes; the
wheel turns over a point, with keys held through a click or a drag; forward goes forward; a tab a link opens is told as one; a quiet
press that shows nothing is made by the pointer; a link is done once the window is at its address; the picture says what the lines
do not; a drag goes at a hand's pace; and short words are found as whole words. (2027-01-02: the real-use trials on public sites, runs
53080922249, 53080780155, 53081827899, 53082653230 and 53083180594.)"""
from __future__ import annotations

import asyncio
import json
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands

from mibo.desk import page, pageacts, pagehands
from mibo.safety.review import Verdict
from mibo.system import access, win32
from mibo.web import pagetext

URL = "https://lists.example.com/items"


def _showing(monkeypatch, hands, brought=lambda node: None):
    """Scrolling that brings an element into sight, and `brought(node)` for what the page loads as it is scrolled."""
    def show(node):
        node.real.off = False
        brought(node)
    monkeypatch.setattr(access, "show", show)
    monkeypatch.setattr(hands.page.acts, "shown", lambda node: (show(node), node.taken(node.parent))[1] if node.off else node)
    monkeypatch.setattr(pagehands, "LOADS_S", 0.1)
    monkeypatch.setattr(pagehands.time, "sleep", lambda s: None)


def test_words_below_the_fold_are_brought_into_sight_before_scroll_to_says_so(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"), Element("text", "Item 1", off=True))
    _showing(monkeypatch, hands)
    got = hands.step("scroll_to", text="Item 1")
    assert got["status"] == "ok" and "in sight now" in got["lines"][0]
    assert not next(n for n in hands.doc.under() if n.name == "Item 1").off


def test_words_the_page_holds_out_of_sight_and_cannot_bring_into_it_are_not_said_to_show(monkeypatch, tmp_path):
    """The page's lines hold what is scrolled away: SortableJS's "Item 1" answered ok in 0.1 s at the page's top."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"), Element("text", "Item 1", off=True))
    _showing(monkeypatch, hands)
    monkeypatch.setattr(hands.page.acts, "shown", lambda node: node)
    got = hands.step("scroll_to", text="Item 1")
    assert got["status"] == "failed" and "as far as the page goes" in got["lines"][0]


def test_an_endless_feed_is_scrolled_for_a_while_and_said_to_go_on(monkeypatch, tmp_path):
    """dev.to took 317 to 387 s to fail scroll_to."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Post 0", off=True))
    posts = iter(range(1, 10_000))

    def more(node):
        post = Element("text", f"Post {next(posts)}", off=True, rect=(20, 100 + 30 * len(hands.doc.kids), 200, 24))
        post.parent = hands.doc
        hands.doc.kids.append(post)
    _showing(monkeypatch, hands, more)
    monkeypatch.setattr(hands.page.acts, "shown", lambda node: node)
    clock = iter(range(0, 10_000, 5))
    monkeypatch.setattr(pagehands.time, "monotonic", lambda: next(clock))
    got = hands.step("scroll_to", text="never there")
    assert got["status"] == "failed" and "the page goes on" in got["lines"][0] and len(hands.doc.kids) < pagehands.SCROLLS


def test_reading_a_feed_to_its_end_stops_at_what_one_read_carries_and_says_it_goes_on(monkeypatch, tmp_path):
    """dev.to gave 460k to 533k characters."""
    hands = Hands(monkeypatch, tmp_path, URL, *(Element("text", f"A long post about something, number {n}") for n in range(40)))
    _showing(monkeypatch, hands, lambda node: None)
    monkeypatch.setattr(pagehands, "READ_MOST", 200)
    got = hands.page.steps([{"do": "read", "what": "read it", "more": "all"}])
    assert len(got["texts"][0]["text"]) == 200 and got["texts"][0]["goes_on"] and "goes on past what was read" in got["lines"][0]


def test_their_stop_while_a_feed_is_read_to_its_end_ends_the_read(monkeypatch, tmp_path):
    """A read to the end loads for LOADS_MOST_S: their Stop holds between the screens, as it does in scroll_to, and what was read
    goes with it as a page that goes on."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Post 0", off=True))
    posts = iter(range(1, 10_000))

    def more(node):
        post = Element("text", f"Post {next(posts)}", off=True, rect=(20, 100 + 30 * len(hands.doc.kids), 200, 24))
        post.parent = hands.doc
        hands.doc.kids.append(post)
    _showing(monkeypatch, hands, more)
    hands.page.desk.held = lambda: "stopped" if len(hands.doc.kids) > 2 else ""
    got = hands.page.steps([{"do": "read", "what": "read it", "more": "all"}])
    assert got["status"] == "stopped" and got["lines"][0].startswith("[stopped] read the page") and len(hands.doc.kids) == 3
    assert got["texts"][0]["goes_on"] and "Post 1" in got["texts"][0]["text"]


def test_a_page_read_only_as_far_as_one_read_goes_is_not_told_as_read_to_its_end():
    async def ask(system, messages):
        return json.dumps({"answer": "some of them", "found": "partly"})

    async def more(how):
        return "## Posts\n- one\n- two\n- three", True
    got = asyncio.run(pagetext.answer(ask, "list every post", "## Posts\n- one", 50_000, more=more, goes_on=True))
    assert "loaded to its end" not in got["read"] and "goes on past what was read" in got["read"]


def test_short_words_are_found_as_whole_words_and_before_controls_that_only_hold_them(monkeypatch, tmp_path):
    """Drag by words "A" found "Elemental Selenium" and "Sauce Labs" (the-internet.herokuapp.com)."""
    header = Element("text", "A", rect=(80, 300, 20, 20))
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Elemental Selenium", value="https://e.example.org/"),
                  Element("link", "Sauce Labs", value="https://s.example.org/"), header)
    assert hands.page._point({"do": "drag", "text": "A"}) == (90, 310)
    assert hands.page._target({"do": "click", "text": "Labs"}) == hands.ref("Sauce Labs")
    with pytest.raises(pagehands.uia.Refused):
        hands.page._point({"do": "click", "text": "S"})


def test_two_chinese_characters_are_a_word_found_within_longer_words(monkeypatch, tmp_path):
    """A shop header's menu "更多 ▾" hovered by the words "更多" (tools/opsite t23)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "更多 ▾", rect=(80, 300, 60, 20)))
    assert hands.page._point({"do": "hover", "text": "更多"}) == (110, 310)


def test_the_wheel_turns_over_a_ref_or_a_point_a_notch_at_a_time_and_is_not_reviewed(monkeypatch, tmp_path):
    """The grid of AG Grid scrolls on its own, where scroll_to moved the page alone."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "Grid", Element("button", "Row 1"), rect=(20, 200, 400, 300)))
    turned = []
    monkeypatch.setattr(hands.page.acts, "wheel", lambda at, notches, sideways=False: turned.append((at(), notches, sideways)))
    got = hands.page.steps([{"do": "scroll", "what": "down the grid", "ref": hands.ref("Row 1"), "scroll": "down 40"},
                            {"do": "scroll", "what": "left", "x": 100, "y": 100, "scroll": "Left"}])
    assert got["status"] == "ok" and hands.reviews == [] and hands.cards == []
    assert turned[0][1:] == (-10, False) and turned[1][1:] == (-3, True)
    assert got["lines"][0].startswith("[ok] scroll down 10 over [")


def test_the_wheel_turns_notch_by_notch(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"))
    made, turned = pageacts.Acts(hands.page.view), []
    monkeypatch.setattr(made, "in_one_go", lambda act: act())
    monkeypatch.setattr(win32, "wheel_at", lambda x, y, notches, sideways=False: turned.append((x, y, notches, sideways)))
    monkeypatch.setattr(pageacts.time, "sleep", lambda s: None)
    made.wheel(lambda: (5, 6), -3, sideways=True)
    assert turned == [(5, 6, -1, True)] * 3


def test_a_click_and_a_drag_hold_the_keys_asked_for_and_are_read_first(monkeypatch, tmp_path):
    """Excalidraw pans while Space is held through a drag."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Canvas"))
    clicks, drags = [], []
    monkeypatch.setattr(hands.page.acts, "click", lambda *point, **how: clicks.append(how["hold"]))
    monkeypatch.setattr(hands.page.acts, "drag", lambda points, hold=(): drags.append(hold))
    hands.page.steps([{"do": "click", "what": "x", "x": 100, "y": 100, "keys": "shift"}])
    hands.page.steps([{"do": "drag", "what": "pan", "x": 100, "y": 100, "to_x": 300, "to_y": 100, "keys": "Space+Control"}])
    assert clicks == [(win32.VK["Shift"],)] and drags == [(win32.VK["Space"], win32.VK["Ctrl"])]
    assert [any(f"{key} is held down" in fact for fact in review["facts"]) for review, key in zip(hands.reviews, ("Shift", "Space+Ctrl"))] == [True, True]
    got = hands.page.steps([{"do": "click", "what": "x", "x": 100, "y": 100, "keys": "Win"}])
    assert got["status"] == "failed" and "holds Space, Shift or Ctrl" in got["lines"][0] and len(clicks) == 1
    got = hands.page.steps([{"do": "scroll", "what": "x", "scroll": "sideways"}])
    assert got["status"] == "failed" and "as down 3" in got["lines"][0]


def test_forward_goes_forward_without_a_review_and_fails_where_there_is_no_page_after(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"))
    assert hands.step("forward")["lines"][0] == "[failed] there is no page after this one in the window"
    hands.shell.forward = Element("button", "Forward", rect=(60, 10, 30, 30))
    monkeypatch.setattr(hands.page.acts, "quietly", lambda act, watch=0: act())

    def press(node):
        hands.did.append(("press", node.name))
        hands.doc.value = "https://lists.example.com/later"
    monkeypatch.setattr(access, "press", press)
    got = hands.step("forward")
    assert got["status"] == "ok" and got["lines"][0].startswith("[ok] forward") and ("press", "Forward") in hands.did and hands.reviews == []


def test_a_back_press_that_stays_is_made_by_the_pointer_and_then_fails_honestly(monkeypatch, tmp_path):
    """Firefox's Back button by its ref answered ok on the World War II article and stayed there (run 53188850007)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"))
    hands.shell.back = Element("button", "Back", rect=(20, 10, 30, 30))
    monkeypatch.setattr(hands.page.acts, "quietly", lambda act, watch=0: act())
    monkeypatch.setattr(access, "press", lambda node: hands.did.append(("press", node.name)))
    _pointed(monkeypatch, hands)
    monkeypatch.setattr(pagehands, "LEAVES_S", 0.05)
    got = hands.step("back")
    assert hands.did == [("press", "Back"), ("click", (35, 25))]
    assert got["status"] == "failed" and got["lines"][0].startswith(f"[failed] back: the window stayed at {URL}")


def _pointed(monkeypatch, hands, meanwhile=lambda: None):
    """Real clicks kept in `did`; `meanwhile`: what the page does while the person is waited for."""
    monkeypatch.setattr(hands.page.acts, "in_one_go", lambda act, **how: (meanwhile(), act()))
    monkeypatch.setattr(win32, "click_at", lambda x, y, *how: hands.did.append(("click", (x, y))))


@pytest.mark.parametrize("late", ["loading", "committed while waited for"])
def test_a_back_press_a_slow_page_takes_late_is_never_made_twice(monkeypatch, tmp_path, late):
    """A page that came after LEAVES_S took the quiet press, and the pointer's went back a second page (2027-01-02 checks)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"))
    hands.shell.back = Element("button", "Back", rect=(20, 10, 30, 30))
    monkeypatch.setattr(hands.page.acts, "quietly", lambda act, watch=0: act())

    def press(node):
        hands.did.append(("press", node.name))
        hands.shell.loading = late == "loading"
    monkeypatch.setattr(access, "press", press)
    _pointed(monkeypatch, hands, meanwhile=lambda: _goes(hands, "https://lists.example.com/before"))
    monkeypatch.setattr(pagehands, "LEAVES_S", 0.05)
    got = hands.step("back")
    assert hands.did == [("press", "Back")]
    if late == "loading":
        assert got["status"] == "ok" and got["lines"][0].startswith("[ok] back: the window is on its way to that page")
    else:
        assert got["status"] == "ok" and hands.page.view.url == "https://lists.example.com/before"


def test_whether_the_window_went_is_asked_again_while_the_browser_is_busy_with_a_page(monkeypatch, tmp_path):
    """_went read the window once, which a browser drawing a page may answer with an error."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Top"))
    hands.page.tabs_then = set()
    busy = [True]

    def shell(hwnd):
        if busy.pop() if busy else False:
            raise OSError("the browser answered nothing")
        return hands.shell
    monkeypatch.setattr(page, "shell", shell)
    _goes(hands, "https://lists.example.com/later")
    assert hands.page._went()


def _goes(hands, url: str) -> None:
    """The window at another page, in the reading of it kept and in the page itself."""
    hands.doc.value = hands.shell.doc.value = url


@pytest.mark.parametrize(("browser", "buttons"), [
    ("Chrome_WidgetWin_1", [("BackForwardButton", ""), ("BackForwardButton", ""), ("ReloadButton", "")]),
    (page.GECKO_WINDOW, [("toolbarbutton-1", "back-button"), ("toolbarbutton-1", "forward-button")])])
def test_the_windows_forward_button_is_found_beside_its_back_button(monkeypatch, browser, buttons):
    made = []
    for cls, auto in buttons:
        one = Element("button", cls, auto=auto or None)
        one.cls = cls
        made.append(one)
    window = Element("window", "W", Element("toolbar", "", *made))
    monkeypatch.setattr(access, "window", lambda hwnd, scope=0: window)
    monkeypatch.setattr(access, "again", lambda node, scope=0: node)
    monkeypatch.setattr(access, "now", lambda node, prop: node.read(prop))
    monkeypatch.setattr(win32, "class_of", lambda hwnd: browser)
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "W")
    found = page.shell(7)
    assert (found.back, found.forward) == (made[0], made[1])


def test_a_link_that_opens_a_tab_is_told_as_a_new_tab_whose_page_is_waited_for(monkeypatch, tmp_path):
    """Bing on Firefox said 'navigated to', and back then failed."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Result", value="https://other.example.org/page"))
    first = Element("tab", "Items", selected=1, rect=(0, 0, 200, 30))
    hands.shell.tabs = [first]
    hands.page.look({})

    def press(node, role):
        hands.did.append(("press", node.name))
        first.said[access.SELECTED] = 0
        hands.shell.tabs = [first, Element("tab", "The result", selected=1, rect=(200, 0, 200, 30))]
        hands.shell.doc = Element("document", "The result", Element("text", "Hello", rect=(20, 100, 200, 24)), value="https://other.example.org/page",
                                  rect=(0, 80, 1000, 4000), aria_role="document")
    monkeypatch.setattr(hands.page.acts, "press", press)
    got = hands.step("click", "Result")
    line = got["lines"][0]
    assert "opened in a new tab [" in line and 'tab "The result"' in line and "https://other.example.org/page" in line
    assert 'stays in tab [' in line and 'tab "Items"' in line and "navigated to" not in line


def test_a_link_press_that_goes_nowhere_is_a_failed_step(monkeypatch, tmp_path):
    """Medium on Firefox: '[ok] click', the address unchanged."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "An article", value="https://lists.example.com/article"))
    monkeypatch.setattr(hands.page.acts, "press", lambda node, role: hands.did.append(("press", node.name)))
    got = hands.step("click", "An article")
    assert got["status"] == "failed" and "did not go to its address https://lists.example.com/article" in got["lines"][0]


@pytest.mark.parametrize(("element", "proof"), [
    (Element("link", "Next", value="https://lists.example.com/2"), "_went"),
    (Element("button", "Rectangle"), "did"),
    (Element("link", "Top", value=URL + "#top"), "did"),
    # An entry of a list may leave the page late, as a choice in it does (test_a_choice_by_what_sites_show.py).
    (Element("listitem", "Lisbon", selectable=True, selected=False, aria_role="option"), "chose")])
def test_each_quiet_press_carries_what_says_it_did_something(monkeypatch, tmp_path, element, proof):
    hands = Hands(monkeypatch, tmp_path, URL, element)
    carried = []
    monkeypatch.setattr(hands.page.acts, "press", lambda node, role: carried.append(hands.page.acts.proof))
    hands.step("click", element.name)
    assert carried[0] is not None and carried[0][0].__name__ == proof and hands.page.acts.proof is None
    assert carried[0][1] == (pagehands.SHOWS_S if proof == "did" else pagehands.LEAVES_S)


def test_a_press_that_may_send_is_never_made_again_by_the_pointer(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", Element("textbox", "Message", value="hi"), Element("button", "Send"),
                                                      aria_role="form"))
    carried = []
    monkeypatch.setattr(hands.page.acts, "press", lambda node, role: carried.append(hands.page.acts.proof))
    hands.step("click", "Send")
    assert carried == [None]


@pytest.mark.parametrize(("costly", "unread"), [("order", False), ("", True)])
def test_a_press_the_review_reads_as_costly_or_could_not_read_is_never_made_again_by_the_pointer(monkeypatch, tmp_path, costly, unread):
    """A plain button is a "press" until the reviewer reads it: "Buy now" read as an order, and asked, is pressed once."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Buy now"),
                  verdict=Verdict("ask", "it buys", "review", costly=costly, complete=not unread))
    carried = []
    monkeypatch.setattr(hands.page.acts, "press", lambda node, role: carried.append(hands.page.acts.proof))
    hands.step("click", "Buy now")
    assert len(hands.cards) == 1 and carried == [None]


def test_keys_held_through_a_click_never_make_a_costlier_act_a_plain_press(monkeypatch, tmp_path):
    """Shift held on a form's Send is still a send (a sign-in page's button held so stays theirs: tests/floors/asked)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", Element("textbox", "Message", value="hi"), Element("button", "Send"),
                                                      aria_role="form"))
    clicks = []
    monkeypatch.setattr(hands.page.acts, "click", lambda *point, **how: clicks.append(how["hold"]))
    got = hands.step("click", "Send", keys="Shift")
    assert hands.reviews[0]["kind"] == "submit" and clicks == [(win32.VK["Shift"],)] and got["status"] == "ok"


@pytest.mark.parametrize("took", [True, False])
def test_a_quiet_press_that_shows_nothing_is_made_by_the_pointer(monkeypatch, tmp_path, took):
    """Excalidraw's Rectangle by its ref: ok, and the tool was not chosen."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Rectangle"))
    made, done = pageacts.Acts(hands.page.view), []
    monkeypatch.setattr(made, "quietly", lambda act, watch=0: act())
    monkeypatch.setattr(made, "shown", lambda node: node)
    monkeypatch.setattr(access, "press", lambda node: done.append("quiet"))
    monkeypatch.setattr(made, "click", lambda *point, **how: done.append("pointer"))
    made.proof = (lambda: took, 0.05)
    made.press(hands.doc.kids[0], "button")
    assert done == (["quiet"] if took else ["quiet", "pointer"])


@pytest.mark.parametrize("draws", [True, False])
def test_the_picture_says_what_the_lines_do_not_and_never_again_needs_both_to_stand(monkeypatch, tmp_path, draws):
    """Google Maps moved about 230 px under a drag that was told 'never press again'."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Map"))

    def drag(points, hold=()):
        if draws:
            hands.picture.paste((0, 0, 0), (100, 300, 300, 500))
    monkeypatch.setattr(hands.page.acts, "drag", drag)
    line = hands.page.steps([{"do": "drag", "what": "pan", "x": 200, "y": 400, "to_x": 260, "to_y": 400}])["lines"][0]
    if draws:
        assert "its lines did not change, but its picture did, in" in line and "never press again" not in line
    else:
        assert "nothing on the page changed yet in its lines or its picture" in line and "never press again" in line


@pytest.mark.parametrize(("box", "counts"), [((300, 390, 312, 402), True), ((300, 390, 302, 414), False)])
def test_two_letters_drawn_anew_are_a_change_and_a_caret_blinking_is_not(monkeypatch, tmp_path, box, counts):
    """The-internet's A and B swapped by a drag changed about 140 pixels in Chrome, and was told 'never press again'."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "A"))
    monkeypatch.setattr(hands.page.acts, "drag", lambda points, hold=(): hands.picture.paste((0, 0, 0), box))
    line = hands.page.steps([{"do": "drag", "what": "swap", "x": 200, "y": 400, "to_x": 400, "to_y": 400}])["lines"][0]
    assert ("but its picture did" in line) is counts and ("never press again" in line) is not counts


class _Sent:
    def __init__(self, monkeypatch):
        self.log: list = []
        # The pointer stands where it was put last, unless a test moves it as the person's hand.
        self.hand: tuple[int, int] | None = None
        monkeypatch.setattr(win32, "_move_to", lambda x, y: ("move", x, y))
        monkeypatch.setattr(win32, "pointer", lambda: self.hand or next(one[1:] for one in reversed(self.log) if one[0] == "move"))
        monkeypatch.setattr(win32, "_send", self.send)
        # What is let up as something ends it goes this way.
        monkeypatch.setattr(win32, "_dispatch", lambda inputs: self.send(inputs) or len(inputs))
        monkeypatch.setattr(win32.time, "sleep", lambda s: self.log.append(("wait", s)))
        monkeypatch.setattr(win32.user32, "GetSystemMetrics", lambda i: 4)
        monkeypatch.setattr(win32, "composing", lambda: False)
        monkeypatch.setattr(win32, "_open_ime", lambda: 0)

    def send(self, inputs):
        for one in inputs:
            if isinstance(one, tuple):
                self.log.append(one)
            elif one.type == 1:
                self.log.append(("key", one.u.ki.wVk, bool(one.u.ki.dwFlags & win32.KEYUP)))
            else:
                self.log.append(("button", one.u.mi.dwFlags))


def test_a_drag_goes_at_a_hands_pace_with_its_keys_held_about_the_button(monkeypatch):
    """SortableJS took a drag held 200 ms and rested 300 ms over the target, and not the 8 ms one."""
    sent, hand = _Sent(monkeypatch), win32.pace()["drag"]
    win32.drag([(0, 0), (100, 0)], [win32.VK["Space"]])
    log = sent.log
    assert log[:4] == [("move", 0, 0), ("wait", hand["hover_s"]), ("key", win32.VK["Space"], False), ("button", 0x0002)]
    assert log[4] == ("wait", hand["hold_s"]) and log[5] == ("move", 4 + hand["past_px"], 0)
    moves = [one for one in log if one[0] == "move"]
    assert moves[-2:] == [("move", 100 + hand["jiggle_px"], 0), ("move", 100, 0)] and ("move", 100, 0) in moves[:-2]
    assert log[-4:] == [("wait", hand["move_s"]), ("wait", hand["rest_s"]), ("button", 0x0004), ("key", win32.VK["Space"], True)]
    waits = [one[1] for one in log if one[0] == "wait"]
    assert all(wait == hand["move_s"] for wait in waits[2:-1])


def test_their_stop_ends_a_drag_between_moves_with_the_button_let_up_where_it_stands(monkeypatch):
    """The paced drag took about 2.5 s that Stop could not cut short (2027-01-02 checks)."""
    sent, asked = _Sent(monkeypatch), []

    def halted() -> str:
        asked.append(1)
        return "stopped" if len(asked) > 5 else ""
    with pytest.raises(win32.Refused, match=r"^\[stopped\] the person stopped it during the drag"):
        win32.drag([(0, 0), (300, 0)], [win32.VK["Space"]], halted)
    moves = [one for one in sent.log if one[0] == "move"]
    # Five moves made, the pointer held where the fifth put it, then the button and the key up.
    assert len(moves) == 7 and moves[-1] == moves[-2] and sent.log[-2:] == [("button", 0x0004), ("key", win32.VK["Space"], True)]


@pytest.mark.parametrize("why", ["moved", "paused"])
def test_a_drag_drops_nothing_where_the_person_moved_the_mouse_or_paused_it(monkeypatch, why):
    """Their hand on the mouse during the rest over the target would have dropped it where they moved it."""
    sent, hand, state = _Sent(monkeypatch), win32.pace()["drag"], {"why": ""}

    def sleep(seconds):
        sent.log.append(("wait", seconds))
        if seconds == hand["rest_s"] and why == "moved":
            sent.hand = (180, 90)
        elif seconds == hand["rest_s"]:
            state["why"] = "paused"
    monkeypatch.setattr(win32.time, "sleep", sleep)
    with pytest.raises(win32.Refused, match=r"^\[paused\] " + ("the person moved the mouse" if why == "moved" else "the run was paused")):
        win32.drag([(10, 10), (100, 10)], halted=lambda: state["why"])
    # Back where it began before the button comes up: the target is not dropped on.
    assert sent.log[-3:] == [("wait", hand["rest_s"]), ("move", 10, 10), ("button", 0x0004)]


def test_keys_held_close_an_open_input_method_about_them_and_go_in_over_no_half_written_word(monkeypatch):
    """Microsoft Pinyin switches its mode as Shift comes up and writes its word at Space, as for chord."""
    sent, done = _Sent(monkeypatch), []
    monkeypatch.setattr(win32, "_open_ime", lambda: 77)
    monkeypatch.setattr(win32, "_ime_control", lambda ime, command, value=0: done.append(("ime", value)))
    monkeypatch.setattr(win32, "handled", lambda hwnd: done.append(("handled",)))
    monkeypatch.setattr(win32, "foreground", lambda: 5)
    with win32.keys_held([win32.VK["Shift"]]):
        done.append(("held", list(sent.log)))
    assert done == [("ime", 0), ("held", [("key", win32.VK["Shift"], False)]), ("handled",), ("ime", 1)]
    assert sent.log[-1] == ("key", win32.VK["Shift"], True)
    sent.log.clear()
    monkeypatch.setattr(win32, "composing", lambda: True)
    with pytest.raises(win32.Refused, match=r"^\[paused\] the person is writing a word"), win32.keys_held([win32.VK["Space"]]):
        pass
    assert sent.log == []
