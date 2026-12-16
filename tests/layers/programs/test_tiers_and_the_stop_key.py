"""A program's tier is its category's, as Claude's computer use fixes it: a kept row may lower it, never raise it
past the category, and one an earlier version kept above it reads as the category's. A view tier only looks; a
click tier clicks and scrolls but types nothing, presses no key, opens no right-click menu and drags nothing; read only
also scrolls; an act by picture is held to the same. The person's Esc or Ctrl+Alt+M stops a run under way and goes to
no program, as Claude Code consumes its stop key. No window, hook or key press: the strip's watch is called with
stand-in key events."""
from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import grants as g
from mibo.desk import hands, strip
from mibo.safety.rules import Rules
from mibo.system import win32

BROWSER = {"exe": "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", "name": "Google Chrome",
           "product": ""}
EDITOR = {"exe": "C:\\Program Files\\Microsoft VS Code\\Code.exe", "name": "Visual Studio Code", "product": ""}
NOTEPAD = {"exe": "C:\\Windows\\notepad.exe", "name": "Notepad", "product": ""}


def _kept(desktop, program: dict, tier: str | None = None) -> str:
    """A program kept with Always allow, at `tier` when given, as an earlier version kept it; its key."""
    key = g.key_of(program)
    Rules(desktop).put({"kind": "program", "match": "path", "key": key, "decision": "allow", "exe": program["exe"],
                        "shown": program["name"], "by": "earlier", **({"tier": tier} if tier else {})})
    return key


def _stored(desktop, key: str):
    return next(row.get("tier") for row in Rules(desktop).rows("program") if row["key"] == key)


def test_a_tier_is_lowered_but_never_raised_past_the_programs_category(tmp_path):
    rows = g.Grants(tmp_path)
    browser, editor, notepad = (_kept(tmp_path, p) for p in (BROWSER, EDITOR, NOTEPAD))
    assert [rows.tier(p) for p in (BROWSER, EDITOR, NOTEPAD)] == ["view", "click", "full"]
    for key, tier in ((browser, "click"), (browser, "full"), (editor, "full")):
        assert rows.set_tier(key, tier) is False
        assert _stored(tmp_path, key) is None
    assert [rows.tier(p) for p in (BROWSER, EDITOR)] == ["view", "click"]
    # Lowered, and back up as far as the category's.
    assert rows.set_tier(notepad, "view") and rows.tier(NOTEPAD) == "view" and rows.narrowed(notepad)
    assert rows.set_tier(notepad, "full") and rows.tier(NOTEPAD) == "full" and not rows.narrowed(notepad)
    assert rows.set_tier(editor, "view") and rows.tier(EDITOR) == "view"


def test_a_tier_kept_above_its_category_reads_as_the_category_and_the_next_write_brings_it_down(tmp_path):
    rows = g.Grants(tmp_path)
    browser, editor = _kept(tmp_path, BROWSER, "full"), _kept(tmp_path, EDITOR, "full")
    notepad = _kept(tmp_path, NOTEPAD)
    assert [rows.tier(p) for p in (BROWSER, EDITOR)] == ["view", "click"]
    assert not rows.narrowed(browser)
    assert rows.set_tier(notepad, "click")
    assert [_stored(tmp_path, k) for k in (browser, editor, notepad)] == ["view", "click", "click"]


@pytest.fixture
def hand(tmp_path, monkeypatch):
    """Hands on a program whose tier and acting mode the test sets."""
    one = hands.Hands(tmp_path, ask=lambda card: {"yes": False}, lang="en")
    one.program = {"name": "Lumen", "exe": "C:\\Apps\\Lumen.exe"}
    state = {"tier": "full", "mode": "auto"}
    monkeypatch.setattr(one.grants, "tier", lambda program: state["tier"])
    monkeypatch.setattr(one.modes, "mode", lambda: state["mode"])
    one.state = state
    return one


ACTIONS = ("look", "wait", "switch", "scroll", "focus", "click", "invoke", "menu", "double", "select", "set", "type",
           "append", "paste", "key")


@pytest.mark.parametrize(("tier", "mode", "done"), [
    ("full", "auto", set(ACTIONS)),
    ("click", "auto", set(ACTIONS) - {"set", "type", "append", "paste", "key", "menu"}),
    ("view", "auto", {"look", "wait", "switch"}),
    ("full", "read", {"look", "wait", "switch", "scroll", "focus"}),
    ("click", "read", {"look", "wait", "switch", "scroll", "focus"}),
    ("view", "read", {"look", "wait", "switch"}),
])
def test_what_each_tier_and_read_only_let_through(hand, tier, mode, done):
    hand.state.update(tier=tier, mode=mode)
    assert {do for do in ACTIONS if not hand._limit(do)} == done
    for do in set(ACTIONS) - done:
        line = hand._limit(do)
        assert line.startswith("[click-only]" if tier == "click" and mode != "read" else "[read-only]"), line


def test_a_click_tier_presses_no_key_at_all_not_even_one_that_only_moves(hand, monkeypatch):
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Lumen")
    hand.state["tier"] = "click"
    hand.task, hand.view = "Go down the list", SimpleNamespace(hwnd=7)
    for key in ("Tab", "Down", "PageDown", "Escape", "Enter", "Ctrl+V"):
        done = hand.act({"do": "key", "key": key})
        assert (done["status"], done["line"][:16]) == ("failed", "[click-only] key"), key


@pytest.mark.parametrize(("tier", "mode", "done"), [
    ("full", "auto", {"wait", "scroll", "click", "double_click", "drag", "type", "key"}),
    ("click", "auto", {"wait", "scroll", "click", "double_click"}),
    ("view", "auto", {"wait"}),
    ("full", "read", {"wait", "scroll"}),
])
def test_an_act_by_picture_is_held_to_the_tier_and_the_mode(hand, monkeypatch, tier, mode, done):
    from mibo.see import remote
    sent = []

    async def serve(sight, op, fields):
        sent.extend([fields["action"]["do"]] if op == "see_act" else [])
        return {"status": "ok", "line": "[ok]"}
    monkeypatch.setattr(remote, "serve", serve)
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Lumen")
    hand.state.update(tier=tier, mode=mode)
    hand.task, hand.view, hand.sees, hand.sight = "Draw a box", SimpleNamespace(hwnd=7), "scripted", object()
    monkeypatch.setattr(hand.folders, "barred", lambda view: "")
    for do in ("wait", "scroll", "click", "double_click", "drag", "type", "key"):
        result = hand.see("see_act", {"action": {"do": do}})
        assert (result["status"] == "ok") == (do in done), (do, result)
    assert set(sent) == done
    # A look by picture is a look in every tier.
    assert hand.see("see_look", {})["status"] == "ok"


# --- the stop key

class Keys:
    """The strip's keyboard watch as Windows calls it, with the modifiers held as the test says."""

    def __init__(self, monkeypatch, halted: str = ""):
        self.strip = strip.Strip.__new__(strip.Strip)
        self.strip.halted, self.strip.why, self.strip.label = halted, "", 0
        self.strip.own_until, self.strip.handles, self.strip.eaten = 0.0, {1}, set()
        self.held: set[int] = set()
        self.passed: list[tuple[int, int]] = []
        monkeypatch.setattr(strip.user32, "GetAsyncKeyState", lambda vk: 0x8000 if vk in self.held else 0)
        monkeypatch.setattr(strip.user32, "CallNextHookEx", lambda hook, code, wparam, lparam: self.passed.append(
            (wparam, strip.KBDLLHOOKSTRUCT.from_address(lparam).vkCode)) or 0)
        monkeypatch.setattr(win32, "foreground", lambda: 2)
        monkeypatch.setattr(win32, "top_of", lambda hwnd: hwnd)

    def press(self, vk: int, up: bool = False, marked: bool = False) -> int:
        event = strip.KBDLLHOOKSTRUCT(vkCode=vk, dwExtraInfo=win32.MARK if marked else 0)
        return self.strip._on_key(0, strip.WM_KEYUP if up else strip.WM_KEYDOWN, ctypes.addressof(event))


@pytest.mark.parametrize("halted", ["", "paused"])
def test_the_persons_esc_stops_a_run_under_way_and_reaches_no_program(monkeypatch, halted):
    keys = Keys(monkeypatch, halted)
    assert keys.press(strip.VK_ESCAPE) == 1 and keys.strip.halted == "stopped"
    # Held down, the key repeats; its repeats and its release are the person's stop too.
    assert keys.press(strip.VK_ESCAPE) == 1 and keys.press(strip.VK_ESCAPE, up=True) == 1
    assert keys.passed == []
    # Once the run is over, Esc is the program's again.
    assert keys.press(strip.VK_ESCAPE) == 0 and keys.press(strip.VK_ESCAPE, up=True) == 0
    assert keys.passed == [(strip.WM_KEYDOWN, strip.VK_ESCAPE), (strip.WM_KEYUP, strip.VK_ESCAPE)]


def test_ctrl_alt_m_stops_and_is_consumed_and_m_alone_passes(monkeypatch):
    keys = Keys(monkeypatch)
    assert keys.press(strip.VK_M) == 0 and keys.press(strip.VK_M, up=True) == 0 and keys.strip.halted == ""
    keys.held |= {0x11, 0x12}
    assert keys.press(strip.VK_M) == 1 and keys.strip.halted == "stopped"
    keys.held.clear()
    assert keys.press(strip.VK_M, up=True) == 1
    assert keys.passed == [(strip.WM_KEYDOWN, strip.VK_M), (strip.WM_KEYUP, strip.VK_M)]


def test_a_key_the_app_sent_itself_passes_untouched(monkeypatch):
    keys = Keys(monkeypatch)
    assert keys.press(strip.VK_ESCAPE, marked=True) == 0 and keys.press(strip.VK_ESCAPE, up=True, marked=True) == 0
    assert keys.strip.halted == "" and len(keys.passed) == 2


def test_after_the_person_took_over_esc_is_the_programs(monkeypatch):
    keys = Keys(monkeypatch, "handover")
    assert keys.press(strip.VK_ESCAPE) == 0 and keys.press(strip.VK_ESCAPE, up=True) == 0
    assert keys.strip.halted == "handover" and len(keys.passed) == 2
