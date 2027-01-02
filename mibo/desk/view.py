"""How the character acts in one granted program's window, by the ids of its last look (looking.py).

UI Automation patterns first; then input posted to the window where it stands, not brought in front, where it takes that
(dsh's computer-use rules: "Level 4 is the default"); real input only where neither did, once the person left the keyboard
and mouse and the window is in front. A minimised window is acted on where it lies, restored only for a step that needs it
drawn. An element no longer the kind and name the look printed is not pressed; the line after reports what the program now
shows, not what the action meant to do."""
from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Callable

from mibo.desk import writing
from mibo.desk.looking import Looking
from mibo.see.act import _point_type
from mibo.system import access, browser, uia, win32
from mibo.text.pagewords import SECRET_LABEL, clip, quote, well_formed

PRESS_S = 0.3
OPENS_S = 1.5
# [own choice] the idle wait, its cap and the wait limit below.
# Real input waits until the person has left the keyboard and mouse alone this long, and this long at most.
IDLE_S = 1.5
IDLE_MAX_S = 10.0
# A toggle whose menu closed with it, so its state could not be read after.
CLOSED = " (pressed once; its menu closed with it, so it could not be read back: look again before pressing it again)"
# The snapshot an action left is the next one's start while it is this fresh.
FRESH_S = 1.5
# Keys sent this soon after a click into a field wait: Notepad on Windows 11 on Arm, still taking the click, read Ctrl+V
# as "v" and every typed character as the last one (run 53156607105) [own choice].
CLICKED_S = 0.3
# The actions whose place the pointer shows on the screen (cues).
POINTED = ("click", "press", "toggle", "select", "expand", "collapse", "menu", "double", "set", "append", "type", "paste",
           "drag")
# The HRESULT UI Automation fails with on an element that went (UIA_E_ELEMENTNOTAVAILABLE, uiautomationcoreapi.h).
GONE_HRESULT = -2147220991
# How long a window restored from the taskbar takes to be drawn again [own choice].
RESTORED_S = 2.0
# What the line of an action says of input that went to the window where it stands.
BEHIND = "where the window stands, not brought in front"


def gone(e: Exception) -> bool:
    """Whether a UI Automation call failed only because its element went, not because the call itself failed."""
    return "ElementNotAvailable" in type(e).__name__ or getattr(e, "hresult", None) == GONE_HRESULT


class View(Looking):
    """One granted program's target window: `look()` prints it, the actions act by the ids of the last look."""

    # Where the marks of its hand are shown (cues.layer.Layer); None shows none.
    cues = None
    # The words the action just before selected (`select_text`): (the field's id, where they start in its text, the words).
    chosen: tuple[int, int, str] | None = None

    def __init__(self, hwnd: int, pid: int, **window) -> None:
        super().__init__(hwnd, pid, **window)
        # Whether the action under way brought the window in front, the snapshot the last action left, and the
        # app's own processes (read on the first action).
        self.forwarded = False
        self.snap: tuple[float, dict] | None = None
        self.own: set[int] | None = None
        # The windows restored from the taskbar for a step, which the hands minimise again once the task ends (`shown`).
        self.restored: set[int] = set()

    # --- around every action

    def _before(self) -> dict:
        """The snapshot an action starts from: the one the action just before left, when it is that fresh."""
        if self.snap is not None and time.monotonic() - self.snap[0] < FRESH_S:
            return self.snap[1]
        return self.snapshot()

    def _settled(self, before: dict, front: int, wait: float) -> tuple[dict, list[str]]:
        """Read the program again until something changed, `wait` seconds at most. A packaged app takes the
        front when one of its buttons is invoked: whatever the person had in front goes back there at once."""
        end = time.monotonic() + wait
        while True:
            self._give_back(front)
            self.noticed()
            after = self.snapshot()
            said = self.changes(before, after)
            if said or time.monotonic() >= end or self.halted():
                self._give_back(front)
                self.snap = (time.monotonic(), after)
                return after, said
            time.sleep(uia.POLL_S)

    def _give_back(self, front: int) -> None:
        # Not to one that went to the taskbar meanwhile, as the app's own does when work begins (window/pill.py).
        if not self.forwarded and front and win32.foreground() != front and not win32.minimized(front) and \
                win32.top_of(win32.foreground()) in self.windows():
            win32.give_back(front)

    def _cue(self, op: str, ident) -> None:
        """The action marked on the screen for the person watching (cues): the pointer where it presses or
        writes. From the last look's rectangle, so nothing is asked of the program for it."""
        if self.cues is None or op not in POINTED:
            return
        scale = win32.scale_of(self.hwnd)
        if isinstance(ident, str) and ident in self.grid:
            self.cues.point(*self.grid[ident], scale)
            return
        n = self.nodes.get(ident)
        if n is None:
            return
        # The middle of the part the window shows: a document or a list runs on far past it.
        x, y, wide, high = n.rect
        left, top, right, bottom = win32.rect(self.hwnd)
        left, top, right, bottom = max(x, left), max(y, top), min(x + wide, right), min(y + high, bottom)
        if right > left and bottom > top:
            self.cues.point((left + right) / 2, (top + bottom) / 2, scale)

    def act(self, op: str, ident, body: Callable[[], str], wait: float = uia.SETTLE_S) -> str:
        """`body` done as one action: its line, with what the window then shows changed."""
        if self.halted():
            raise uia.Refused(f"[{self.halted()}]")
        before = self._before()
        what = self.describe(ident) if ident is not None else ""
        self._cue(op, ident)
        # Waiting makes no program take the front: what comes there meanwhile, the person put there.
        front, self.forwarded = 0 if op == "wait" else win32.foreground(), False
        # While this app's own window is the one in front, no other program may take the front for itself.
        if self.own is None:
            self.own = win32.own_tree()
        locked = bool(front) and win32.pid_of(front) in self.own and win32.lock_front(True)
        try:
            detail = body()
        except uia.Refused:
            raise
        except uia.Missed as e:
            # A passing problem the program had (covered, gone for a moment): its own words carry the next step.
            return well_formed(f"[failed] {op} {what}: {e}")
        except Exception as e:
            return well_formed(f"[failed] {op} {what}: {uia.reason(e)}. Look again to see whether it took before "
                               f"the next step")
        finally:
            if locked:
                win32.lock_front(False)
            self._give_back(front)
            if op != "select_text":
                self.chosen = None
        _after, said = self._settled(before, front, wait)
        if op in ("set", "append", "type", "paste"):
            # The field written was read back in the action itself.
            said = [line for line in said if not line.startswith(f"{what} now holds")]
        return well_formed(f"[ok] {op} {what}{detail}" + (" -> " + "; ".join(said) if said else
                                                           "" if wait == 0 else " -> the window shows no change yet"))

    # --- input where the window stands (dsh's computer-use rules: Level 4 first, Level 3 only for a step that needs it)

    def shown(self) -> None:
        """A minimised window back in its place, not in front, for a step that needs it drawn; the hands minimise it again once
        the task ends unless the person used it meanwhile."""
        if not win32.minimized(self.hwnd):
            return
        win32.restore(self.hwnd)
        self.restored.add(self.hwnd)
        end = time.monotonic() + RESTORED_S
        while win32.minimized(self.hwnd) and time.monotonic() < end:
            time.sleep(0.05)

    def aim(self, ident) -> tuple[uia.Node | None, int]:
        """Where a key goes: (the control, the window it is posted to) where the window takes posted keys and the control is
        known, the window left where it stands; else (the control, 0), the window brought in front for real keys."""
        n = self.node(ident) if ident is not None else None
        if win32.posts(self.hwnd, "keys"):
            self.shown()
            to = self._focus_behind(n) if n is not None else win32.focus_in(self.hwnd)
            landed = n if n is not None else self._control_of(to)
            if to and landed is not None:
                return landed, to
        self.forward()
        return (n if n is not None else self.focused()), 0

    def _focus_behind(self, n: uia.Node) -> int:
        """The focus of the window's own thread put in `n` without the front, and the window keys for it then go to (0 where it
        did not go there): its own window's by SetFocus; a control drawn inside one (Chromium, Electron) through UI Automation's
        COM side, which takes no front (system/access.py), and only once it says it has the focus."""
        if n.hwnd:
            return win32.focus_in(n.top, n.hwnd)
        try:
            el = access.found(n.top, list(n.el.GetRuntimeId()))
            access.focus(el)
        except Exception:
            return 0
        end = time.monotonic() + uia.SETTLE_S
        while not access.now(el, access.FOCUSED):
            if time.monotonic() >= end:
                return 0
            time.sleep(uia.POLL_S)
        return win32.focus_in(n.top)

    def _control_of(self, to: int) -> uia.Node | None:
        """The control of the last look that is the window `to` itself and holds no other control, so that a key posted there
        lands in it: an edit box, not a page that holds many (its focus then is not known)."""
        mine = [n for n in self.nodes.values() if n.hwnd == to and n.role in uia.CONTROLS]
        for n in mine:
            if not any(m is not n and m.role in uia.CONTROLS and self._within(m, n) for m in self.nodes.values()):
                return n
        return None

    @staticmethod
    def _within(m: uia.Node, n: uia.Node) -> bool:
        up = m.parent
        while up is not None:
            if up is n:
                return True
            up = up.parent
        return False

    def behind_field(self, n: uia.Node) -> int:
        """The window text for the field `n` is posted to, the window left where it stands (0 where it takes none)."""
        if n.secret or not win32.posts(self.hwnd, "keys"):
            return 0
        self.shown()
        return self._focus_behind(n)

    def click_behind(self, x: int, y: int, double: bool = False) -> bool:
        """A click posted at a screen point of the window where it stands: True once the window shows a change after it, or,
        for a double click, once it went (a second would open twice). False where it takes no posted click or showed no
        change, for real input to follow."""
        if not win32.posts(self.hwnd, "mouse"):
            return False
        self.shown()
        before = self.snapshot()
        if not win32.post_click(self.hwnd, x, y, double):
            return False
        return double or self._changed_since(before)

    def wheel_behind(self, x: int, y: int, notches: int) -> bool:
        """The wheel posted over a point of the window where it stands; True once the window shows a change after it."""
        if not win32.posts(self.hwnd, "mouse"):
            return False
        self.shown()
        before = self.snapshot()
        return win32.post_wheel(self.hwnd, x, y, notches) and self._changed_since(before)

    def _changed_since(self, before: dict) -> bool:
        win32.handled(self.hwnd)
        end = time.monotonic() + PRESS_S
        while not self.changes(before, self.snapshot()):
            if time.monotonic() >= end:
                return False
            time.sleep(uia.POLL_S)
        return True

    def spot(self, n: uia.Node) -> tuple[int, int]:
        """Where a posted click lands on `n`: the centre of the part of it within its window, whatever covers it there."""
        x, y, wide, high = n.rect
        left, top, right, bottom = win32.rect(n.top)
        left, top, right, bottom = max(x, left), max(y, top), min(x + wide, right), min(y + high, bottom)
        return (left + right) // 2, (top + bottom) // 2

    # --- the window in front, and the focus, for real input

    def forward(self) -> None:
        """The target window in front, for real input; failed when Windows puts anything else there, which passes."""
        self.forwarded = True
        self.shown()
        win32.lock_front(False)
        self.idle()
        shown = self.windows()
        if win32.top_of(win32.foreground()) not in shown:
            # A modal dialog leaves the main window disabled, and a disabled window takes no focus: the dialog does.
            front = self.hwnd if win32.enabled(self.hwnd) else next((h for h in shown[1:] if win32.enabled(h)), self.hwnd)
            with contextlib.suppress(Exception):
                # An Electron or other Chromium window takes no focus from UI Automation.
                uia.element(front).SetFocus()
            time.sleep(win32.FRONT_S)
            # Windows refuses the front to a process whose input did not come last. A browser is brought without Alt:
            # its page may answer one. In front then, it takes the keyboard focus it was refused.
            if win32.top_of(win32.foreground()) not in shown and win32.bring(front, keyed=not browser.is_browser(front)):
                with contextlib.suppress(Exception):
                    uia.element(front).SetFocus()
        front = win32.top_of(win32.foreground())
        if front not in self.windows():
            raise uia.Refused("[failed] the window could not be brought in front; nothing was typed or clicked. Look "
                              "again; if it stays behind, ask the person to bring it up")

    def idle(self) -> None:
        """Real keys and clicks wait until the person has left the keyboard and mouse alone: taking the front under
        their hand would send their keys here and these keys there. After IDLE_MAX_S the pill on the screen tells them."""
        end = time.monotonic() + IDLE_MAX_S
        while win32.idle_s() < IDLE_S:
            if self.halted():
                raise uia.Refused(f"[{self.halted()}]")
            if time.monotonic() >= end:
                self.busy()
                raise uia.Refused(f"[paused] the person kept using the computer for {IDLE_MAX_S:g}s; nothing was "
                                  f"typed or clicked")
            time.sleep(0.1)

    def focused_ok(self, typing: bool) -> None:
        """Real keys go where the focus is: it must be in this program, and never in a password field. A window just
        brought in front gets the focus a moment after it, SETTLE_S at most."""
        A = uia.automation()
        end = time.monotonic() + uia.SETTLE_S
        f = A.AutomationElement.FocusedElement
        while (f is None or not (self.ours(f.Current.ProcessId) or f.Current.ProcessId == win32.pid_of(self.hwnd))) and \
                time.monotonic() < end:
            time.sleep(uia.POLL_S)
            f = A.AutomationElement.FocusedElement
        if f is None or not (self.ours(f.Current.ProcessId) or f.Current.ProcessId == win32.pid_of(self.hwnd)):
            where = "on nothing" if f is None else f"in {os.path.basename(win32.exe_of(f.Current.ProcessId)) or 'another program'}"
            raise uia.Refused(f"[failed] the keyboard focus is {where}, not in this program; nothing was typed. Look "
                              "again and name the field the keys are for, so it is clicked into first; if the focus stays "
                              "elsewhere, ask the person to click into the program")
        if f.Current.IsPassword or (typing and SECRET_LABEL.search(f"{f.Current.Name} {f.Current.AutomationId}")
                                    and f.Current.ControlType.ProgrammaticName.endswith("Edit")):
            raise uia.Refused("[refused] the focus is in a password field: that is for the person to type")

    def focus_on(self, n: uia.Node, click: bool) -> None:
        """The keyboard focus put in `n` with its window in front: by UI Automation, or with `click` by a real
        click at its clickable point (a Chromium page's editable box takes no focus from UI Automation). Missed,
        with why, unless the focus is then in `n`; refused where a password field has it."""
        A = uia.automation()
        if click and n.role not in uia.FIELDS:
            # Clicked, any other control would be pressed, past the gate.
            raise uia.Missed(f"it is a {n.role}, not a text field, so it is not clicked into")
        self.forward()
        if click:
            x, y = self._point(n)
            win32.click_at(x, y)
            win32.handled(n.top)
            time.sleep(CLICKED_S)
        else:
            try:
                n.el.SetFocus()
            except Exception as e:
                raise uia.Missed(f"it takes no focus from UI Automation: {uia.reason(e)}") from None
        end = time.monotonic() + uia.SETTLE_S
        while not self._has_focus(n):
            if time.monotonic() >= end:
                f = A.AutomationElement.FocusedElement
                where = "nothing" if f is None else (
                    f"{uia.role_of(f.Current.ControlType)} {quote(clip(uia.norm(f.Current.Name), 40))}")
                raise uia.Missed(f"the focus went to {where}, not to it")
            time.sleep(uia.POLL_S)
        self.focused_ok(True)

    def _has_focus(self, n: uia.Node) -> bool:
        """Whether the keyboard focus is on `n` or inside it, or on the edit box `n` sits in (a Chromium editable
        host round the element the look printed)."""
        A = uia.automation()
        f = A.AutomationElement.FocusedElement
        if f is None:
            return False
        walker = A.TreeWalker.RawViewWalker
        el = f
        for _up in range(8):
            if el is None:
                break
            if A.Automation.Compare(el, n.el):
                return True
            el = walker.GetParent(el)
        if not f.Current.ControlType.ProgrammaticName.endswith("Edit"):
            return False
        el = walker.GetParent(n.el)
        for _up in range(4):
            if el is None:
                return False
            if A.Automation.Compare(el, f):
                return True
            el = walker.GetParent(el)
        return False

    def _focus(self, n: uia.Node) -> str:
        """The focus put in `n` for a key: by UI Automation, else by a real click on it. Returns how it went in."""
        missed = []
        for click in (False, True):
            try:
                self.focus_on(n, click)
                return " (after a click on it)" if click else ""
            except uia.Missed as e:
                missed.append(str(e))
        raise uia.Refused(f"[failed] the focus would not go into {n.role} {quote(clip(n.name, 60))}: "
                          f"{'; then, after a click on it, '.join(missed)}. Nothing was pressed or typed: look again "
                          f"(it may be covered, or open only after another control is pressed), or ask the person")

    def _point(self, n: uia.Node) -> tuple[int, int]:
        """Where a click lands on `n`: the centre of the part of it its window shows (a list row runs on under
        the columns out of view). Missed when UI Automation finds there neither `n` nor an element inside it, or
        the window there is not the program's (something covers it, or it scrolled away): that passes, so a write
        tries its next way and an action fails with a next step."""
        A = uia.automation()
        Point = _point_type()
        r = n.el.Current.BoundingRectangle
        x, y, wide, high = int(r.X), int(r.Y), int(r.Width), int(r.Height)
        left, top, right, bottom = win32.rect(n.top)
        shown = win32.on_work_area((max(x, left), max(y, top), min(x + wide, right), min(y + high, bottom)),
                                   win32.monitors())
        if shown is None:
            raise uia.Missed("it lies off every screen; nothing was clicked. Look again; if it stays there, ask the "
                             "person to move the window onto the screen")
        x, y = (shown[0] + shown[2]) // 2, (shown[1] + shown[3]) // 2
        self.clear(x, y)
        hit = A.AutomationElement.FromPoint(Point(x, y))
        for _up in range(8):
            if hit is None or A.Automation.Compare(hit, n.el):
                break
            hit = A.TreeWalker.ControlViewWalker.GetParent(hit)
        # Inside a window that does not know the monitor's scale (not DPI aware, on a monitor at 150%), UI Automation
        # gives an element's offset from its native window unscaled, while the window is drawn scaled.
        el = n.el
        while el is not None and not el.Current.NativeWindowHandle:
            el = A.TreeWalker.RawViewWalker.GetParent(el)
        if el is not None and not A.Automation.Compare(el, n.el):
            h = el.Current.NativeWindowHandle
            scale = win32.unscaled(h)
            if scale != 1:
                left, top = win32.client_origin(h)
                x, y = int(left + (x - left) * scale), int(top + (y - top) * scale)
                self.clear(x, y)
        if hit is None or win32.pid_of(win32.window_at(x, y)) not in self.pids:
            raise uia.Missed("something else shows at its point; nothing was clicked. Look again; if it stays "
                             "covered, ask the person to move what lies over it")
        return x, y

    # --- the actions

    def invoke(self, ident) -> str:
        """The element's own action: invoke, else toggle, select, expand or collapse; a real click only for
        a control with none of those (and for a grid point of the picture)."""
        if isinstance(ident, str) and ident in self.grid:
            x, y = self.grid[ident]

            def at() -> str:
                if self.click_behind(x, y):
                    return f" at {x},{y} ({BEHIND})"
                self.forward()
                self.clear(x, y)
                win32.click_at(x, y)
                return f" at {x},{y}"
            return self.act("click", ident, at)
        ident = self.live(ident)
        n = self.node(ident)
        A = uia.automation()

        def press() -> str:
            if not n.enabled:
                raise uia.Refused(f"[failed] {self.describe(ident)} is disabled")
            if "invoke" in n.patterns:
                n.el.GetCurrentPattern(A.InvokePattern.Pattern).Invoke()
                return " (pressed once)"
            if "toggle" in n.patterns:
                now = self._flip(n)
                return CLOSED if now == "gone" else f" (toggled), read back and it is {'checked' if now == 'On' else 'unchecked'}"
            if "select" in n.patterns:
                n.el.GetCurrentPattern(A.SelectionItemPattern.Pattern).Select()
                return " (selected)"
            if "expand" in n.patterns:
                return self._expand(n, None)
            return click() + " (no pattern)"

        def click(behind: bool = True) -> str:
            if behind and self.click_behind(*self.spot(n)):
                return f" (clicked {BEHIND})"
            self.forward()
            x, y = self._point(n)
            win32.click_at(x, y)
            return f" (clicked at {x},{y})"

        def body() -> str:
            # The ladder of UI automation tools: the control's own action; a click posted where the window stands; its own
            # action once more with its window in front (a menu, or a control that acts only there); then a real click at
            # its clickable point.
            start = self.snapshot()
            try:
                return press()
            except (uia.Refused, uia.Missed):
                raise
            except Exception as e:
                why = uia.reason(e)
            if self.changes(start, self.snapshot()):
                return f" (pressed once; it answered {quote(clip(why, 80))}, and the window changed)"
            if self.click_behind(*self.spot(n)):
                return f" (clicked {BEHIND}, once its own action failed ({clip(why, 80)}))"
            if not self.forwarded:
                self.forward()
                try:
                    return press()
                except (uia.Refused, uia.Missed):
                    raise
                except Exception as e:
                    why = uia.reason(e)
            if self.changes(start, self.snapshot()):
                # The action went through though it answered with an error: a click now would press twice.
                return f" (pressed once; it answered {quote(clip(why, 80))}, and the window changed)"
            return click(behind=False) + f", once its own action failed ({clip(why, 80)})"
        # A control that unfolds, or whose name ends in an ellipsis, opens a menu or a dialog: that is given
        # longer to show (the wait ends as soon as it does).
        opens = "expand" in n.patterns or n.name.rstrip().endswith(("...", "…"))
        line = self.act("press", ident, body, wait=OPENS_S if opens else PRESS_S)
        if "expand" in n.patterns and line.endswith("no change yet") and str(
                n.el.GetCurrentPropertyValue(A.ExpandCollapsePattern.ExpandCollapseStateProperty)) == "Collapsed":
            # Pressed, and what it should unfold did not show: unfolded by its own pattern.
            return self.expand(ident, True)
        return line

    def _flip(self, n: uia.Node) -> str:
        """Toggle `n` and wait for its state to change, SETTLE_S at most; its state then ("On", "Off", ...)."""
        A = uia.automation()

        def state() -> str:
            return str(n.el.GetCurrentPropertyValue(A.TogglePattern.ToggleStateProperty))
        was = state()
        n.el.GetCurrentPattern(A.TogglePattern.Pattern).Toggle()
        end = time.monotonic() + uia.SETTLE_S
        try:
            while state() == was and time.monotonic() < end:
                time.sleep(uia.POLL_S)
            return state()
        except Exception as e:
            # The toggle went through and its menu closed with it (a ribbon's box): there is nothing left to read.
            if gone(e):
                return "gone"
            raise

    def toggle(self, ident: int, on: bool | None = None) -> str:
        """Flip a tick box, or with `on` bring it to that state (nothing is pressed when it is there already);
        the state is read back."""
        ident = self.live(ident)
        n = self.node(ident)
        A = uia.automation()

        def body() -> str:
            if "toggle" not in n.patterns:
                raise uia.Refused(f"[failed] {self.describe(ident)} is not a tick box or a switch")
            want = None if on is None else "On" if on else "Off"
            if str(n.el.GetCurrentPropertyValue(A.TogglePattern.ToggleStateProperty)) == want:
                return f" (it was already {'checked' if on else 'unchecked'}; nothing pressed)"
            now = self._flip(n)
            if now == "gone":
                return CLOSED
            if want is not None and now != want:
                raise uia.Refused(f"[failed] {self.describe(ident)} did not become {'checked' if on else 'unchecked'}")
            return f", read back and it is {'checked' if now == 'On' else 'unchecked'}"
        return self.act("toggle", ident, body, wait=0)

    def select(self, ident: int, option: str = "") -> str:
        """Select an item; for a list or a combo box, the item named `option` under it (also one scrolled out
        of view). The selection is read back."""
        ident = self.live(ident)
        n = self.node(ident)
        A = uia.automation()

        def picked(el) -> bool:
            end = time.monotonic() + uia.SETTLE_S
            while time.monotonic() < end:
                if el.GetCurrentPropertyValue(A.SelectionItemPattern.IsSelectedProperty):
                    return True
                time.sleep(uia.POLL_S)
            return False

        def body() -> str:
            if not option:
                if "select" not in n.patterns:
                    raise uia.Refused(f"[failed] {self.describe(ident)} is not an item that can be selected; for a "
                                      f"list or a combobox give the item's name as \"option\"")
                n.el.GetCurrentPattern(A.SelectionItemPattern.Pattern).Select()
                if not picked(n.el):
                    raise uia.Refused(f"[failed] {self.describe(ident)} does not show as selected")
                return ", read back and it is selected"
            if "expand" in n.patterns:
                n.el.GetCurrentPattern(A.ExpandCollapsePattern.Pattern).Expand()
                time.sleep(0.2)
            items = n.el.FindAll(A.TreeScope.Descendants, A.PropertyCondition(
                A.AutomationElement.IsSelectionItemPatternAvailableProperty, True))
            want = uia.norm(option).lower()
            hits = [it for it in items if uia.norm(it.Current.Name).lower() == want] or [
                it for it in items if uia.norm(it.Current.Name).lower().startswith(want)] or self._unmade(n, option)
            if len(hits) != 1:
                names = " | ".join(uia.norm(it.Current.Name) for it in list(items)[:30])
                raise uia.Refused(f"[failed] {'several' if hits else 'no'} options match {option!r}. Options: {names}")
            hits[0].GetCurrentPattern(A.SelectionItemPattern.Pattern).Select()
            chosen = picked(hits[0])
            if "expand" in n.patterns:
                with contextlib.suppress(Exception):
                    n.el.GetCurrentPattern(A.ExpandCollapsePattern.Pattern).Collapse()
            if not chosen:
                raise uia.Refused(f"[failed] {quote(uia.norm(hits[0].Current.Name))} does not show as selected in "
                                  f"{self.describe(ident)}")
            return f" = {quote(uia.norm(hits[0].Current.Name))}, read back and it is selected"
        return self.act("select", ident, body, wait=0)

    @staticmethod
    def _unmade(n: uia.Node, option: str) -> list:
        """The item named `option` of a virtualizing list that has no element for it yet, made one (Realize), as
        UI Automation's ItemContainerPattern and VirtualizedItemPattern are meant for; [] when there is none."""
        A = uia.automation()
        try:
            found = n.el.GetCurrentPattern(A.ItemContainerPattern.Pattern).FindItemByProperty(
                None, A.AutomationElement.NameProperty, option)
        except Exception:
            return []
        if found is None:
            return []
        with contextlib.suppress(Exception):
            found.GetCurrentPattern(A.VirtualizedItemPattern.Pattern).Realize()
        return [found]

    def expand(self, ident: int, open_: bool | None = None) -> str:
        ident = self.live(ident)
        n = self.node(ident)
        return self.act("expand" if open_ is not False else "collapse", ident, lambda: self._expand(n, open_))

    def _expand(self, n: uia.Node, open_: bool | None) -> str:
        A = uia.automation()
        p = n.el.GetCurrentPattern(A.ExpandCollapsePattern.Pattern)
        if open_ is None:
            open_ = str(p.Current.ExpandCollapseState) != "Expanded"
        (p.Expand if open_ else p.Collapse)()
        return " (opened)" if open_ else " (closed)"

    def scroll(self, ident: int | None = None, down: bool = True) -> str:
        """Scroll an element that scrolls, the nearest one above `ident`, or the window's biggest; the wheel
        over it when none offers the scroll pattern."""
        A = uia.automation()

        def body() -> str:
            target = None
            if ident is not None:
                n = self.node(ident)
                while n is not None and "scroll" not in n.patterns:
                    n = n.parent
                target = n
            if target is None:
                scrolling = [n for n in self.nodes.values() if "scroll" in n.patterns and n.top == self.hwnd]
                target = max(scrolling, key=lambda n: n.rect[2] * n.rect[3], default=None)
            if target is not None:
                p = target.el.GetCurrentPattern(A.ScrollPattern.Pattern)
                if p.Current.VerticallyScrollable:
                    p.ScrollVertical(A.ScrollAmount.LargeIncrement if down else A.ScrollAmount.LargeDecrement)
                    return (" down" if down else " up") + f" ({p.Current.VerticalScrollPercent:.0f}%)"
            if ident is not None:
                x, y = self.node(ident).center()
            else:
                left, top, right, bottom = win32.rect(self.hwnd)
                x, y = (left + right) // 2, (top + bottom) // 2
            if self.wheel_behind(x, y, -5 if down else 5):
                return (" down" if down else " up") + f" (wheel, {BEHIND})"
            self.forward()
            self.clear(x, y)
            win32.wheel_at(x, y, -5 if down else 5)
            return (" down" if down else " up") + " (wheel)"
        return self.act("scroll", ident, body, wait=0)

    def focus(self, ident: int) -> str:
        n = self.node(ident)
        return self.act("focus", ident, lambda: n.el.SetFocus() or "")

    def menu(self, ident: int) -> str:
        """Open the element's right-click menu as the keyboard does: selected and focused, then Shift+F10, or the
        Apps key when that opens nothing. The menu is read with the window from then on (`menus`)."""
        ident = self.live(ident)
        n = self.node(ident)
        A = uia.automation()

        def body() -> str:
            self.forward()
            if "select" in n.patterns and not n.el.GetCurrentPropertyValue(A.SelectionItemPattern.IsSelectedProperty):
                n.el.GetCurrentPattern(A.SelectionItemPattern.Pattern).Select()
            n.el.SetFocus()
            self.focused_ok(False)
            for keys in ([win32.VK["Shift"], win32.VK["F10"]], [win32.VK["Apps"]]):
                before = set(win32.top_windows())
                win32.chord(keys)
                popup = self._popup(before)
                if popup:
                    self.menus[popup] = n
                    return " (its menu opened)"
            raise uia.Refused(f"[failed] {self.describe(ident)} opened no menu; nothing else was done")
        return self.act("menu", ident, body, wait=OPENS_S)

    def _popup(self, before: set[int]) -> int:
        """A menu or pop-up of the program that came up after `before`, waited for OPENS_S at most, or 0."""
        end = time.monotonic() + OPENS_S
        while time.monotonic() < end:
            for h in win32.top_windows():
                if h not in before and win32.pid_of(h) in self.pids and win32.shown(h) and (
                        win32.class_of(h) == "#32768" or win32.popup(h)):
                    return h
            time.sleep(uia.POLL_S)
        return 0

    def double(self, ident: int) -> str:
        """A real double click at the element's clickable point, once it is in front and nothing covers it there."""
        ident = self.live(ident)
        n = self.node(ident)

        def body() -> str:
            if self.click_behind(*self.spot(n), double=True):
                return f" (double-clicked {BEHIND})"
            self.forward()
            x, y = self._point(n)
            win32.click_at(x, y, double=True)
            return f" (double-clicked at {x},{y})"
        return self.act("double", ident, body, wait=OPENS_S)

    def key(self, keys: str, ident: int | None = None, to: int = 0) -> str:
        """One keystroke with its modifiers, e.g. "Enter", "Ctrl+A", "Shift+Tab", "F2", "Ctrl+Shift+S": where the
        focus is, or with `ident` in that control, the focus put there first (by a real click on it when it takes
        none from UI Automation). `to`: the window `aim` judged it to be posted to, the window left where it stands; where
        that no longer holds, nothing is pressed, and where Windows takes no posted key there, it goes by the keyboard."""
        vks = uia.parse_key(keys, self.hwnd)
        n = self.node(ident) if ident is not None else None

        def body() -> str:
            if to:
                landed = n if n is not None else self._control_of(to)
                if landed is None or (self._focus_behind(n) if n is not None else win32.focus_in(self.hwnd)) != to:
                    raise uia.Refused("[changed] where the key goes changed since it was judged; nothing was pressed. Look "
                                      "again")
                if landed.secret:
                    raise uia.Refused("[refused] the focus is in a password field: that is for the person to type")
                if win32.post_keys(to, vks):
                    return f" {keys} ({BEHIND})"
            self.forward()
            how = self._focus(n) if n is not None else ""
            self.focused_ok(False)
            if to and n is None and self.focused() is not landed:
                raise uia.Refused("[changed] the window took no key where it stands, and in front its focus is elsewhere; "
                                  "nothing was pressed. Look again")
            win32.chord(vks)
            return f" {keys}{how}"
        return self.act("key", ident, body)

    def drag(self, ident: int, to: Callable[[], tuple[int, int]], onto: str) -> str:
        """The control dragged with the left button from its clickable point to the screen point `to()` gives, past the
        system's drag distance first and over the target before the drop, once it is in front and nothing covers it."""
        ident = self.live(ident)
        n = self.node(ident)

        def body() -> str:
            self.forward()
            x, y = self._point(n)
            # Read once this window is in front: a target it now covers is missed, not dropped on through it.
            tx, ty = to()
            self.clear(tx, ty)
            win32.drag([(x, y), (x + 8, y + 8), (tx - 4, ty - 4), (tx, ty)])
            return f" onto {onto} (from {x},{y} to {tx},{ty})"
        return self.act("drag", ident, body, wait=OPENS_S)

    def wait(self, seconds: float, until: str = "") -> str:
        """Wait for the program: until it shows the words `until`, or until anything in it changes, `seconds`
        at most."""
        seconds = min(max(float(seconds), 0.2), 8.0)  # [own choice]
        if not until:
            return self.act("wait", None, lambda: f" up to {seconds:g}s", wait=seconds)
        want = uia.norm(until).lower()

        def body() -> str:
            end = time.monotonic() + seconds
            while not self.halted():
                if want in self.look().lower():
                    return f" until it shows {quote(clip(until, 40))}: it does"
                if time.monotonic() >= end:
                    break
                time.sleep(0.3)
            raise uia.Refused(f"[failed] waited {seconds:g}s and the window does not show {quote(clip(until, 40))}")
        return self.act("wait", None, body, wait=0)

    def select_text(self, ident: int, words: str, before: str = "", after: str = "") -> str:
        """`words` selected where the field or document holds them, at the one place with `before` right ahead of them and
        `after` right behind, as dsh's selectText finds it, through UI Automation's COM side, which takes no front; the
        selection read back. Typing next replaces them, and a key acts on them."""
        ident = self.live(ident)
        n = self.node(ident)

        def body() -> str:
            if n.secret:
                raise uia.Refused(f"[refused] {self.describe(ident)} is a password field: its text is never read or selected")
            if "text" not in n.patterns:
                raise uia.Refused(f"[failed] {self.describe(ident)} offers no way to select part of its text; nothing was "
                                  f"selected. Set its whole text instead")
            at = access.place_of(self.plain(ident), words, before, after)
            if at is None or not access.mark_text(access.found(n.top, list(n.el.GetRuntimeId())), words, before, after):
                raise uia.Refused(f"[failed] {self.describe(ident)} does not hold {quote(clip(words, 60))}"
                                  f"{' with that text around it' if before or after else ''}; nothing was selected. Look "
                                  f"again and give the words exactly as it shows them")
            self.chosen = (ident, at, words)
            return f" {quote(clip(words, 60))}, read back and it is selected"
        return self.act("select_text", ident, body, wait=0)

    # --- writing into a field (writing.py)

    def set_value(self, ident: int, text: str, append: bool = False) -> str:
        return writing.set_value(self, ident, text, append)

    def type(self, ident: int | None, text: str) -> str:
        return writing.type_into(self, ident, text)

    def paste(self, ident: int | None, text: str) -> str:
        return writing.paste_into(self, ident, text)
