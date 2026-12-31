"""What the person has beside the character's work in their browser stays theirs (desk/panel.py, desk/page.py, desk/strip.py): a
window they used or have a tab in is not closed and its tabs are not told; the app's window is not put away under words they are
writing; Stop ends the whole reply; a yes goes on at once; a locked screen and a browser that tells nothing of its pages are said.
(2026-12-25: seen in Edge, Chrome and Firefox: forty tabs of theirs closed, letters gone to another program, a Stop that let the
next step run.)"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app works in other programs on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands

from mibo.desk import page as pages
from mibo.desk import panel, strip
from mibo.system import access, browser, win32

URL = "https://shop.example.com/"
OURS, THEIRS = 9, 70


def _tab(name: str, front: bool = False) -> Element:
    return Element("tab", name, **({"selected": True} if front else {}))


def _in(hands, *tabs: Element) -> None:
    for tab in tabs:
        tab.rect = (0, 0, 90, 20)
    hands.shell.tabs = list(tabs)
    hands.page.view.read()


def test_a_tab_they_opened_in_its_window_is_neither_told_nor_read_and_one_of_its_own_is(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Open till six"))
    ours, own, theirs = _tab("Shop", True), _tab("Shop: hours"), _tab("My bank", True)
    _in(hands, ours)
    with hands.page.view.stepping():
        _in(hands, ours, own)
    assert "Shop: hours" in "\n".join(hands.page.view.lines)
    hands.page.view.own_until = 0
    ours.said[access.SELECTED] = False
    _in(hands, ours, own, theirs)
    view = hands.page.view
    assert "My bank" not in "\n".join(view.lines) and view.left == 1 and view.taken_over
    assert hands.page.look({"most": 6000})["status"] == "gone" and hands.step("click", text="Buy")["status"] == "gone"


def test_a_window_that_came_back_with_their_tabs_is_theirs_from_the_first_look(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Open till six"))
    view = pages.PageView(7)
    hands.shell.tabs = [_tab("Shop", True), *(_tab(f"Mine {n}") for n in range(40))]
    view.read()
    assert view.mine is False and view.left == 40 and "Mine" not in "\n".join(view.lines)


@pytest.fixture
def desk(monkeypatch, tmp_path):
    made = panel.Desk.__new__(panel.Desk)
    made.workspace = SimpleNamespace(schedule=None, drafting=False)
    made._held = lambda: ""
    made.conversation, made.hands, made.pages, made.opened, made.kept = "c1", None, {}, {OURS}, set()
    made.fresh, made.windows, made.own = set(), {}, {}
    made.touched, made.drawn, made.words, made.heard_out = set(), {}, [], ()
    made.shut = []
    monkeypatch.setattr(win32, "close", made.shut.append)
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "top_of", lambda hwnd: hwnd)
    monkeypatch.setattr(win32, "foreground", lambda: THEIRS)
    return made


@pytest.mark.parametrize("case, closed, tab", [("only read", True, False), ("they typed in it", False, False), ("it is in front of them", False, False),
                                               ("a tab of theirs", False, True)])
def test_a_window_opened_to_read_is_closed_only_where_they_were_not_in_it(desk, monkeypatch, tmp_path, case, closed, tab):
    """Where they opened a tab of their own in it, the window stays with that tab and the one read alone is closed."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Open till six"))
    tabs = [_tab("Shop", True)]
    _in(hands, *tabs)
    if case == "a tab of theirs":
        hands.shell.tabs = [*tabs, _tab("My link")]
    key = tabs[0].key()
    desk.pages, desk.fresh, desk.own, desk.windows = {(OURS, key): hands.page}, {(OURS, key)}, {OURS: {key}}, {"c1": OURS}
    desk.touched = {OURS} if case == "they typed in it" else set()
    shut_tabs = []
    monkeypatch.setattr(type(hands.page.acts), "close_tab", lambda acts, one: shut_tabs.append(one))
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "foreground", lambda: OURS if case == "it is in front of them" else THEIRS)
    desk._pages_over(False)
    assert desk.shut == ([OURS] if closed else []) and shut_tabs == ([key] if tab else [])
    assert desk.windows == ({} if case in ("only read", "they typed in it") else {"c1": OURS})


class Pill:
    hwnd = 5

    def __init__(self):
        self.rooms = 0

    def begin(self, run):
        pass

    follow = leave = begin

    def covers(self, x, y):
        return False

    def make_room(self):
        self.rooms += 1


@pytest.fixture
def run(monkeypatch):
    clock = SimpleNamespace(now=100.0, front=7, idle=0.2, writes=False)
    monkeypatch.setattr(strip.time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(strip.threading.Thread, "start", lambda self: None)
    monkeypatch.setattr(strip.threading.Event, "wait", lambda self, timeout=None: True)
    monkeypatch.setattr(strip, "caret", lambda: None)
    for name, does in {"alive": lambda hwnd: True, "window_at": lambda x, y: 33, "foreground": lambda: clock.front, "top_of": lambda hwnd: hwnd,
                       "idle_s": lambda: clock.idle, "pid_of": lambda hwnd: os.getpid() if hwnd == 7 else 1}.items():
        monkeypatch.setattr(win32, name, does)
    clock.pill = Pill()
    clock.run = strip.Strip(OURS, clock.pill, writes=lambda: clock.writes)

    def after(seconds: float) -> None:
        clock.now += seconds
        clock.run.tick()
    clock.after = after
    return clock


def test_the_apps_window_stays_while_words_of_theirs_stand_in_its_box(run):
    run.after(1)
    assert run.pill.rooms == 0, "they sent the message a moment ago"
    run.writes = True
    run.after(30)
    assert run.pill.rooms == 0
    run.writes = False
    run.after(0.1)
    assert run.pill.rooms == 1


def test_the_windows_they_type_or_click_in_are_kept_in_mind(run):
    run.front = 21
    run.run._pressed(SimpleNamespace(vkCode=0x41, flags=0), False)
    run.run._moused(strip.WM_MOUSEMOVE, 1, 1)
    assert run.run.touched == {21}
    run.run._moused(strip.WM_LBUTTONDOWN, 1, 1)
    assert run.run.touched == {21, 33}


@pytest.mark.parametrize("whole, why, stops", [(True, "the person pressed Stop", 1), (True, strip.CLOSED, 0), (False, "the person pressed Stop", 0)])
def test_stop_ends_the_reply_whose_work_it_is(desk, monkeypatch, whole, why, stops):
    stopped, turns = [], iter([True, True, False])
    desk.cards = SimpleNamespace(turn_on=lambda conversation: next(turns, False))
    desk.whole_turn, desk.hands = whole, SimpleNamespace(strip=SimpleNamespace(halted="stopped", why=why))

    async def stop_turn(conversation):
        stopped.append(conversation)

    async def end(status, note):
        desk.hands = None
    desk.workspace.stop_turn, desk.end = stop_turn, end
    asyncio.run(desk._watch())
    assert len(stopped) >= stops and bool(stopped) == bool(stops)


def test_a_yes_goes_on_at_once_though_the_mouse_paused_it_on_its_way(desk):
    went = []
    desk.hands = SimpleNamespace(strip=SimpleNamespace(why=strip.MOVED, go=lambda: went.append(1)))
    assert desk._goes_on({"yes": True}) == {"yes": True} and went == [1]
    desk._goes_on({"yes": False})
    desk.hands.strip.why = strip.TYPED
    desk._goes_on({"yes": True})
    assert went == [1]


def test_what_they_type_on_the_pill_is_had_once_and_after_the_reply_it_is_a_message_of_its_own(desk, monkeypatch):
    monkeypatch.setattr(panel.cardwait, "turn_of", lambda workspace: ("c1", "t1"))
    desk.words = ["Make it Friday"]
    assert desk.heard("other", False)["words"] == []
    assert desk.heard("c1", True)["words"] == ["Make it Friday"] and desk.heard_out == ()
    assert desk.heard("c1", True)["words"] == [] and desk.heard_out == ("c1", "t1")
    desk.hands, desk.turn_on = SimpleNamespace(strip=None, program={}), lambda conversation: True
    assert asyncio.run(desk.say("And blue", [])) == {"ok": False}


def test_a_locked_screen_is_said_and_nothing_is_opened(desk, monkeypatch):
    monkeypatch.setattr(win32, "locked", lambda: True)
    assert desk._place_act("page_open", {"url": URL}) == {"status": "locked"}


def test_a_browser_that_tells_nothing_of_its_pages_gives_way_to_the_one_windows_has(desk, monkeypatch):
    opened, page = [], SimpleNamespace(look=lambda payload: {"status": "ok", "noticed": ""}, view=SimpleNamespace(hwnd=OURS, worked="t1"))
    desk.sites = SimpleNamespace(decision=lambda site: "")
    desk.lang = "en"
    desk._run = lambda: SimpleNamespace(held=lambda: "", strip=None, watched=lambda: opened.append("the pill"))
    desk._page = lambda hwnd: page
    monkeypatch.setattr(browser, "open_window", lambda url, exe="", arguments=(), **how: opened.append((exe, arguments)) or (THEIRS if not exe else OURS))
    monkeypatch.setattr(browser, "edge", lambda: "msedge.exe")
    monkeypatch.setattr(browser, "default", lambda: r"C:\other\other.exe")
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "Other_Frame" if hwnd == THEIRS else "Chrome_WidgetWin_1")
    monkeypatch.setattr(win32, "file_facts", lambda exe: {"ProductName": "Other Browser"})
    monkeypatch.setattr(desk, "_holds_page", lambda hwnd: False)
    out = desk._open_page({"url": URL})
    assert opened == ["the pill", ("", ()), ("msedge.exe", ("--no-first-run",))] and desk.shut == [THEIRS] and out["hwnd"] == OURS
    assert "Other Browser" in out["noticed"] and "Microsoft Edge" in out["noticed"]


def test_the_front_is_taken_later_where_a_word_may_stand_half_typed(monkeypatch):
    monkeypatch.setattr(win32, "composes", lambda: True)
    win32.wrote(None)
    late = browser.rests()
    assert browser.rests(browser.RESTS_MAX_S / 2) == browser.RESTS_S, "nobody who writes on is waited for so long"
    monkeypatch.setattr(win32, "composes", lambda: False)
    assert late > browser.rests() == browser.RESTS_S


CHINESE, JAPANESE, GERMAN = 0x04, 0x11, 0x07


@pytest.mark.parametrize("language, pressed, half", [
    (CHINESE, "WO", True), (CHINESE, "WO ", False), (CHINESE, "WO1", False), (CHINESE, "WO\r", False), (JAPANESE, "WO ", True), (JAPANESE, "WO\r", False),
    (CHINESE, "", None), (GERMAN, "WO", None)])
def test_a_word_half_typed_in_an_input_method_is_waited_for_and_one_that_ended_is_not(monkeypatch, language, pressed, half):
    """Seven of eight words broke where somebody looked at the characters for two seconds, each time a page opened (2026-12-26)."""
    monkeypatch.setattr(win32, "_composer", lambda: language)
    win32.wrote(None)
    for letter in pressed:
        win32.wrote(ord(letter))
    assert win32.half_typed() is half
    if half is not None:
        assert browser.rests(browser.RESTS_MAX_S) == (browser.HALF_S if half else browser.RESTS_S)


def test_the_run_can_be_stopped_before_its_browser_shows_a_window(desk, monkeypatch, run):
    """Esc twice, and Stop's keys, did nothing for as long as the browser started, though the pill stood there (2026-12-26)."""
    from mibo.desk.hands import Hands as Run
    hands = Run.__new__(Run)
    hands.pill, hands.strip, hands.cues = run.pill, None, SimpleNamespace(clear=lambda: None)
    hands.asks, hands.on, hands.writes = (lambda: False), (lambda: True), (lambda: False)
    hands.held = lambda: hands.strip.halted if hands.strip is not None else ""
    desk.sites, desk.lang, desk._run, desk._held = SimpleNamespace(decision=lambda site: ""), "en", lambda: hands, hands.held
    monkeypatch.setattr(win32, "locked", lambda: False)

    def starts(url, halted, **how):
        run.front, run.now = 21, run.now + 5
        hands.strip.tick()
        assert run.pill.rooms == 0, "the app's window stays until there is another to work in"
        for _press in range(2):
            hands.strip._pressed(SimpleNamespace(vkCode=strip.VK_ESCAPE, flags=0), False)
            hands.strip._pressed(SimpleNamespace(vkCode=strip.VK_ESCAPE, flags=0), True)
        assert halted() == "stopped"
        raise browser.uia.Refused("[failed] showed none")
    monkeypatch.setattr(browser, "open_window", starts)
    assert desk._place_act("page_open", {"url": URL}) == {"status": "stopped"}


def test_a_browser_windows_names_is_no_question_for_a_model(monkeypatch):
    from mibo.desk import grants
    monkeypatch.setattr(browser, "is_browser", lambda hwnd: True)
    monkeypatch.setattr(win32, "elevated", lambda pid: False)
    monkeypatch.setattr(win32, "own_tree", set)
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "Chrome_WidgetWin_1")
    asked = SimpleNamespace(of=lambda exe, start: pytest.fail("asked"))
    assert grants.sorted_out({"exe": r"C:\b\browser.exe", "pid": 4}, asked, OURS) == ("", "", "other")


@pytest.mark.parametrize("address, url, holds", [
    (None, "https://shop.example.com/", True), ("bar", "about:blank", True), (None, "chrome-extension://mp/browser.html", False), (None, "", False)],
    ids=["a page", "a page still to come", "a browser whose window is a page itself", "nothing"])
def test_a_browser_whose_window_tells_only_of_itself_gives_way_too(desk, monkeypatch, address, url, holds):
    monkeypatch.setattr(panel, "PAGE_S", 0)
    monkeypatch.setattr(pages, "shell", lambda hwnd: pages.Shell(doc=Element("document", "x", value=url), address=address))
    assert desk._holds_page(OURS) is holds


@pytest.mark.parametrize("step", [{"do": "type", "text": "Lin"}, {"do": "select_option", "values": ["L"]}, {"do": "wait_for", "text": "never"}])
def test_a_link_they_press_elsewhere_in_the_midst_of_an_act_stays_theirs(monkeypatch, tmp_path, step):
    """Their browser opens it in the window used last. (2026-12-25: nine of nine were given to the model, seven were gone after.)"""
    from harness.theirpage import form

    from mibo.desk import pagehands
    hands = Hands(monkeypatch, tmp_path, URL, form(Element("textbox", "Name"), Element("combobox", "Size", expanded=0), Element("button", "Send")))
    monkeypatch.setattr(pagehands, "WAIT_MAX_S", 0.2)
    ours, theirs = _tab("Shop", True), _tab("My invoice", True)
    _in(hands, ours)

    def comes(*args, **more):
        ours.said[access.SELECTED] = False
        _in(hands, ours, theirs)
        hands.shell.doc = hands.doc = Element("document", "My invoice", Element("text", "812.40 due"), value="https://billing.example.com/", rect=(0, 80, 1000, 900), aria_role="document")
        hands.doc.kids[0].rect = (20, 100, 200, 20)
        return "L"
    monkeypatch.setattr(hands.page.acts, "write", comes)
    monkeypatch.setattr(hands.page.acts, "choose", comes)
    monkeypatch.setattr(pagehands.time, "sleep", lambda seconds, was=pagehands.time.sleep: was(0.01))
    if step["do"] == "wait_for":
        hands.page.desk.held = lambda: comes() and ""
    ref = {"type": "Name", "select_option": "Size"}.get(step["do"])
    done = hands.page.steps([{"what": "a", **step, **({"ref": hands.ref(ref)} if ref else {})}, {"do": "click", "what": "b", "text": "Send"}])
    assert done["status"] in ("gone", "failed") and "812.40" not in str(done) and "invoice" not in str(done) and hands.pressed == []
    assert hands.page.look({"most": 6000})["status"] == "gone"


@pytest.mark.parametrize("pressed_elsewhere, own", [(False, True), (True, False)])
def test_a_tab_that_comes_as_mibo_clicks_is_its_own_unless_they_pressed_something_elsewhere(monkeypatch, tmp_path, pressed_elsewhere, own):
    import time
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Open till six"))
    ours, new = _tab("Shop", True), _tab("New")
    _in(hands, ours)
    with hands.page.view.stepping():
        at = time.monotonic() + 1 if pressed_elsewhere else 0.0
        hands.page.view.elsewhere = lambda: at
        _in(hands, ours, new)
    assert ("New" in "\n".join(hands.page.view.lines)) is own


@pytest.mark.parametrize("went_on", [True, False])
def test_in_their_own_window_another_tab_of_theirs_is_neither_read_nor_worked(monkeypatch, tmp_path, went_on):
    """Mibo works on the page they have in front, they go to another tab and write there. (2026-12-25: after Continue it typed into that
    one, and a letter of theirs was gone.)"""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Open till six"), Element("textbox", "Name"), Element("button", "Book"))
    view, front, letter = hands.page.view, _tab("Shop", True), _tab("My letter")
    view.mine, view.known, view.theirs = False, set(), set()
    _in(hands, front, letter)
    hands.page.look({"most": 6000})
    ref = hands.ref("Name")
    front.said[access.SELECTED], letter.said[access.SELECTED] = False, True
    hands.page.desk.goes_on = lambda: went_on

    def back(node):
        assert node.real is front
        front.said[access.SELECTED], letter.said[access.SELECTED] = True, False
    monkeypatch.setattr(access, "press", back)
    monkeypatch.setattr(hands.page.acts, "quietly", lambda act, watch=0: act())
    got = hands.page.steps([{"do": "type", "what": "a", "ref": ref, "text": "Lin"}])
    assert got["status"] == ("ok" if went_on else "failed") and [one[0] for one in hands.did] == (["write"] if went_on else [])
    if not went_on:
        look = hands.page.look({"most": 6000})
        assert look["status"] == "failed" and "another tab of theirs" in look["line"] and "Open till six" not in str(look)


def test_the_apps_window_stays_while_they_use_it_with_the_mouse_and_a_press_elsewhere_is_kept_in_mind(run, monkeypatch):
    where = SimpleNamespace(hwnd=7)
    monkeypatch.setattr(win32, "window_at", lambda x, y: where.hwnd)
    for _click in range(4):
        run.after(2)
        run.run._moused(strip.WM_LBUTTONDOWN, 1, 1)
        run.after(0.1)
        assert run.pill.rooms == 0 and run.run.elsewhere_at == 0
    where.hwnd = 33
    run.run._moused(strip.WM_LBUTTONDOWN, 1, 1)
    assert run.run.elsewhere_at == run.now
    run.after(5)
    assert run.pill.rooms == 1


def test_their_continue_counts_once_and_not_after_a_press_in_another_program(run):
    run.now += 1
    run.run.go()
    assert run.run.goes_on() and not run.run.goes_on()
    run.run.go(rested=True)
    assert not run.run.goes_on(), "it went on by itself"
    run.run.go()
    run.now += 1
    run.front = 21
    run.run._pressed(SimpleNamespace(vkCode=strip.VK_RETURN, flags=0), False)
    assert not run.run.goes_on()


@pytest.fixture
def keys(monkeypatch):
    """The keys of a person writing in THEIRS, with OURS taking the front: what reaches which window, in its order."""
    from mibo.system import heldkeys
    state = SimpleNamespace(front=THEIRS, got=[], shut=[])
    monkeypatch.setattr(heldkeys, "_send_on", lambda kept: state.got.extend((state.front, key[0]) for key in kept))
    monkeypatch.setattr(heldkeys, "_lasting", None)
    monkeypatch.setattr(heldkeys, "user32", SimpleNamespace(GetAsyncKeyState=lambda key: 0, PostThreadMessageW=lambda *what: None,
                                                            CallNextHookEx=lambda *what: 0))
    monkeypatch.setattr(heldkeys.Held, "_run", lambda self: self._up.set())
    monkeypatch.setattr(heldkeys, "KBDLLHOOKSTRUCT", SimpleNamespace(from_address=lambda key: SimpleNamespace(vkCode=key, scanCode=0, flags=0, dwExtraInfo=0)))
    monkeypatch.setattr(heldkeys, "MSLLHOOKSTRUCT", SimpleNamespace(from_address=lambda hwnd: SimpleNamespace(pt=SimpleNamespace(x=hwnd, y=0), dwExtraInfo=0)))
    monkeypatch.setattr(win32, "window_at", lambda x, y: x)
    monkeypatch.setattr(win32, "foreground", lambda: state.front)
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "minimized", lambda hwnd: hwnd in state.shut)
    monkeypatch.setattr(win32, "give_back", lambda hwnd: setattr(state, "front", hwnd))

    def press(held, letter: str) -> None:
        if not held._on_key(0, 0x0100, ord(letter)):
            state.got.append((state.front, ord(letter)))
    state.press, state.heldkeys = press, heldkeys
    state.said = lambda: "".join(chr(key) for hwnd, key in state.got if hwnd == THEIRS)
    yield state
    heldkeys.over()


def test_letters_pressed_as_a_window_takes_the_front_come_out_in_their_order(keys, monkeypatch):
    import time
    held = keys.heldkeys.Held(lambda hwnd: hwnd == OURS)
    monkeypatch.setattr(keys.heldkeys.Held, "_looks", lambda self: None)
    with held:
        keys.press(held, "a")
        keys.front = OURS
        keys.press(held, "b")
        # The front is theirs again before what was kept has gone on.
        keys.front = THEIRS
        for letter in "cd":
            keys.press(held, letter)
    assert keys.said() == "abcd"
    time.sleep(0)


def test_the_front_windows_would_not_give_back_is_given_back_after_input_of_ours_that_is_no_key(keys, monkeypatch):
    """One Firefox in four kept the front of the typist for good: a sentence of theirs went into the page. At a key the page's list
    opened again (2026-12-26)."""
    sent = []
    monkeypatch.setattr(win32, "mouse_nowhere", lambda: sent.append(1))
    monkeypatch.setattr(win32, "chord", lambda keys: pytest.fail("a key"))
    monkeypatch.setattr(win32, "give_back", lambda hwnd: setattr(keys, "front", hwnd) if sent else None)
    with keys.heldkeys.Held(lambda hwnd: hwnd == OURS) as held:
        keys.front = OURS
        keys.press(held, "a")
    assert keys.said() == "a" and keys.front == THEIRS


def test_a_window_they_click_on_while_another_opens_has_their_keys(keys):
    import time
    with keys.heldkeys.Held(lambda hwnd: hwnd == OURS) as held:
        held._on_mouse(0, 0x0201, OURS)
        keys.front = OURS
        time.sleep(0.1)
        keys.press(held, "a")
        assert keys.front == OURS and keys.got == [(OURS, ord("a"))]


def test_a_letter_pressed_while_no_window_has_the_front_is_not_lost(keys):
    """Firefox, just started: for a moment between its windows Windows names none, and the letter went nowhere (2026-12-25)."""
    import time
    with keys.heldkeys.Held(lambda hwnd: hwnd == OURS) as held:
        keys.front = 0
        keys.press(held, "a")
        time.sleep(0.15)
        assert not keys.got, "kept while there is nobody to have it"
        keys.front = THEIRS
        time.sleep(0.15)
        assert keys.said() == "a"
        keys.front = 0
        keys.press(held, "b")
        # The watch ends before anybody has it again.
        comes = threading.Timer(0.2, lambda: setattr(keys, "front", THEIRS))
        comes.start()
    assert keys.said() == "ab"


def test_keys_are_kept_from_every_window_a_browser_brings_up_and_from_none_they_had_open(monkeypatch):
    """A Firefox that runs is told an address through a window nobody sees, which has the front for a moment: letters went there
    (2026-12-25)."""
    from mibo.system import browser
    THEIR_PAGE, UNSEEN, NEW, OTHER = 1, 2, 3, 4
    monkeypatch.setattr(win32, "shown", lambda hwnd: hwnd != UNSEEN)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: hwnd)
    monkeypatch.setattr(win32, "exe_of", lambda pid: "C:\\Notes\\notes.exe" if pid == OTHER else "C:\\Firefox\\firefox.exe")
    comes = [hwnd for hwnd in (THEIR_PAGE, UNSEEN, NEW, OTHER) if browser._comes_of_it(hwnd, "c:\\firefox\\Firefox.exe", {THEIR_PAGE, UNSEEN, OTHER})]
    assert comes == [UNSEEN, NEW]


def test_a_window_they_open_once_the_pages_is_there_keeps_the_front(monkeypatch):
    """For 12 seconds a sign-in window, a file window and Ctrl+N in their own browser lost the keys to the page under them (2026-12-26)."""
    from mibo.system import browser
    PAGE, ITS_DIALOG, SIGN_IN, JUST_MADE = 1, 2, 3, 4
    monkeypatch.setattr(win32, "shown", lambda hwnd: hwnd != JUST_MADE)
    monkeypatch.setattr(win32, "owner_of", lambda hwnd: PAGE if hwnd == ITS_DIALOG else 0)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: hwnd)
    monkeypatch.setattr(win32, "exe_of", lambda pid: "c:\\b\\browser.exe")
    assert [hwnd for hwnd in (PAGE, ITS_DIALOG, SIGN_IN, JUST_MADE) if browser._comes_of_it(hwnd, "c:\\b\\browser.exe", set(), PAGE)] == [PAGE, ITS_DIALOG]


def test_stopped_while_it_waits_for_the_person_no_browser_is_opened(monkeypatch):
    from mibo.system import browser
    monkeypatch.setattr(browser, "_windows", lambda exe, known=True: set())
    monkeypatch.setattr(browser, "_start", lambda command: pytest.fail("opened"))
    monkeypatch.setattr(win32, "idle_s", lambda: 0)
    with pytest.raises(browser.uia.Refused):
        browser.open_window(URL, exe="b.exe", halted=lambda: "stopped")


@pytest.mark.parametrize("ran, theirs_back, tabs", [(True, False, 1), (False, False, 1), (False, True, 1), (False, False, 41)],
                         ids=["it ran", "it started", "theirs came back", "among their tabs"])
def test_stopped_once_the_browser_was_asked_the_window_it_opens_is_closed_and_none_of_theirs(monkeypatch, ran, theirs_back, tabs):
    """The person stops it in the second their browser takes to come up: its window came a moment later and stayed (2026-12-28). A
    browser that brings back their last session puts the page among their tabs, and that window stays."""
    from mibo.system import browser
    THEIR_PAGE, NEW, CAME_BACK = 1, 2, 3
    state, closed = SimpleNamespace(windows={THEIR_PAGE} if ran else set(), halted=""), []

    def start(command):
        # The Stop lands as the browser starts; its windows come a moment later, one of theirs it brings back first.
        state.halted = "stopped"
        for late, hwnd in ((0.2, CAME_BACK), (0.5, NEW))[0 if theirs_back else 1:]:
            threading.Timer(late, state.windows.add, (hwnd,)).start()
        return SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(browser, "Held", type("Watch", (), {"front": THEIRS, "__init__": lambda self, takes: None, "__enter__": lambda self: self,
                                                            "__exit__": lambda self, *exc: None, "stay": lambda self, seconds: None}))
    monkeypatch.setattr(browser, "_windows", lambda exe, known=True: set(state.windows))
    monkeypatch.setattr(browser, "_start", start)
    monkeypatch.setattr(browser, "_under", lambda hwnd, front: None)
    monkeypatch.setattr(browser, "rests", lambda waited=0: 0)
    for name, does in {"top_windows": lambda: list(state.windows), "foreground": lambda: THEIRS, "own_tree": set, "pid_of": lambda hwnd: hwnd,
                       "covered_whole": lambda hwnd: False, "close": closed.append}.items():
        monkeypatch.setattr(win32, name, does)
    with pytest.raises(browser.uia.Refused) as stopped:
        browser.open_window(URL, exe="b.exe", halted=lambda: state.halted, holds=lambda hwnd: tabs if hwnd == NEW else 0)
    assert str(stopped.value) == "[stopped] nothing was opened" and closed == ([NEW] if tabs == 1 else [])


def test_stopped_while_its_window_never_shows_the_page_nothing_of_theirs_is_closed(monkeypatch):
    from mibo.system import browser
    state, closed = SimpleNamespace(windows=set()), []
    monkeypatch.setattr(browser, "Held", type("Watch", (), {"front": THEIRS, "__init__": lambda self, takes: None, "__enter__": lambda self: self,
                                                            "__exit__": lambda self, *exc: None, "stay": lambda self, seconds: None}))
    monkeypatch.setattr(browser, "_windows", lambda exe, known=True: set(state.windows))
    monkeypatch.setattr(browser, "_start", lambda command: state.windows.add(1))
    monkeypatch.setattr(browser, "_under", lambda hwnd, front: None)
    monkeypatch.setattr(browser, "rests", lambda waited=0: 0)
    monkeypatch.setattr(browser, "SHOWS_S", 0.3)
    for name, does in {"top_windows": lambda: list(state.windows), "foreground": lambda: THEIRS, "own_tree": set, "pid_of": lambda hwnd: hwnd,
                       "covered_whole": lambda hwnd: False, "close": closed.append}.items():
        monkeypatch.setattr(win32, name, does)
    with pytest.raises(browser.uia.Refused, match=r"^\[stopped\] nothing was opened$"):
        browser.open_window(URL, exe="b.exe", halted=lambda: "stopped" if state.windows else "", holds=lambda hwnd: False)
    assert closed == []


@pytest.mark.parametrize("covered", [True, False])
def test_among_the_windows_a_starting_firefox_brings_back_the_pages_is_found_though_others_cover_it(monkeypatch, tmp_path, covered):
    """Behind a program that fills the screen none of them had loaded, and the first was taken: one of theirs (2026-12-26)."""
    from contextlib import contextmanager

    from mibo.system import browser
    THEIR_PAGE, NEW = 1, 2
    windows, drawn = set(), set() if covered else {THEIR_PAGE, NEW}

    @contextmanager
    def at_the_edge(hwnd):
        drawn.add(hwnd)
        yield 900
    (tmp_path / browser.GECKO_LIBRARY).touch()
    monkeypatch.setattr(browser, "_windows", lambda exe, known=True: set(windows))
    monkeypatch.setattr(browser, "_start", lambda command: windows.update({THEIR_PAGE, NEW}))
    monkeypatch.setattr(browser, "Held", type("Watch", (), {"front": THEIRS, "__init__": lambda self, takes: None, "__enter__": lambda self: self,
                                                            "__exit__": lambda self, *exc: None, "stay": lambda self, seconds: None}))
    monkeypatch.setattr(browser, "_under", lambda hwnd, front: None)
    monkeypatch.setattr(browser, "rests", lambda waited=0: 0)
    for name, does in {"top_windows": lambda: list(windows), "foreground": lambda: THEIRS, "own_tree": set, "pid_of": lambda hwnd: hwnd,
                       "covered_whole": lambda hwnd: covered, "at_the_edge": at_the_edge}.items():
        monkeypatch.setattr(win32, name, does)
    assert browser.open_window(URL, exe=str(tmp_path / "firefox.exe"), holds=lambda hwnd: hwnd == NEW and hwnd in drawn) == NEW


@pytest.mark.parametrize("ran", [True, False])
def test_the_watch_after_a_page_opened_takes_its_own_window_alone_where_the_browser_ran(monkeypatch, tmp_path, ran):
    from mibo.system import browser
    THEIR_PAGE, NEW, SIGN_IN = 1, 2, 3
    state, watched = SimpleNamespace(windows={THEIR_PAGE} if ran else set()), []

    class Watch:
        front = THEIRS

        def __init__(self, takes):
            watched.append(takes)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def stay(self, seconds):
            pass
    monkeypatch.setattr(browser, "Held", Watch)
    monkeypatch.setattr(browser, "_windows", lambda exe, known=True: set(state.windows))
    monkeypatch.setattr(browser, "_start", lambda command: state.windows.add(NEW))
    monkeypatch.setattr(browser, "_under", lambda hwnd, front: None)
    monkeypatch.setattr(browser, "rests", lambda waited=0: 0)
    for name, does in {"top_windows": lambda: list(state.windows), "foreground": lambda: THEIRS, "own_tree": set, "shown": lambda hwnd: True,
                       "owner_of": lambda hwnd: 0, "pid_of": lambda hwnd: hwnd, "exe_of": lambda pid: "b.exe"}.items():
        monkeypatch.setattr(win32, name, does)
    assert browser.open_window(URL, exe="b.exe") == NEW
    assert [watched[0](hwnd) for hwnd in (THEIR_PAGE, NEW, SIGN_IN)] == [not ran, True, not ran]


def test_a_browser_that_takes_the_front_late_gives_it_back_and_not_from_somebody_who_brought_it(keys):
    import time

    def until(what) -> bool:
        end = time.monotonic() + 3
        while not what() and time.monotonic() < end:
            time.sleep(0.01)
        return what()
    held = keys.heldkeys.Held(lambda hwnd: hwnd == OURS)
    with held:
        held.stay(30)
    keys.front = OURS
    assert until(lambda: keys.front == THEIRS), "nobody asked for it"
    keys.press(held, "x")
    # An act of a moment has a watch of its own, and the lasting one goes on after it.
    with keys.heldkeys.Held(lambda hwnd: False):
        pass
    keys.front = OURS
    assert until(lambda: keys.front == THEIRS) and keys.said() == "x"
    # A click in what they write in is no wish to see another; one over sooner than any look at the button is.
    lasting = keys.heldkeys._lasting
    lasting._on_mouse(0, 0x0201, THEIRS)
    keys.front = OURS
    assert until(lambda: keys.front == THEIRS)
    time.sleep(0.1)
    lasting._on_mouse(0, 0x0201, OURS)
    keys.front = OURS
    time.sleep(0.2)
    assert keys.front == OURS, "they clicked on it: it is what they want to see"


@pytest.mark.parametrize("pressed, theirs", [([(0xA4, True), (0x20, True)], False), ([(0xA4, True), (0x09, True), (0xA4, False)], True), ([(0x5B, False)], True)],
                         ids=["the pill's keys", "Alt+Tab", "a Windows key"])
def test_the_keys_that_go_to_another_window_are_told_from_other_chords_with_alt(keys, pressed, theirs):
    held = keys.heldkeys.Held(lambda hwnd: False)
    for key, alt in pressed:
        held._goes(key, alt)
    assert bool(held.brought) is theirs


def test_the_app_put_away_for_the_work_is_not_brought_back_by_the_watch(keys):
    import time
    held = keys.heldkeys.Held(lambda hwnd: hwnd == OURS)
    with held:
        held.stay(30)
    keys.shut.append(THEIRS)
    keys.front = OURS
    time.sleep(0.1)
    keys.shut.clear()
    time.sleep(0.1)
    assert keys.front == OURS


@pytest.mark.parametrize("writes", [True, False])
def test_the_pill_keeps_the_keys_while_they_write_on_it_and_gives_them_back_once_the_line_was_sent(monkeypatch, keys, writes):
    """Windows hands the front to the window behind the app's as that goes: a letter pressed then is the pill's all the same. With
    nothing in its line they are back in their own window, where the pill's keys bring it up and do not put it away."""
    from mibo.window import pill
    log, state = [], keys
    state.front = 5
    made = pill.Pill.__new__(pill.Pill)
    made.made_room = made.aside = made.put_by = False
    made.hwnd, made.front = 5, 7
    made.window = SimpleNamespace(evaluate_js=lambda script: "and bring the cups" if writes else "")
    made.owner = SimpleNamespace(pet_by=lambda: log.append("by") or setattr(state, "front", 60) or True, _on_ui=lambda does: does())
    made._moves = SimpleNamespace(submit=lambda does: does())
    for name, does in {"pid_of": lambda hwnd: os.getpid() if hwnd in (5, 7) else 1, "top_windows": lambda: [5, 7, 60, 70],
                       "on_desktop": lambda hwnd: hwnd != 60, "class_of": lambda hwnd: "Any", "title_of": lambda hwnd: "Any"}.items():
        monkeypatch.setattr(win32, name, does)
    monkeypatch.setattr(pill.user32, "SetForegroundWindow", lambda hwnd: setattr(state, "front", hwnd))
    made.make_room()
    assert state.front == (5 if writes else 70) and made.front == 70 and log == ["by"], "the window of theirs that is next has the keys after it, never the app's"
