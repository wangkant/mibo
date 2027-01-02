"""Real input as dsh's Input.cs sends it: a character's key in the target window's keyboard layout, and a batch Windows took
only part of is a failure to look again on, with every key and button that went down let up again; a drag lets its
button up whatever ends it. SendInput and the layout calls are stand-ins here: nothing reaches this computer's input."""
from __future__ import annotations

import asyncio
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from floors.asked.test_keys_that_send_in_other_programs import Composer
from floors.asked.test_the_lean_set_on_other_programs import window as window

from mibo.desk import hands, surface
from mibo.safety import review
from mibo.system import uia, win32

PASS = review.Verdict("go", "stand-in", "review", complete=True)
CTRL, SHIFT, LEFT_DOWN, LEFT_UP = 0x11, 0x10, 0x0002, 0x0004


class Input:
    """A stand-in SendInput that takes `takes(n)` of the n-th batch's inputs and keeps what it was given."""

    def __init__(self, takes=lambda n: None):
        self.takes, self.batches = takes, []
        self.at = (0, 0)

    def __call__(self, count, inputs, size):
        batch = [(i.type, i.u.ki.wVk, i.u.ki.dwFlags) if i.type == 1 else (0, i.u.mi.dwFlags) for i in inputs[:count]]
        self.batches.append(batch)
        took = self.takes(len(self.batches))
        return count if took is None else took


@pytest.fixture
def sent(monkeypatch):
    fake = Input()
    monkeypatch.setattr(win32.user32, "SendInput", fake)
    # No input method open and no word half written: the keys go as they are.
    monkeypatch.setattr(win32, "composing", lambda: False)
    monkeypatch.setattr(win32, "_open_ime", lambda: 0)
    monkeypatch.setattr(win32, "handled", lambda hwnd: None)
    monkeypatch.setattr(win32, "time", type("Clock", (), {"sleep": staticmethod(lambda s: None)}))
    # The pointer stands where a drag put it last: no hand of the person's moves it.
    moved_to = win32._move_to

    def move(x, y):
        fake.at = (x, y)
        return moved_to(x, y)
    monkeypatch.setattr(win32, "_move_to", move)
    monkeypatch.setattr(win32, "pointer", lambda: fake.at)
    return fake


@pytest.fixture
def layout(monkeypatch):
    """A keyboard layout of the window's own thread (3) where = is VK_OEM_PLUS, + is Shift on it and € has no key."""
    asked = []
    keys = {"=": 0xBB, "+": 0x1BB, "a": 0x41, "A": 0x141}
    monkeypatch.setattr(win32, "thread_of", lambda hwnd: {9: 3}.get(hwnd, 0))
    monkeypatch.setattr(win32.user32, "GetKeyboardLayout", lambda thread: asked.append(thread) or 0x0409)
    monkeypatch.setattr(win32.user32, "VkKeyScanExW", lambda ch, hkl: keys.get(ch, -1))
    return asked


def test_a_character_takes_its_key_and_modifiers_from_the_windows_keyboard_layout(layout):
    assert uia.parse_key("Ctrl+=", 9) == [CTRL, 0xBB] and layout == [3]
    assert uia.parse_key("+", 9) == [SHIFT, 0xBB]
    # A letter by its own key: Ctrl+A is not Ctrl+Shift+A.
    assert uia.parse_key("ctrl+a", 9) == [CTRL, 0x41]
    assert uia.parse_key("Shift++", 9) == [SHIFT, 0xBB]
    assert (uia.parse_key("f12", 9), uia.parse_key("kp_1", 9), uia.parse_key("esc", 9)) == ([0x7B], [0x61], [0x1B])
    with pytest.raises(uia.Refused, match="no key in the window's keyboard layout"):
        uia.parse_key("€", 9)
    with pytest.raises(uia.Refused, match=r"^\[refused\]"):
        uia.parse_key("Alt+Tab", 9)


def test_a_letter_or_a_digit_is_its_own_key_in_any_layout(monkeypatch):
    # A Cyrillic layout has no key for a Latin letter; an AZERTY one puts 1 on Shift.
    keys = {"1": 0x131}
    monkeypatch.setattr(win32, "thread_of", lambda hwnd: 3)
    monkeypatch.setattr(win32.user32, "GetKeyboardLayout", lambda thread: 0x0419)
    monkeypatch.setattr(win32.user32, "VkKeyScanExW", lambda ch, hkl: keys.get(ch, -1))
    assert uia.parse_key("Ctrl+C", 9) == [CTRL, 0x43]
    assert uia.parse_key("ctrl+1", 9) == [CTRL, 0x31]
    assert uia.parse_key("a", 9) == [0x41]


@pytest.mark.parametrize("space", ["\xa0", "\u202f", "Ctrl+\xa0"])
def test_a_no_break_space_is_no_key_lest_it_press_space_unjudged(layout, space):
    # French layouts put these on the space bar with AltGr: read as a character, they would press Space past its rule.
    with pytest.raises(uia.Refused, match="no key"):
        uia.parse_key(space, 9)
    assert layout == []


@pytest.mark.parametrize("took", [0, 2])
def test_typed_text_never_leaves_shift_down_between_its_batches(sent, took):
    # 31 letters fill 62 of a batch's 64 inputs: the line break's Shift+Enter goes whole into the next batch.
    sent.takes = lambda n: took if n == 2 else None
    with pytest.raises(win32.Blocked):
        win32.type_text("a" * 31 + "\nb")
    down: list = []
    for n, batch in enumerate(sent.batches, 1):
        for _kind, vk, flags in batch[:sent.takes(n) if sent.takes(n) is not None else len(batch)]:
            if flags & win32.KEYUP:
                down.remove((vk, flags & ~win32.KEYUP))
            else:
                down.append((vk, flags))
    assert down == []


def test_a_chord_windows_took_in_part_lets_up_what_went_down_and_says_to_look_again(sent):
    # Ctrl went down, then only the down of A.
    sent.takes = lambda n: 1 if n == 2 else None
    with pytest.raises(win32.Blocked, match="Look again before retrying"):
        win32.chord([CTRL, 0x41])
    assert sent.batches[2:] == [[(1, 0x41, win32.KEYUP)], [(1, CTRL, win32.KEYUP)]]


def test_only_what_is_still_down_is_let_up_the_last_first(sent):
    sent.takes = lambda n: 1 if n == 1 else None
    with pytest.raises(win32.Blocked):
        win32.chord([CTRL, SHIFT, 0x41])
    # Only Ctrl went down, and A was never sent.
    assert sent.batches[1:] == [[(1, CTRL, win32.KEYUP)]]
    sent.batches, sent.takes = [], (lambda n: 1 if n == 2 else None)
    with pytest.raises(win32.Blocked):
        win32.chord([CTRL, SHIFT, 0x41])
    # Ctrl, Shift and A went down; nothing came up.
    assert sent.batches[2:] == [[(1, 0x41, win32.KEYUP)], [(1, SHIFT, win32.KEYUP)], [(1, CTRL, win32.KEYUP)]]


def test_a_click_windows_took_in_part_lets_the_button_up(sent):
    sent.takes = lambda n: 2 if n == 1 else None
    with pytest.raises(win32.Blocked):
        win32.click_at(10, 10, right=True)
    assert sent.batches[1:] == [[(0, 0x0010)]]


def test_a_whole_batch_is_quiet_and_a_move_that_presses_nothing_lets_nothing_up(sent):
    win32.chord([0x41])
    assert sent.batches == [[(1, 0x41, 0), (1, 0x41, win32.KEYUP)]]
    # With a modifier, the key goes once the program has taken the modifier, and the modifier comes up after it.
    sent.batches = []
    win32.chord([CTRL, 0x41])
    assert sent.batches == [[(1, CTRL, 0)], [(1, 0x41, 0), (1, 0x41, win32.KEYUP)], [(1, CTRL, win32.KEYUP)]]
    sent.batches = []
    sent.takes = lambda n: 0
    with pytest.raises(win32.Blocked):
        win32.put_pointer(5, 5)
    win32.mouse_nowhere()
    # The move and the input that presses nothing, and no up after either.
    assert len(sent.batches) == 2


def test_a_drag_cut_short_lets_its_button_up(sent):
    # The move to the start, the button down, then a step Windows does not take.
    sent.takes = lambda n: 0 if n == 4 else None
    with pytest.raises(win32.Blocked):
        win32.drag([(0, 0), (100, 0)])
    assert sent.batches[1] == [(0, LEFT_DOWN)] and sent.batches[-1] == [(0, LEFT_UP)]


class Stops(list):
    """Points whose walk is stopped once the button is down."""

    def __iter__(self):
        raise KeyboardInterrupt


def test_a_drag_stopped_by_anything_lets_its_button_up(sent):
    with pytest.raises(KeyboardInterrupt):
        win32.drag(Stops([(0, 0), (100, 0)]))
    assert sent.batches[-2:] == [[(0, LEFT_DOWN)], [(0, LEFT_UP)]]


def test_the_pointer_goes_to_the_nearest_step_of_the_desktop(monkeypatch):
    metrics = {76: 0, 77: 0, 78: 8, 79: 8}
    monkeypatch.setattr(win32.user32, "GetSystemMetrics", lambda i: metrics[i])
    # 4 of 7 steps of 65535 is 37448.57: cut, it fell a pixel short.
    moved = win32._move_to(4, 4).u.mi
    assert (moved.dx, moved.dy) == (37449, 37449)


def test_by_sight_input_windows_did_not_take_is_a_failed_step_and_the_button_goes_up(sent, layout):
    seen = surface.WindowSurface.__new__(surface.WindowSurface)
    seen.hwnd, seen.cues = 9, None
    sent.takes = lambda n: 0 if n == 3 else None
    line = asyncio.run(seen.drag(0, 0, 50, 50))
    assert line.startswith("[failed] Windows did not dispatch all input") and sent.batches[-1] == [(0, LEFT_UP)]
    sent.takes = lambda n: None
    assert asyncio.run(seen.click(5, 5)) == "" and asyncio.run(seen.key("ctrl+a")) == ""
    assert asyncio.run(seen.key("€")).startswith("[failed]")


@pytest.mark.parametrize("written", ["return", "RETURN", "kp_enter"])
def test_enter_by_any_name_is_judged_as_enter(tmp_path, window, written):
    shown: list = []
    hand = hands.Hands(tmp_path, ask=lambda card: {"yes": False}, lang="en",
                       review=lambda action: shown.append(action) or PASS)
    hand.task, hand.view = "Tidy my notes", Composer()
    hand.program = {"name": "Chat", "exe": "C:\\Apps\\chat.exe", "kind": "other"}
    assert hand.act({"do": "set", "id": 3, "text": "the notes"})["status"] == "ok" and shown == []
    hand.act({"do": "key", "key": written})
    assert len(shown) == 1 and hand.view.done[-1] == ("key", "Enter")


def test_a_key_by_no_name_is_refused_in_the_actions_own_words():
    actions, refused = hands.as_actions([{"do": "click", "ref": 2}, {"do": "key", "keys": "Hyper+Q"}, {"do": "click", "ref": 3}])
    assert actions == [{"do": "press", "id": 2}] and refused.startswith("[failed] no key 'Hyper'")
    assert refused.endswith("What came after it was not done")
    assert hands.as_actions([{"do": "key", "keys": "Control+Shift+esc"}])[1].startswith("[refused]")
