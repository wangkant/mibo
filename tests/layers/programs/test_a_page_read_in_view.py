"""What a look at a page costs and when it is taken (desk/page.py, desk/pagehands.py, system/access.py): a look lists what is in
view, a part of a look and the look an act ends with stand on the last reading while the page is as it was, a page stands still
once its lines stay the same though a clock in it ticks, a page that has not come says so, and the browser's own signs tell
that it is still loading. (2027-01-01: a look at a long article took 9 to 42 s on windows-2022 and every click about a minute.)"""
from __future__ import annotations

import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands, form

from mibo.desk import page, pagehands
from mibo.system import access, uia, win32

URL = "https://news.example.com/world"


def _in_view_only(monkeypatch) -> None:
    """The stand-in reads what lies out of view too; UI Automation's filter leaves it out and puts what is under it in its place."""
    taken = access.again

    def again(node, scope=access.SUBTREE):
        now = taken(node, scope)
        if scope == access.IN_VIEW:
            _drop(now)
        return now
    monkeypatch.setattr(access, "again", again)


def _drop(node) -> None:
    kept = []
    for kid in node.kids:
        _drop(kid)
        kept.extend(kid.kids if kid.off else [kid])
    for kid in kept:
        kid.parent = node
    node.kids = kept


def _capped(monkeypatch, view, most: float) -> list[tuple]:
    """Each wait for the page to stand still, with its cap and how it was asked for; each waits `most` seconds at most."""
    waits, settle = [], view.settle

    def capped(cap: float = page.SETTLE_S, **how) -> None:
        waits.append((cap, how.get("boxes", False)))
        settle(most, **how)
    monkeypatch.setattr(view, "settle", capped)
    return waits


def _counted(monkeypatch, view) -> list[str]:
    """Each reading of the view, "in view" or "whole"."""
    reads, read = [], view.read

    def counted(whole: bool = True) -> str:
        reads.append("whole" if whole else "in view")
        return read(whole)
    monkeypatch.setattr(view, "read", counted)
    return reads


@pytest.mark.parametrize("shown, url, going", [
    ("spiegel.de", "https://www.spiegel.de/", False),
    ("https://www.spiegel.de", "https://www.spiegel.de/", False),
    ("zh.wikipedia.org/wiki/\u957f\u57ce", "https://zh.wikipedia.org/wiki/%E9%95%BF%E5%9F%8E", False),
    ("docs.python.org", "https://docs.python.org/3/library/pathlib.html", False),
    ("", "about:newtab", False),
    ("weather in lisbon", "https://en.wikipedia.org/wiki/World_War_II", False),
    ("httpbin.org/delay/9", "https://en.wikipedia.org/wiki/World_War_II", True),
    ("httpbin.org/delay/9", "", True),
    ("www.spiegel.de", "about:newtab", True),
    ("docs.python.org/3/library/os.html", "https://docs.python.org/3/library/pathlib.html", True)],
    ids=["elided", "whole address", "unescaped path", "host alone", "new tab", "a search", "another site", "no page yet", "first page",
         "another path"])
def test_the_address_field_tells_a_page_on_its_way(shown, url, going):
    assert page.going(shown, url) is going


def test_a_clock_a_count_and_a_part_drawn_anew_leave_a_line_as_it_stands():
    assert page.steady('[164] clickable "0 7 : 3 7 : 3 6 a m"') == page.steady('[171] clickable "0 7 : 3 7 : 3 7 a m"')
    assert page.steady('[186] slider "Video Progress bar" = "1.678743"') == page.steady('[186] slider "Video Progress bar" = "2.170533"')
    assert page.steady("Breaking: the talks end") != page.steady("Breaking: the talks go on")


class Ticking(Element):
    """An element whose words change each time the page is read, as a clock's do."""

    def taken(self, parent):
        self.real.name = f"It is 10:{time.monotonic_ns() // 1000 % 60:02}:{time.monotonic_ns() % 60:02}"
        return super().taken(parent)


def test_a_page_whose_clock_ticks_stands_still_at_once(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Ticking("text", "It is 10:00:00"), Element("link", "Lisbon", value=URL + "/lisbon"))
    monkeypatch.setattr(page, "QUIET_S", 0.5)
    began = time.monotonic()
    hands.page.view.settle(4.0)
    assert time.monotonic() - began < 2.0 and not hands.page.view.loading


def test_a_page_that_stood_still_is_read_once_at_the_next_look_with_no_step_between(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Ticking("text", "It is 10:00:00"), Element("link", "Lisbon", value=URL + "/lisbon"))
    view = hands.page.view
    waits = _capped(monkeypatch, view, 0.6)
    view.stepped = True
    hands.page.look({"most": 6000})
    reads = _counted(monkeypatch, view)
    hands.page.look({"most": 6000})
    assert len(waits) == 1 and reads == ["in view"]
    # A step began: the page is waited for again.
    view.stepped = True
    hands.page.look({"most": 6000})
    assert len(waits) == 2


def test_a_page_still_loading_says_so_and_no_page_of_the_browser_is_told_in_its_place(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "The talks end"))
    _capped(monkeypatch, hands.page.view, 0.6)
    hands.doc.value, hands.shell.loading, hands.shell.doc = "about:newtab", True, hands.doc
    hands.page.view.stepped = True
    look = hands.page.look({"most": 6000})
    assert page.LOADING in look["state"] and "still loading" in look["noticed"] and "browser's own pages" not in look["noticed"]
    hands.doc.value, hands.shell.loading, hands.shell.doc = URL, False, hands.doc
    hands.page.view.stepped = True
    look = hands.page.look({"most": 6000})
    assert "The talks end" in look["state"] and not look["noticed"]


def test_a_page_that_showed_its_lines_a_whole_wait_ago_is_no_longer_told_as_loading(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "It is 12:58"))
    hands.shell.loading, hands.shell.doc = True, hands.doc
    monkeypatch.setattr(page, "SETTLE_S", 0.4)
    view = hands.page.view
    view.settle(0.3)
    assert view.loading
    time.sleep(0.5)
    view.settle(0.3)
    assert not view.loading


def test_a_frame_in_view_still_loading_is_waited_for(monkeypatch, tmp_path):
    frame = Element("document", "Map", Element("text", "Tiles"), value="https://maps.example.com/embed")
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Where we are"), frame)
    frame.said[access.OLD_STATE] = access.STATE_BUSY
    hands.page.view.settle(0.6)
    assert hands.page.view.busy and hands.page.view.loading
    frame.said[access.OLD_STATE] = 0
    hands.page.view.settle(1.0)
    assert not hands.page.view.loading


def test_a_window_that_drew_nothing_yet_is_looked_at_once_more_and_says_so(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "The talks end"))
    view = hands.page.view
    hands.shell.doc, anew = None, []
    monkeypatch.setattr(win32, "nudge", lambda hwnd: None)
    settles = _capped(monkeypatch, view, 0.3)
    monkeypatch.setattr(view.sight, "anew", lambda: anew.append(1) or True)
    view.stepped = True
    look = hands.page.look({"most": 6000})
    assert len(settles) == 2 and anew == [1] and page.UNDRAWN in look["state"]


def test_a_look_lists_what_is_in_view_and_words_are_found_in_the_whole_page(monkeypatch, tmp_path):
    # The story at the foot of the view reaches past it.
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Top story", value=URL + "/1", rect=(20, 4050, 200, 60)), Element(
        "group", "", Element("text", "Pearl Harbor was attacked", off=True), Element("link", "Later story", value=URL + "/2", off=True), off=True))
    monkeypatch.setattr(win32, "idle_s", lambda: 0.0)
    _in_view_only(monkeypatch)
    view = hands.page.view
    view.stepped = True
    look = hands.page.look({"most": 6000})
    assert "Top story" in look["state"] and "Later story" not in look["state"]
    assert "only what is in view is listed (the page goes on below it)" in look["omitted"]
    found = hands.page.look({"most": 6000, "find": "Pearl Harbor"})
    assert "Pearl Harbor" in found["state"] and not view.bounded
    later = hands.ref("Later story")
    # A ref of the whole page is worked, though the last look was of what is in view.
    view.stepped = True
    hands.page.look({"most": 6000})
    assert view.bounded and "Later story" not in "\n".join(view.lines)
    assert hands.page.steps([{"do": "click", "what": "open", "ref": later}])["status"] == "ok"
    assert hands.pressed == ["Later story"]


def test_a_part_of_a_look_and_the_look_an_act_ends_with_stand_on_the_last_reading(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "The talks end"), Element("link", "More", value=URL + "/more"))
    monkeypatch.setattr(win32, "idle_s", lambda: 0.0)
    view = hands.page.view
    reads = _counted(monkeypatch, view)
    hands.page.look({"most": 6000, "ref": hands.ref("More")})
    hands.page.look({"most": 6000, "from": 1})
    assert reads == []
    hands.page.steps([{"do": "click", "what": "more", "ref": hands.ref("More")}])
    done = len(reads)
    assert hands.page.look({"most": 6000, "after": True})["status"] == "ok" and len(reads) == done
    # Once the page is no longer as it was read, or a step began, it is read again.
    hands.doc.name = "The talks go on"
    hands.shell.doc = hands.doc
    hands.page.look({"most": 6000, "ref": hands.ref("More")})
    assert len(reads) > done


def test_a_part_of_a_look_taken_a_while_after_the_last_reading_is_read_again(monkeypatch, tmp_path):
    """(2027-01-02, windows-2022 Chrome and Edge: a look from line 1 taken 7 s after the last showed time.is's clock as it was then.)"""
    clock = Element("text", "It is 10:00:00")
    hands = Hands(monkeypatch, tmp_path, URL, clock, Element("link", "More", value=URL + "/more"))
    view = hands.page.view
    reads = _counted(monkeypatch, view)
    clock.name = "It is 10:00:07"
    view.settled -= page.FRESH_S
    assert "10:00:07" in hands.page.look({"most": 6000, "from": 1})["state"] and reads == ["in view"]


def test_a_page_told_as_out_of_view_is_read_from_its_head_and_not_whole(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "The talks end"))
    taken, scopes = access.again, []

    def again(node, scope=access.SUBTREE):
        scopes.append(scope)
        now = taken(node, scope)
        if scope == access.IN_VIEW:
            now.kids = []
        return now
    monkeypatch.setattr(access, "again", again)
    hands.page.view.stepped = True
    assert "The talks end" in hands.page.look({"most": 6000})["state"] and access.HEAD in scopes and access.SUBTREE not in scopes


def test_a_look_standing_on_the_last_reading_is_read_again_once_a_site_in_it_is_closed(monkeypatch, tmp_path):
    frame = Element("document", "Letters", Element("text", "the rent is 812 now"), value="https://closed.example/box", rect=(0, 300, 600, 200))
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "More", value=URL + "/more"), frame)
    assert "812" in hands.look["state"]
    hands.page.allowed.table.put({"kind": "site", "key": "closed.example", "by": "settings", "decision": "deny"})
    assert "812" not in hands.page.look({"most": 6000, "ref": hands.ref("More")})["state"] and "812" not in "\n".join(hands.page.view.lines)


def test_a_control_named_by_its_words_out_of_view_is_found_in_the_whole_page(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Top story", value=URL + "/1"),
                  Element("group", "", Element("button", "Chengdu", off=True), off=True))
    monkeypatch.setattr(win32, "idle_s", lambda: 0.0)
    _in_view_only(monkeypatch)
    hands.page.view.stepped = True
    assert "Chengdu" not in hands.page.look({"most": 6000})["state"]
    assert hands.page.steps([{"do": "click", "what": "choose", "text": "Chengdu"}])["status"] == "ok" and hands.pressed == ["Chengdu"]


@pytest.mark.parametrize("y, then, up", [(3900, 3950, True), (400, 450, False), (2800, 5600, False)],
                         ids=["at the foot of the view", "in the middle of it", "with the control far below"])
def test_words_scrolled_to_at_the_foot_of_the_view_bring_the_control_after_them(monkeypatch, tmp_path, y, then, up):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Lin Xiaoyu wrote", rect=(20, y, 200, 24)),
                  Element("button", "Like", rect=(20, then, 60, 24)))
    shown = []
    monkeypatch.setattr(access, "show", lambda node: shown.append(node.name))
    assert hands.page.steps([{"do": "scroll_to", "what": "find", "text": "Lin Xiaoyu"}])["status"] == "ok"
    assert shown == (["Like"] if up else [])


def test_words_out_of_view_that_no_press_says_are_scrolled_into_it(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Share"), Element("text", "Lin Xiaoyu", off=True, rect=(20, 5000, 200, 24)),
                  Element("button", "Like", off=True, rect=(20, 5040, 60, 24)))
    shown = []

    def show(node):
        # The browser scrolls the control to the foot of the view, the words just above it.
        shown.append(node.name)
        for one in hands.doc.under():
            if one.rect[1] > 4000:
                one.off, one.rect = False, (one.rect[0], one.rect[1] - 1100, *one.rect[2:])
    monkeypatch.setattr(access, "show", show)
    assert hands.page.steps([{"do": "scroll_to", "what": "find", "text": "Lin Xiaoyu"}])["status"] == "ok"
    # What follows the words is brought up with them, and scroll_to is ok once the words are in sight.
    assert shown == ["Like"]


def test_a_press_judged_on_what_is_in_view_is_judged_on_the_whole_page_and_a_link_is_not(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, form(Element("textbox", "Note", value="for May", off=True), Element("button", "Save")),
                  Element("link", "More", value=URL + "/more"))
    monkeypatch.setattr(win32, "idle_s", lambda: 0.0)
    _in_view_only(monkeypatch)
    view = hands.page.view
    view.stepped = True
    hands.page.look({"most": 6000})
    reads = _counted(monkeypatch, view)
    hands.page.steps([{"do": "click", "what": "more", "ref": hands.ref("More")}])
    assert "whole" not in reads
    view.stepped = True
    hands.page.look({"most": 6000})
    hands.page.steps([{"do": "click", "what": "save", "ref": hands.ref("Save")}])
    assert "whole" in reads and hands.reviews[-1]["kind"] == "submit" and "for May" in hands.reviews[-1]["values"]


@pytest.mark.parametrize("anew, waited", [(False, pagehands.SAME_S), (True, pagehands.MOVES_S)], ids=["same document", "another document"])
def test_a_press_that_leaves_the_document_as_it_was_is_waited_for_a_moment_only(monkeypatch, tmp_path, anew, waited):
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Zoom in", value=URL + "#z"))
    monkeypatch.setattr(win32, "idle_s", lambda: 0.0)
    monkeypatch.setattr(pagehands, "MOVES_S", 8.0)

    def press(node, role):
        hands.doc.value = URL + "#z"
        if anew:
            other = page.Shell(doc=Element("document", "Their page", Element("text", "Zoomed"), value=URL + "/z", rect=(0, 80, 1000, 4000)))
            monkeypatch.setattr(page, "shell", lambda hwnd: other)
    monkeypatch.setattr(hands.page.acts, "press", press)
    settled = _capped(monkeypatch, hands.page.view, 0.3)
    hands.page.steps([{"do": "click", "what": "zoom", "ref": hands.ref("Zoom in")}])
    assert settled[0] == (waited, anew)


class Cached:
    """What an element read with a cache answers of itself, as one with nothing to tell."""
    CachedControlType, CachedName, CachedClassName = 0, "", ""
    CachedIsOffscreen = CachedIsEnabled = CachedHasKeyboardFocus = CachedIsPassword = False
    CachedBoundingRectangle = SimpleNamespace(left=0, top=0, right=0, bottom=0)


def test_a_read_in_view_or_of_the_head_of_a_page_stops_at_the_cap_of_one_look(monkeypatch):
    class Kids:
        def __init__(self, kids):
            self.kids, self.Length = kids, len(kids)

        def GetElement(self, n):
            return self.kids[n]

    class El(Cached):
        def __init__(self, kids=()):
            self.kids = Kids(list(kids))

        def GetCachedChildren(self):
            return self.kids

        def GetCachedPropertyValueEx(self, prop, ignore):
            return "" if prop in (access.NAME, access.CLASS) else None
    monkeypatch.setattr(uia, "NODES_MAX", 10)
    live = SimpleNamespace(BuildUpdatedCache=lambda asked: El([El([El() for _ in range(5)]) for _ in range(5)]))
    root = SimpleNamespace(el=live, live=live, parent=None)
    monkeypatch.setattr(access, "client", lambda: None)
    monkeypatch.setattr(access._kept, "cache", {access.IN_VIEW: None, access.HEAD: None, access.SUBTREE: None}, raising=False)
    assert sum(1 for _ in access.again(root, access.IN_VIEW).under()) == 10 and access.cut_short()
    assert sum(1 for _ in access.again(root, access.HEAD).under()) == 10 and access.cut_short()
    assert sum(1 for _ in access.again(root, access.SUBTREE).under()) == 30 and not access.cut_short()


def test_a_page_read_whole_lets_go_of_its_elements_and_finds_the_one_acted_on_by_its_id(monkeypatch):
    """A whole page is read with no live reference to the browser's elements (releasing those of a long page took 3 s); the one acted
    on is found by its RuntimeId under the element the read began from."""
    class Kids:
        def __init__(self, kids):
            self.kids, self.Length = kids, len(kids)

        def GetElement(self, n):
            return self.kids[n]

    class El(Cached):
        def __init__(self, rid, kids=()):
            self.rid, self.kids = rid, Kids(list(kids))

        def GetCachedChildren(self):
            return self.kids

        def GetCachedPropertyValueEx(self, prop, ignore):
            return self.rid if prop == access.RUNTIME_ID else "" if prop in (access.NAME, access.CLASS) else None

    asked, sought = [], []
    found = SimpleNamespace(GetCurrentPropertyValueEx=lambda prop, ignore: "Lisbon")

    def first(scope, condition, cache):
        sought.append((scope, condition, cache))
        return found
    live = SimpleNamespace(BuildUpdatedCache=lambda cache: asked.append(cache) or El((42, 1), [El((42, 2), [El((42, 3))])]),
                           FindFirstBuildCache=first)
    monkeypatch.setattr(access, "client", lambda: None)
    monkeypatch.setattr(access._kept, "client", SimpleNamespace(CreatePropertyCondition=lambda prop, value: (prop, tuple(value))),
                        raising=False)
    monkeypatch.setattr(access._kept, "cache", {access.SUBTREE: "hollow"}, raising=False)
    monkeypatch.setattr(access._kept, "seek", "every element", raising=False)
    top = access.again(SimpleNamespace(el=live, live=live, parent=None), access.SUBTREE)
    leaf = list(top.under())[-1]
    assert asked == ["hollow"] and top.live is live and [n.live for n in top.under()] == [None, None]
    assert access.now(leaf, access.NAME) == "Lisbon" and leaf.live is found
    # The raw view: a page's text stands in no other.
    assert sought == [(access.DESCENDANTS, (access.RUNTIME_ID, (42, 3)), "every element")]
