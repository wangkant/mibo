"""What passes in another program is a failure with a next step, never a refusal: something lying over the point to
click, a window Windows would not bring in front, the keyboard focus outside the program. The task goes on, the
model is told to look again, a write tries its next way, and no command of the turn is held for it. A password
field is still refused. (2026-12-28 audit: a toast or a foreground lock made Mibo say it never operates the program.)
Every window call is a stand-in; nothing is sent to this computer."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import hands, operate, view
from mibo.desk import tool as desk_tool
from mibo.desk.view import View
from mibo.system import uia, win32

OURS, THEIRS = 1, 2


class Element:
    def __init__(self, x=100, y=20, wide=80, high=30, pid=OURS, password=False):
        self.Current = SimpleNamespace(BoundingRectangle=SimpleNamespace(X=x, Y=y, Width=wide, Height=high),
                                       NativeWindowHandle=7, ProcessId=pid, IsPassword=password, Name="Message",
                                       AutomationId="", ControlType=SimpleNamespace(ProgrammaticName="ControlType.Edit"))


@pytest.fixture
def window(monkeypatch):
    """(a View over program 1's window 7, the stand-in screen): `screen.over` is the program whose window shows at
    any point, `screen.front` the window Windows keeps in front, `screen.focus` the focused element."""
    screen = SimpleNamespace(over=OURS, front=7, focus=None, clicks=[])
    monkeypatch.setattr(win32, "dpi_aware", lambda: None)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    for name, does in {"rect": lambda hwnd: (0, 0, 800, 600), "window_at": lambda x, y: 70 + screen.over,
                       "pid_of": lambda hwnd: hwnd - 70 if hwnd > 70 else OURS, "foreground": lambda: screen.front,
                       "top_of": lambda hwnd: hwnd, "enabled": lambda hwnd: True, "lock_front": lambda on: True,
                       "own_tree": set, "minimized": lambda hwnd: False, "unscaled": lambda hwnd: 1,
                       "click_at": lambda x, y, double=False, right=False: screen.clicks.append((x, y))}.items():
        monkeypatch.setattr(win32, name, does)
    monkeypatch.setattr(view, "_point_type", lambda: lambda x, y: (x, y))
    walker = SimpleNamespace(GetParent=lambda el: None)
    monkeypatch.setattr(uia, "automation", lambda: SimpleNamespace(
        AutomationElement=SimpleNamespace(FromPoint=lambda p: "hit", FocusedElement=screen.focus),
        Automation=SimpleNamespace(Compare=lambda a, b: True),
        TreeWalker=SimpleNamespace(ControlViewWalker=walker, RawViewWalker=walker)))
    monkeypatch.setattr(uia, "element", lambda hwnd: SimpleNamespace(SetFocus=lambda: None))
    v = View(7, OURS, shared=True)
    v.nodes = {46: uia.Node(el=Element(), role="textbox", name="Message", auto="", cls="", pid=OURS, enabled=True,
                            focused=False, secret=False, rect=(100, 20, 80, 30), hwnd=0, patterns=[], readonly=False,
                            top=7, parent=None, cells=[])}
    v.live = lambda i: i
    v.idle = lambda: None
    v.windows = lambda: [7]
    v.snapshot = dict
    v.changes = lambda before, after: []
    return v, screen


def test_something_over_the_point_fails_the_click_with_a_next_step_and_clicks_nothing(window):
    v, screen = window
    screen.over = THEIRS
    line = v.double(46)
    assert line.startswith('[failed] double [46] textbox "Message": something else shows at its point'), line
    assert "nothing was clicked" in line and "Look again" in line and screen.clicks == []
    screen.over = OURS
    assert v.double(46).startswith("[ok] double") and screen.clicks == [(140, 35)]


def test_in_a_write_a_covered_point_is_a_missed_way_so_the_next_way_is_tried(window):
    v, screen = window
    screen.over = THEIRS
    with pytest.raises(uia.Missed) as missed:
        v.focus_on(v.nodes[46], click=True)
    assert "something else shows at its point" in str(missed.value)
    # The ladder takes a missed way as one that did not take and goes on to the next (uia.climb).
    took, _holds, tried = uia.climb([(uia.BY_CLICK, lambda: v.focus_on(v.nodes[46], click=True)),
                                     (uia.BY_FOCUS_PASTE, lambda: None)], None, lambda h: True, again=False)
    assert took == uia.BY_FOCUS_PASTE and tried[0].startswith(uia.BY_CLICK)


def test_a_window_windows_would_not_bring_in_front_fails_with_a_next_step(window):
    v, screen = window
    screen.front = 99
    with pytest.raises(uia.Refused) as no:
        v.forward()
    assert str(no.value).startswith("[failed] the window could not be brought in front")
    assert "Look again" in str(no.value)


def test_the_focus_outside_the_program_fails_and_a_password_field_is_still_refused(window, monkeypatch):
    v, screen = window
    screen.focus = Element(pid=THEIRS)
    monkeypatch.setattr(win32, "exe_of", lambda pid: "C:\\Apps\\chat.exe")
    with pytest.raises(uia.Refused) as elsewhere:
        v.focused_ok(True)
    assert str(elsewhere.value).startswith("[failed] the keyboard focus is in chat.exe, not in this program")
    assert "Look again" in str(elsewhere.value)
    screen.focus = Element(password=True)
    with pytest.raises(uia.Refused) as secret:
        v.focused_ok(True)
    assert str(secret.value).startswith("[refused] the focus is in a password field")


def test_an_error_of_the_program_is_said_in_words_with_a_next_step(window):
    v, _screen = window

    class Gone(Exception):
        hresult = -2147220991
    line = v.act("press", 46, lambda: (_ for _ in ()).throw(Gone("0x80040201")))
    assert "the program did not answer for it" in line and "0x8004" not in line and "Look again" in line


# --- the task goes on, and no command of the turn is held

class Program:
    """operate.Remote over real Hands whose window comes in front only on the second try."""

    def __init__(self, hand: hands.Hands, screen):
        self.hand, self.screen, self.tries = hand, screen, 0

    async def begin(self, task, program, sight="", also=()):
        return {"status": "ok", "program": "Lumen", "line": "[ok] using Lumen"}

    async def look(self) -> dict:
        return {"status": "ok", "state": '[46] textbox "Message" @bottom', "controls": 1, "program": "Lumen",
                "named": 20, "drawn": 0.0, "unnamed": [], "others": []}

    async def batch(self, actions: list[dict], look: bool = True) -> dict:
        results = []
        for a in actions:
            self.tries += 1
            self.screen.front = 7 if self.tries > 1 else 99
            results.append(self.hand.act(a))
        return {"status": "ok", "results": results, "look": await self.look()}

    def _post(self, op, timeout, **fields):
        return {"status": "ok"}

    async def step(self, n, note):
        return None

    async def words(self) -> list[str]:
        return []

    async def end(self, status, note):
        return None


def test_a_window_that_would_not_come_in_front_once_leaves_the_task_and_the_turns_commands_going(window, monkeypatch,
                                                                                                tmp_path):
    v, screen = window
    v.key = lambda keys, ident=None: f"[ok] key {keys}"
    hand = hands.Hands(tmp_path, ask=lambda card: {"yes": False}, lang="en")
    hand.task, hand.view, hand.program = "按 End", v, {"name": "Lumen", "exe": "C:\\Apps\\Lumen.exe"}  # copy: voice
    monkeypatch.setattr(hand, "_access_key", lambda keys, focused, top: None)
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "Lumen")
    program = Program(hand, screen)
    monkeypatch.setattr(operate, "Remote", lambda home, conversation, page: program)
    said: list[str] = []

    async def ask(system, messages, model, **kwargs):
        said.append(messages[-1]["content"])
        if "[ok] key End" in said[-1]:
            return json.dumps({"note": "", "actions": [{"do": "done", "success": True, "result": "pressed End"}]})
        return json.dumps({"note": "", "actions": [{"do": "key", "key": "End", "name": "Message"}]})
    agent = SimpleNamespace(llm_dm_model="stand-in", shows_pictures=lambda: False, models=SimpleNamespace(
        endpoint_for=lambda model: ("http://127.0.0.1:9/v1", None), runtime=tmp_path, ask=ask))

    class Lookups(SimpleNamespace):
        unfinished = 0

        def doing(self, *args):
            pass

        def away(self) -> float:
            return 0.0
    lookups = Lookups(conversation="main", trace=[], pictures=[], away_s=0.0, away_since=None)
    told = asyncio.run(desk_tool.use(agent, {"task": "按 End", "program": "Lumen"}, lookups))  # copy: voice
    assert program.tries == 2 and any("could not be brought in front" in s and "Look again" in s for s in said)
    assert told.startswith("Task in Lumen: done") and lookups.trace[-1]["status"] == "done", told
    assert not getattr(lookups, "shell_held", "") and not getattr(lookups, "desk_held", "")


def test_keys_after_a_click_into_a_field_wait_until_the_program_took_the_click(window, monkeypatch):
    v, screen = window
    done = []
    monkeypatch.setattr(win32, "monitors", lambda: [{"left": 0, "top": 0, "right": 800, "bottom": 560, "primary": True}])
    monkeypatch.setattr(win32, "handled", lambda hwnd: done.append(("handled", hwnd)))
    monkeypatch.setattr(time, "sleep", lambda s: done.append(("slept", s)))
    v._has_focus = v.focused_ok = lambda *_: True
    v.focus_on(v.nodes[46], click=True)
    assert screen.clicks == [(140, 35)] and done[-2:] == [("handled", 7), ("slept", view.CLICKED_S)]


def test_the_focus_a_moment_after_the_window_came_in_front_is_waited_for(window, monkeypatch):
    v, _screen = window
    mine = SimpleNamespace(Current=SimpleNamespace(ProcessId=OURS, IsPassword=False, Name="", AutomationId=""))
    late = iter([None, None, mine])

    class Elements:
        FocusedElement = property(lambda self: next(late))
    monkeypatch.setattr(uia, "automation", lambda: SimpleNamespace(AutomationElement=Elements()))
    v.focused_ok(typing=True)
    assert next(late, "all read") == "all read"


def test_a_window_brought_in_front_past_the_lock_is_given_the_focus_again(window, monkeypatch):
    v, screen = window
    screen.front, focused = 99, []
    monkeypatch.setattr(uia, "element", lambda hwnd: SimpleNamespace(SetFocus=lambda: focused.append(hwnd)))
    monkeypatch.setattr(win32, "bring", lambda hwnd, keyed=True: setattr(screen, "front", hwnd) or "alt")
    v.forward()
    # Refused the first time, while another program had the front.
    assert focused == [7, 7]
