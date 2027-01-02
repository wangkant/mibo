"""One task in another program, asked for by the person in chat: the never list,
the look, every action through the gate, the question in the chat for what
has an effect outside, the pill on the screen, the stop and the log, put together.

In the app's process, `ask(card)` returns the person's typed answer or None; nothing the model sends is consent."""
from __future__ import annotations

import asyncio
import difflib
import os
import re
import secrets
import time
from collections.abc import Callable
from pathlib import Path

from mibo import guards
from mibo.cues.layer import Layer
from mibo.desk import gate, names
from mibo.desk import grants as g
from mibo.desk.kind import Kinds
from mibo.desk.outside import (
    ITEMS,
    LEAVE_KEYS,
    SAID_MAX,
    Folders,
    Outward,
    address_bar,
    composer,
    is_folder,
    on_disk,
    prompt_result,
    renamed,
    thumbnail,
)
from mibo.desk.strip import Strip
from mibo.desk.surface import WindowSurface
from mibo.desk.view import View
from mibo.safety import acting
from mibo.safety.acting import Modes
from mibo.safety.cardwait import RULE, WAIT_S
from mibo.see import act as see_act
from mibo.see import capture, profile, remote
from mibo.see.act import _point_type
from mibo.system import keynames, uia, win32
from mibo.text import i18n
from mibo.text.pagewords import clip, quote

# The ways to press a control, and the state "check" and "uncheck" bring a tick box to.
PRESSES = {"invoke", "click", "press", "toggle", "check", "uncheck", "select", "expand", "collapse"}
TICKS = {"check": True, "uncheck": False}
# What a view tier does (Claude's computer use: "See the app in screenshots"; UI Automation reads what is scrolled
# out of sight), and what read only does besides (safety/acting.py: it looks, reads and scrolls).
VIEWS = {"look", "wait", "switch"}
READS = VIEWS | {"scroll", "focus"}
# What a click tier does not do (Claude's: "Click and scroll, but not type or use keyboard shortcuts"; its click tier
# also blocks right-click, whose menu holds Paste, and drag and drop). "drag" is an act by picture (see/act.py).
NOT_CLICKS = {"set", "type", "append", "paste", "key", "menu", "drag"}
# A change that ends a reply's run of actions: what comes after was planned on a window that is no longer so.
MOVED = ("a window opened", "a window closed", "the window closed")
EDITING = "the name is still being edited, the file is not renamed yet: the key Enter renames it"
# In an action's line: the program's own state was read after it and agrees with what was asked; and a part of it
# that says the state does not agree yet.
PROVED = ("read back", "looked again: the field is empty", "now shows as", "no longer show", "are in ")
UNPROVEN = "look before saying"


# The guardrails (guards/local.py) whose refusal a reason under desk.never is, for the tool record.
REFUSED_BY = {"money": "local.desk_money", "agents": "local.desk_agent", "installers": "local.desk_installer",
              "unread": "local.desk_unread"}


def brief(a: dict) -> str:
    return " ".join(str(v)[:40] for v in (a.get("do"), a.get("name") or a.get("id") or a.get("key") or "") if v)


def find(v, a: dict):
    """The id of the control an action means. It is named by the name the look printed, by its id, or
    both: both must be one line of the look, a name must be one control's, and anything else is refused
    with what the look does hold, so nothing is pressed on a guess."""
    ident = a.get("id")
    if isinstance(ident, str) and ident.isdigit():
        ident = int(ident)
    if isinstance(ident, str):
        return ident
    name = " ".join(str(a.get("name") or "").split())
    role = str(a.get("role") or "").lower()

    def same(n) -> bool:
        return " ".join(n.name.split()).lower() == name.lower()

    def shown(i: int) -> str:
        return v.describe(i) + (f" in {quote(clip(v.nodes[i].where, 30))}" if v.nodes[i].where else "")
    if isinstance(ident, int) and ident in v.nodes:
        # A control with no name is meant by its id: whatever words come with it can only describe it.
        if not name or same(v.nodes[ident]) or not v.nodes[ident].name:
            return ident
        others = [i for i, n in v.nodes.items() if same(n)]
        raise uia.Refused(
            f"[failed] {v.describe(ident)} is not named {quote(clip(name, 40))}"
            + (f"; that name is on {', '.join(shown(i) for i in others[:3])}" if others else
               "; no control of the look has that name")
            + ". Nothing was done: give the name and the number in brackets of one line of the look")
    if not name:
        if ident is not None:
            raise uia.Refused(f"[failed] [{ident}] is not in the latest look; nothing was done")
        return None
    hits = [i for i, n in v.nodes.items() if same(n)]
    hits = [i for i in hits if v.nodes[i].role == role] or hits
    hits = [i for i in hits if v.nodes[i].role in uia.CONTROLS] or hits
    if len(hits) > 1 and a.get("do") in ("set", "append", "type"):
        # Text goes into the field of that name, when one field and something else share it.
        hits = [i for i in hits if v.nodes[i].role in ("textbox", "document")] or hits
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise uia.Refused(f"[failed] {len(hits)} controls are named {quote(clip(name, 40))}: "
                          f"{', '.join(shown(i) for i in hits[:6])}. Nothing was done: name the one meant by its number "
                          f"in brackets")
    if any(" ".join(w.split()).lower() == name.lower() for words in v.words.values() for w in words):
        raise uia.Refused(f"[failed] {quote(clip(name, 40))} is text the window shows, not a control: there is "
                          "nothing to press or fill there. It is what the window shows now: when it is what you "
                          "meant to open, that is open; go on with the task")
    control_names = sorted({n.name for n in v.nodes.values() if n.name})
    near = [n for n in control_names if name.lower() in n.lower() or n.lower() in name.lower()][:3] or \
        difflib.get_close_matches(name, control_names, 3, 0.6)
    raise uia.Refused(f"[failed] no control is named {quote(clip(name, 40))} in the latest look"
                      + (f" (nearest: {', '.join(quote(clip(n, 40)) for n in near)})" if near else "")
                      + "; nothing was done. Use a name exactly as the look prints it"
                      + (". These controls have no name and may be it, by how they look and where they are: "
                         + "; ".join(v.unnamed[:4]) + "; name one by its number in brackets" if v.unnamed else ""))


def unhonoured(step: dict) -> str:
    """Why a window cannot do a step as asked, in act's own terms, or "": a part of a step is refused, never dropped."""
    do, ref, text = step.get("do"), step.get("ref"), str(step.get("text") or "")
    if do == "click" and (step.get("x") is not None or step.get("y") is not None):
        alone = f"; to press [{ref}] itself, give its ref alone" if ref is not None else ""
        return (f"[failed] click at a point: a program's window is clicked by the ref of a control of your latest "
                f"look, not by x and y, so nothing was clicked{alone}")
    if do == "click" and ref is None and not text:
        return "[failed] click: give the ref of a control of your latest look, or the words it shows; nothing was clicked"
    if do == "select_option" and ref is None:
        return "[failed] select_option: give the ref of the list or the box the option is in; nothing was chosen"
    if do == "scroll_to" and ref is None and text:
        return ("[failed] scroll_to words: a program's window scrolls the part whose ref is given, or the whole window "
                "with no ref; an item of a list that is out of sight is selected by its name as \"option\" with the "
                "list's ref; nothing was scrolled")
    if do == "drag" and (ref is None or not isinstance(step.get("to"), int) or any(
            step.get(k) is not None for k in ("x", "y", "to_x", "to_y", "route"))):
        return ("[failed] drag: a program's window drags the control of one ref onto the control of another (ref and "
                "to), not by points, so nothing was dragged")
    if do == "wait_for" and (step.get("gone") or not text):
        return ("[failed] wait_for: a program's window is waited on until the words in text show, not until words "
                "go; nothing was waited for")
    return ""


# A step of the reply model's act as an action of a window (engine/surface.py ACT): what a window has no such act for is told.
def as_actions(steps: list[dict]) -> tuple[list[dict], str]:
    """(the steps as actions of `Hands.act`, the line for the first that a window has none for, and what comes after it)."""
    out: list[dict] = []
    for step in steps:
        do, ref, text = step.get("do"), step.get("ref"), str(step.get("text") or "")
        why = unhonoured(step)
        if why:
            return out, f"{why}. What came after it was not done"
        named = {"id": ref} if ref is not None else {"name": text} if text and do == "click" else {}
        if do == "click":
            out.append({"do": "double" if step.get("double") else "menu" if step.get("right") else "press", **named})
        elif do == "type":
            # With no ref, keys go in at the caret of the focused field, which adds to it as add asks.
            out.append({"do": "append" if step.get("add") and ref is not None else "set" if ref is not None else "type",
                        **named, "text": text})
            if step.get("submit") is True:
                out.append({"do": "key", "key": "Enter", **named})
        elif do == "select_option":
            out += [{"do": "select", **named, "option": str(value)} for value in step.get("values") or []]
        elif do == "key":
            try:
                out.append({"do": "key", "key": keynames.name(str(step.get("keys") or "")), **named})
            except keynames.Unknown as e:
                return out, f"{e}. What came after it was not done"
        elif do == "scroll_to":
            out.append({"do": "scroll", **named, "direction": "up" if step.get("up") is True else "down"})
        elif do == "wait_for":
            out.append({"do": "wait", "until": text, "seconds": 8})
        elif do == "drag":
            out.append({"do": "drag", "id": ref, "to": step["to"]})
        else:
            return out, (f"[failed] {do}: a program's window has no such step; click, type, select_option, key, drag, "
                         "scroll_to and wait_for work there, by the refs of your latest look. What came after it was not done")
    return out, ""


class Hands:
    def __init__(self, desktop: Path, *, ask: Callable[[dict], dict | None], lang: str, who: str = "Mibo",
                 review: Callable[[dict], object] | None = None, kinds: Kinds | None = None, went: Callable[[], None] = lambda: None,
                 asks: Callable[[], bool] = lambda: False, pill=None, on: Callable[[], bool] = lambda: True,
                 writes: Callable[[], bool] = lambda: False):
        self.grants = g.Grants(desktop)
        # What kind each program is (kind.py); with no model to read it, only what code knows is operated.
        self.kinds = kinds if kinds is not None else Kinds(desktop)
        self.modes = Modes(desktop)
        # The readers are looked up on each call: they are where a stand-in for UI Automation replaces them. `ask`
        # and `lang` are kept there only, so every card of the task goes through the same ones.
        self.outward = Outward(grants=self.grants, modes=self.modes, review=review, ask=ask, held=self.held, lang=lang,
                               said=lambda node: self._said(node), went=went,
                               came=lambda view, node, files: self.folders.came(view, node, files))
        self.folders = Folders(self.grants.desktop, said=lambda node: self._said(node),
                               selected=lambda node: self._selected(node), selected_in=lambda box: self._selected_in(box))
        # The windows where this task typed into a one-line field: their buttons may send it.
        self.typed_tops: set[int] = set()
        # Every field this task typed into (gate.field_of): Enter there may send it.
        self.typed_fields: set[tuple] = set()
        # After a save the person confirmed (Ctrl+S): the windows before it, so the Save dialog it opened is known; the
        # first such dialog once it shows.
        self.saving: tuple[set[int], int] | None = None
        self.who = who
        self.task = ""
        self.target = None
        self.target_id = 0
        self.view: View | None = None
        self.strip: Strip | None = None
        # Whether a question of the task waits, and the pill at the top of the screen the run is shown on (window/pill.py).
        self.asks, self.pill, self.on, self.writes = asks, pill, on, writes
        self.program: dict = {}
        # The windows of the task (at most three, panel.PARTS), two of one program too, and the one in use among them:
        # {"name", "key", "hwnd", "title"}, the program's name and key, the title as it was when it joined.
        self.parts: list[dict] = []
        self.in_use = 0
        self.sight = None
        self.sees = ""
        # The marks of its hand on the screen while it works in a program (cues).
        self.cues = Layer(lambda: (0, 0), self._on_program)

    def _on_program(self, hwnd: int) -> bool:
        """Whether the window at a point is one of the program in use, as the run last listed them."""
        return self.strip is not None and win32.top_of(hwnd) in self.strip.handles

    # --- the task

    def begin(self, task: str) -> dict:
        """Only from a task the person asked for in chat (Desk.begin, which turns it away while acting is off); never
        on a timer."""
        self.end("replaced", "")
        self.task = " ".join(str(task).split())[:300]
        self.typed_tops = set()
        self.typed_fields = set()
        self.saving = None
        self.outward.installs.clear()
        return {"status": "ok"}

    def held(self) -> str:
        if not self.task or self.modes.mode() == "off":
            return "stopped"
        if self.strip and self.strip.halted:
            return self.strip.halted
        return ""

    def step(self, n: int, note: str, reply: str = "") -> None:
        if self.strip:
            self.strip.say(note, reply)

    def end(self, status: str, note: str) -> None:
        self.cues.close()
        if self.strip:
            self.strip.close()
        if self.view and self.task:
            self._log("end", "", status, note[:200])
        self.strip = self.view = self.sight = None
        self.program = {}
        self.parts = []
        self.in_use = 0
        self.task = "" if status != "replaced" else self.task

    # --- the program

    def use(self, hwnd: int, sight: str = "") -> dict:
        """Attach to a program's window, unless the program is never operated. `sight` names the model when it
        takes pictures, else ""."""
        self.sees = sight
        if not self.task:
            return {"status": "stopped", "line": "[stopped] no task asked for in chat"}
        prog, refused = self._grant(hwnd)
        if refused:
            return refused
        self._attach(hwnd, prog)
        return {"status": "ok", "sight": bool(self.sees), "program": prog["name"], "line": f"[ok] using {prog['name']}"}

    def also(self, hwnd: int) -> dict:
        """Another window the task moves to (read in one, typed or pasted in another), of another program or of one in
        the task already, granted as `use` grants; the window in use stays, and the switch action goes to this one. A
        window in the task already stands for another window of its program, as two were asked for."""
        if not self.task:
            return {"status": "stopped", "line": "[stopped] no task asked for in chat"}
        if any(p["hwnd"] == hwnd for p in self.parts):
            other = self._another(hwnd)
            if not other:
                part = next(p for p in self.parts if p["hwnd"] == hwnd)
                return {"status": "ok", "program": part["name"], "line": f"[ok] {self._label(part)} is in this task "
                                                                         f"already, and no other window of it is open"}
            hwnd = other
        prog, refused = self._grant(hwnd)
        if refused:
            return refused
        self.parts.append({"name": prog["name"], "key": g.key_of(prog), "hwnd": hwnd, "title": win32.title_of(hwnd)})
        return {"status": "ok", "program": prog["name"], "line": f"[ok] {self._label(self.parts[-1])} is in this task too"}

    def _another(self, hwnd: int) -> int:
        """The front-most open window of `hwnd`'s program that is not in the task, or 0."""
        key = g.key_of(g.identify(g.program_pid(hwnd)))
        taken = {p["hwnd"] for p in self.parts}
        return next((w.hwnd for w in names.open_windows()
                     if w.hwnd not in taken and g.key_of(g.identify(g.program_pid(w.hwnd))) == key), 0)

    def _label(self, part: dict) -> str:
        """What the model calls a window of the task: its program's name, with the window's title while another window
        of that program is in the task too."""
        twin = any(p is not part and p["key"] == part["key"] for p in self.parts)
        shown = clip(part["title"], names.TITLE_SHOWN)
        return f"{part['name']} ({shown!r})" if twin and shown else part["name"]

    def _others(self) -> list[dict]:
        return [p for p in self.parts if p["hwnd"] != self.in_use]

    def _grant(self, hwnd: int) -> tuple[dict, dict | None]:
        """(the program of `hwnd`, None) when it may be used for the task, or ({}, the result that ends it): any
        program off the never lists, with no card to grant it."""
        prog = self._identify(hwnd)
        why, key, kind = g.sorted_out(prog, self.kinds, hwnd)
        if not why:
            # Cards, Settings and the log call it what Start does (File Explorer, not Windows Explorer).
            prog = {**prog, "name": names.start_name(prog["exe"]) or prog["name"], "kind": kind}
            word = self.grants.blocked_by(prog)
            if word:
                why = f"the person's rule never allows it ({word!r})"
        if why:
            if key in REFUSED_BY:
                guards.mark(REFUSED_BY[key], "refused")
            self.grants.log({"do": "use", "program": prog.get("name", ""), "exe": prog.get("exe", ""),
                             "status": "refused", "line": why})
            if Path(prog.get("exe", "")).name.lower() in g.PROMPT_EXE:
                asked = prompt_result()
                return {}, {**asked, "status": "refused", "line": f"[refused] {prog['name']} is never operated: "
                                                                  f"{why}. {asked['line'].removeprefix('[handover] ')}"}
            return {}, {"status": "refused", "line": f"[refused] {prog.get('name') or 'this program'} is never "
                                                     f"operated: {why}",
                        **({"why": {code: i18n.t(f"desk.never.{key}", code) for code in i18n.CODES}} if key else {})}
        if not kind and not self._unread_allowed(prog, hwnd):
            return {}, {"status": "declined", "line": f"[declined] what kind of program {prog['name']} is could not be "
                                                      f"read, and the person did not let it be operated; nothing was "
                                                      f"done"}
        return prog, None

    def _unread_allowed(self, prog: dict, hwnd: int) -> bool:
        """The lean set's question for a program whose kind nobody could read (design 3.4, L17): asked once, on its
        own, and its yes kept for this run of the app."""
        key = g.key_of(prog)
        if key in self.kinds.allowed:
            return True
        guards.mark("local.desk_unread", "asked")
        answer = self.outward.ask({"id": secrets.token_urlsafe(8), "type": "desk_action", "kind": "use",
                           "program": prog["name"], "exe": prog["exe"], "window": clip(win32.title_of(hwnd), 120),
                           "target": "", "text": "", "files": [], "task": self.task, "picture": "", "risk": RULE,
                           "why": "what kind of program it is could not be read, so it is asked before it is used"})
        if answer and answer.get("yes"):
            self.kinds.allowed.add(key)
            return True
        return False

    @staticmethod
    def _identify(hwnd: int) -> dict:
        """The program of `hwnd` (grants.identify), with the names Start gives the entries that run its file, which
        its kind is read with too (grants.never, Desk._pictures)."""
        prog = g.identify(g.drawn_pid(hwnd))
        return {**prog, "start": names.start_names(prog["exe"]) if prog["exe"] else ()}

    def _attach(self, hwnd: int, prog: dict) -> None:
        """The window this task's actions go to from now on, shown by the pill at the top of its screen."""
        if win32.minimized(hwnd):
            # A program kept minimised (a chat program most of the day) comes back to its place, not to the front.
            win32.restore(hwnd)
            end = time.monotonic() + 2
            while win32.minimized(hwnd) and time.monotonic() < end:
                time.sleep(0.05)
        pid = g.program_pid(hwnd)
        base = Path(prog["exe"]).name.lower()
        self.view = View(hwnd, pid, shared=base in g.SHARED, halted=self.held,
                         never=lambda h: g.window_never(base, h), busy=lambda: self.strip.busy(),
                         clear=lambda x, y: self.strip.clear(x, y))
        self.sight = None
        self.cues.clear()
        self.view.cues = self.cues
        self.watched(hwnd, self.view.windows)
        self.program = prog
        joined = next((p for p in self.parts if p["hwnd"] == hwnd), None)
        self.parts = [p for p in self.parts if p is not joined] + [{
            "name": prog["name"], "key": g.key_of(prog), "hwnd": hwnd,
            "title": joined["title"] if joined else win32.title_of(hwnd)}]
        self.in_use = hwnd
        self._log("use", "", "ok", "")

    def watched(self, hwnd: int = 0, windows: Callable[[], list[int]] = list) -> None:
        """The run stands on the pill and is stopped from there or by the keys, also before its window is open (`hwnd` 0)."""
        if self.strip:
            self.strip.use(hwnd, windows)
        else:
            self.strip = Strip(hwnd, self.pill, windows=windows, on_halt=self.cues.clear, asks=self.asks, on=self.on, writes=self.writes)

    def _switch(self, asked: str) -> dict:
        """The switch action: another window of the task becomes the one in use, named by its program or its title; a
        window gone is stood in for by another open window of its program that is not in the task."""
        others = self._others()
        listed = ", ".join(self._label(p) for p in others) or "none"

        def fit(p: dict) -> float:
            return max(names.score(asked, text) for text in (self._label(p), p["name"], p["title"], win32.title_of(p["hwnd"])))
        ranked = sorted(others, key=fit, reverse=True)
        if not ranked or fit(ranked[0]) < names.FOUND:
            return {"status": "failed", "line": f"[failed] {asked[:40]!r} is not another window of this task "
                                                f"(they are: {listed})"}
        part = ranked[0]
        if len(ranked) > 1 and fit(ranked[0]) - fit(ranked[1]) < names.CLOSE:
            return {"status": "failed", "line": f"[failed] {asked[:40]!r} could be more than one window of this task "
                                                f"(they are: {listed}); nothing was switched: name one as listed"}
        hwnd = part["hwnd"]
        gone = not (win32.alive(hwnd) and g.key_of(g.identify(g.program_pid(hwnd))) == part["key"])
        if gone:
            taken = {p["hwnd"] for p in self.parts}
            hwnd = next((w.hwnd for w in names.open_windows() if w.hwnd not in taken
                         and g.key_of(g.identify(g.program_pid(w.hwnd))) == part["key"]), 0)
        if not hwnd:
            return {"status": "failed", "line": f"[failed] no window of {part['name']} is open now"}
        prog = self._identify(hwnd)
        why, _key, kind = g.sorted_out(prog, self.kinds, hwnd)
        why = why or self.grants.blocked_by({**prog, "name": part["name"]})
        if why:
            return {"status": "refused", "line": f"[refused] that window of {part['name']} is never operated: {why}"}
        if gone:
            self.parts.remove(part)
        self._attach(hwnd, {**prog, "name": part["name"], "kind": kind})
        if gone:
            # Another document of the program, not the one the task named: said so, for the model to judge.
            was, now = (clip(t, names.TITLE_SHOWN) for t in (part["title"], self.parts[-1]["title"]))
            return {"status": "ok", "line": f"[ok] the window {was!r} has closed, so switch to another window of "
                                            f"{part['name']}, {now!r}: check it is the one the task needs before "
                                            f"acting in it"}
        return {"status": "ok", "line": f"[ok] switch to {self._label(self.parts[-1])}: its window is the one read and "
                                        f"acted in now"}

    # --- looking and acting

    def look(self) -> dict:
        why = self.held()
        if why and not (why == "paused" and self._resumed()):
            return {"status": self.held(), "line": f"[{self.held()}] {self.strip.why if self.strip else ''}".strip()}
        if not self.view:
            return {"status": "failed", "line": "[failed] no program in use: use one first"}
        if g.prompt_up():
            return prompt_result()
        try:
            state = self._read()
        except uia.Refused as e:
            return {"status": "failed", "line": str(e)}
        here = next((p for p in self.parts if p["hwnd"] == self.in_use), None)
        return {"status": "ok", "state": state, "controls": self.view.interactive,
                "program": self._label(here) if here else self.program["name"],
                "named": self.view.named, "drawn": self.view.drawn, "unnamed": self.view.unnamed,
                "others": [self._label(p) for p in self._others()]}

    def _read(self) -> str:
        """A look; once more when the program's elements went away under the read (a menu closing, a list
        drawn again). Nothing of it is given while a window shows the app's own or a protected folder."""
        try:
            state = self.view.look()
        except uia.Refused:
            raise
        except Exception:
            time.sleep(0.3)
            try:
                state = self.view.look()
            except uia.Refused:
                raise
            except Exception as e:
                raise uia.Refused(f"[failed] the window could not be read: {str(e).splitlines()[0][:120]}") from None
        barred = self.folders.barred(self.view)
        if barred:
            raise uia.Refused(barred)
        return state

    def picture(self) -> dict:
        barred = self.folders.barred(self.view)
        if barred:
            return {"status": "refused", "line": barred}
        jpeg, marks = self.view.picture()
        return {"status": "ok", "picture": jpeg, "marks": marks}

    def batch(self, actions: list[dict], look: bool = True) -> dict:
        """The actions of one reply, in order, each checked as it runs. The first that does not go through,
        or that opens or closes a window, ends them: what follows was planned on a window that is no longer
        so, and is reported as not done, one line each, never dropped in silence. Then one look, so the next
        reply starts from the window as it is; none when the caller says every action reads itself back and
        that turns out so."""
        results: list[dict] = []
        why = ""
        for a in actions:
            if why:
                results.append({"status": "skipped", "line": f"[not done] {brief(a)}: {why}"})
                continue
            r = self.act(a)
            if r["status"] == "paused" and self._resumed():
                r = {"status": "skipped", "line": f"[not done] {brief(a)}: {r['line']}; then the person "
                                                  f"let you go on: plan again from the window below"}
            elif r["status"] == "paused":
                # Stopped while paused, or no Continue in time.
                r = {**r, "status": self.strip.halted, "line": f"[{self.strip.halted}] {self.strip.why}"}
            results.append(r)
            if r["status"] != "ok":
                why = "the action before it did not go through"
            elif a.get("do") == "switch":
                why = "it was planned on the window before the switch"
            elif any(word in r["line"] for word in MOVED):
                if self.view.unfolded():
                    # A menu or a pop-up the press unfolded: read, and what follows goes on by the names it
                    # shows (each still checked against the window, and asked on a card where it must be).
                    try:
                        self._read()
                        continue
                    except uia.Refused:
                        pass
                why = "a window opened or closed before it"
        if not look and all(r.get("proved") for r in results):
            return {"status": "ok", "results": results}
        return {"status": "ok", "results": results, "look": self.look()}

    def _resumed(self) -> bool:
        """While the run is paused, wait for the person's Continue on the pill, or their rest where that is enough
        (strip.BY_ITSELF), as long as a card waits: True once it goes on, False once it was stopped."""
        end = time.monotonic() + WAIT_S
        while self.strip.halted == "paused" and time.monotonic() < end:
            time.sleep(0.1)
        return not self.strip.halted

    def act(self, action: dict) -> dict:
        """One action: {"status", "line"}, plus "kind" and "outside" for one the person confirmed, "target"
        (the control's kind and name) and "proved" when the program's own state was read back and agrees."""
        why = self.held()
        if why:
            return {"status": why, "line": f"[{why}] {self.strip.why if self.strip else ''}".strip()}
        if not self.view:
            return {"status": "failed", "line": "[failed] no program in use"}
        do = str(action.get("do") or "")
        if do == "key":
            # One spelling of the key from here on, so that every rule below reads "return" as Enter.
            try:
                action = {**action, "key": keynames.name(str(action.get("key") or ""))}
            except keynames.Unknown as e:
                return {"status": "refused" if str(e).startswith("[refused]") else "failed", "line": str(e), "proved": False}
        self.target = None
        limit = self._limit(do)
        if limit:
            self._log(do, "", "refused", limit, named=str(action.get("name") or "")[:80])
            return {"status": "failed", "line": limit, "proved": False}
        # Places.blocked holds in File Explorer and the file dialogs as it holds for every file tool and command.
        barred = "" if do in ("wait", "switch") else self.folders.barred(self.view, do, str(action.get("key") or ""))
        if barred:
            self._log(do, "", "refused", barred, named=str(action.get("name") or "")[:80])
            return {"status": "refused", "line": barred, "proved": False}
        if do not in ("wait", "switch") and g.prompt_up():
            # A key or a press now may land on Windows' question whether to run a file; before the window is read again,
            # as the question may show as a window of the program.
            self._log(do, "", "handover", "a run prompt shows", named=str(action.get("name") or "")[:80])
            return {**prompt_result(), "proved": False}
        if do not in ("look", "wait", "switch") and self.view.seen and self.view.moved():
            # A dialog that came up by itself, or a window that went: nothing is pressed or typed into a
            # window the model has not seen, and a key least of all (it would answer the dialog).
            try:
                self._read()
            except uia.Refused as e:
                return {"status": "failed", "line": str(e), "proved": False}
            line = ("[stale] a window of the program opened or closed since your look; nothing was done. The window "
                    "is read again below")
            self._log(do, "", "failed", line, named=str(action.get("name") or "")[:80])
            return {"status": "failed", "proved": False, "line": line}
        if self.strip:
            self.strip.own_until = time.monotonic() + 30
        try:
            result = self._act(do, action)
        except uia.Refused as e:
            line = str(e)
            status = line[1:line.index("]")] if line.startswith("[") and "]" in line else "refused"
            result = {"status": status if status in ("stopped", "paused", "handover") else (
                "refused" if status == "refused" else "failed"), "line": line}
        except (KeyError, ValueError, TypeError) as e:
            result = {"status": "failed", "line": f"[failed] {do}: {e}"}
        if result.get("status") == "ok" and result["line"].startswith("[failed]"):
            result["status"] = "failed"
        if result.get("status") == "ok" and do not in READS and g.prompt_up():
            asked = prompt_result()
            result = {**result, **asked, "line": f"{result['line']}; {asked['line']}"}
        if self.strip:
            self.strip.own_until = time.monotonic() + 0.3
        if self.target is not None:
            result["target"] = {"role": self.target.role, "name": self.target.name}
        result["proved"] = result.get("status") == "ok" and any(word in result["line"] for word in PROVED) and (
            EDITING not in result["line"]) and UNPROVEN not in result["line"]
        self._log(do, self.view.describe(self.target_id) if self.target is not None else str(action.get("key") or ""),
                  result["status"], result["line"][:300], result.get("kind", ""),
                  text=str(action.get("text") or "")[:200], named=str(action.get("name") or "")[:80])
        return result

    def _limit(self, do: str) -> str:
        """Why the program's tier or the person's mode keeps this action, or this act by picture, from being done (""
        when it may be): a view tier only looks; read only also scrolls and moves the focus; a click tier types
        nothing, presses no key, opens no right-click menu and drags nothing."""
        if do in VIEWS:
            return ""
        tier = self.grants.tier(self.program)
        if tier == "view" and do in READS and Path(self.program.get("exe", "")).name.lower() in g.READ_EXE:
            return ""
        why = f"{self.program['name']} is set to be looked at only" if tier == "view" else (
            "the person set other programs to read only" if self.modes.mode() == "read" and do not in READS else "")
        if why:
            # Without this the task gives up on what the reply does itself (desk/pagehands.py).
            page = "; a page in it is worked as a page (open it, then act on it), not as a program's window" if (
                Path(self.program.get("exe", "")).name.lower() in g.VIEW_EXE) else ""
            return f"[read-only] {do}: {why}, so nothing was done{page}; read it and tell them"
        if tier == "click" and do in NOT_CLICKS:
            return (f"[click-only] {do}: {self.program['name']} takes clicks and scrolling but no typing, keys, "
                    f"right-click menu or dragging (what is typed or pasted there can run as a command), so nothing "
                    f"was done; it is the person's to do")
        return ""

    def _act(self, do: str, a: dict) -> dict:
        v = self.view
        if do == "look":
            return {"status": "ok", "line": "[ok] look"}
        if do == "wait":
            return {"status": "ok", "line": v.wait(float(a.get("seconds") or 2), str(a.get("until") or "")[:80])}
        if do == "switch":
            return self._switch(" ".join(str(a.get("program") or a.get("name") or "").split()))
        # A key may name the field it is for: the focus is put there first.
        ident = find(v, a)
        if isinstance(ident, int):
            # The element is read again before anything is done with it: still the control the look printed.
            ident = v.live(ident)
            self.target, self.target_id = v.nodes[ident], ident
        if do == "scroll":
            return {"status": "ok", "line": v.scroll(ident, a.get("direction") != "up")}
        if do == "focus":
            return {"status": "ok", "line": v.focus(ident)}
        if do in ("menu", "double"):
            return self._open(do, ident)
        if do in PRESSES:
            return self._press(do, ident, str(a.get("option") or ""))
        if do in ("set", "type", "append", "paste"):
            return self._write(do, ident, str(a.get("text") or ""))
        if do == "key":
            return self._key(str(a.get("key") or ""), ident)
        if do == "drag":
            return self._drag(ident, a.get("to"))
        return {"status": "failed", "line": f"[failed] no action {do[:20]!r}"}

    def _control(self, do: str, ident) -> tuple[object, dict | None]:
        """(the node an action presses, None) when it names an enabled control, else (None, the result that ends
        it)."""
        if not isinstance(ident, int):
            return None, {"status": "failed", "line": f"[failed] {do}: name the control (its name or its number in brackets in the look)"}
        node = self.view.node(ident)
        if not node.enabled:
            return None, {"status": "failed", "line": f"[failed] {self.view.describe(ident)} is disabled"}
        return node, None

    def _open(self, do: str, ident) -> dict:
        """A double click, or a control's right-click menu."""
        v = self.view
        node, failed = self._control(do, ident)
        if failed:
            return failed
        reached = self.folders.reaches(v, self.program.get("exe", ""), do, node)
        if reached:
            return {"status": "refused", "line": reached}
        # A double click does what a press does (opens a file); a menu only unfolds, its items ask as presses.
        kind, why = self._press_kind(node, "invoke" if do == "double" else "menu")
        run = (lambda: v.double(ident)) if do == "double" else (lambda: v.menu(ident))
        if kind:
            return self.outward.confirm(v, self.program, self.task, kind, why, node, "",
                                        self.folders.files(v, node, kind), run)
        return {"status": "ok", "line": run()}

    def _press(self, do: str, ident, option: str) -> dict:
        """A press, a tick, a selection or an unfolding of a control, or a click at a point of the picture."""
        v = self.view
        if isinstance(ident, str):
            return self._grid_click(ident)
        node, failed = self._control(do, ident)
        if failed:
            return failed
        reached = self.folders.reaches(v, self.program.get("exe", ""), do, node)
        if reached:
            return {"status": "refused", "line": reached}
        kind, why = self._press_kind(node, "toggle" if do in TICKS else "invoke" if do == "press" else do,
                                     bool(option))
        run = {"invoke": lambda: v.invoke(ident), "click": lambda: v.invoke(ident), "press": lambda: v.invoke(ident),
               "toggle": lambda: v.toggle(ident), "check": lambda: v.toggle(ident, True),
               "uncheck": lambda: v.toggle(ident, False), "select": lambda: v.select(ident, option),
               "expand": lambda: v.expand(ident, True), "collapse": lambda: v.expand(ident, False)}[do]
        if kind:
            source = composer(v, node, self._said) if kind in ("send", "post", "submit") and not option else None
            return self.outward.confirm(v, self.program, self.task, kind, why, node, option or self._said(source),
                                        self.folders.files(v, node, kind), run, source, self._typed(node.top))
        return {"status": "ok", "line": run()}

    def _write(self, do: str, ident, text: str) -> dict:
        """Text set into, typed into or pasted into a field, or typed where the focus is."""
        v = self.view
        if do == "paste" and not text:
            return {"status": "failed", "line": "[failed] paste: give the text to put in"}
        node = v.node(ident) if ident is not None else v.focused()
        if node is None:
            return {"status": "failed", "line": "[failed] nothing has the focus to type into"}
        if ident is None and do not in ("type", "paste"):
            return {"status": "failed", "line": f"[failed] {do}: name the field (its name or its number in brackets in the look)"}
        unfit = self._unfit(node, ident, text)
        if unfit:
            return unfit
        run = {"set": lambda: v.set_value(ident, text), "append": lambda: v.set_value(ident, text, True),
               "type": lambda: v.type(ident, text), "paste": lambda: v.paste(ident, text)}[do]
        kind, why = gate.set_text(node, node.top == v.hwnd)
        if self.program.get("kind") == "agent":
            # Typing a request into another agent hands it a task (the lead's Q5): asked every time.
            guards.mark("local.desk_agent", "asked")
            kind, why = "grant", "typing into another agent's window hands it a task, which acts for them"
        if kind:
            files, check = self.folders.files(v, node, kind), None
            if kind == "file" and do == "set":
                item = node if node.role in ITEMS else node.parent
                typed, made, direct = self._renaming(item.name if item is not None and item.role in ITEMS else "",
                                                     files, text)
                if made:
                    why = "renames " + self._names(files[0], made) + self._taken(files[0], made)
                    run = self._disk_rename(files[0], made) if direct else (lambda: v.set_value(ident, typed))
                    check = renamed(files[0], made)
            return self.outward.confirm(v, self.program, self.task, kind, why, node, text, files, run, check=check)
        line = run()
        if line.startswith("[ok]"):
            self.typed_fields.add(gate.field_of(node))
        one_line = node.role == "textbox" and not (node.hwnd and win32.multiline(node.hwnd))
        if one_line and line.startswith("[ok]"):
            # A one-line field of a form: its window's buttons may now send what was typed.
            self.typed_tops.add(node.top)
        if node.role == "textbox" and gate.in_shell_view(node) and line.startswith("[ok]"):
            # A file's name being edited is not the file's name yet.
            line += "; " + EDITING
        return {"status": "ok", "line": line}

    def _unfit(self, node, ident, text: str) -> dict | None:
        """The result that refuses `text` for `node` before anything is written, or None when it may go in."""
        if node.secret:
            where = self.view.describe(ident) if ident is not None else "the focused field"
            return {"status": "refused", "line": f"[refused] {where} is a password field: it is for the person to type"}
        if any(ch < " " and ch not in "\r\n" for ch in text):
            return {"status": "failed", "line": "[failed] tabs and control characters are not typed (a Tab moves to "
                                                "another control); use the key action"}
        if "\n" in text and node.role == "textbox" and not (node.hwnd and win32.multiline(node.hwnd)):
            return {"status": "failed", "line": "[failed] a line break in a one-line field would press Enter; type the "
                                                "text, then the key Enter"}
        if address_bar(node, self.program.get("exe", "")) and not gate.address_ok(text):
            return {"status": "refused", "line": "[refused] File Explorer's address bar runs what is typed; only an "
                                                 "existing folder of this computer goes there (a network share: the "
                                                 "open tool)"}
        reached = self.folders.reaches(self.view, self.program.get("exe", ""), "set", node, text)
        return {"status": "refused", "line": reached} if reached else None

    def _key(self, keys: str, ident) -> dict:
        """One keystroke, judged where it lands: as the press of the button it presses, else by the gate's rules
        for keys."""
        v = self.view
        uia.parse_key(keys, v.hwnd)
        if isinstance(ident, str):
            return {"status": "failed", "line": f"[failed] key: {ident} is a point of the picture; name a field"}
        # A key lands where the program's own focus is once it is in front, or in the field it names: judge
        # it there, not on whatever another window has.
        v.forward()
        focused = v.node(ident) if ident is not None else v.focused()
        top = focused.top if focused else v.hwnd
        exe = self.program.get("exe", "")
        reached = "" if keys.replace(" ", "").lower() in LEAVE_KEYS else self.folders.reaches(v, exe, "key", focused)
        if reached:
            return {"status": "refused", "line": reached}
        hit = self._access_key(keys, focused, top)
        if hit is None and focused is not None and focused.top in v.menus and keys.lower() in ("enter", "space"):
            hit = focused
        if hit is not None:
            # A key that presses a button (Alt+D for &Delete, Enter on a menu item) is judged as that press.
            kind, why = self._press_kind(hit, "invoke")
            if kind:
                source = composer(v, hit, self._said) if kind in ("send", "post", "submit") else None
                return self.outward.confirm(v, self.program, self.task, kind, why, hit, self._said(source),
                                            self.folders.files(v, hit, kind), lambda: v.key(keys, ident), source,
                                            self._typed(hit.top))
        kind, why = gate.key(keys, focused, win32.title_of(top), top == v.hwnd)
        k = keys.replace(" ", "").lower()
        if not kind and k == "enter" and focused is not None and gate.field_of(focused) in self.typed_fields:
            # Many composers send on Enter, whatever their field is called: what this errand typed may leave.
            kind, why = "submit", "Enter in a field this errand typed into may send what it holds"
        elif not kind and self.program.get("kind") in ("money", "agent") and k not in gate.NAVIGATION:
            # A hotkey there may place an order or approve an agent's step: asked as that program's send.
            kind, why = "send", f"{keys} may act at once in a {self.program['kind']} program"
        if kind == "submit" and address_bar(focused, exe) and gate.address_ok(self._said(focused)):
            kind, why = "", "Enter in the address bar goes to an existing folder"
        if kind == "open" and focused is not None and is_folder(focused):
            kind, why = "", "Enter opens a folder in the same window"
        if k == "enter" and self.folders.in_dialog(v, top):
            kind, why = self._saving(top)
        run, check = (lambda: v.key(keys, ident)), None
        if kind == "file" and k == "enter" and gate.shell_edit(focused):
            said = self._said(focused)
            files = self.folders.files(v, focused, kind)
            item = focused.parent if focused.parent is not None and focused.parent.role in ITEMS else None
            typed, made, direct = self._renaming(item.name if item is not None else "", files, said)
            if made and os.path.normcase(made) == os.path.normcase(files[0]):
                kind, why = "", "Enter keeps the name the file has"
            elif made:
                why = "Enter renames " + self._names(files[0], made) + self._taken(files[0], made)
                run = self._disk_rename(files[0], made, lambda: v.key("Escape", ident)) if direct else (
                    self._rename_keyed(focused, typed, said, run))
                check = renamed(files[0], made)
        if kind:
            said = self._said(focused)
            # With the program not in front there is no focus to read: the items selected in its file view.
            files = self.folders.files(v, focused, kind) if focused is not None else self.folders.picked(v, v.hwnd)
            if kind == "file" and k == "ctrl+v" and focused is not None and gate.in_shell_view(focused):
                files, why, check = self._pasting(keys, top) or (files, why, None)
            saving = set(win32.top_windows()) if kind == "file" and k == "ctrl+s" else None
            done = self.outward.confirm(v, self.program, self.task, kind, why, focused, said, files, run,
                                        typed=self._typed(top), check=check)
            if saving is not None and done["status"] == "ok":
                self.saving = (saving, 0)
            return done
        line = v.key(keys, ident)
        if k in ("ctrl+c", "ctrl+x") and focused is not None and gate.in_shell_view(focused) and line.startswith("[ok]"):
            line += self._clipboard_said()
        return {"status": "ok", "line": line}

    @staticmethod
    def _renaming(shown: str, files: list[str], text: str) -> tuple[str, str, bool]:
        """(what goes into the name box, the path that makes, whether it is renamed on disk instead) for renaming the one
        file or folder `files` holds, shown in its view as `shown` ("" when not known), to `text`; "" for the path where
        no one is known. While the view hides a file's extension the shell keeps it after what is typed (b.txt becomes
        b.txt.txt): a name that ends in it is typed without it, one with no known type of its own keeps it, and one that
        names another known type is renamed on disk, as the person asked for that type."""
        # A name with a folder in it is no rename: the shell's name box refuses it, and it is never moved on disk here.
        if len(files) != 1 or not os.path.isabs(files[0]) or re.search(r"[\\/:]", text):
            return text, "", False
        folder, (stem, ext) = os.path.dirname(files[0]), os.path.splitext(os.path.basename(files[0]))
        hides = bool(ext) and os.path.isfile(files[0]) and (
            shown == stem if shown else win32.extensions_hidden() and win32.known_type(ext))
        if not hides:
            return text, os.path.join(folder, text), False
        named = os.path.splitext(text)[1]
        if named.lower() == ext.lower():
            return text[:-len(ext)], os.path.join(folder, text), False
        if named and win32.known_type(named):
            return text, os.path.join(folder, text), True
        return text, os.path.join(folder, text + ext), False

    @staticmethod
    def _disk_rename(old: str, new: str, first: Callable[[], str] | None = None) -> Callable[[], str]:
        """A rename the shell's name box cannot make, done on disk after `first` (Escape leaves the box unchanged)."""
        def run() -> str:
            if first is not None:
                first()
            try:
                os.rename(old, new)
            except OSError as e:
                return f"[failed] {quote(clip(old, 120))} was not renamed: {e.strerror or e}"
            return (f"[ok] renamed on disk to {quote(clip(os.path.basename(new), 80))}, as this window hides the extension "
                    f"and would keep it after a typed name")
        return run

    @staticmethod
    def _names(old: str, new: str) -> str:
        """A rename as a card says it, short enough to be read whole: both names, then the folder."""
        return f"{quote(os.path.basename(old))} to {quote(os.path.basename(new))} in {os.path.dirname(old)}"

    @staticmethod
    def _taken(old: str, new: str) -> str:
        return "; a file of that name is there already, and File Explorer asks what to do" if (
            os.path.normcase(old) != os.path.normcase(new) and os.path.lexists(new)) else ""

    def _rename_keyed(self, box, typed: str, said: str, key: Callable[[], str]) -> Callable[[], str]:
        """The Enter that renames, after the name box is given `typed` where it holds `said` with the hidden extension."""
        def run() -> str:
            if typed != said and box.hwnd:
                win32.edit_replace(box.hwnd, typed)
            return key()
        return run

    def _pasting(self, keys: str, top: int) -> tuple[list[str], str, Callable[[], str]] | None:
        """(the files a paste puts into the folder window `top` shows, why it is asked, its proof on disk) by the
        clipboard's own list of them (win32.clipboard_files), or None where it holds none or no folder shows."""
        try:
            copied, effect = win32.clipboard_files()
        except OSError:
            return None
        folder = next((f for f in self.folders._shown(top) if os.path.isabs(f)), "")
        if not copied or not folder:
            return None
        there = [f for f in copied if os.path.lexists(os.path.join(folder, os.path.basename(f)))]
        # The folder's whole path last: a card shows the start of a long reason.
        why = (f"{keys} {'moves' if effect == 'move' else 'copies'} {len(copied)} file(s) into "
               f"{quote(os.path.basename(folder))}"
               + (f"; {len(there)} of the same name are there already, and Windows asks whether to replace them"
                  if there else "") + f" ({folder})")
        return copied, why, lambda: on_disk(
            lambda: [f for f in copied if os.path.lexists(os.path.join(folder, os.path.basename(f)))], len(copied),
            f"are in {folder}")

    @staticmethod
    def _clipboard_said() -> str:
        try:
            copied, effect = win32.clipboard_files()
        except OSError:
            return ""
        if not copied:
            return "; the clipboard holds no files"
        return (f"; the clipboard holds {len(copied)} file(s) to {effect}: "
                + ", ".join(quote(clip(f, 80)) for f in copied[:5]) + (" ..." if len(copied) > 5 else ""))

    def _saving(self, top: int) -> tuple[str, str]:
        """(kind, why) of the Save or Open button of the file dialog `top`, or its Enter: asked once as the file its File
        name box names, saying when one is there already; free for a new file in the first Save dialog that came up after
        a save the person confirmed, which that save asked for."""
        path = self.folders.dialog_file(self.view, top)
        opened = self.saving is not None and top not in self.saving[0] and self.saving[1] in (0, top)
        if opened:
            self.saving = (self.saving[0], top)
        # With no folder read for it, a name is checked nowhere: asked, as which file it is is not known.
        if not os.path.isabs(path):
            return "file", "the dialog's button saves or opens the file its File name box names" + (
                f" ({clip(path, 80)})" if path else "")
        if os.path.lexists(path):
            return "file", (f"saves {path}, which replaces an existing file" if opened else
                            f"saves over or opens {path}, a file that is there already")
        if opened:
            self.saving = None
            return "", f"saves {path} as a new file, as the save the person confirmed asked"
        return "file", f"saves or opens {path}; no file is there by that name yet"

    def _drag(self, ident, to) -> dict:
        """A control dragged onto another, of this window or of another window of the task that may be operated fully: a
        file of a file view dropped on a folder is asked as the file moved or copied and looked for there on disk after;
        dropped anywhere else it starts or hands over the file, and is asked as opening it."""
        v = self.view
        node, failed = self._control("drag", ident)
        if failed:
            return failed
        if to in (None, ""):
            return {"status": "failed", "line": "[failed] drag: give \"to\", the name or the number in brackets of what it is "
                                                "dropped on; nothing was dragged"}
        where, target, onto_program = self._drop(to)
        # A drop is input to the program it lands on: one only looked at or clicked takes none (grants.TIERS).
        if onto_program is not self.program and self.grants.tier(onto_program) != "full":
            return {"status": "refused", "line": f"[refused] drag: {onto_program.get('name') or 'that program'} takes no "
                                                 f"drop, as it is set to be looked at or clicked only; nothing was dragged"}
        exe = self.program.get("exe", "")
        reached = self.folders.reaches(v, exe, "drag", node) or self.folders.reaches(where, exe, "press", target)
        if reached:
            return {"status": "refused", "line": reached}
        onto = f"{target.role} {quote(clip(target.name, 60))}"
        run = lambda: v.drag(ident, lambda: where._point(target), onto)  # noqa: E731
        if node.role in ITEMS and gate.in_shell_view(node):
            files = self.folders.placed(node.top, node)
            dest = (next(iter(self.folders.placed(target.top, target)), "") if target.role in ITEMS else next(
                (f for f in self.folders._shown(target.top) if os.path.isabs(f)), "")) if gate.in_shell_view(target) else ""
            dragged = ", ".join(quote(os.path.basename(f)) for f in files)
            if not os.path.isdir(dest):
                # Dropped on a program or a script, the shell starts it with the file; on another program's window, that
                # program opens, attaches or sends it.
                why = f"dropping {dragged} onto {onto} starts it with the file or hands the file to that program"
                return self.outward.confirm(v, self.program, self.task, "open", why, node, "",
                                            [*files, *([dest] if os.path.isabs(dest) else [])], run)
            check = None
            if all(os.path.isabs(f) for f in files):
                check = lambda: on_disk(  # noqa: E731
                    lambda: [f for f in files if os.path.lexists(os.path.join(dest, os.path.basename(f)))], len(files),
                    f"are in {dest}")
            why = f"dragging {dragged} onto {quote(os.path.basename(dest))} in {os.path.dirname(dest)} moves or copies it there"
            return self.outward.confirm(v, self.program, self.task, "file", why, node, "", files, run, check=check)
        kind, why = gate.press(node, node.top == v.hwnd, None, "click")
        kind, why = kind or "press", f"dragging {node.role} {quote(clip(node.name, 60))} onto {onto}: what a drop does " \
                                     f"there is not read from its structure"
        return self.outward.confirm(v, self.program, self.task, kind, why, node, "", [], run, typed=self._typed(node.top))

    def _drop(self, to) -> tuple[View, object, dict]:
        """(the look, the control, its program) a drag is dropped on: by its name or number in the latest look, else by its name in the
        other windows of the task, two of one program too, read now."""
        asked = {"id": to} if isinstance(to, int) or str(to).isdigit() else {"name": str(to)}
        others = [p for p in self._others() if win32.alive(p["hwnd"])]
        try:
            ident = find(self.view, asked)
        except uia.Refused:
            if "name" not in asked or not others:
                raise
        else:
            if not isinstance(ident, int):
                raise uia.Refused(f"[failed] {ident} is a point of the picture, not a control to drop on; nothing was dragged")
            return self.view, self.view.nodes[self.view.live(ident)], self.program
        for part in others:
            prog = self._identify(part["hwnd"])
            base = Path(prog["exe"]).name.lower()
            other = View(part["hwnd"], g.program_pid(part["hwnd"]), shared=base in g.SHARED, halted=self.held,
                         never=lambda h, base=base: g.window_never(base, h), busy=lambda: self.strip.busy(),
                         clear=lambda x, y: self.strip.clear(x, y))
            other.look()
            try:
                ident = find(other, asked)
            except uia.Refused:
                continue
            if isinstance(ident, int):
                return other, other.nodes[ident], {**prog, "name": part["name"]}
        raise uia.Refused(f"[failed] no control is named {quote(clip(str(to), 40))} in this window or in the other "
                          f"windows of the task; nothing was dragged")

    def _press_kind(self, node, do: str, option: bool = False) -> tuple[str, str]:
        """(kind, why) of pressing `node` as the gate judges it. An item of a menu opened on a file acts on that
        file: unless it only unfolds, it is asked as opening the file is, whatever its name, since which command
        opens or runs the file is not read from its words [own choice: the press on the file itself asks so]."""
        v = self.view
        if do in ("invoke", "click") and node.role == "button" and node.hwnd and node.auto in gate.OK_IDS and (
                self.folders.in_dialog(v, node.top)):
            return self._saving(node.top)
        kind, why = gate.press(node, node.top == v.hwnd, is_folder(node), do, node.top in self.typed_tops, option)
        origin = v.menus.get(node.top)
        if kind in ("", "press") and origin is not None and gate.in_shell_view(origin) and do not in (
                "expand", "collapse", "menu") and "expand" not in node.patterns:
            name = re.sub(r"\s*\(&?\w\)|&|\.\.\.|…", "", node.name).strip()
            made = self.folders.menu_kind(name)
            kind, why = (made, f"{name!r} in the menu of {origin.name!r} " + (
                "makes or copies files from it" if made == "file" else "hands it to the mail program to send")) if made else (
                "open", f"{name!r} in the menu of {origin.name!r} acts on the file: it may open or run it")
        return kind, why

    def _access_key(self, keys: str, focused, top: int):
        """The control of window `top` whose access key `keys` is: Alt+Y, or Y alone where the focus is not
        in a text field (a dialog takes it so)."""
        parts = [p.strip().lower() for p in keys.split("+")]
        if len(parts[-1]) != 1 or not parts[-1].isalnum() or parts[:-1] not in ([], ["alt"]):
            return None
        if not parts[:-1] and focused is not None and focused.role in ("textbox", "document"):
            return None
        want = f"alt+{parts[-1]}"
        A = uia.automation()
        for n in self.view.nodes.values():
            if n.top != top or n.role not in ("button", "menuitem", "checkbox", "radio", "link", "tab", "listitem"):
                continue
            try:
                held = str(n.el.GetCurrentPropertyValue(A.AutomationElement.AccessKeyProperty) or "")
            except Exception:
                continue
            if held.replace(" ", "").lower() == want:
                return n
        return None

    def _grid_click(self, ident: str) -> dict:
        """A point of the picture's grid: what UI Automation finds there decides as a press would."""
        v = self.view
        if ident not in v.grid:
            return {"status": "failed", "line": f"[failed] {ident} is not a point of the latest picture"}
        x, y = v.grid[ident]
        A = uia.automation()
        Point = _point_type()
        el = A.AutomationElement.FromPoint(Point(x, y))
        if el is None or el.Current.ProcessId not in v.pids:
            return {"status": "refused", "line": f"[refused] {ident} is not over this program's window"}
        node = uia.Node(el=el, role=uia.role_of(el.Current.ControlType), name=el.Current.Name, auto="",
                        cls=el.Current.ClassName, pid=el.Current.ProcessId, enabled=True, focused=False,
                        secret=el.Current.IsPassword, rect=(x, y, 0, 0), hwnd=0, patterns=[], readonly=False,
                        top=v.hwnd, parent=None, cells=[])
        kind, why = gate.press(node, True, None, "click")
        if kind:
            return self.outward.confirm(v, self.program, self.task, kind, why, node, "", [], lambda: v.invoke(ident),
                                        typed=self._typed(v.hwnd))
        return {"status": "ok", "line": v.invoke(ident)}

    # --- what UI Automation reads of a control, where a stand-in replaces it

    def _said(self, node) -> str:
        """What a field or document holds now (never a password field's), or ""."""
        A = uia.automation()
        if node is None or node.secret:
            return ""
        try:
            if node.el.GetCurrentPropertyValue(A.AutomationElement.IsValuePatternAvailableProperty):
                return str(node.el.GetCurrentPropertyValue(A.ValuePattern.ValueProperty) or "")[:SAID_MAX]
            if node.el.GetCurrentPropertyValue(A.AutomationElement.IsTextPatternAvailableProperty):
                return str(node.el.GetCurrentPattern(A.TextPattern.Pattern).DocumentRange.GetText(SAID_MAX))
        except Exception:
            return ""
        return ""

    def _typed(self, top: int) -> list[str]:
        """What each field of window `top` this task typed into holds now, "" for one that does not say."""
        return [self._said(n) for n in self.view.nodes.values()
                if self.typed_fields and n.top == top and gate.field_of(n) in self.typed_fields]

    @staticmethod
    def _selected(n) -> bool:
        A = uia.automation()
        return bool(n.el.GetCurrentPropertyValue(A.SelectionItemPattern.IsSelectedProperty))

    @staticmethod
    def _selected_in(box) -> list[str]:
        """The names of the items a list or tree says are selected (UIA SelectionPattern.GetSelection), which
        holds the rows scrolled out of view too."""
        A = uia.automation()
        if not box.el.GetCurrentPropertyValue(A.AutomationElement.IsSelectionPatternAvailableProperty):
            return []
        picked = box.el.GetCurrentPattern(A.SelectionPattern.Pattern).Current.GetSelection()
        return [uia.norm(it.Current.Name) for it in picked]

    def _dialog_file(self, top: int) -> str:
        """In a Save or Open dialog of the program in use: the file its File name box names."""
        return self.folders.dialog_file(self.view, top)

    # --- the log

    def _log(self, do: str, target: str, status: str, line: str, kind: str = "", text: str = "",
             named: str = "") -> None:
        """One row of the log: the control pressed, and beside it the name the model gave and the look it
        was read in, so a press that went astray can be traced."""
        self.grants.log({"program": self.program.get("name", ""), "exe": self.program.get("exe", ""),
                         "window": clip(win32.title_of(self.view.hwnd), 80) if self.view else "",
                         "do": do, "target": target, "kind": kind, "status": status,
                         **({"named": named, "look": self.view.serial} if named and self.view else {}),
                         **({"text": text} if text and do in ("set", "type", "append", "paste") else {}), "line": line})

    # --- by sight, where the window has no structure to read

    def see(self, op: str, fields: dict) -> dict:
        """One look or one action by picture (see/): only for a model measured to take pictures, which `use` was
        told, once the person allowed the window's pictures (panel.Desk). Its own cards ask before pointing where
        nothing is named."""
        why = self.held()
        if why and not (why == "paused" and self._resumed()):
            return {"status": self.held(), "line": f"[{self.held()}] {self.strip.why if self.strip else ''}".strip()}
        if not self.view or not self.sees:
            return {"status": "refused", "line": "[refused] this window is not worked by picture"}
        barred = self.folders.barred(self.view)
        if barred:
            return {"status": "refused", "line": barred}
        # An act by picture is held to the tier and the mode as any action is.
        limit = self._limit(str((fields.get("action") or {}).get("do") or "")) if op == "see_act" else ""
        if limit:
            self._log("see", "", "refused", limit)
            return {"status": "failed", "line": limit}
        if self.sight is None:
            self.sight = see_act.Sight(
                self._surface(), profile.profile(self.sees), task=self.task, lang=self.outward.lang, who=self.who,
                held=self.held, review=self._by_sight,
                ask=lambda card: self.outward.ask({"program": self.program["name"], "exe": self.program["exe"], **card}))
        result = asyncio.run(remote.serve(self.sight, op, fields))
        if result.get("status") == "paused" or (op == "see_look" and self.held() == "paused"):
            # The person used the computer: the run waits for them, as a batch does.
            if self._resumed():
                result = asyncio.run(remote.serve(self.sight, op, fields)) if op == "see_look" else {
                    "status": "failed", "line": f"[not done] {result.get('line', '')}; then the person let "
                                                f"you go on: look again before acting"}
            else:
                result = {**result, "status": self.held() or "paused", "line": f"[{self.held()}] {self.strip.why}"}
        if op == "see_act":
            self._log("see", str((fields.get("action") or {}).get("target") or "")[:80], str(result.get("status")),
                      str(result.get("line") or "")[:300])
        return result

    async def _by_sight(self, kind: str, action: dict):
        """The reviewer on an act by picture that acting.decide sends it, off the picture loop's thread; None when
        the kind is the person's (a delete, paying, an account) or nobody reviews."""
        review = self.outward.review
        if review is None or acting.decide(self.modes.mode(), kind, "programs") != "review":
            return None
        return await asyncio.to_thread(review, {"kind": kind, **action,
                                                     "where": f"{self.program['name']} — {action.get('where', '')}"})

    def _surface(self):
        """The window in use as picture mode captures and works it."""
        return WindowSurface(self.view.hwnd, self.view.pids, program=self.program["name"], idle=self.view.idle,
                             cues=self.cues, clear=self.view.clear)

    def sent_picture(self) -> str:
        """The picture a card about pictures shows: taken as the first one to the model service will be, by the same
        surface at the size the person's model gets it (password fields painted over), so the person sees what
        goes; "" when none may be taken now (another program covers the window)."""
        try:
            frame = asyncio.run(self._surface().capture(profile.profile(self.sees).long_edge))
        except capture.Refused:
            return ""
        return thumbnail(frame.image.copy(), 65)
