"""Computer use without taking the front, as dsh's cua-windows does it (Input.cs window-directed input, AccessibilityActions
selectText, computer-use.md): keys, characters, clicks and the wheel posted to the window's focus child where the window
stands, real input only where Windows took none of it or nothing changed; a part of a document selected by its words and the
text around them; a minimised window acted on where it lies, minimised again at the end unless the person used it; and a
covered window's picture drawn by the window itself. Every window call is a stand-in: nothing reaches this computer."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import hands, view, writing
from mibo.desk.view import View
from mibo.see import capture
from mibo.system import access, uia, win32

WM_KEYDOWN, WM_KEYUP, WM_CHAR, WM_MOUSEMOVE, WM_LDOWN, WM_LUP, WM_LDOUBLE = 0x100, 0x101, 0x102, 0x200, 0x201, 0x202, 0x203
TOP, CHILD, OTHER = 70, 71, 90
ENTER, CTRL, A_KEY = win32.VK["Enter"], win32.VK["Ctrl"], ord("A")


class Thread:
    """The input of the window's own thread (3): where its focus is, what was posted to which window, and what real input went."""

    def __init__(self, hands_on=CHILD, takes=True):
        # `hands_on`: where the program puts its focus once its window is given it (a window hands it to its own field).
        self.focus, self.hands_on, self.takes = 0, hands_on, takes
        self.posted: list[tuple[int, int, int]] = []
        self.states: list[int] = []

    def set_focus(self, hwnd):
        self.focus = self.hands_on if hwnd == TOP else hwnd
        return 0

    def post(self, hwnd, message, wparam, lparam):
        self.posted.append((hwnd, message, wparam))
        return int(self.takes)

    def messages(self, *kinds):
        return [(h, m, p) for h, m, p in self.posted if m in kinds]


@pytest.fixture
def thread(monkeypatch):
    t = Thread()
    quick = {**win32._behind(), "hold_s": 0}
    monkeypatch.setattr(win32, "_behind", lambda: quick)
    monkeypatch.setattr(win32, "thread_of", lambda hwnd: 3 if hwnd in (TOP, CHILD) else 0)
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "Notepad" if hwnd == TOP else "RichEditD2DPT")
    monkeypatch.setattr(win32, "top_of", lambda hwnd: TOP if hwnd in (TOP, CHILD) else hwnd)
    monkeypatch.setattr(win32.kernel32, "GetCurrentThreadId", lambda: 1)
    monkeypatch.setattr(win32.user32, "AttachThreadInput", lambda here, there, on: 1)
    monkeypatch.setattr(win32, "_thread_focus", lambda there: t.focus)
    monkeypatch.setattr(win32.user32, "SetFocus", t.set_focus)
    monkeypatch.setattr(win32.user32, "IsChild", lambda top, hwnd: int(top == TOP and hwnd == CHILD))
    monkeypatch.setattr(win32.user32, "GetKeyboardState", lambda state: 1)
    monkeypatch.setattr(win32.user32, "SetKeyboardState", lambda state: t.states.append(state[0x11]) or 1)
    monkeypatch.setattr(win32.user32, "GetKeyboardLayout", lambda there: 0x0409)
    monkeypatch.setattr(win32.user32, "MapVirtualKeyExW", lambda vk, kind, layout: 0x1C)
    monkeypatch.setattr(win32.user32, "PostMessageW", t.post)
    monkeypatch.setattr(win32, "time", SimpleNamespace(sleep=lambda s: None, monotonic=lambda: 0.0))
    return t


# --- keys and characters posted to the focus child

def test_keys_and_characters_go_to_the_child_the_window_hands_its_focus_to_not_to_the_window(thread):
    to = win32.focus_in(TOP)
    assert to == CHILD, "the window's own field has the focus of its thread once the window is given it"
    assert win32.post_keys(to, [CTRL, A_KEY]) and win32.post_chars(to, "hi\nyo")
    assert {h for h, _m, _p in thread.posted} == {CHILD}
    assert thread.messages(WM_KEYDOWN, WM_KEYUP)[:4] == [(CHILD, WM_KEYDOWN, CTRL), (CHILD, WM_KEYDOWN, A_KEY),
                                                         (CHILD, WM_KEYUP, A_KEY), (CHILD, WM_KEYUP, CTRL)]
    assert [chr(p) for _h, _m, p in thread.messages(WM_CHAR)] == list("hiyo")
    # A line break goes as Shift+Enter, as real typing sends it.
    assert (CHILD, WM_KEYDOWN, ENTER) in thread.posted
    # A posted key carries no modifier: the thread's key state holds Ctrl down while A goes, and up again after.
    assert thread.states[:4] == [0x80, 0x80, 0x80, 0]


def test_the_focus_the_thread_already_has_in_the_window_is_used_as_it_is(thread):
    thread.focus = CHILD
    thread.hands_on = OTHER
    assert win32.focus_in(TOP) == CHILD, "no SetFocus moves it where it already is"


def test_a_field_named_gets_the_focus_and_is_refused_when_the_focus_does_not_go_there(thread, monkeypatch):
    assert win32.focus_in(TOP, CHILD) == CHILD
    monkeypatch.setattr(win32.user32, "SetFocus", lambda hwnd: setattr(thread, "focus", OTHER))
    assert win32.focus_in(TOP, CHILD) == 0


def test_nothing_is_posted_to_a_window_whose_thread_cannot_be_joined_or_to_a_packaged_app(thread, monkeypatch):
    monkeypatch.setattr(win32.user32, "AttachThreadInput", lambda here, there, on: 0)
    assert win32.focus_in(TOP) == 0 and not win32.post_keys(CHILD, [ENTER])
    monkeypatch.setattr(win32.user32, "AttachThreadInput", lambda here, there, on: 1)
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "ApplicationFrameWindow")
    assert not win32.posts(TOP, "keys") and not win32.post_keys(CHILD, [ENTER]) and not win32.post_chars(CHILD, "x")
    assert thread.posted == []
    # WPF takes posted keys, not posted clicks (dsh's README, Known Limitations).
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "HwndWrapper[App;;1]")
    assert win32.posts(TOP, "keys") and not win32.posts(TOP, "mouse")


def test_a_click_goes_to_the_innermost_child_under_the_point_and_a_double_click_as_the_class_takes_it(thread, monkeypatch):
    monkeypatch.setattr(win32, "_aware", lambda: __import__("contextlib").nullcontext())
    monkeypatch.setattr(win32.user32, "ScreenToClient", lambda hwnd, at: 1)
    monkeypatch.setattr(win32.user32, "ChildWindowFromPointEx", lambda hwnd, at, flags: CHILD)
    monkeypatch.setattr(win32, "unscaled", lambda hwnd: 1.0)
    monkeypatch.setattr(win32.user32, "GetClassLongPtrW", lambda hwnd, index: win32.CS_DBLCLKS)
    assert win32.post_click(TOP, 120, 80)
    assert [(h, m) for h, m, _p in thread.posted] == [(CHILD, WM_MOUSEMOVE), (CHILD, WM_LDOWN), (CHILD, WM_LUP)]
    thread.posted.clear()
    assert win32.post_click(TOP, 120, 80, double=True)
    assert [m for _h, m, _p in thread.posted] == [WM_MOUSEMOVE, WM_LDOWN, WM_LUP, WM_LDOUBLE, WM_LUP]
    monkeypatch.setattr(win32.user32, "ChildWindowFromPointEx", lambda hwnd, at, flags: 0)
    thread.posted.clear()
    assert not win32.post_click(TOP, 5000, 5000) and thread.posted == [], "a point outside the window posts nothing"


# --- the view: posted first, real input where it did not take

def node(role="textbox", hwnd=CHILD, name="Text editor", patterns=("value", "text"), parent=None):
    return uia.Node(el=SimpleNamespace(GetRuntimeId=lambda: [42, 1]), role=role, name=name, auto="", cls="", pid=1,
                    enabled=True, focused=False, secret=False, rect=(100, 60, 200, 40), hwnd=hwnd, patterns=list(patterns),
                    readonly=False, top=TOP, parent=parent, cells=[])


@pytest.fixture
def window(thread, monkeypatch):
    """A View over the window, whose look holds a field (5); what went by real input is kept."""
    v = View.__new__(View)
    v.hwnd, v.nodes, v.grid, v.forwarded, v.restored, v.chosen = TOP, {5: node()}, {}, False, set(), None
    v.real, v.screen = [], {"text": ""}
    v.live = lambda i: i
    v.halted = lambda: ""
    v.describe = lambda i: f"[{i}] {v.nodes[i].role}"
    v.act = lambda op, ident, body, wait=0: f"[ok] {op}{body()}"
    v.forward = lambda: v.real.append("front")
    v.focused = lambda: v.nodes[5]
    v.focused_ok = lambda typing: None
    v.snapshot = lambda: dict(v.screen)
    v.changes = lambda a, b: a != b
    v._point = lambda n: (200, 80)
    monkeypatch.setattr(win32, "minimized", lambda hwnd: False)
    monkeypatch.setattr(win32, "handled", lambda hwnd: None)
    monkeypatch.setattr(win32, "rect", lambda hwnd: (0, 0, 800, 600))
    monkeypatch.setattr(win32, "chord", lambda vks: v.real.append(("chord", vks)))
    monkeypatch.setattr(win32, "click_at", lambda x, y, double=False, right=False: v.real.append(("click", x, y)))
    monkeypatch.setattr(view, "PRESS_S", 0)
    return v


def test_a_key_judged_on_the_field_is_posted_there_and_the_window_is_never_brought_in_front(window, thread):
    focused, to = window.aim(5)
    assert focused is window.nodes[5] and to == CHILD
    line = window.key("Enter", 5, to)
    assert (CHILD, WM_KEYDOWN, ENTER) in thread.posted and window.real == []
    assert view.BEHIND in line


def test_a_key_windows_took_no_part_of_goes_by_the_keyboard_once_the_window_is_in_front(window, thread):
    _focused, to = window.aim(5)
    thread.takes = False
    window._focus = lambda n: ""
    window.key("Enter", 5, to)
    assert window.real == ["front", ("chord", [ENTER])], "one Enter, by real input only where the posted one was not taken"


def test_a_key_whose_landing_moved_since_it_was_judged_presses_nothing(window, thread):
    _focused, to = window.aim(None)
    assert to == CHILD
    thread.hands_on = OTHER
    thread.focus = OTHER
    with pytest.raises(uia.Refused, match=r"^\[changed\]"):
        window.key("Enter", None, to)
    assert thread.messages(WM_KEYDOWN) == [] and window.real == []


def test_in_a_window_whose_focus_holds_many_controls_a_key_is_judged_in_front(window, thread):
    # A Chromium page: its render window holds the controls, so which has the keys is known only as the system's focus.
    page = node(role="document", hwnd=TOP, name="Page")
    window.nodes = {1: page, 2: node(role="button", hwnd=0, name="Send", parent=page)}
    window.focused = lambda: window.nodes[2]
    thread.hands_on = TOP
    focused, to = window.aim(None)
    assert to == 0 and focused is window.nodes[2] and window.real == ["front"]


def test_a_click_that_changed_the_window_is_not_sent_again_and_one_that_did_not_goes_by_the_mouse(window, thread, monkeypatch):
    clicks = []

    def posted(hwnd, x, y, double=False, right=False):
        clicks.append((x, y))
        window.screen["text"] = "opened"
        return True
    monkeypatch.setattr(win32, "post_click", posted)
    monkeypatch.setattr(uia, "automation", lambda: SimpleNamespace())
    window.nodes[6] = node(role="custom", hwnd=0, name="Canvas", patterns=())
    line = window.invoke(6)
    assert clicks == [(200, 80)] and window.real == [] and view.BEHIND in line
    monkeypatch.setattr(win32, "post_click", lambda hwnd, x, y, double=False, right=False: True)
    window.invoke(6)
    assert window.real == ["front", ("click", 200, 80)], "no change after the posted click: the real click follows"


def test_text_is_posted_into_the_field_read_back_and_no_real_key_or_click_goes(window, thread, monkeypatch):
    monkeypatch.setattr(writing, "STILL_S", 0)
    monkeypatch.setattr(writing, "MISSED_S", 0)
    monkeypatch.setattr(win32, "in_combo", lambda hwnd: False)
    monkeypatch.setattr(win32, "edit_box", lambda hwnd: False)
    monkeypatch.setattr(uia, "automation", lambda: SimpleNamespace(ValuePattern=SimpleNamespace(Pattern="value")))
    window.nodes[5] = node(patterns=("text",))
    window.plain = lambda i: window.screen["text"]
    window.text_of = window.plain
    window.focus_on = lambda n, click: window.real.append("focus")
    real_post = win32.post_chars

    def post_chars(to, text):
        window.screen["text"] = text
        return real_post(to, text)
    monkeypatch.setattr(win32, "post_chars", post_chars)
    line = window.set_value(5, "Dear Ms. Lee")
    assert window.screen["text"] == "Dear Ms. Lee" and window.real == []
    assert uia.HOW[uia.BY_POSTED] in line and "read back" in line
    assert (CHILD, WM_KEYDOWN, CTRL) in thread.posted, "Ctrl+A first, as the keyboard rung does"


def test_text_posted_that_the_field_did_not_show_is_typed_by_the_keyboard_rung(window, thread, monkeypatch):
    monkeypatch.setattr(writing, "STILL_S", 0)
    monkeypatch.setattr(writing, "MISSED_S", 0)
    monkeypatch.setattr(win32, "in_combo", lambda hwnd: False)
    monkeypatch.setattr(win32, "edit_box", lambda hwnd: False)
    window.nodes[5] = node(patterns=("text",))
    window.plain = lambda i: window.screen["text"]
    window.text_of = window.plain
    window.focus_on = lambda n, click: window.real.append("focus")
    monkeypatch.setattr(writing, "type_keys", lambda v, text, *reading: window.screen.update(text=text))
    line = window.type(5, "hello")
    assert window.screen["text"] == "hello" and window.real[0] == "focus"
    assert uia.HOW[uia.BY_KEYS] in line and uia.BY_POSTED in line, "the line says the posted rung did not take"


# --- select_text

class Range:
    """A UI Automation text range over a document's text: [start, end)."""

    def __init__(self, doc, start, end):
        self.doc, self.start, self.end = doc, start, end

    def Clone(self):
        return Range(self.doc, self.start, self.end)

    def GetText(self, most):
        return self.doc.text[self.start:self.end]

    def FindText(self, words, backward, ignore_case):
        at = self.doc.text.find(words, self.start, self.end)
        return Range(self.doc, at, at + len(words)) if at >= 0 else None

    def MoveEndpointByRange(self, endpoint, other, other_endpoint):
        setattr(self, ("start", "end")[endpoint], (other.start, other.end)[other_endpoint])

    def MoveEndpointByUnit(self, endpoint, unit, count):
        name = ("start", "end")[endpoint]
        setattr(self, name, min(len(self.doc.text), getattr(self, name) + count))

    def CompareEndpoints(self, endpoint, other, other_endpoint):
        return (self.start, self.end)[endpoint] - (other.start, other.end)[other_endpoint]

    def Select(self):
        self.doc.selected = self


class Document:
    def __init__(self, text):
        self.text, self.selected = text, None
        self.DocumentRange = Range(self, 0, len(text))

    def GetSelection(self):
        chosen = self.selected
        return SimpleNamespace(Length=1, GetElement=lambda i: chosen)


@pytest.fixture
def document(monkeypatch):
    doc = Document("The cat sat. Then the cat ran. A cat.")
    monkeypatch.setattr(access, "side", lambda holder, pattern: doc)
    return doc


def held(_doc):
    return SimpleNamespace(role="document", above=lambda: (), live=None)


def test_select_text_chooses_the_place_the_text_around_it_names(document):
    assert access.mark_text(held(document), "cat", "the ", " ran")
    assert document.text[document.selected.start:document.selected.end] == "cat"
    assert document.selected.start == document.text.index("the cat ran") + 4
    assert access.mark_text(held(document), "cat", "A ")
    assert document.selected.start == document.text.rindex("cat")


def test_select_text_refuses_words_that_stand_in_several_places_and_selects_nothing(document):
    with pytest.raises(uia.Refused, match="several places"):
        access.mark_text(held(document), "cat", "", "")
    assert document.selected is None
    assert not access.mark_text(held(document), "cat", "a dog ")
    assert document.selected is None


def test_select_text_without_text_around_it_selects_as_before(document):
    assert access.mark_text(held(document), "sat")
    assert access.place_of("one two one", "two", "", "") == 4


def test_typing_after_select_text_replaces_those_words_where_they_stand(window, thread, monkeypatch):
    monkeypatch.setattr(writing, "STILL_S", 0)
    monkeypatch.setattr(writing, "MISSED_S", 0)
    monkeypatch.setattr(win32, "edit_box", lambda hwnd: False)
    monkeypatch.setattr(win32, "posts", lambda hwnd, what: False)
    doc = {"text": "The cat sat. Then the cat ran.", "at": None}
    window.plain = lambda i: doc["text"]
    window.focus_on = lambda n, click: window.real.append("click" if click else "focus")
    marked = []
    monkeypatch.setattr(access, "found", lambda hwnd, rid: ("live", hwnd, tuple(rid)))
    monkeypatch.setattr(access, "mark_text", lambda el, words, before, after: marked.append((el, words, before, after)) or True)
    line = window.select_text(5, "cat", "the ", " ran")
    assert marked == [(("live", TOP, (42, 1)), "cat", "the ", " ran")] and "selected" in line
    at = doc["text"].index("the cat ran") + 4
    assert window.chosen == (5, at, "cat")

    def typed(v, text, *reading):
        doc["text"] = doc["text"][:at] + text + doc["text"][at + 3:]
    monkeypatch.setattr(writing, "type_keys", typed)
    line = window.type(5, "dog")
    assert doc["text"] == "The cat sat. Then the dog ran." and window.real == ["focus"]
    assert "read back" in line


def test_select_text_in_a_password_field_or_one_with_no_text_to_select_is_refused(window):
    window.plain = lambda i: "hunter2"
    window.nodes[5] = node()
    window.nodes[5].secret = True
    with pytest.raises(uia.Refused, match="password"):
        window.select_text(5, "hunter2")
    window.nodes[5] = node(patterns=("value",))
    with pytest.raises(uia.Refused, match="no way to select"):
        window.select_text(5, "hunter2")


def test_the_act_tool_s_select_text_step_reaches_the_window_with_its_context():
    out, why = hands.as_actions([{"do": "select_text", "ref": 5, "text": "cat", "before": "the ", "after": " ran"}])
    assert why == "" and out == [{"do": "select_text", "id": 5, "text": "cat", "before": "the ", "after": " ran"}]


# --- a minimised window

def test_a_minimised_window_is_drawn_back_only_for_a_step_that_needs_it(window, monkeypatch):
    shown = {TOP: True}
    monkeypatch.setattr(win32, "minimized", lambda hwnd: shown[hwnd])
    monkeypatch.setattr(win32, "restore", lambda hwnd: shown.update({hwnd: False}))
    window.restored = set()
    window.shown()
    assert shown[TOP] is False and window.restored == {TOP}


@pytest.mark.parametrize("touched, minimised", [(set(), [TOP]), ({CHILD}, [])])
def test_a_window_restored_for_the_task_is_minimised_again_unless_the_person_used_it(touched, minimised, tmp_path, monkeypatch):
    hand = hands.Hands(tmp_path, ask=lambda card: {"yes": False}, lang="en")
    put_back = []
    monkeypatch.setattr(win32, "top_of", lambda hwnd: TOP if hwnd in (TOP, CHILD) else hwnd)
    monkeypatch.setattr(win32, "foreground", lambda: OTHER)
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "minimized", lambda hwnd: False)
    monkeypatch.setattr(win32, "minimize", put_back.append)
    hand.restored.add(TOP)
    hand.strip = SimpleNamespace(touched=touched, close=lambda: None)
    hand.end("done", "")
    assert put_back == minimised and hand.restored == set()


def test_a_window_replaced_by_the_next_task_or_in_front_at_the_end_stays_as_it_is(tmp_path, monkeypatch):
    hand = hands.Hands(tmp_path, ask=lambda card: {"yes": False}, lang="en")
    put_back = []
    monkeypatch.setattr(win32, "top_of", lambda hwnd: hwnd)
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "minimized", lambda hwnd: False)
    monkeypatch.setattr(win32, "minimize", put_back.append)
    monkeypatch.setattr(win32, "foreground", lambda: TOP)
    hand.restored.add(TOP)
    hand.end("done", "")
    hand.restored.add(TOP)
    hand.end("replaced", "")
    assert put_back == []


# --- a covered window's picture

@pytest.fixture
def covered(monkeypatch):
    image = SimpleNamespace(size=(800, 600), paste=lambda part, at: None)
    monkeypatch.setattr(capture, "aware", lambda: __import__("contextlib").nullcontext())
    monkeypatch.setattr(win32, "alive", lambda hwnd: True)
    monkeypatch.setattr(win32, "shown", lambda hwnd: True)
    monkeypatch.setattr(win32, "capture_excluded", lambda hwnd: False)
    monkeypatch.setattr(capture, "covering", lambda hwnd, pids, own: ([], "chrome.exe"))
    monkeypatch.setattr(win32, "capture", lambda hwnd: (image, (0, 0)))
    monkeypatch.setattr(win32, "rect", lambda hwnd: (0, 0, 800, 600))
    monkeypatch.setattr(capture.user32, "GetDpiForWindow", lambda hwnd: 96)
    monkeypatch.setattr(capture, "secret_boxes", lambda hwnd: [])
    monkeypatch.setattr(capture, "paint_over", lambda image, boxes, at: None)
    monkeypatch.setattr(capture, "fit", lambda image, edge: (image, 1.0))


def test_a_covered_window_is_pictured_as_it_draws_itself_when_it_is_worked_where_it_stands(covered):
    with pytest.raises(capture.Refused, match="covers the window"):
        capture.window(TOP, {1}, set())
    frame = capture.window(TOP, {1}, set(), behind=True)
    assert frame.hwnd == TOP and frame.kind == "window"
