"""The pages Mibo opens for a chat are tabs of one window of its own in the person's browser (desk/panel.py, desk/page.py,
desk/pagehands.py, desk/pageacts.py, engine/surface.py): each is its own place, read and worked in its own tab, which is brought in
front of the others first; an act judged on one tab never lands on another; a window the person used or has a tab in takes no more
pages; a tab opened only to read is closed at the end of the turn, the whole window where nothing else stands in it.
(2026-12-28: "now, when Mibo looks at several web pages, each opens a different window; they can be put in one window".)"""
from __future__ import annotations

import asyncio
import contextlib
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app works in other programs on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands

from mibo.desk import page as pages
from mibo.desk import pageacts, pagehands, panel
from mibo.system import access, browser, uia, win32

SHOP, NEWS = "https://shop.example.com/", "https://news.example.com/today"
OURS, OTHER, THEIRS = 9, 11, 70


def _tab(name: str, front: bool = False, *kids: Element) -> Element:
    tab = Element("tab", name, *kids, selected=front)
    for one in (tab, *tab.under()):
        one.rect = (0, 0, 90, 20)
    return tab


def _held(*what, **how):
    """heldkeys.Held stood in for: no key is kept from anyone."""
    return contextlib.nullcontext(SimpleNamespace())


def _doc(url: str, *kids: Element) -> Element:
    doc = Element("document", url, *kids, value=url, rect=(0, 80, 1000, 900), aria_role="document")
    for n, node in enumerate(doc.under()):
        node.rect = (20, 100 + 30 * n, 200, 24)
    return doc


class Window:
    """One browser window of tabs, each with its page: `front` brings one in front, as a press on it does."""

    def __init__(self, hands: Hands, *tabs: tuple[Element, Element]):
        self.hands, self.tabs = hands, dict(tabs)
        self.show(next(tab for tab in self.tabs if tab.read(access.SELECTED)))

    def show(self, tab: Element) -> None:
        for one in self.tabs:
            one.said[access.SELECTED] = one is tab
        self.hands.shell.tabs = list(self.tabs)
        self.hands.shell.doc = self.hands.doc = self.tabs[tab]

    def front(self) -> Element:
        return next(tab for tab in self.tabs if tab.read(access.SELECTED))


@pytest.fixture
def two(monkeypatch, tmp_path):
    """Two pages of Mibo's own as tabs of one window, the second in front; each with its hands, sharing what is theirs."""
    hands = Hands(monkeypatch, tmp_path, SHOP, Element("text", "Open till six"), Element("button", "Book"))
    shop, news = _tab("Shop"), _tab("News", True)
    window = Window(hands, (shop, hands.doc), (news, _doc(NEWS, Element("text", "Rain at noon"), Element("button", "Share"))))
    own = {shop.key(), news.key()}
    first = hands.page
    first.view.own, first.view.known, first.view.theirs, first.view.lines = own, set(), set(), []
    first.view.take(shop.key())
    second = pagehands.PageHands(pages.PageView(7, own=own), first.desk, first.allowed)
    second.view.take(news.key())
    monkeypatch.setattr(second.view, "_nameless", lambda: None)
    switched = []
    monkeypatch.setattr(win32, "top_windows", list)
    # The person is in another program of theirs.
    monkeypatch.setattr(win32, "foreground", lambda: THEIRS)
    monkeypatch.setattr(win32, "own_tree", set)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: 1 if hwnd == 7 else 2)
    monkeypatch.setattr(win32, "exe_of", lambda pid: "chrome.exe" if pid == 1 else "notepad.exe")
    monkeypatch.setattr(pageacts, "Held", _held)

    def press(node):
        switched.append(node.name)
        window.show(node.real)
    monkeypatch.setattr(access, "press", press)
    return SimpleNamespace(hands=hands, window=window, first=first, second=second, shop=shop, news=news, switched=switched)


def test_each_page_is_read_in_its_own_tab_and_the_other_is_neither_told_nor_counted_theirs(two):
    seen = two.second.look({"most": 6000})
    assert "Rain at noon" in seen["state"] and "Open till six" not in seen["state"] and "Shop" not in seen["state"]
    assert two.switched == [] and not seen["omitted"]
    seen = two.first.look({"most": 6000})
    assert two.switched == ["Shop"], "its own tab is brought in front of the other first"
    assert "Open till six" in seen["state"] and "Rain at noon" not in seen["state"] and "News" not in seen["state"]
    assert not seen["omitted"] and two.first.view.left == 0 and not two.first.view.taken_over


def test_a_step_on_a_page_goes_to_its_tab_first_and_lands_there(two, monkeypatch):
    two.first.look({"most": 6000})
    ref = two.hands.ref("Book")
    two.second.look({"most": 6000})
    landed = []
    monkeypatch.setattr(two.first.acts, "press", lambda node, role: landed.append((node.name, two.window.front().name)))
    done = two.first.steps([{"do": "click", "what": "book", "ref": ref}])
    assert done["status"] == "ok" and landed == [("Book", "Shop")]


def test_a_tab_another_page_told_as_its_own_late_is_not_taken_for_theirs(two):
    """A tab a step of the first page opened comes up a moment late, and the second page sees it in front before the first knew it."""
    late = _tab("Shop: map", True)
    two.window.tabs[late] = _doc(SHOP + "map", Element("text", "Map"))
    two.window.show(late)
    two.second.look({"most": 6000})
    two.first.view.own.add(late.key())
    seen = two.second.look({"most": 6000})
    assert not two.second.view.taken_over and two.switched[-1:] == ["News"] and "Rain at noon" in seen["state"]


def test_a_page_whose_tab_was_closed_is_gone(two):
    del two.window.tabs[two.shop]
    two.window.show(two.news)
    assert two.first.look({"most": 6000})["status"] == "gone"


@pytest.fixture
def still(monkeypatch):
    """Real input stood in for: the person is still, the window in front (Hands), and what would reach the screen is kept."""
    reached = []
    monkeypatch.setattr(pageacts, "Held", _held)
    for name, does in {"foreground": lambda: 7, "pointer": lambda: (0, 0), "put_pointer": lambda x, y: None, "top_windows": list,
                       "chord": lambda keys: reached.append(tuple(keys))}.items():
        monkeypatch.setattr(win32, name, does)
    return reached


@pytest.mark.parametrize("how", ["real input", "quietly"])
def test_an_act_judged_on_one_tab_never_lands_on_another_that_came_in_front(two, still, how):
    """They bring another tab of the window in front between the look and the press."""
    two.first.look({"most": 6000})
    two.window.show(two.news)
    acts, pressed = pageacts.Acts(two.first.view), []
    acts._still = lambda: False
    with pytest.raises(uia.Refused, match="another tab"):
        if how == "real input":
            acts._in_one_go(lambda: pressed.append("Book"), False)
        else:
            acts.quietly(lambda: pressed.append("Book"))
    assert still == [] and pressed == []
    two.window.show(two.shop)
    acts._in_one_go(lambda: pressed.append("Book"), False)
    acts.quietly(lambda: pressed.append("Book"))
    assert pressed == ["Book", "Book"], "in its own tab both go on"


def test_a_new_tab_is_opened_by_the_browsers_own_key_and_its_address_typed_there(two, still, monkeypatch):
    acts = pageacts.Acts(two.second.view)
    monkeypatch.setattr(acts, "in_one_go", lambda act, stays=False, checked=True: act())
    made = _tab("New tab")
    field = Element("textbox", "Address")
    typed = []

    def chord(keys):
        still.append(tuple(keys))
        if tuple(keys) == (win32.VK["Ctrl"], ord("T")):
            two.window.tabs[made] = _doc("about:blank")
            two.window.show(made)
            two.hands.shell.address = field
    monkeypatch.setattr(win32, "chord", chord)
    monkeypatch.setattr(access, "now", lambda node, prop: True)
    monkeypatch.setattr(access, "write", lambda node, text: typed.append((node.name, text)))
    assert acts.new_tab(SHOP) == made.key()
    assert still == [(win32.VK["Ctrl"], ord("T")), (win32.VK["Delete"],), (win32.VK["Enter"],)] and typed == [("Address", SHOP)]


def test_a_browser_that_answers_nothing_as_its_new_tab_comes_is_asked_again(two, still, monkeypatch):
    """Chrome answers a read with a COM error a moment after a page opens, as the new tab's is."""
    acts = pageacts.Acts(two.second.view)
    monkeypatch.setattr(acts, "in_one_go", lambda act, stays=False, checked=True: act())
    made, busy = _tab("New tab"), [False]
    read = pages.shell

    def shell(hwnd):
        if busy[0]:
            busy[0] = False
            raise OSError("busy")
        return read(hwnd)

    def chord(keys):
        if tuple(keys) == (win32.VK["Ctrl"], ord("T")):
            two.window.tabs[made] = _doc("about:blank")
            two.window.show(made)
            two.hands.shell.address, busy[0] = Element("textbox", "Address"), True
    monkeypatch.setattr(pages, "shell", shell)
    monkeypatch.setattr(win32, "chord", chord)
    monkeypatch.setattr(access, "now", lambda node, prop: True)
    monkeypatch.setattr(access, "write", lambda node, text: None)
    assert acts.new_tab(SHOP) == made.key()


def test_a_window_that_opens_no_new_tab_has_nothing_typed_in_it(two, still, monkeypatch):
    acts = pageacts.Acts(two.second.view)
    monkeypatch.setattr(acts, "in_one_go", lambda act, stays=False, checked=True: act())
    monkeypatch.setattr(pageacts, "SHOWS_S", 0.2)
    monkeypatch.setattr(access, "write", lambda node, text: pytest.fail("typed"))
    with pytest.raises(uia.Refused, match="no new tab"):
        acts.new_tab(SHOP)
    assert still == [(win32.VK["Ctrl"], ord("T"))]


def test_a_tab_is_closed_by_the_last_button_in_it(two, monkeypatch):
    close = Element("button", "Close")
    shut = _tab("Shop: hours", False, Element("button", "Mute"), close)
    two.window.tabs[shut] = _doc(SHOP)
    two.window.show(two.news)
    pressed = []
    monkeypatch.setattr(access, "press", lambda node: pressed.append(node.name))
    pageacts.Acts(two.second.view).close_tab(shut.key())
    assert pressed == ["Close"]


def test_a_page_shown_to_them_is_never_flipped_away_to_read_or_work_another(two, monkeypatch):
    """Its window shows them the page; the other tab is answered with what was read, and nothing is done on it."""
    two.second.look({"most": 6000})
    two.first.look({"most": 6000})
    two.second.look({"most": 6000})
    monkeypatch.setattr(two.first.desk, "shown", lambda hwnd, tab: tab == two.news.key())
    del two.switched[:]
    seen = two.first.look({"most": 6000, "picture": True})
    assert two.switched == [] and two.window.front() is two.news
    assert "Open till six" in seen["state"] and "Rain at noon" not in seen["state"] and "as read before" in seen["noticed"]
    assert "picture" not in seen and "no picture" in seen["omitted"], "a picture would show the page in front"
    landed = []
    monkeypatch.setattr(two.first.acts, "press", lambda node, role: landed.append(node.name))
    done = two.first.steps([{"do": "click", "what": "book", "ref": two.hands.ref("Book")}])
    assert done["status"] == "failed" and done["lines"][0].startswith("[behind]") and landed == [] and two.switched == []


def test_in_the_window_they_are_in_no_other_tab_is_brought_in_front(two, monkeypatch):
    two.second.look({"most": 6000})
    two.first.look({"most": 6000})
    monkeypatch.setattr(win32, "foreground", lambda: 7)
    seen = two.second.look({"most": 6000})
    assert two.switched == ["Shop"] and two.window.front() is two.shop
    assert "Rain at noon" in seen["state"] and "as read before" in seen["noticed"]
    done = two.second.steps([{"do": "click", "what": "share", "ref": 1}])
    assert done["status"] == "failed" and done["lines"][0].startswith("[behind]") and two.switched == ["Shop"]


def test_to_show_them_a_page_its_tab_comes_in_front_once_they_are_still_and_with_their_keys_kept(two, monkeypatch):
    """The marks are drawn over the tab they are about (desk/guide.py), even in the window they are in."""
    two.second.look({"most": 6000})
    two.first.look({"most": 6000})
    monkeypatch.setattr(two.first.desk, "shown", lambda hwnd, tab: True)
    monkeypatch.setattr(win32, "foreground", lambda: 7)
    went = []
    monkeypatch.setattr(two.second.acts, "in_one_go", lambda act, stays=False, checked=True: went.append(checked) or act())
    assert two.second.in_front(showing=True) and went == [False] and two.window.front() is two.news


# --- the desk


class Browser:
    """The person's browser as the desk sees it: windows of tabs, each new window or tab a page of its own."""

    def __init__(self, monkeypatch):
        self.shells: dict[int, pages.Shell] = {}
        self.opened: list[str] = []
        self.next = iter(range(OURS, OURS + 20, 2))
        monkeypatch.setattr(pages, "shell", lambda hwnd: self.shells[hwnd])
        monkeypatch.setattr(browser, "open_window", self.window)
        monkeypatch.setattr(browser, "edge", lambda: "")
        monkeypatch.setattr(browser, "private", lambda hwnd, profile="": False)
        monkeypatch.setattr(pageacts.Acts, "new_tab", lambda acts, url: self.tab(acts.view.hwnd, url))
        monkeypatch.setattr(pagehands.PageHands, "look", self.look)
        # The person has been still a while.
        monkeypatch.setattr(browser, "rests", lambda waited=0: 1.5)
        for name, does in {"idle_s": lambda: 60.0, "locked": lambda: False, "alive": lambda hwnd: hwnd in self.shells, "minimized": lambda hwnd: False, "dpi_aware": lambda: None, "give_back": lambda hwnd: None,
                           "pid_of": lambda hwnd: 1, "class_of": lambda hwnd: "Chrome_WidgetWin_1", "title_of": lambda hwnd: "",
                           "top_of": lambda hwnd: hwnd, "foreground": lambda: THEIRS, "close": lambda hwnd: self.shells.pop(hwnd)}.items():
            monkeypatch.setattr(win32, name, does)

    @staticmethod
    def look(hands, payload: dict) -> dict:
        """The tabs told as a look tells them; what the page holds is no matter here."""
        hands.view.shell = pages.shell(hands.view.hwnd)
        hands.view._tabs_told()
        hands.view.url = hands.view.shell.doc.value
        return {"status": "ok", "state": "", "noticed": ""}

    def window(self, url, **how) -> int:
        self.opened.append(url)
        hwnd = next(self.next)
        self.shells[hwnd] = pages.Shell()
        self.tab(hwnd, url)
        return hwnd

    def tab(self, hwnd: int, url: str) -> str:
        shell = self.shells[hwnd]
        for one in shell.tabs:
            one.said[access.SELECTED] = False
        made = _tab(url, True)
        shell.tabs.append(made)
        shell.doc = _doc(url, Element("text", url))
        return made.key()

    def theirs(self, hwnd: int) -> None:
        self.shells[hwnd].tabs.append(_tab("My bank"))


@pytest.fixture
def desk(monkeypatch, tmp_path):
    made = panel.Desk.__new__(panel.Desk)
    made.workspace, made.desktop, made.lang = SimpleNamespace(schedule=None, drafting=False), tmp_path, "en"
    made.conversation, made.hands, made.pages, made.opened, made.fresh, made.kept = "c1", None, {}, set(), set(), set()
    made.windows, made.own, made.touched, made.drawn, made.peeks = {}, {}, set(), {}, {}
    made.sites = SimpleNamespace(decision=lambda site: "")
    run = SimpleNamespace(held=lambda: "", strip=None, watched=lambda: None, view=None, use=lambda hwnd: setattr(run, "view", SimpleNamespace(hwnd=hwnd)) or {"status": "ok"})
    made._run, made._held, made._doing = lambda: run, lambda: "", lambda words: None
    made._round = lambda: SimpleNamespace(held=lambda: "", busy=lambda: None, cue=lambda x, y: None, elsewhere=lambda: 0.0,
                                          shown=lambda hwnd, tab: (hwnd, tab) in made.kept)
    made.browser = Browser(monkeypatch)
    return made


def test_the_pages_of_one_chat_open_as_tabs_of_one_window_and_another_chat_has_its_own(desk):
    first = desk._open_page({"url": SHOP})
    second = desk._open_page({"url": NEWS})
    assert desk.browser.opened == [SHOP] and second["hwnd"] == first["hwnd"] and second["joined"] and not first["joined"]
    assert first["tab"] != second["tab"] and len(desk.browser.shells[first["hwnd"]].tabs) == 2
    assert set(desk.pages) == {(first["hwnd"], first["tab"]), (first["hwnd"], second["tab"])}
    desk.conversation = "c2"
    assert desk._open_page({"url": NEWS})["hwnd"] != first["hwnd"] and len(desk.browser.opened) == 2


@pytest.mark.parametrize("why", ["they used it", "a tab of theirs", "put away", "no tab opened there"])
def test_a_window_the_person_made_theirs_or_that_opens_no_tab_takes_no_more_pages(desk, monkeypatch, why):
    first = desk._open_page({"url": SHOP})["hwnd"]
    if why == "they used it":
        desk.touched = {first}
    elif why == "a tab of theirs":
        desk.browser.theirs(first)
    elif why == "put away":
        monkeypatch.setattr(win32, "minimized", lambda hwnd: hwnd == first)
    else:
        monkeypatch.setattr(pageacts.Acts, "new_tab", lambda acts, url: (_ for _ in ()).throw(uia.Refused("[paused] the person kept using the computer")))
    second = desk._open_page({"url": NEWS})
    assert second["hwnd"] != first and not second["joined"]
    assert desk.windows["c1"] == (first if why == "no tab opened there" else second["hwnd"]), "a moment's hindrance leaves it the chat's"


def test_a_tab_opened_only_to_read_is_closed_and_the_window_with_it_where_nothing_else_stands_there(desk, monkeypatch):
    closed = []
    monkeypatch.setattr(pageacts.Acts, "close_tab", lambda acts, key: closed.append(key))
    read = desk._open_page({"url": NEWS})
    shown = desk._open_page({"url": SHOP, "show": True})
    desk._pages_over(False)
    assert closed == [read["tab"]] and shown["hwnd"] in desk.browser.shells, "the page shown to them stays, in its window"
    assert desk.windows == {"c1": shown["hwnd"]}, "and takes the chat's next page"
    joined = desk._open_page({"url": NEWS})
    assert joined["joined"] and joined["hwnd"] == shown["hwnd"]
    desk.conversation = "c2"
    alone = desk._open_page({"url": SHOP})["hwnd"]
    desk._open_page({"url": NEWS})
    desk._pages_over(False)
    assert alone not in desk.browser.shells and "c2" not in desk.windows


def test_a_window_in_front_of_them_keeps_every_tab_and_takes_no_page_of_a_later_turn_while_they_look_at_it(desk, monkeypatch):
    closed, front = [], [THEIRS]
    monkeypatch.setattr(pageacts.Acts, "close_tab", lambda acts, key: closed.append(key))
    monkeypatch.setattr(win32, "foreground", lambda: front[0])
    hwnd = desk._open_page({"url": SHOP})["hwnd"]
    front[0] = hwnd
    assert desk._open_page({"url": NEWS})["joined"], "in front as this turn put it there"
    desk._pages_over(False)
    assert closed == [] and hwnd in desk.browser.shells and desk.windows == {"c1": hwnd}
    assert not desk._open_page({"url": NEWS})["joined"], "they are looking at it"
    desk._pages_over(False)
    front[0] = THEIRS
    assert desk._open_page({"url": SHOP})["joined"], "back in their program, the chat's window takes its pages again"


@pytest.mark.parametrize("where", ["in front of them", "they went on in a program of theirs"])
def test_a_page_shown_to_them_in_this_turn_is_not_hidden_behind_the_next(desk, monkeypatch, where):
    """Shown, the window is theirs to look at, in front or not as they may be back in it any moment: the next page opens in a window
    of its own behind, which goes at the end."""
    front = [THEIRS]
    monkeypatch.setattr(win32, "foreground", lambda: front[0])
    monkeypatch.setattr(pageacts.Acts, "new_tab", lambda acts, url: pytest.fail("a tab over the page they were shown"))
    shown = desk._open_page({"url": SHOP, "show": True})
    front[0] = shown["hwnd"] if where == "in front of them" else THEIRS
    read = desk._open_page({"url": NEWS})
    assert read["hwnd"] != shown["hwnd"] and not read["joined"] and desk.windows == {"c1": shown["hwnd"]}
    desk._pages_over(False)
    assert read["hwnd"] not in desk.browser.shells and len(desk.browser.shells[shown["hwnd"]].tabs) == 1


def test_the_page_in_front_in_a_window_of_its_own_is_the_place_of_its_tab(desk, monkeypatch):
    opened = desk._open_page({"url": SHOP})
    desk._open_page({"url": NEWS})
    desk.before, desk.workspace.schedule, desk.beside = (lambda: opened["hwnd"]), None, ((), "")
    monkeypatch.setattr(panel.cardwait, "turn_of", lambda workspace: ("c1", "t1"))
    for name, does in {"root_owner": lambda hwnd: hwnd, "shown": lambda hwnd: True, "elevated": lambda pid: False}.items():
        monkeypatch.setattr(win32, name, does)
    monkeypatch.setattr(browser, "is_browser", lambda hwnd: True)
    front = desk._front_page()
    assert front["tab"] == desk.browser.shells[opened["hwnd"]].tabs[1].key() != opened["tab"]


def test_their_page_that_came_out_from_under_a_closed_one_is_the_page_in_front(desk, monkeypatch):
    """Chromium said nothing of the page of their window once the sign-in page over it was closed, until it moved (2027-01-02 on
    github.com in Edge and Chrome, run 53182069489)."""
    hwnd = desk.browser.window("https://github.com/python/cpython")
    page, nudged = desk.browser.shells[hwnd].doc, []
    desk.browser.shells[hwnd].doc = None
    desk.before, desk.workspace.schedule, desk.beside = (lambda: hwnd), None, ((), "")
    monkeypatch.setattr(panel.cardwait, "turn_of", lambda workspace: ("c1", "t1"))
    for name, does in {"root_owner": lambda hwnd: hwnd, "shown": lambda hwnd: True, "elevated": lambda pid: False,
                       "nudge": lambda hwnd: nudged.append(hwnd) or setattr(desk.browser.shells[hwnd], "doc", page)}.items():
        monkeypatch.setattr(win32, name, does)
    monkeypatch.setattr(browser, "is_browser", lambda hwnd: True)
    assert desk._front_page() | {"tab": ""} == {"status": "ok", "hwnd": hwnd, "url": "https://github.com/python/cpython", "title": page.name,
                                                "tab": ""} and nudged == [hwnd]


def test_asked_on_the_pill_over_a_page_they_closed_since_the_window_before_is_where_they_went(desk, monkeypatch):
    """The pill followed them onto the sign-in page handed to them, which they closed (2027-01-02, run 53186342363)."""
    over = desk.browser.window("https://github.com/login")
    monkeypatch.setattr(panel.Desk, "pill", property(lambda self: SimpleNamespace(came_over=lambda: over)))
    desk.front = THEIRS
    assert desk.before() == over
    desk.browser.shells.pop(over)
    assert desk.before() == THEIRS


def test_a_browser_busy_drawing_a_page_has_its_tabs_asked_again(monkeypatch):
    """Chrome answered a read of its window with a COM error once, a moment after a page opened (2026-12-28)."""
    answers = iter([OSError("busy"), pages.Shell(tabs=[_tab("Shop", True)])])

    def shell(hwnd):
        one = next(answers)
        if isinstance(one, Exception):
            raise one
        return one
    monkeypatch.setattr(pages, "shell", shell)
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    assert [tab.name for tab in pages.tabs_of(OURS)] == ["Shop"]


def test_in_a_covered_firefox_the_page_is_the_one_of_the_tab_in_front(monkeypatch):
    """Firefox tells the pages of its tabs behind too, and where others cover the window every one is out of sight."""
    shop, news = _doc(SHOP), _doc(NEWS)
    shop.name, news.name = "Shop", "News"
    top = Element("window", "", Element("tab", "Shop", selected=False), Element("tab", "News", selected=True), shop, news)
    for node in top.under():
        node.off, node.rect = True, (0, 0, 800, 600)
    monkeypatch.setattr(access, "window", lambda hwnd, scope=0: top)
    monkeypatch.setattr(access, "now", lambda node, prop: node.read(prop))
    monkeypatch.setattr(access, "again", lambda node, scope=0: node)
    monkeypatch.setattr(win32, "class_of", lambda hwnd: pages.GECKO_WINDOW)
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "")
    found = pages.shell(OURS)
    assert found.doc is news and [tab.name for tab in found.tabs] == ["Shop", "News"]


def test_an_act_on_a_page_behind_the_one_shown_opens_it_anew_in_a_window_of_its_own(desk, monkeypatch):
    """The steps were judged on the old tab: none is done in the new window, which goes at the end, as read only."""
    closed = []
    monkeypatch.setattr(pageacts.Acts, "close_tab", lambda acts, key: closed.append(key))
    read = desk._open_page({"url": SHOP})
    shown = desk._open_page({"url": NEWS, "show": True})
    assert shown["joined"]
    monkeypatch.setattr(access, "press", lambda node: pytest.fail("a tab brought in front over the page shown"))
    out = desk._place_act("page_act", {"hwnd": read["hwnd"], "tab": read["tab"], "steps": [{"do": "click", "what": "book", "ref": 1}]})
    assert out["status"] == "failed" and out["moved"] and out["lines"][0].startswith("[moved]") and out["hwnd"] != read["hwnd"]
    assert desk.browser.opened == [SHOP, SHOP] and out["url"] == SHOP
    front = next(tab for tab in desk.browser.shells[read["hwnd"]].tabs if tab.read(access.SELECTED))
    assert front.key() == shown["tab"], "the page shown stays in front of its window"
    looked = desk._place_act("page_look", {"hwnd": out["hwnd"], "tab": out["tab"]})
    assert looked["status"] == "ok" and "moved" not in looked, "the new window is its own place"
    desk._pages_over(False)
    assert out["hwnd"] not in desk.browser.shells and closed == [read["tab"]]


def test_a_tab_its_marks_were_shown_on_stays_in_front_of_them_for_the_rest_of_the_turn(desk, monkeypatch):
    """Marks bring their tab in front of the person (desk/guide.py): no look at another tab turns it away, no new tab hides it, and it
    is not closed at the end of the turn."""
    from mibo.desk import guide
    closed = []
    monkeypatch.setattr(pageacts.Acts, "close_tab", lambda acts, key: closed.append(key))
    read = desk._open_page({"url": SHOP})
    other = desk._open_page({"url": NEWS})
    tabs = desk.browser.shells[read["hwnd"]].tabs
    real = pagehands.PageHands.in_front

    def brought(hands, showing=False):
        assert showing
        for one in tabs:
            one.said[access.SELECTED] = one.key() == hands.view.worked
        return True
    monkeypatch.setattr(pagehands.PageHands, "in_front", brought)
    monkeypatch.setattr(guide, "Slate", lambda under: None)
    monkeypatch.setattr(win32, "covered_whole", lambda hwnd: False)
    monkeypatch.setattr(win32, "rect", lambda hwnd: (0, 0, 1000, 900))
    assert guide.Guide(desk).show(read["hwnd"], [{"ref": 999}], False, "", "en", read["tab"])["status"] == "unfit"
    monkeypatch.setattr(pagehands.PageHands, "in_front", real)
    monkeypatch.setattr(access, "press", lambda node: pytest.fail("a tab brought in front over the one marked"))
    with pytest.raises(pageacts.Looked):
        desk.pages[(other["hwnd"], other["tab"])].in_front()
    monkeypatch.setattr(pageacts.Acts, "new_tab", lambda acts, url: pytest.fail("a tab over the page they were shown"))
    assert not desk._open_page({"url": SHOP + "more"})["joined"]
    desk._pages_over(False)
    assert closed == [other["tab"]] and read["hwnd"] in desk.browser.shells


@pytest.mark.parametrize("still", [False, True], ids=["they go on using the computer", "they just sent the request"])
def test_a_tab_waits_for_them_a_moment_at_most_and_otherwise_a_window_opens_behind_them(desk, monkeypatch, still):
    first = desk._open_page({"url": SHOP})["hwnd"]
    monkeypatch.setattr(browser, "rests", lambda waited=0: 0.3)
    since = panel.time.monotonic()
    monkeypatch.setattr(win32, "idle_s", lambda: panel.time.monotonic() - since if still else 0.0)
    if not still:
        monkeypatch.setattr(pageacts.Acts, "new_tab", lambda acts, url: pytest.fail("Ctrl+T waits for them"))
    second = desk._open_page({"url": NEWS})
    assert second["joined"] is still and (second["hwnd"] == first) is still and desk.windows == {"c1": first}
    assert panel.time.monotonic() - since < 1.0, "never the ten seconds a press in one go waits"


class Pill:
    """The pill as Desk.end and its turn's end reach it: what it says, and the app's window and the figure brought back."""

    def __init__(self):
        from mibo.window import pill
        self.made = made = pill.Pill.__new__(pill.Pill)
        self.back: list[str] = []
        made.state, made.aside, made.out, made.chat = {"on": "work"}, True, True, "c1"
        made._say = lambda said: self.back.append(said["on"])
        made._moves = SimpleNamespace(submit=lambda does: does())
        made._return = lambda: self.back.append("the app's window")
        made.owner = SimpleNamespace(pet_back=lambda: self.back.append("the figure"))


@pytest.mark.parametrize("fails", ["tabs_of", "close_tab", "the whole of it"])
def test_the_screen_is_given_back_though_closing_the_pages_read_fails(desk, monkeypatch, fails):
    """A tab gone, a window put away or a browser that answers nothing as its tabs are closed: the pill, its hooks, the app's window and
    the figure come back all the same, and the other windows' tabs are still closed."""
    pill = Pill()
    desk.app = SimpleNamespace(state=SimpleNamespace(window=SimpleNamespace(pill=pill.made)))
    desk.workspace.replying = lambda conversation: False
    desk.cards = SimpleNamespace(drop=lambda: None, turn_on=lambda conversation: False)
    desk.worker, desk.watch, desk.over = ThreadPoolExecutor(1), None, None
    ended = []
    desk.hands = SimpleNamespace(strip=None, end=lambda status, note: ended.append(status))
    gone = desk._open_page({"url": SHOP})
    desk.conversation = "c2"
    other = desk._open_page({"url": NEWS})
    desk.browser.theirs(gone["hwnd"])
    read = pages.tabs_of

    def tabs_of(hwnd):
        if hwnd == gone["hwnd"]:
            raise OSError("the browser answers nothing")
        return read(hwnd)

    def close_tab(acts, key):
        raise OSError("the tab went")
    if fails == "tabs_of":
        monkeypatch.setattr(pages, "tabs_of", tabs_of)
    monkeypatch.setattr(pageacts.Acts, "close_tab", close_tab)
    if fails == "the whole of it":
        monkeypatch.setattr(desk, "_pages_over", lambda stopped: (_ for _ in ()).throw(RuntimeError("cleanup")))

    async def end():
        try:
            await desk.end("done", "")
        finally:
            await desk.over
    if fails == "the whole of it":
        with pytest.raises(RuntimeError):
            asyncio.run(end())
    else:
        asyncio.run(end())
        assert other["hwnd"] not in desk.browser.shells, "the other window is closed all the same"
        assert desk.pages == {} and desk.fresh == set() and desk.kept == set()
    desk.worker.shutdown()
    assert ended == ["done"] and pill.back == ["turn", "over", "the app's window", "the figure"]


def test_the_turns_end_gives_the_screen_back_though_its_pages_were_not_closed(desk, monkeypatch):
    pill = Pill()
    desk.workspace.replying = lambda conversation: False
    desk.cards = SimpleNamespace(turn_on=lambda conversation: False)
    desk.worker = ThreadPoolExecutor(1)
    desk._open_page({"url": SHOP})
    monkeypatch.setattr(desk, "_pages_over", lambda stopped: (_ for _ in ()).throw(RuntimeError("cleanup")))
    desk.hands = None
    with pytest.raises(RuntimeError):
        asyncio.run(desk._turn_over("c1", pill.made))
    desk.worker.shutdown()
    assert pill.back == ["over", "the app's window", "the figure"]
