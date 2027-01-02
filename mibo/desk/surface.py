"""A granted window as acting by picture works it (see/act.py's surfaces), on a per-monitor-aware thread. Where the window
takes posted input, it is worked where it stands, as dsh's computer-use rules make the default ("window-directed click,
typeText, pressKey and scroll. None of these takes focus"): posted to it, its picture drawn by itself also while another
program covers it. Otherwise, and where Windows takes no posted input, input is real (SendInput), sent only after the window
is checked to be the one in front and the point is checked to land on it (WindowFromPoint)."""
from __future__ import annotations

import asyncio
import contextlib
import os
import time
from collections.abc import Callable
from typing import Any

from mibo.desk import gate, grants
from mibo.see import capture
from mibo.see.act import DRAG_STEPS, DRAWN_SHARE, _point_type
from mibo.see.frame import Frame
from mibo.system import uia, win32
from mibo.text.pagewords import SECRET_LABEL

ANSWER_S = 15.0


class WindowSurface:
    kind = "window"

    def __init__(self, hwnd: int, pids: set[int], own: set[int] | None = None, program: str = "",
                 idle: Callable[[], None] = lambda: None, cues=None,
                 clear: Callable[[int, int], None] = lambda x, y: None, shown: Callable[[], None] = lambda: None):
        self.hwnd = hwnd
        # Brings a minimised window back to its place for a picture or input (desk/view.View.shown).
        self.shown = shown
        # Worked where it stands; and the window keys go to there, as `focused` last found it (0: by the keyboard, in front).
        self.behind = win32.posts(hwnd, "keys") and win32.posts(hwnd, "mouse")
        self.to = 0
        # Where a click is marked on the screen for the person watching (cues.layer.Layer), when anywhere.
        self.cues = cues
        # Waits until the person's keyboard and mouse are still, as the structure layer does before real input
        # (desk/view.View.idle); raises its Refused when they kept on, and the pill on the screen tells them.
        self.idle = idle
        # Takes the app's own pill off a point about to be read or clicked (strip.Strip.clear).
        self.clear = clear
        # A packaged app's frame belongs to ApplicationFrameHost; the app inside it is another process.
        self.pids = set(pids) | {win32.pid_of(hwnd)}
        self.own = win32.own_tree() if own is None else own
        self.program = program
        self.exe = os.path.basename(win32.exe_of(grants.program_pid(hwnd))).lower()

    @property
    def name(self) -> str:
        return self.program or win32.title_of(self.hwnd)[:60] or "the window"

    def place(self) -> str:
        return f"window:{self.hwnd}"

    async def capture(self, long_edge: int) -> Frame:
        return await _answer(self._captured, long_edge)

    def _captured(self, long_edge: int) -> Frame:
        self.shown()
        return capture.window(self.hwnd, self.pids, self.own, long_edge, self.behind)

    def _marks(self) -> list:
        """The named controls of the target window (kept as `tree` for looking up a point), as marks."""
        A = uia.automation()
        self.tree = []
        with capture.aware():
            cond = A.Automation.ControlViewCondition
            for e in uia.element(self.hwnd).FindAll(A.TreeScope.Descendants, cond):
                c = e.Current
                role = _role(c)
                r = c.BoundingRectangle
                if role in uia.CONTROLS and c.Name and not c.IsOffscreen and r.Width >= 4 and r.Height >= 4:
                    self.tree.append(((r.X, r.Y, r.Width, r.Height), role, " ".join(c.Name.split())[:80], e))
                if len(self.tree) >= uia.NODES_MAX:
                    break
        return [(box, f'{role} "{name[:40]}"') for box, role, name, _e in self.tree]

    async def marks(self) -> list:
        return await _answer(self._marks)

    def _at(self, x: float, y: float) -> dict:
        self.clear(int(x), int(y))
        A = uia.automation()
        Point = _point_type()
        with capture.aware():
            root = win32.window_at(int(x), int(y))
            covered = root != self.hwnd and win32.pid_of(root) not in self.pids
            if covered and not self.behind:
                exe = os.path.basename(win32.exe_of(win32.pid_of(root))) or "another window"
                return {"known": False, "obscured": exe, "what": f"{exe}, not this window"}
            # Under another program's window the point names what lies on top: there only the last look's controls say.
            el = None if covered else A.AutomationElement.FromPoint(Point(x, y))
            if not covered and (el is None or el.Current.ProcessId not in self.pids):
                return {"known": False, "what": "nothing this window names"}
            box = win32.rect(self.hwnd)
            area = max(1, (box[2] - box[0]) * (box[3] - box[1]))

            def sort(e) -> tuple:
                c = e.Current
                role = _role(c)
                r = c.BoundingRectangle
                name = " ".join(str(c.Name or "").split())[:80]
                return role, name, role in uia.CONTROLS and bool(name) and r.Width * r.Height / area < DRAWN_SHARE
            role, name, known = sort(el) if el is not None else ("", "", False)
            if not known:
                # Some programs (Paint's XAML islands) answer FromPoint with their host pane: the smallest named
                # control of the last look whose box holds the point is what is there.
                held = [(b[2] * b[3], e) for b, _role, _name, e in getattr(self, "tree", [])
                        if b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3] and b[2] * b[3] / area < DRAWN_SHARE]
                if held:
                    el = min(held, key=lambda t: t[0])[1]
                    role, name, known = sort(el)
            if el is None:
                return {"known": False, "what": "a part of the window under another program's, where it names nothing"}
            c = el.Current
            r = c.BoundingRectangle
            node = uia.Node(el=el, role=role, name=name, auto=c.AutomationId, cls=c.ClassName, pid=c.ProcessId,
                            enabled=c.IsEnabled, focused=False, secret=c.IsPassword,
                            rect=(r.X, r.Y, r.Width, r.Height), hwnd=c.NativeWindowHandle, patterns=[],
                            readonly=False, top=self.hwnd, parent=None, cells=[])
            return {"known": known, "role": role, "name": name, "node": node, "size": (r.Width, r.Height),
                    "ident": list(el.GetRuntimeId() or ()),
                    "what": f'{role} "{name}"' if known else f"a drawn area ({role}{' ' + repr(name) if name else ''})"}

    async def at(self, x: float, y: float) -> dict:
        return await _answer(self._at, x, y)

    async def gate(self, mode: str, hit: dict) -> tuple[str, str]:
        if mode == "drag" and hit["role"] in ("listitem", "treeitem", "row"):
            return "file", f"dragging {hit['name']!r} can move it"
        return gate.press(hit["node"], True, None, "click")

    def _focused(self) -> dict:
        """Where keys go: the focus of the window's own thread while it stands behind, where that is a control of its own (a
        window holding others, as a page, does not say which has the keys: it is brought in front and read as the system's
        focus)."""
        A = uia.automation()
        with capture.aware():
            self.to = 0
            if self.behind:
                to = win32.focus_in(self.hwnd)
                el = uia.element(to) if to else None
                if el is not None and el.FindFirst(A.TreeScope.Descendants, A.PropertyCondition(
                        A.AutomationElement.IsKeyboardFocusableProperty, True)) is None:
                    self.to = to
                    return self._said(el)
                if self._in_front(None, None):
                    return {"known": False, "secret": False, "elsewhere": True}
            return self._said(A.AutomationElement.FocusedElement)

    def _said(self, f) -> dict:
        """What the gate and the password check read of the element with the keys."""
        with capture.aware():
            if f is None or f.Current.ProcessId not in self.pids:
                return {"known": False, "secret": False, "elsewhere": True}
            c = f.Current
            role = _role(c)
            node = uia.Node(el=f, role=role, name=c.Name, auto=c.AutomationId, cls=c.ClassName, pid=c.ProcessId,
                            enabled=True, focused=True, secret=c.IsPassword, rect=(0, 0, 0, 0),
                            hwnd=c.NativeWindowHandle, patterns=[], readonly=False, top=self.hwnd, parent=None,
                            cells=[])
            secret = c.IsPassword or (role == "textbox" and bool(SECRET_LABEL.search(f"{c.Name} {c.AutomationId}")))
            return {"known": role in ("textbox", "document") or bool(c.Name), "secret": secret, "node": node,
                    "role": role, "name": c.Name}

    async def focused(self) -> dict:
        return await _answer(self._focused)

    async def key_gate(self, keys: str, focus: dict) -> tuple[str, str]:
        return gate.key(keys, focus.get("node"), win32.title_of(self.hwnd), True)

    def _ready(self, x: float | None, y: float | None) -> str:
        """Why no input may go now, or "": worked behind, a point within the window; else `_in_front`."""
        if not self.behind:
            return self._in_front(x, y)
        self.shown()
        left, top, right, bottom = win32.rect(self.hwnd)
        if x is not None and not (left <= x < right and top <= y < bottom):
            return "that point is outside the window; nothing was sent"
        return ""

    def _in_front(self, x: float | None, y: float | None) -> str:
        """Real input only into the window in front, and only at a point that lands on it, once the person's hands
        are still: why not, or ""."""
        try:
            self.idle()
        except uia.Refused as e:
            return str(e).split("] ", 1)[-1]
        if x is not None:
            self.clear(int(x), int(y))
        with capture.aware():
            front = win32.top_of(win32.foreground())
            if front != self.hwnd and win32.pid_of(front) not in self.pids:
                with contextlib.suppress(Exception):
                    uia.element(self.hwnd).SetFocus()
                time.sleep(0.2)
                front = win32.top_of(win32.foreground())
            if front != self.hwnd and win32.pid_of(front) not in self.pids:
                _activate(self.hwnd)
                front = win32.top_of(win32.foreground())
            if front != self.hwnd and win32.pid_of(front) not in self.pids:
                return "the window could not be brought in front; nothing was sent"
            if x is not None:
                root = win32.window_at(int(x), int(y))
                if root != self.hwnd and win32.pid_of(root) not in self.pids:
                    return "something else is over that point now; nothing was sent"
        return ""

    async def ready(self, x: float | None, y: float | None) -> str:
        return await _answer(self._ready, x, y)

    def _run(self, body: Callable[[], None]) -> str:
        """The input sent: "" once Windows took all of it, else the line on why (a key the layout lacks, or input that
        was blocked and let up again)."""
        with capture.aware():
            try:
                body()
            except win32.Refused as e:
                return str(e)
        return ""

    def _front(self, x: float | None = None, y: float | None = None) -> None:
        """Behind, input Windows took no posted part of goes by real input once the window is in front."""
        why = self._in_front(x, y) if self.behind else ""
        if why:
            raise win32.Refused(f"[failed] {why}")

    async def click(self, x: float, y: float, count: int = 1, right: bool = False) -> str:
        if self.cues is not None:
            self.cues.point(x, y, win32.scale_of(self.hwnd))

        def body() -> None:
            if self.behind and win32.post_click(self.hwnd, round(x), round(y), count == 2, right):
                return
            self._front(x, y)
            win32.click_at(round(x), round(y), double=count == 2, right=right)
        return await asyncio.to_thread(self._run, body)

    async def drag(self, x0: float, y0: float, x1: float, y1: float) -> str:
        def body() -> None:
            self._front(x0, y0)
            win32.put_pointer(round(x0), round(y0))
            with win32.left_held():
                for i in range(1, DRAG_STEPS + 1):
                    t = i / DRAG_STEPS
                    time.sleep(0.015)
                    win32.put_pointer(round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t))
        return await asyncio.to_thread(self._run, body)

    async def scroll(self, x: float, y: float, notches: int) -> str:
        def body() -> None:
            if self.behind and win32.post_wheel(self.hwnd, round(x), round(y), notches):
                return
            self._front(x, y)
            win32.wheel_at(round(x), round(y), notches)
        return await asyncio.to_thread(self._run, body)

    def _posted(self) -> bool:
        """Whether keys go to the window `focused` found, which still has the focus of its thread."""
        return bool(self.to) and win32.focus_in(self.hwnd) == self.to

    async def type(self, text: str) -> str:
        def body() -> None:
            if self._posted() and win32.post_chars(self.to, text):
                return
            self._front()
            win32.type_text(text)
        return await asyncio.to_thread(self._run, body)

    async def key(self, keys: str) -> str:
        def body() -> None:
            vks = uia.parse_key(keys, self.hwnd)
            if self._posted() and win32.post_keys(self.to, vks):
                return
            self._front()
            win32.chord(vks)
        return await asyncio.to_thread(self._run, body)


def _role(current) -> str:
    """The role of a UI Automation element's Current, as the structure layer names it (desk/uia.ROLES)."""
    return uia.ROLES.get(current.ControlType.ProgrammaticName.split(".")[-1], "custom")


async def _answer(fn: Callable, *args: Any) -> Any:
    """A UI Automation or window call on a thread of its own, given ANSWER_S: a program that hangs (Paint with
    a pop-up open stopped answering FromPoint on 2026-11-19) ends the work by sight instead of the loop."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), ANSWER_S)
    except asyncio.TimeoutError:
        raise capture.Refused(f"[failed] the window did not answer for {ANSWER_S:g} s; nothing more was sent") from None


def _activate(hwnd: int) -> None:
    """The window in front when UI Automation's SetFocus did not do it (a program that will not take the
    focus that way while another process holds it): this thread joins the input of the one in front for the
    moment of the switch, as Windows allows the process in front to hand it over."""
    u = win32.user32
    theirs = win32.thread_of(win32.foreground())
    mine = win32.kernel32.GetCurrentThreadId()
    joined = bool(theirs and theirs != mine and u.AttachThreadInput(mine, theirs, True))
    try:
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if joined:
            u.AttachThreadInput(mine, theirs, False)
    time.sleep(0.2)

