"""Input into another program as it holds up in real use (2027-01-01 trials on hosted runners): the front taken as
pywinauto's set_focus takes it on a Windows 11 client, the keys waited for until they land, typing with no field named
only into a field, an open input method closed for a key, the person's clipboard put back as it was, and a click kept on
the screen. Windows' input, clipboard and input method calls are stand-ins: nothing reaches this computer."""
from __future__ import annotations

import contextlib
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import writing
from mibo.system import uia, win32

ALT, TARGET, THEIRS = 0x12, 50, 60


@pytest.fixture
def keys(monkeypatch):
    """Every batch of keys sent, as (vk, up) pairs; no input method open and no word half written."""
    batches: list = []

    def send(inputs):
        batches.append([(i.u.ki.wVk, bool(i.u.ki.dwFlags & win32.KEYUP)) for i in inputs])
        return len(inputs)
    monkeypatch.setattr(win32, "_dispatch", send)
    monkeypatch.setattr(win32, "composing", lambda: False)
    monkeypatch.setattr(win32, "_open_ime", lambda: 0)
    monkeypatch.setattr(win32, "FRONT_S", 0)
    monkeypatch.setattr(win32, "handled", lambda hwnd: None)
    return batches


@pytest.fixture
def desk(monkeypatch, keys):
    """A desk where THEIRS stays in front until the step `opens` is taken; what was done, in order."""
    state = {"front": THEIRS, "opens": "alt", "done": []}

    def give_back(hwnd):
        state["done"].append(("front", hwnd))
        if state["opens"] == "joined" or (state["opens"] == "alt" and keys and keys[-1] == [(ALT, False)]) or (
                state["opens"] == "no key" and keys and keys[-1][0] == (win32.NO_KEY, False)):
            state["front"] = hwnd
    monkeypatch.setattr(win32, "give_back", give_back)
    monkeypatch.setattr(win32, "foreground", lambda: state["front"])
    monkeypatch.setattr(win32, "top_of", lambda hwnd: hwnd)
    monkeypatch.setattr(win32.user32, "ShowWindow", lambda hwnd, how: state["done"].append(("show", how)))
    monkeypatch.setattr(win32.user32, "SetForegroundWindow", lambda hwnd: state["done"].append(("set", hwnd)))
    return state


# --- the front

def test_the_front_refused_is_taken_with_alt_held_across_the_change_and_alt_always_comes_up(desk, keys):
    assert win32.bring(TARGET) == "alt"
    assert keys[0] == [(win32.NO_KEY, False), (win32.NO_KEY, True)], "a key that means nothing first"
    assert keys[1:] == [[(ALT, False)], [(ALT, True)]], "Alt goes down before the change and up after it"
    assert [d for d in desk["done"] if d[0] != "front"] == [], "nothing minimised once Alt brought it"


def test_a_window_joined_to_the_front_needs_no_key(desk, keys):
    desk["opens"] = "joined"
    assert win32.bring(TARGET) == "joined" and keys == []


def test_a_browser_is_brought_without_alt_and_last_by_minimising_and_restoring(desk, keys):
    desk["opens"] = ""
    assert win32.bring(TARGET, keyed=False) == ""
    assert all(vk != ALT for batch in keys for vk, _up in batch), "a page may answer a lone Alt"
    assert ("show", win32.SW_MINIMIZE) in desk["done"] and ("show", win32.SW_RESTORE) in desk["done"]


def test_alt_comes_up_when_the_change_itself_fails(desk, keys, monkeypatch):
    def broken(hwnd):
        if keys and keys[-1] == [(ALT, False)]:
            raise OSError("access denied")
    monkeypatch.setattr(win32, "give_back", broken)
    with pytest.raises(OSError):
        win32.bring(TARGET)
    assert keys[-1] == [(ALT, True)]


# --- a click kept on the screen

def test_a_click_on_a_window_half_off_the_screen_goes_to_the_part_on_it():
    screen = [{"left": 0, "top": 0, "right": 1920, "bottom": 1040}]
    assert win32.on_work_area((-300, 250, 200, 300), screen) == (0, 250, 200, 300)
    assert win32.on_work_area((-300, 250, -10, 300), screen) is None
    two = [*screen, {"left": 1920, "top": 0, "right": 3840, "bottom": 1040}]
    assert win32.on_work_area((1800, 10, 2400, 40), two) == (1920, 10, 2400, 40), "the monitor showing most of it"


# --- an input method closed for a key

def test_an_open_input_method_is_closed_for_a_key_and_opened_again_once_the_program_took_it(keys, monkeypatch):
    done = []
    monkeypatch.setattr(win32, "_open_ime", lambda: 77)
    monkeypatch.setattr(win32, "_ime_control", lambda ime, command, value=0: done.append(("ime", ime, command, value)))
    monkeypatch.setattr(win32, "handled", lambda hwnd: done.append(("handled",)))
    monkeypatch.setattr(win32, "foreground", lambda: TARGET)
    monkeypatch.setattr(win32, "_pressed", lambda vks: done.append(("keys", len(vks))))

    @contextlib.contextmanager
    def read_through(vk):
        yield
        done.append(("read", vk))
    monkeypatch.setattr(win32, "_read_through", read_through)
    win32.chord([ord("A")])
    assert done == [("ime", 77, win32.IMC_SETOPENSTATUS, 0), ("keys", 1), ("read", ord("A")), ("handled",),
                    ("ime", 77, win32.IMC_SETOPENSTATUS, 1)]


def test_a_key_counts_as_read_once_the_joined_key_state_shows_its_press_and_release(monkeypatch):
    # A sent message is answered before queued keys: only the key state says the program read them (run 53198446633).
    states = iter([0, 0, 0, -32767, 1])
    joins = []
    monkeypatch.setattr(win32, "foreground", lambda: TARGET)
    monkeypatch.setattr(win32.kernel32, "GetCurrentThreadId", lambda: 1)
    monkeypatch.setattr(win32.user32, "GetWindowThreadProcessId", lambda hwnd, pid: 2)
    monkeypatch.setattr(win32.user32, "AttachThreadInput", lambda here, there, join: joins.append(join) or True)
    monkeypatch.setattr(win32.user32, "GetKeyState", lambda vk: next(states))
    monkeypatch.setattr(win32.time, "sleep", lambda s: None)
    with win32._read_through(ord("A")):
        assert joins == [True]
    assert joins == [True, False] and next(states, "read") == "read", "waited through the press until the release"


def test_the_window_with_the_focus_is_asked_for_whatever_structure_the_strip_gave_user32(monkeypatch):
    from mibo.desk import strip  # noqa: F401 it sets user32's GetGUIThreadInfo to a structure of its own
    monkeypatch.setattr(win32, "foreground", lambda: 0x123)
    assert isinstance(win32.focus_window(), int)


def test_a_shortcut_with_ctrl_or_alt_goes_past_an_open_input_method_as_it_is(keys, monkeypatch):
    done = []
    monkeypatch.setattr(win32, "_open_ime", lambda: 77)
    monkeypatch.setattr(win32, "_ime_control", lambda ime, command, value=0: done.append(command))
    win32.chord([win32.VK["Ctrl"], ord("V")])
    assert done == [] and keys == [[(win32.VK["Ctrl"], False)], [(ord("V"), False), (ord("V"), True)], [(win32.VK["Ctrl"], True)]]


def test_no_key_goes_in_while_a_word_is_half_written(keys, monkeypatch):
    monkeypatch.setattr(win32, "composing", lambda: True)
    with pytest.raises(uia.Refused, match=r"^\[paused\] the person is writing a word"):
        win32.chord([ord("A")])
    assert keys == []


def test_a_composition_window_shown_is_a_word_half_written(monkeypatch):
    monkeypatch.setattr(win32, "half_typed", lambda: None)
    monkeypatch.setattr(win32, "top_windows", lambda: [1, 2])
    monkeypatch.setattr(win32, "class_of", lambda h: {1: "Notepad", 2: "MSCTFIME Composition"}[h])
    monkeypatch.setattr(win32, "shown", lambda h: True)
    assert win32.composing()
    monkeypatch.setattr(win32, "shown", lambda h: h == 1)
    assert not win32.composing()


# --- the clipboard

def test_the_text_of_a_paste_stays_out_of_the_history_and_their_own_copy_goes_back_as_it_was(monkeypatch):
    names = {}
    monkeypatch.setattr(win32.user32, "RegisterClipboardFormatW", lambda name: names.setdefault(name, 0xC100 + len(names)))
    mine = win32.clipboard_text("hi")
    assert [fmt for fmt, _ in mine[1:]] == [names[n] for n in win32.UNSEEN]
    put: list = []

    class Open:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None
    monkeypatch.setattr(win32, "_Clipboard", Open)
    monkeypatch.setattr(win32.user32, "EmptyClipboard", lambda: put.clear())
    monkeypatch.setattr(win32.user32, "SetClipboardData", lambda fmt, memory: put.append(fmt) or 1)
    theirs = [(13, b"t\0\0\0"), (0xC0F0, b"<b>x</b>")]
    win32.clipboard_put(theirs)
    assert put == [13, 0xC0F0], "nothing added to the person's own copy"


def test_a_held_clipboard_is_waited_for_and_then_names_the_program_holding_it(monkeypatch):
    tries = []
    monkeypatch.setattr(win32, "CLIPBOARD_S", 0.05)
    monkeypatch.setattr(win32.user32, "CreateWindowExW", lambda *a: 5)
    monkeypatch.setattr(win32.user32, "DestroyWindow", lambda hwnd: True)
    monkeypatch.setattr(win32.user32, "OpenClipboard", lambda hwnd: tries.append(hwnd) and False)
    monkeypatch.setattr(win32, "holder", lambda: "EXCEL.EXE")
    with pytest.raises(win32.ClipboardHeld, match=r"held by EXCEL\.EXE"):
        win32.clipboard_save()
    assert len(tries) > 2


# --- typing where the focus is, and keys that land late

class Field:
    """A focused element: a control of `role` whose text arrives `lag` reads after its keys were sent."""

    def __init__(self, role: str, name: str = "", text: bool = True, lag: int = 2):
        self.Current = SimpleNamespace(ControlType=SimpleNamespace(ProgrammaticName=f"ControlType.{role}"), Name=name)
        self.has_text, self.lag, self.text, self.queued, self.reads = text, lag, "", "", 0

    def GetRuntimeId(self):
        return [1]

    def GetCurrentPropertyValue(self, prop):
        return {"text": self.has_text, "value": False, "readonly": True}[prop]

    def GetCurrentPattern(self, pattern):
        self.reads += 1
        if self.queued and self.reads % self.lag == 0:
            self.text, self.queued = self.text + self.queued[0], self.queued[1:]
        return SimpleNamespace(DocumentRange=SimpleNamespace(GetText=lambda n: self.text))


@pytest.fixture
def at_focus(monkeypatch):
    def make(field: Field):
        monkeypatch.setattr(uia, "automation", lambda: SimpleNamespace(
            AutomationElement=SimpleNamespace(FocusedElement=field, IsTextPatternAvailableProperty="text",
                                              IsValuePatternAvailableProperty="value"),
            ValuePattern=SimpleNamespace(IsReadOnlyProperty="readonly", ValueProperty="value"), TextPattern=SimpleNamespace(Pattern="t")))
        monkeypatch.setattr(win32, "type_text", lambda text: setattr(field, "queued", field.queued + text))
        monkeypatch.setattr(win32, "handled", lambda hwnd: None)
        clock = SimpleNamespace(now=0.0)
        monkeypatch.setattr(writing, "time", SimpleNamespace(
            monotonic=lambda: clock.now, sleep=lambda s: setattr(clock, "now", clock.now + s)))
        view = SimpleNamespace(hwnd=7, forward=lambda: None, focused_ok=lambda typing: None, halted=lambda: "")
        view.act = lambda op, ident, body, wait=0: f"[ok] {op}{body()}"
        return view
    return make


def test_typing_with_no_field_named_reads_back_only_once_the_keys_all_landed(at_focus):
    field = Field("Document")
    line = writing.type_into(at_focus(field), None, "你好，世界")
    assert field.text == "你好，世界" and line.endswith("read back and it is there")


def test_keys_that_pause_after_the_first_character_are_waited_for_until_all_landed(at_focus):
    # Notepad on Windows 11 on Arm took more than STILL_S between characters (run 53154846818).
    field = Field("Document", lag=8)
    line = writing.type_into(at_focus(field), None, "你好，世界")
    assert field.text == "你好，世界" and line.endswith("read back and it is there")


def test_typing_with_the_focus_on_a_button_types_nothing_and_names_it(at_focus):
    field = Field("Button", "Save", text=False)
    with pytest.raises(uia.Refused, match=r"the focus is on button .Save., not a field; nothing was typed"):
        writing.type_into(at_focus(field), None, "Trip plan")
    assert field.queued == ""


def test_keys_still_arriving_past_their_wait_are_not_reported_as_what_the_field_holds(at_focus, monkeypatch):
    monkeypatch.setattr(writing, "LANDS_MAX_S", 0.2)
    field = Field("Document")
    with pytest.raises(uia.Refused, match="still taking the keys"):
        writing.type_into(at_focus(field), None, "a long line of text")


@pytest.mark.parametrize(("was", "holds", "text", "right"), [
    ("", "👍🏽👨👩👧OK  \u200d\u200d", "OK 👍🏽 👨\u200d👩\u200d👧", "OK 👍🏽 👨\u200d👩\u200d👧"),
    ("ab", "a21b", "12", "a12b"),
    ("ab", "a2b", "12", None),
    ("abc", "a21", "12", None),
])
def test_keys_a_program_took_out_of_order_are_put_right_only_when_every_one_went_in_at_one_place(was, holds, text, right):
    assert writing._put_right(was, holds, text) == right


def test_keys_wait_for_a_program_busy_elsewhere_to_answer(monkeypatch):
    done = []
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: 40)
    monkeypatch.setattr(win32.kernel32, "OpenProcess", lambda access, inherit, pid: 9)
    monkeypatch.setattr(win32.kernel32, "CloseHandle", lambda handle: True)
    monkeypatch.setattr(win32.user32, "WaitForInputIdle", lambda handle, ms: done.append(("idle", ms)))
    monkeypatch.setattr(win32.user32, "SendMessageTimeoutW", lambda *a: done.append(("answers", a[0], a[1], a[5])))
    monkeypatch.setattr(win32.time, "sleep", lambda s: None)
    win32.handled(7)
    assert done == [("idle", 500), ("answers", 7, 0, int(win32.RESPONDS_S * 1000))]
