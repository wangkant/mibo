"""The app page's side of operating other programs: where a task's steps run, the questions wait, and Settings'
section in Privacy & security reads the pictures switch, the kept tiers, the never list and the log.

The character's turn runs in the service; its loop (operate.py) sends each step here (/api/programs/op). Here one
`Hands` does it on one worker thread (UI Automation, the input and the per-monitor scale belong to the thread
that started them). A step that needs the person's yes is said in the chat in the app's own words (the program,
the window, the control, the exact text or the files) and waits for their typed yes (cardwait.py), which only the
app's own page passes on, never the service and never the model's words. A step runs only while the person's own
chat turn is under way in the app: nothing for a turn nobody started, on a timer or in the background. The turn
stopped in the chat stops the run and closes the strip.

Which program a name means is found the way Start finds one (names.py): a window of it already open, the
front-most first, or else its entry in Start, opened for the task with no question; never a path from the model. No
name at all means the window that was in front before the person came to the app. A program the never list's
catalogue names is refused by its name before any window is looked for; any other by the kind its file is read as
(kind.py), before its entry is started when Start names its file, else once its window is found.

A window only a picture can work sends its pictures to the model service the person chose, as every word of the chat
goes there, with no question; the window of a program read as a password manager, a bank or payment program or a mail
client, or of one whose kind could not be read, and, whatever its kind, one holding a password field ask in the chat
first, and one kept out of captures is refused. The pictures allowed cover clicking by sight in that window for the
task, while typing and keys ask as any step does.
"""
from __future__ import annotations

import asyncio
import contextvars
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import url2pathname

from fastapi import Request
from fastapi.responses import JSONResponse

from .. import guards as guardrails
from .. import i18n
from ..cardwait import UNREAD, Card
from ..crossing import downloaded
from ..langs import normalize
from ..shell.pstables import EXE_INSTALL, EXE_NET, EXE_NEVER, INTERPRETERS, OPEN_RISKY
from ..shell.tool import NAME as SHELL_TOOL
from . import grants as g
from .kind import NEVER, Kinds, never_key
from .operate import UNANSWERED
from .tool import TASK_MAX

# [own choice] How long a program started from Start has to show its window.
LAUNCH_S = 15.0
# [own choice] Programs one task may move across (copy in one, paste in another).
PARTS = 3

# The launchers an installed program's shortcut starts it through (Zero Install's, Squirrel's Update.exe for
# Discord or Slack): their file names read as an installer's, so the entry is judged by its own name, and the window
# that comes up by its program's (Hands._grant).
LAUNCHERS = frozenset({"0install-win.exe", "0install.exe", "update.exe"})


def _error(code: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


def _has(key: str) -> bool:
    return i18n.t(key, "en") != key


def in_all(key: str, **values) -> dict[str, str]:
    """`key` in every language of the interface, for the page to show its own."""
    return {code: i18n.t(key, code, **values) for code in i18n.CODES}


# Why a program is never operated, as the model reads it (the catalog's desk.never is the person's), and a Never allow
# rule's refusal.
NEVER_EN = {
    "terminals": "Terminals and shells: commands are not typed for you",
    "system": "System and security settings, the registry, Task Manager, administrator prompts",
    "passwords": "Password managers and dialogs that ask for a password",
    "installers": "Installers, uninstallers and app stores",
    "money": "Banking, payment, trading and wallet programs",
    "agents": "Other AI agents, and this app's own permission screens",
    "listed": "This program is on the never list",
    "unread": ("What kind of program this is could not be determined, so it was not used. It is checked again the "
        "next time it is asked for."),
}
RULE_NEVER_EN = "your rule never allows “{what}”"


def never_named(program: str) -> str | None:
    """Why a program named so is never operated, as the key of its reason under desk.never, when the catalogue
    (grants.NEVER_EXE) names its executable, or None. A full path or a shortcut is judged by its file's name, not by
    the folders it sits in. What kind any other program is, is read from its file once it is found (kind.py)."""
    from .names import SEVERAL
    name = " ".join((Path(program).name if os.path.isabs(program) else program).lower().split())
    return next((g.NEVER_EXE[exe] for exe in (f"{os.path.splitext(part.strip())[0]}.exe"
                                              for part in SEVERAL.split(name)) if g.never_now(g.NEVER_EXE.get(exe, ""))),
                None)


def what_runs(app) -> tuple[list[str], str, str]:
    """What starting an entry of Start or the Desktop runs: the files (the entry itself, a shortcut's target, a .url's
    file, the files a shortcut gives its program that run or open in a program of their own), the command line when
    its program is an interpreter or a system tool given arguments, or Explorer handed an address, which is a
    command, not the program the person named ("" otherwise), and the web address a .url opens ("" otherwise). A
    file URL is read as Windows reads it (url2pathname); one naming another computer is that computer's share."""
    from . import win32
    files, args, web = [f for f in (app.file, app.target) if f], "", ""
    if app.file.lower().endswith(".url"):
        aim = re.search(r"^\s*URL\s*=\s*(.+?)\s*$", Path(app.file).read_text(encoding="utf-8", errors="replace"),
                        re.M | re.I)
        address = urlsplit(aim.group(1) if aim else "")
        if address.scheme.lower() == "file":
            host = "" if address.netloc.lower() in ("", "localhost") else "\\\\" + address.netloc
            files.append(host + url2pathname(address.path))
        elif address.scheme.lower() in ("http", "https"):
            web = address.geturl()
    elif app.file.lower().endswith(".lnk"):
        args = win32.link_arguments(app.file).strip()
        files += [w.strip('"') for w in re.findall(r'"[^"]+"|\S+', args)
                  if os.path.splitext(w.strip('"'))[1].lower() in OPEN_RISKY]
    base = Path(app.target).stem.lower()
    tool = base in INTERPRETERS or base in EXE_NEVER or base in EXE_INSTALL or base in EXE_NET or (
        base == "explorer" and re.search(r"://|url\.dll|^\s*\\\\", args, re.I))
    return files, f"{app.target} {args}" if tool and args else "", web


def said(action: dict, node, status: str, outside: bool, lang: str) -> str:
    """One step in the person's words, for the step log under the reply."""
    do = str(action.get("do") or "")
    text = str(action.get("text") or "")
    lines = text.count("\n") + 1 if text else 0
    count = (i18n.t("desk.count.lines", lang, count=lines) if lines > 1
             else i18n.t("desk.count.chars", lang, count=len(text)))
    name = (node.name if node is not None and node.name else (node.role if node is not None else "")) or str(
        action.get("program") or action.get("name") or "") or i18n.t("desk.caret", lang)
    if do == "scroll":
        name = i18n.t("desk.up" if action.get("direction") == "up" else "desk.down", lang)
    line = i18n.t(f"desk.do.{do}", lang, t=name[:40], n=count, k=str(action.get("key") or "")[:20]) if _has(
        f"desk.do.{do}") else do
    if do == "select" and action.get("option"):
        line = i18n.t("desk.option", lang, line=line, option=action["option"])
    state = "outside" if outside else status
    if _has(f"desk.status.{state}"):
        line = i18n.t("desk.withStatus", lang, step=line, status=i18n.t(f"desk.status.{state}", lang))
    return line


def worded(action: dict, result: dict) -> dict:
    """An action's result with the step in the person's words, for the step log under the reply."""
    target = result.get("target")
    node = SimpleNamespace(**target) if target else None
    result["said"] = {code: said(action, node, result.get("status", ""), bool(result.get("outside")), code)
                      for code in i18n.CODES}
    return result


def serve(hands, op: str, payload: dict) -> dict:
    """One op of the loop on the Hands, on the thread that owns them."""
    if op == "look":
        return hands.look()
    if op == "picture":
        return hands.picture()
    if op == "act":
        action = payload.get("action") or {}
        return worded(action, hands.act(action))
    if op == "batch":
        actions = [a for a in payload.get("actions") or [] if isinstance(a, dict)][:40]
        out = hands.batch(actions, payload.get("look") is not False)
        for action, result in zip(actions, out["results"]):
            worded(action, result)
        return out
    if op in ("see_look", "see_act"):
        return hands.see(op, payload)
    if op == "step":
        hands.step(int(payload.get("n") or 0), str(payload.get("note") or "")[:80])
        return {"status": "ok"}
    if op == "end":
        hands.end(str(payload.get("status") or "")[:20], str(payload.get("note") or "")[:200])
        return {"status": "ok"}
    raise ValueError("generic")


class Desk:
    """One task at a time: its Hands on the worker thread, the question waiting for the person, the turn it is for."""

    def __init__(self, app, workspace):
        self.app, self.workspace = app, workspace
        self.desktop = Path(workspace.home) / "runtime" / "desktop"
        self.grants = g.Grants(self.desktop)
        self.kinds = Kinds(self.desktop, self.kind_ask)
        self.worker = ThreadPoolExecutor(1, thread_name_prefix="desk")
        self.hands = None
        self.lang = i18n.lang(workspace.config())
        self.conversation = ""
        # The question waiting for the person, and the event loop it waits on (the worker thread asks through it).
        self.cards = Card(workspace, lambda: getattr(app.state, "window", None))
        self.loop: asyncio.AbstractEventLoop | None = None
        self.watch: asyncio.Task | None = None
        self.front = 0
        # The Hands of the task whose pictures the person allowed (the yes covers clicking by sight there).
        self.pictured = None
        # Windows looked at with no task (surface.py's look), each with Hands that only look, by window handle.
        self.peeks: dict[int, object] = {}
        # The reviewer's tally for cost-only readings (`review`).
        self.readings = None

    def who(self) -> str:
        return self.workspace.config().get("PERSONA_NAME", "").strip() or "Mibo"

    def service(self) -> str:
        """The model service pictures would go to, by its host name."""
        from urllib.parse import urlsplit
        return urlsplit(self.workspace.config().get("LLM_BASE_URL", "")).hostname or ""

    def fronted(self) -> None:
        """Told each time the window in front changes (quiet.py's watch of the system's own events): keeps the
        last one that is another program's, which is what the current window means once the person has come to the app
        to ask. The taskbar, Start and the window switcher pass in front on the way and are not it."""
        from .. import quiet
        front = quiet.front()
        base = Path(front["path"]).name.lower()
        if front["hwnd"] and front["pid"] != os.getpid() and base not in quiet._SHELL_EXES and not (
                base in g.SHARED and g.window_never(base, front["hwnd"])):
            self.front = front["hwnd"]

    def turn_on(self, conversation: str) -> bool:
        return self.cards.turn_on(conversation)

    async def kind_ask(self, system: str, messages: list[dict]) -> str:
        """The question of a program's kind (kind.py), on the reviewer's model call and settings (acting.reviewer)."""
        from .. import acting
        return await acting.reviewer(self.workspace)(system, messages)

    async def _on(self, fn, *args):
        self.loop = asyncio.get_running_loop()
        # In the context of the request it serves, as asyncio.to_thread runs one: the guardrail set (guards.now) too.
        return await asyncio.wrap_future(self.worker.submit(contextvars.copy_context().run, fn, *args))

    # --- the question, from the worker thread

    def ask(self, card: dict, conversation: str = "") -> dict | None:
        """Says `card` in the chat of `conversation` (the task's when "") and waits on the worker thread: {"yes": True}
        on the person's typed yes (or a yes earlier in the turn that reaches its kind), {"yes": False} on any other
        message, None when nobody answered, the turn ended or the strip halted the run."""
        from ..cardwait import risk_of
        what = in_all("desk.what", program=card.get("program") or "")
        # Sending a window's pictures out is its own risk; a step the reviewer looked at as the gate says
        # (cardwait.reviewed_risk); any other step as its kind is.
        risk = "send" if card.get("type") == "see_grant" else card.get("risk") or risk_of(str(card.get("kind") or ""))

        def halted() -> bool:
            return self.hands is not None and self.hands.strip is not None and self.hands.strip.halted
        return asyncio.run_coroutine_threadsafe(
            self.cards.ask(card, conversation or self.conversation, what, halted, yes={"yes": True}, no={"yes": False},
                           risk=risk),
            self.loop).result()

    # --- the steps

    async def begin(self, task: str, program: str, conversation: str, lang: str, sight: str = "",
                    also: tuple[str, ...] = ()) -> dict:
        """A task in `program`, and in the programs `also` names when it moves across them (read in one, written
        in another): each found, opened and granted as the first is, before anything is done."""
        from ..acting import Modes
        if Modes(self.desktop).mode() == "off":
            return {"status": "off"}
        if not self.turn_on(conversation):
            return {"status": "unwatched"}
        # The task's text is not searched for programs: a program it leads to is judged when its window is reached.
        for name in (program, *also):
            reason = never_named(name)
            if reason:
                self.grants.log({"do": "use", "program": name[:60], "status": "refused", "line": NEVER_EN[reason]})
                return {"status": "refused", "line": f"[refused] {name[:60]} is never operated: {NEVER_EN[reason]}",
                        "why": in_all(f"desk.never.{reason}")}
        if self.hands is not None:
            await self.end("replaced", "")
        self.conversation, self.lang = conversation, lang
        result = await self._on(self._begin, task, program, sight, also)
        if result.get("status") == "ok":
            self.watch = asyncio.create_task(self._watch())
        return result

    def _begin(self, task: str, program: str, sight: str = "", also: tuple[str, ...] = ()) -> dict:
        from .hands import Hands
        hands = Hands(self.desktop, ask=self.ask, who=self.who(), lang=self.lang, review=self.review, kinds=self.kinds)
        hands.begin(task)
        self.hands = hands
        result = self._window(program)
        if result.get("hwnd"):
            result = hands.use(result["hwnd"], sight=sight)
        for name in also if result["status"] == "ok" else ():
            found = self._window(name)
            more = hands.also(found["hwnd"]) if found.get("hwnd") else found
            if more["status"] != "ok":
                result = more
                break
        if result["status"] == "refused":
            result.setdefault("why", in_all("desk.never.listed"))
        if result["status"] != "ok":
            hands.end(result["status"], result["line"])
            self.hands = None
        return result

    def _window(self, program: str, conversation: str = "") -> dict:
        """The window a name means: {"hwnd"}, or the result that ends the task before it began."""
        from . import names, win32
        if not program:
            # None named (the tool says "Left out for the window in front"): the window in front of them.
            hwnd = win32.root_owner(self.front) if win32.shown(self.front) else 0
            if hwnd:
                # A dialog in front is read with the window it belongs to, when that one shows.
                return {"hwnd": hwnd if win32.shown(hwnd) else self.front}
            return {"status": "unfound", "line": "No other program's window was in front of them before the "
                                                 "app's own. Ask them which program they mean."}
        found = names.find(program)
        if found.hwnd:
            return {"hwnd": found.hwnd}
        if found.app:
            return self._launch(found.app, conversation)
        listed = ", ".join(found.names)
        # Only a left-out program means the window in front: a model that named it some other way learns it here.
        front = " If they meant the window in front of them, use the tool again with program left out."
        if found.several:
            return {"status": "unfound", "line": f"{program[:60]!r} could be any of: {listed}. Use the tool again "
                                                 f"with the full name of the one they mean, or ask them which.{front}"}
        return {"status": "unfound", "line": (
            f"No program called {program[:60]!r} is open, on the Desktop or in the Start menu of this computer"
            + (f". Open now: {listed}" if listed else "")
            + f". Start names programs in {win32.ui_language() or 'its own language'} here: when this one goes by "
              f"another name, use the tool again with that name; otherwise tell them it was not found.{front}")}

    def _launch(self, app, conversation: str = "") -> dict:
        """A program Start or the Desktop lists and no window shows, opened from its entry with no question when it is
        off the never lists: {"hwnd"}, or the result that ends the task. A shortcut to something that is not a
        program is opened at once, and that ends the task. What came from the web is refused in the full set and asked
        in the lean set (`_unread_start`), in `conversation` (the task's when "")."""
        from . import names, win32
        launcher = Path(app.target).name.lower() in LAUNCHERS
        reason = never_named(app.name) or (None if launcher else never_named(Path(app.target).name))
        word = "" if reason else self.grants.blocked_by({"name": app.name, "exe": app.target or ""})

        def refused(why: dict, told: str) -> dict:
            self.grants.log({"do": "use", "program": app.name, "exe": app.target, "status": "refused", "line": told})
            return {"status": "refused", "line": f"[refused] {app.name} is never operated: {told}", "why": why}
        if reason:
            return refused(in_all(f"desk.never.{reason}"), NEVER_EN[reason])
        if word:
            # A Never allow row of the person's (rules.py).
            return refused(in_all("setup_rules.never", what=word), i18n.filled(RULE_NEVER_EN, what=word))
        files, command, web = what_runs(app)
        if any(f.startswith(("\\\\", "//")) for f in files):
            # Another computer's share: what it holds is not this computer's to start.
            self.grants.log({"do": "use", "program": app.name, "exe": app.file or app.target, "status": "refused",
                             "line": "on another computer"})
            return {"status": "refused", "line": f"[refused] {app.name} starts a file on another computer, which is "
                                                 f"never started for them"}
        if web:
            # A link to a page: opened in the app's browser as any link is, never by Windows' shell.
            return {"status": "unfound", "line": f"{app.name} is a link to the page {web}, not a program. If it is "
                                                 f"what they asked for, open that address in the browser as any link."}
        came = [f for f in files if downloaded(f)]
        if came and guardrails.older("shell").unread_run():
            # Full set: what came from the web is never started by the character (crossing.py), whatever names it.
            self.grants.log({"do": "use", "program": app.name, "exe": app.file or app.target, "status": "refused",
                             "line": "downloaded from the web"})
            return {"status": "refused", "line": f"[refused] {app.name} starts what came from the web, which is never "
                                                 f"started for them; they open it themselves"}
        if command:
            # A shortcut that hands a command to an interpreter or a system tool is that command: judged as one.
            return {"status": "unfound", "line": f"{app.name} is a shortcut that runs a command, not a program to work "
                                                 f"in: {command[:300]}. If running it is what they asked for, run it "
                                                 f"with {SHELL_TOOL}, where it is judged as any command."}
        if came:
            declined = self._unread_start(app, came, conversation)
            if declined:
                return declined
        if app.file and not app.target.lower().endswith(".exe"):
            # A shortcut to a script, a folder or a page, which the person named: opened as a double-click on it
            # opens it, and it has no window of its own to work in.
            win32.open_file(app.file)
            self.grants.log({"do": "open", "program": app.name, "exe": app.file, "status": "ok",
                             "line": "opened the shortcut"})
            return {"status": "done", "line": f"[done] opened {app.name} ({app.file}), which starts "
                                              f"{app.target or 'what the shortcut names'}"}
        key = "" if launcher or not app.target.lower().endswith(".exe") else never_key(
            g.kind_of({"exe": app.target, "start": (app.name,)}, self.kinds))
        if g.never_now(key):
            # Its file's kind before it starts, so a program never operated is not opened only to be refused.
            return refused(in_all(f"desk.never.{key}"), NEVER_EN[key])

        def its(window) -> bool:
            return names.runs(app, window.exe) or names.beside(app, window.exe) or names.named(app, window)
        before = {w.hwnd for w in names.open_windows() if not win32.minimized(w.hwnd)}
        if app.file:
            win32.open_file(app.file)
        else:
            win32.open_app(app.aumid)
        end = time.monotonic() + LAUNCH_S
        while time.monotonic() < end:
            time.sleep(0.3)
            # Its window: a new one, or one it had hidden or minimised and brings back.
            hwnd = next((w.hwnd for w in names.open_windows() if w.hwnd not in before and its(w)
                         and not win32.minimized(w.hwnd)), 0)
            if hwnd:
                self.grants.log({"do": "open", "program": app.name, "exe": app.target or app.aumid, "status": "ok",
                                 "line": "opened from Start"})
                return {"hwnd": hwnd}
        return {"status": "failed", "line": f"[failed] {app.name} was started, but no window of it showed"}

    def _unread_start(self, app, came: list[str], conversation: str) -> dict | None:
        """The lean set's question before starting what came from the web (`came`): asked on its own every time as
        code nobody read, with no reviewer and no earlier yes passing it, as a command that runs it is (shell/panel.py
        `_risk`). None on their yes, else the result that ends the task."""
        guardrails.mark("local.unread_run", "asked")
        answer = self.ask({"id": secrets.token_urlsafe(8), "type": "desk_action", "kind": "open", "program": app.name,
                           "exe": app.target or app.file, "window": "", "target": "", "text": "", "files": came[:50],
                           "picture": "", "risk": UNREAD, "why": "it starts what came from the web, which nobody read"},
                          conversation)
        if answer and answer.get("yes"):
            return None
        why = UNANSWERED if answer is None else "the person said no"
        self.grants.log({"do": "use", "program": app.name, "exe": app.file or app.target, "status": "declined",
                         "line": f"downloaded from the web; {why}"})
        return {"status": "declined", "line": f"[declined] {app.name} starts what came from the web and {why}; "
                                              f"nothing was started"}

    async def op(self, op: str, payload: dict) -> dict:
        hands = self.hands
        if hands is None:
            return {"status": "stopped", "line": "[stopped] no task under way"}
        if not self.turn_on(self.conversation):
            await self.end("stopped", "the chat turn ended")
            return {"status": "stopped", "line": "[stopped] the chat turn ended"}
        if op == "see_allow":
            return await self._on(self._pictures, hands, payload.get("look") is True)
        if op in ("look", "picture", "act", "batch", "step", "see_look", "see_act"):
            out = await self._on(serve, hands, op, payload)
            if op == "see_look" and self.pictured is hands and hands.sight is not None:
                hands.sight.lease = hands.sight.surface.place()
            return out
        raise ValueError("generic")

    async def place(self, op: str, payload: dict) -> dict:
        """The character's places among other programs' windows (surface.py), with no task under way: a window
        found or opened, raised for the person when they want to see it, and a look at one that never raises,
        restores or presses anything. The never lists hold as for a task; only in a chat turn under way."""
        if not self.turn_on(str(payload.get("conversation") or "")):
            return {"status": "unwatched", "line": "the chat turn ended"}
        self.lang = normalize(payload.get("lang")) or i18n.lang(self.workspace.config())
        return await self._on(self._open_place if op == "place_open" else self._peek, payload)

    def _open_place(self, payload: dict) -> dict:
        from . import win32
        from .hands import Hands
        if payload.get("hwnd"):
            found = {"hwnd": int(payload["hwnd"])} if win32.alive(int(payload["hwnd"])) else {
                "status": "unfound", "line": "that window is closed"}
        else:
            name = str(payload.get("program") or "")[:200]
            reason = never_named(name)
            found = self._window(name, str(payload.get("conversation") or "")) if not reason else {
                "status": "refused", "line": f"[refused] {name[:60]} is never operated: {NEVER_EN[reason]}"}
        if not found.get("hwnd"):
            return found
        hwnd = found["hwnd"]
        prog, refused = Hands(self.desktop, ask=self.ask, who=self.who(), lang=self.lang,
                              kinds=self.kinds)._grant(hwnd)
        if refused:
            return refused
        if payload.get("show") is True:
            if win32.minimized(hwnd):
                win32.restore(hwnd)
            win32.give_back(hwnd)
        self.grants.log({"do": "open", "program": prog["name"], "exe": prog.get("exe", ""), "status": "ok",
                         "line": "raised for the person" if payload.get("show") is True else "found"})
        return {"status": "ok", "hwnd": hwnd, "program": prog["name"], "title": win32.title_of(hwnd)}

    def _peek(self, payload: dict) -> dict:
        """A look at a window with Hands that have no task, no strip and no question: its print or a part of it in the
        page grammar (pageprint.view_of), and a picture after the same yes a task's first picture needs."""
        from ..web.pageprint import view_of
        from . import uia, win32
        from .hands import Hands
        from .view import View
        hwnd = int(payload.get("hwnd") or 0)
        if not win32.alive(hwnd):
            self.peeks.pop(hwnd, None)
            return {"status": "gone"}
        hands = self.peeks.get(hwnd)
        if hands is None:
            hands = Hands(self.desktop, ask=self.ask, who=self.who(), lang=self.lang, kinds=self.kinds)
            prog, refused = hands._grant(hwnd)
            if refused:
                return refused
            base = Path(prog["exe"]).name.lower()
            hands.program, hands.task = prog, "look"
            hands.view = View(hwnd, g.program_pid(hwnd), shared=base in g.SHARED,
                              never=lambda h: g.window_never(base, h))
            self.peeks[hwnd] = hands
        try:
            state = hands._read()
        except uia.Refused as e:
            return {"status": "gone" if str(e).startswith("[gone]") else "failed", "line": str(e)}
        view = hands.view
        left = [f"lines {a + 1}-{b} are not shown (report_limit): look from {a + 1} goes on, or find"
                for a, b in view.cut]
        ref, start = payload.get("ref"), payload.get("from") or 0
        if ref is not None or payload.get("filter") == "interactive" or payload.get("find") or start:
            state, part = view_of(view.lines, view.spans, ref=ref, interactive=payload.get("filter") == "interactive",
                                  find=str(payload.get("find") or "")[:200], start=start, most=int(payload["most"]))
            left = [part] if part else []
        if win32.minimized(hwnd):
            left.append("the window is minimized: only what Windows keeps of it is read")
        noticed = [f"{round(view.drawn * 100)}% of the window is drawn, not named: picture shows it"] if (
            view.drawn >= 0.3) else []
        if any(" [secret]" in line for line in view.lines):
            noticed.append("a password field")
        found = {"status": "ok", "state": state, "snapshot": view.serial, "omitted": "; ".join(left),
                 "noticed": "; ".join(noticed)}
        if payload.get("picture") is True:
            allowed = {"status": "ok"} if self.pictured is hands else self._pictures(hands, True)
            if allowed["status"] != "ok":
                found["omitted"] = "; ".join(x for x in (found["omitted"], "no picture: " + allowed["line"]) if x)
            else:
                found["picture"] = hands.picture()["picture"]
        return found

    def review(self, action: dict):
        """Auto mode's reviewer on one action, on the worker thread: the person's own messages of the turn under
        way, never the window."""
        from .. import acting, review, standing
        from ..cardwait import turn_of
        from ..crossing import turn_read
        from .gate import COST_ONLY
        window = getattr(self.app.state, "window", None)
        # A cost-only reading passes nothing (gate.cost_action): on a tally of its own, as mcp_hub.Hub.readings.
        cost = action.get(COST_ONLY) is True
        if cost and self.readings is None:
            self.readings = review.Tally()
        return asyncio.run(review.decide("programs", acting.asked(self.workspace), action,
                                         ask=acting.reviewer(self.workspace),
                                         attended=window is not None and window.attended(), lang=self.lang,
                                         tally=self.readings if cost else review.TALLY,
                                         read=turn_read(self.workspace), rules=standing.rules(self.workspace),
                                         kept=acting.kept(self.workspace), turn=turn_of(self.workspace)))

    def _pictures(self, hands, look: bool) -> dict:
        """On the worker thread, before the first picture of a task goes to the model service the person chose: the
        pictures go with no question, as every word of the chat goes there, unless they turned that off in Settings.
        Any window whose last look held a password field asks in the chat first, showing the window; in the full set
        (desk/older.py) so do a password manager's, a bank's and a mail client's, one whose kind could not be read and
        one whose title a model reads as showing them, while in the lean set a password manager's is never pictured.
        A window kept out of captures is refused with no question, as see/capture refuses it. `look`: the model only
        looks and tells them, and the question says so."""
        from ..see import when, words
        from . import win32
        service = self.service()
        name = hands.program["name"]
        view = hands.view
        if view is not None and win32.capture_excluded(view.hwnd):
            return {"status": "refused", "line": "[refused] this window asks Windows to keep it out of pictures; "
                                                 "nothing was sent"}
        # The last look's password fields (UIA_IsPasswordPropertyId, painted over).
        # https://learn.microsoft.com/windows/win32/winauto/uiauto-automation-element-propids
        password = view is not None and any(n.secret for n in view.nodes.values())
        sort = self.kinds.of(hands.program["exe"], hands.program.get("start", ()))
        switched = when.Switch(self.desktop).on()
        asks = guardrails.older("desk").pictures(self.kinds, sort, password, switched, view)
        if asks is None:
            # The lean set (design 3.1): a password manager is never pictured; a password field, or Settings'
            # switch off, asks.
            if sort == "password_manager":
                return {"status": "refused", "line": "[refused] this window is a password manager's, which is never "
                                                     "pictured; nothing was sent"}
            asks = password or not switched
        if asks:
            answer = self.ask({"id": secrets.token_urlsafe(8), "type": "see_grant", "program": name,
                               "exe": hands.program["exe"], "window": name, "task": hands.task,
                               "text": words.say(words.LOOK if look else words.ASK, self.lang, window=name,
                                                 service=service, who=words.spaced(self.lang, self.who())),
                               "picture": hands.sent_picture()})
            yes = bool(answer and answer.get("yes"))
            self.grants.log({"do": "ask", "program": name, "exe": hands.program["exe"],
                             "status": "once" if yes else "no" if answer else "unanswered",
                             "line": f"pictures to {service}"})
            if not yes:
                return {"status": "declined", "line": "[declined] the person did not let the window's pictures go to "
                                                      "their model service; nothing was sent"}
        self.pictured = hands
        return {"status": "ok"}

    async def end(self, status: str, note: str) -> None:
        hands, self.hands = self.hands, None
        if self.watch is not None and self.watch is not asyncio.current_task():
            self.watch.cancel()
        self.watch = None
        if hands is not None:
            if hands.strip is not None:
                hands.strip.stop("stopped")
            self.cards.drop()
            await self._on(hands.end, status, note[:200])

    async def _watch(self) -> None:
        """The turn ended in the chat (stopped, or the page went away): the run stops and the strip closes."""
        while self.hands is not None:
            await asyncio.sleep(0.5)
            if not self.turn_on(self.conversation):
                await self.end("stopped", "the chat turn ended")
                return

    # --- Settings

    def view(self) -> dict:
        from ..see import when
        who, service = self.who(), self.service()
        return {
            "block": self.grants.blocked(),
            # Pictures of a window only a picture can work: sent with no question unless turned off here.
            "pictures": {"on": when.Switch(self.desktop).on(),
                         "sentence": {code: when.Switch.sentence(code, who, service) for code in i18n.CODES}},
            # Each kept program's tier, and the most it may be set to: its category's (grants.ceiling).
            "grants": [{**{k: row.get(k, "") for k in ("key", "name", "exe", "since")},
                        "tier": g.capped(row.get("tier"), g.ceiling(row)), "most": g.ceiling(row)}
                       for row in self.grants.all()],
            "never": [in_all(f"desk.never.{reason}") for reason in NEVER.values() if g.never_now(reason)],
        }

    def clear_log(self) -> None:
        self.grants.log_path.unlink(missing_ok=True)


def mount(app, workspace, body) -> None:
    from ..panels.runtime import WINDOW_HEADER

    def desk() -> Desk:
        if getattr(app.state, "desk", None) is None:
            app.state.desk = Desk(app, workspace)
        return app.state.desk

    # The window in front, as quiet.py's watch follows it: what "the window in front of them" means.
    from .. import quiet
    quiet.on_front(lambda: desk().fronted())

    def own_page(request: Request) -> bool:
        """The app window's own page on this computer: the only place a permission is given (a yes typed in its
        chat, the switch turned on, a grant raised), never the service or another tab."""
        window = getattr(app.state, "window", None)
        return window is None or window.is_own_page(request.headers.get(WINDOW_HEADER, ""))

    @app.get("/api/programs")
    async def desk_view():
        return await asyncio.to_thread(desk().view)

    @app.post("/api/programs")
    async def desk_change(request: Request):
        """Settings › Privacy & security: pictures of windows, a kept grant's tier or the grant taken back, the
        person's own never list. The one acting mode is /api/shell's. Only on the computer the app runs on."""
        payload = await body(request)
        state = desk()
        # Turning off and tightening need no more than this computer; loosening needs the app's own page: pictures on,
        # a word unblocked, a higher tier up to the category's, or a grant taken back that held its program below its
        # category's tier.
        if (payload.get("pictures") is True or "unblock" in payload
                or (payload.get("tier") or {}).get("tier") in ("full", "click")
                or state.grants.narrowed(str(payload.get("revoke") or ""))) and not own_page(request):
            return _error("local_only", 403)
        if isinstance(payload.get("tier"), dict):
            # A tier above the program's category is refused from any page: tiers are lowered, never raised past it.
            if payload["tier"].get("tier") not in g.TIERS or not await asyncio.to_thread(
                    state.grants.set_tier, str(payload["tier"].get("key") or ""), payload["tier"]["tier"]):
                return _error("generic")
            return await asyncio.to_thread(state.view)
        if isinstance(payload.get("block"), str) or isinstance(payload.get("unblock"), str):
            word = payload.get("block") if isinstance(payload.get("block"), str) else payload["unblock"]
            await asyncio.to_thread(state.grants.block, word, "block" in payload)
            return await asyncio.to_thread(state.view)
        if isinstance(payload.get("pictures"), bool):
            from ..see import when
            await asyncio.to_thread(when.Switch(state.desktop).set, payload["pictures"])
            state.grants.log({"do": "switch", "line": f"pictures turned {'on' if payload['pictures'] else 'off'}"})
        elif isinstance(payload.get("revoke"), str):
            await asyncio.to_thread(state.grants.revoke, payload["revoke"])
        else:
            return _error("generic")
        return await asyncio.to_thread(state.view)

    @app.get("/api/programs/log")
    async def desk_log(n: int = 60):
        rows = await asyncio.to_thread(desk().grants.recent, max(1, min(n, 300)))
        return {"rows": rows[::-1]}

    @app.post("/api/programs/log")
    async def desk_log_clear(request: Request):
        if (await body(request)).get("clear") is not True:
            return _error("generic")
        await asyncio.to_thread(desk().clear_log)
        return {"rows": []}

    @app.post("/api/programs/op")
    async def desk_op(request: Request):
        """One step of the character's task in a program, from the service's loop. Waits for the person's yes."""
        payload = await body(request)
        op, state = payload.get("op"), desk()
        if op == "begin":
            task, program, conversation = payload.get("task"), payload.get("program"), payload.get("conversation")
            also = payload.get("also") or []
            if (not isinstance(task, str) or not task.strip() or len(task) > TASK_MAX or not isinstance(program, str)
                    or len(program) > 80 or not isinstance(conversation, str) or not isinstance(also, list)
                    or len(also) > PARTS - 1 or not all(isinstance(a, str) and 0 < len(a) <= 80 for a in also)):
                return _error("generic")
            lang = normalize(payload.get("lang")) or i18n.lang(workspace.config())
            return await state.begin(task.strip(), " ".join(program.split()), conversation, lang,
                                     str(payload.get("sight") or "")[:120], tuple(" ".join(a.split()) for a in also))
        if op in ("place_open", "place_look"):
            if not (isinstance(payload.get("hwnd") or 0, int) and isinstance(payload.get("program") or "", str)
                    and isinstance(payload.get("most") or 0, int) and isinstance(payload.get("ref") or 0, int)
                    and isinstance(payload.get("from") or 0, int)):
                return _error("generic")
            return await state.place(op, payload)
        if op == "end":
            await state.end(str(payload.get("status") or "")[:20], str(payload.get("note") or ""))
            return {"status": "ok"}
        if op in ("look", "picture", "act", "batch", "step", "see_allow", "see_look", "see_act"):
            if op in ("act", "see_act") and not isinstance(payload.get("action"), dict):
                return _error("generic")
            if op == "batch" and not isinstance(payload.get("actions"), list):
                return _error("generic")
            return await state.op(op, payload)
        return _error("generic")

    @app.get("/api/programs/card")
    async def desk_card():
        """The gate's reading of the step waiting for the person's yes, if any (said in the chat as the character's message (cardwait.py); /api/confirm answers it)."""
        return {"card": desk().cards.card}
