"""open, look and act: one way to every place the character works on: a page in the person's own browser, a program's
window, a file, a folder. open shows it to the person or keeps it behind what they are in; a file goes through the files
gate and a never-listed program is refused. look gives a text accessibility tree with refs and presses nothing. act does
steps in a page or a window (desk/pagehands.py, desk/hands.py) and answers with what it shows then.

On macOS and Linux a page opens in their browser and stays theirs: pages are read unseen there (read_page)."""
from __future__ import annotations

import asyncio
import os
import re
import sys
import time
import webbrowser
from urllib.parse import urlsplit

from mibo.engine import places, resolve, schedule_tool, search, turnon
from mibo.feed import today
from mibo.model import abilities, context
from mibo.model.llm import purpose
from mibo.safety import cardwait, crossing, given
from mibo.shell import scratch
from mibo.shell import tool as shell_tool
from mibo.shell.grants import norm
from mibo.shell.paths import names_share
from mibo.system.spelling import one_path
from mibo.text import i18n
from mibo.text.textproc import WEB_DESC_OPEN, fence_pages
from mibo.text.viewpart import STATE_MAX, STATE_MOST
from mibo.web import apppage
from mibo.web.apppage import NO_ANSWER, SENT_NO_ANSWER, unanswered

# Whether pages of the person's own browser are worked from outside here (desk/pagehands.py).
WORKS_PAGES = sys.platform == "win32"
# What a read step's reader may answer in, in tokens.
READ_ANSWER = 2000
HEARD = "\nGo on as it says; what is done already stays as it is unless they want it undone, and your reply says what you made of it."
LOCKED = ("their computer is locked: no page and no window can be worked until they unlock it. Do not try again this turn; what needs "
          "none of them goes on")
GONE = "Error: place {id} is closed: its window or tab is no longer open. Open it again if it is still needed."
# A look's head line as _page_said and _look_window write it, right before its fenced words, which no page's text can open.
_HEAD = re.compile(r"^Place (p\d+) · (?:page|window) · ([^\n]*?) · (?:[^\n·]* · )?snapshot (\d+)\n(?=" + re.escape(WEB_DESC_OPEN) + ")",
                   re.MULTILINE)

OPEN = {"type": "function", "function": {
    "name": "open",
    "description": (
        "Open what they name, as they would find it: a program, a desktop shortcut, a file, a folder, a page or a "
        "site (\"open YouTube\", \"grok bot on my desktop\", \"back to Notepad\"). show true brings it to the middle "
        "for them to see; left out, it opens behind what they are in, for you to read or work on. "
        + ("A page opens in a window of your own in their browser, signed in as they are: for what "
           "they ask you to do there or what only they can see. " if WORKS_PAGES else "A page or a site opens in their own browser, "
           "where you cannot read or act on it. ")
        + "A public page to read is read_page's. Returns the place id, or the candidates when names tie, and a first look."),
    "parameters": {"type": "object", "properties": {
        "name": {"type": "string", "description": "what they called it (a site by its name alone), an address or a "
                                                  "full path"},
        "near": {"type": "string", "description": "where it is, when they said: desktop, downloads, documents, "
                                                  "pictures, music, videos, or a full folder path"},
        "as": {"type": "string", "enum": list(resolve.AS), "description": "only when the name could be either"},
        "show": {"type": "boolean", "description": "true when they want to see it"}},
        "required": ["name"]}}}
LOOK = {"type": "function", "function": {
    "name": "look",
    "description": (
        "See a page, a window, a file or a folder as it is now. With no place: "
        + ("the page or the program's window they have in front (\"this page\", \"this error\"), else " if WORKS_PAGES else "")
        + "the place last shown to them. A page or a window comes as lines, each control with its ref in brackets [12], "
        "tables as rows; a long one in parts (from). ref reads one part whole, filter interactive only the controls, find "
        "the lines with these words. A file comes as its text, a folder as its list, and a Noticed line gives what the app "
        "spotted. Nothing is pressed."),
    "parameters": {"type": "object", "properties": {
        "place": {"type": "string", "description": "the place id, such as p1; left out for the one in front"},
        "ref": {"type": "integer", "description": "the ref of a part to read whole: a list, a row, a box"},
        "filter": {"type": "string", "enum": ["all", "interactive"]},
        "find": {"type": "string", "description": "words to find; their lines come with their refs"},
        "from": {"type": "integer", "description": "the line to go on from, as the Omitted line says"},
        "picture": {"type": "boolean", "description": "true to see a picture too, when your model takes pictures"}},
        "required": []}}}
_STEP = {"type": "object", "properties": {
    "do": {"type": "string", "enum": ["click", "type", "select_option", "key", "hover", "drag", "select_text",
                                      "scroll_to", "scroll", "wait_for", "upload_file", "go", "back", "forward", "read", "hand_over"]},
    "what": {"type": "string", "description": "two to four words of their language on what it does: they see it"},
    "ref": {"type": "integer", "description": "a ref of the latest look"},
    "text": {"type": "string", "description": "type: the text (a date as 2026-12-31, a time as 14:30); else the words, for "
                                              "click, hover, drag or scroll without a ref"},
    "submit": {"type": "boolean", "description": "type: press Enter after"},
    "add": {"type": "boolean", "description": "type: add to what it holds, not replace it"},
    "values": {"type": "array", "items": {"type": "string"}, "description": "select_option: the options"},
    "keys": {"type": "string", "description": "key: Enter, ArrowLeft, Control+A; click, drag: held, as Space"},
    "double": {"type": "boolean"}, "right": {"type": "boolean"},
    "x": {"type": "number", "description": "a point; with ref, from its top left, else on the picture"},
    "y": {"type": "number"},
    "to": {"type": "integer", "description": "drag: the ref it is dropped on"},
    "to_x": {"type": "number", "description": "drag: where it is let go, from to's top left, else as x is"},
    "to_y": {"type": "number"},
    "route": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
              "description": "drag: [x, y] points on the way, as x is"},
    "up": {"type": "boolean", "description": "scroll_to: upwards"},
    "scroll": {"type": "string", "description": "the wheel: down 3, up 1, left 2"},
    "gone": {"type": "string", "description": "wait_for: until these words go"},
    "file": {"type": "string", "description": "upload_file: the full path of a file they named or a tool found"},
    "url": {"type": "string", "description": "go: the address"},
    "question": {"type": "string", "description": "read: what to find out from the page's whole text"},
    "look_for": {"type": "string"}, "section": {"type": "integer"}},
    "required": ["do", "what"]}
ACT = {"type": "function", "function": {
    "name": "act",
    "description": (
        "Do steps in a page or a program's window, by the refs of your latest look. All you can plan on it goes in one call: a "
        "form's fields, choices, its button. You get what each step changed, what the app noticed and what it shows now, whose refs the "
        "next act takes. Passwords, codes, card numbers and checks for people are theirs: hand_over. You decide whether the task is "
        "done."),
    "parameters": {"type": "object", "properties": {
        "place": {"type": "string", "description": "the place id; left out for the page in front"},
        # As many as the inner loop's (desk/operate.py ACTIONS_A_CALL, desk/panel.py STEPS_MAX): the steps stop at the first that fails
        # or changes the page.
        "steps": {"type": "array", "items": _STEP, "minItems": 1, "maxItems": 20}},
        "required": ["steps"]}}}
# Acting goes by what one system's windows tell of themselves: Windows alone so far.
TOOLS = [OPEN, LOOK, *([ACT] if WORKS_PAGES else [])]


# How a step in a window that worked nothing there ends, for the line over the reply (activity.js).
_WORKED_NOTHING = {"looked": "seen", "showed": "shown", "drew": "shown"}


def _in_window(home, where: str, key: str) -> dict:
    """A step done in a window (`key`: opened, looked, showed or drew), "where: what was done", for the step log in the page's
    language (i18n.step_lang), and as `told` in English where that differs, which the model reads (dm.py)."""
    page = i18n.step_lang(home)

    def said(code: str) -> str:
        return i18n.t("steplog.desk.inProgram", code, program=where, task=i18n.t(f"steplog.desk.{key}", code))
    what, told = said(page), said("en")
    return {"tool": "desk", "status": _WORKED_NOTHING.get(key, "done"), "what": what, **({"told": told} if told != what else {}),
            "program": [where], "task": i18n.t(f"steplog.desk.{key}", page)}


def _ask(home, path: str, timeout: float, fields: dict) -> dict:
    return apppage._ask(home, "POST", path, json=fields, timeout=timeout) or {"status": "no_app"}


async def _desk(home, op: str, timeout: float = 90, **fields) -> dict:
    return await asyncio.to_thread(_ask, home, "/api/programs/op", timeout, {"op": op, **fields})


async def heard(agent, lookups, last: bool = False) -> str:
    """What the person sent this turn while it worked, as the model is told it; "" for nothing: the messages typed in the chat
    since its last calls (workspace.take_steers), and what they typed on the pill while a page or a window was worked.
    `last`: before a reply is taken as the answer, when the chat's wait for the next turn and the pill's still count."""
    if lookups.parent is not None:
        return ""
    words = agent.steered(lookups.conversation, last) if agent.steered is not None else []
    if words:
        # Kept in the turn's record after the step it came behind, as the pill's words are (cardwait.meanwhile).
        doing = lookups.activity[-1]["line"] if lookups.activity else ""
        for line in words:
            cardwait.meanwhile((lookups.conversation, lookups.turn), doing, line)
    if lookups.at_work:
        words += (await _desk(today.runtime_of(agent).parent, "heard", 10, conversation=lookups.conversation,
                              last=last)).get("words") or []
    if not words:
        return ""
    from mibo.desk import operate  # noqa: PLC0415 start: off the engine path
    lookups.said = "\n".join([lookups.said, *words])
    lookups.took("\n".join(words))
    return operate.MEANWHILE.strip().format(lines="\n".join(f"- {line}" for line in words)) + HEARD


async def run(agent, called: dict, args: dict, lookups) -> str:
    if called["name"] == "open":
        return await open_place(agent, args, lookups)
    if called["name"] == "act":
        return await act(agent, args, lookups)
    return await look(agent, args, lookups)


async def _use_file(agent, path: str, kind: str, lookups) -> str:
    """A file or a folder read as a place, recorded as the file tools' own reads are."""
    tool = "list_files" if kind == "folder" else "read_file"
    text = await shell_tool.use_file(agent, tool, {"path": path}, lookups)
    if not text.startswith("Error:"):
        lookups.crossing.saw(crossing.LOCAL, f"{tool}: {path}", text)
    return text


async def _programs_on(agent, home, lookups) -> str:
    """"" when other programs' windows may be read (turnon.py's programs switch, its question asked here), else the
    Error line the call answers with."""
    if "programs" not in await asyncio.to_thread(turnon.off, home):
        return ""
    return await turnon.use(agent, "programs", lookups)


# ---------------------------------------------------------------- open

async def open_place(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    name = " ".join(str(args.get("name") or "").split())[:300]
    show = args.get("show") is True
    if not name:
        return "Error: invalid arguments: name is required"
    found = await asyncio.to_thread(resolve.find, home, name, str(args.get("near") or "").strip(), str(args.get("as") or ""))
    if found.kind == "several":
        return (f"Not opened yet: “{name}” could be any of: {' | '.join(found.candidates)}. Call open again with the "
                f"full name of the one they mean, or ask them which.")
    if found.kind == "none":
        listed = f" Programs open now: {', '.join(found.candidates)}." if found.candidates else ""
        return (f"Error: nothing called “{name}” was found: no open window, no file there, no program or "
                f"shortcut in Start or on the Desktop, and no site the app knows.{listed} If a website does what they "
                f"asked, open its address and go on; otherwise ask them where it is.")
    if schedule_tool.only_reads():
        if found.kind != "page":
            return "Error: this run only reads, so open takes nothing but a web page here; read_file reads a file."
        show = False
    if found.kind == "page" and resolve.address(name):
        # An address it wrote, not a site the app knows by name (safety/given.py).
        refused = await given.opens(agent, str(found.target), lookups)
        if refused:
            return refused
    if found.kind == "page":
        return await _open_page(agent, home, found, show, lookups)
    if found.kind in ("window", "program"):
        return await _open_window(agent, home, found, show, lookups)
    return await _open_file(agent, found, show, lookups)


async def _open_page(agent, home, found: resolve.Resolved, show: bool, lookups) -> str:
    """A page in the person's own browser: on Windows a window of the character's own there, behind what they are in unless
    they want to see it; elsewhere handed to the browser."""
    url = str(found.target)
    if os.environ.get("SHELL_OPEN_DRY") or not WORKS_PAGES:
        if not (os.environ.get("SHELL_OPEN_DRY") or await asyncio.to_thread(webbrowser.open, url)):
            return "Error: no browser on this computer opened it. For a public page, read_page reads it."
        lookups.took(url)
        return f"Opened {url} for them in their own browser. For a public page, read_page reads it."
    refusal = await _programs_on(agent, home, lookups)
    if refusal:
        return refusal
    if lookups.desk_held:
        return f"(nothing more is opened this turn: {lookups.desk_held}. Tell them how far it got.)"
    lookups.at_work = True
    lookups.doing("operate", urlsplit(url).hostname or "")
    out = await _away(lookups, _desk(home, "page_open", 120, conversation=lookups.conversation, url=url, show=show,
                                     lang=i18n.step_lang(home), most=_most(agent)))
    if out.get("status") != "ok":
        return unanswered(out) or _not_done(out, lookups, "opened")
    lookups.took(url)
    place = places.add(lookups.conversation, "page", out["hwnd"], out.get("title") or found.title, urlsplit(
        str(out.get("url") or url)).hostname or "", shown=show, tab=str(out.get("tab") or ""))
    lookups.trace.append({"tool": "operate", "what": place.title[:80] or place.where, "out": "", "status": "ok"})
    # The chat's pages are tabs of one window: each is its own place, and the app brings the one named in front of the others.
    beside = [p.id for p in places.all_of(lookups.conversation) if p.kind == "page" and p.handle == place.handle and p is not place]
    where = f"a new tab of your window that holds {', '.join(beside)}" if out.get("joined") and beside else "a window of your own"
    return (f"Opened {url} as place {place.id} in {where} in their browser, "
            f"{'in front of them' if show else 'behind what they are in'}.\n{_page_said(home, place, out, {}, False, lookups)}")


async def _away(lookups, call) -> dict:
    """A call that may wait on the person or a page: its time is not the turn's."""
    lookups.away_since = time.monotonic()
    try:
        return await call
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None


def _not_done(out: dict, lookups, what: str) -> str:
    """The line a page's or a window's call answers with when nothing came of it."""
    status, line = str(out.get("status") or ""), str(out.get("line") or "")
    if status in ("stopped", "paused"):
        lookups.desk_held = "they stopped it themselves" if status == "stopped" else "they are using the window themselves"
    said = {"no_app": "the app's window is not open", "off": "they have not turned on letting you act; the settings tool opens it "
            "for them at privacy/mode", "unwatched": "it runs only during a turn they started in the app's chat",
            "stopped": "they stopped it themselves", "locked": LOCKED}.get(status, "")
    return f"Error: not {what}: {line or said or status}. Tell them in a sentence; do not try another way."


async def _open_window(agent, home, found: resolve.Resolved, show: bool, lookups) -> str:
    from mibo.desk import operate  # noqa: PLC0415 start: off the engine path
    if not show:
        refusal = await _programs_on(agent, home, lookups)
        if refusal:
            return refusal
    # The app's questions in the interface's language.
    lang = i18n.step_lang(home)
    target = {"hwnd": found.target} if found.kind == "window" else {"program": found.target}
    out = await _desk(home, "place_open", 60, conversation=lookups.conversation, show=show, lang=lang, **target)
    if unanswered(out):
        return unanswered(out)
    status = out.get("status")
    line = str(out.get("line") or status)
    if status == "done":
        # A shortcut to a script, a folder or a page: it opened, and it has no window of its own to work in.
        lookups.trace.append(_in_window(home, found.title, "opened"))
        return f"{line}. It has no window to work in; tell them it is open."
    if status == "refused":
        return f"Error: not opened: {line}. Tell them in a sentence; do not try another way."
    if status != "ok":
        # Not found, or no window of it showed: the same task may be done on the program's website in this turn.
        return (f"Error: not opened: {line}. If the program's website does what they asked, open that and go on; "
                f"otherwise tell them in a sentence.")
    program, title = out.get("program") or found.title, out.get("title") or ""
    # A browser's window is worked as the page it shows (desk/pagehands.py).
    kind = "page" if out.get("page") else "window"
    place = places.add(lookups.conversation, kind, out["hwnd"], title or program, program, shown=show)
    lookups.trace.append(_in_window(home, program, "opened"))
    if show:
        return (f"{program} is in front of them as place {place.id} ({operate.fence(title)}). look with place "
                f"{place.id} reads its window.")
    first = await (_look_page if kind == "page" else _look_window)(agent, home, place, {}, lookups)
    return f"{program} is open as place {place.id}, not brought to the front.\n{first}"


async def _open_file(agent, found: resolve.Resolved, show: bool, lookups) -> str:
    path = str(found.target)
    place = places.add(lookups.conversation, found.kind, path, found.title, os.path.dirname(path), shown=show)
    if not show:
        # The first look open promises, read through the same gate as look's: a read that was not done (a no on the
        # folder's question, a file that cannot be read) is told under the place line, so the model keeps the id.
        first = await _use_file(agent, path, found.kind, lookups)
        return f"{path} is place {place.id} ({found.kind}). look with place {place.id} reads it.\n{first}"
    # A file this reply made or changed, or one in the chat's scratch folder where the chat makes its files, is given
    # to the person with present_files, a card under the reply that opens it in the app and has its own Open
    # (shell/library.py): its program is not started over their screen for them, as Claude.ai presents the files it
    # made in the conversation and leaves opening them to the person.
    home = today.runtime_of(agent).parent
    if not names_share(path) and (_made_now(home, lookups.turn, path) or _in_scratch(home, lookups.conversation, path)):
        return (f"Not opened: {path} is a file made in this chat; give it to them with present_files, a card under "
                f"your reply that opens it in the app. It is place {place.id}; look with place {place.id} reads it.")
    opened = await shell_tool.use_file(agent, "open", {"path": path}, lookups)
    return f"{opened}\nIt is place {place.id}."


def _in_scratch(home, conversation: str, path: str) -> bool:
    """Whether `path` is in the chat's scratch folder (shell/scratch.py)."""
    return bool(conversation) and scratch.inside(norm(path), norm(scratch.folder(home, conversation)), True)


def _made_now(home, turn: str, path: str) -> bool:
    """Whether the turn `turn` made, changed or moved the file at `path` (its checkpoints, shell/checkpoint.py)."""
    from mibo.shell.checkpoint import Checkpoints  # noqa: PLC0415 start: off the engine path
    kept = Checkpoints(home)
    if not turn or not kept.has(turn):
        return False
    target = norm(path)
    return any(item["op"] in ("created", "changed", "moved") and norm(item.get("dest") or item["path"]) == target
               for item in kept.turn(turn).state["items"])


# ---------------------------------------------------------------- look

def _most(agent) -> int:
    """Characters one look may carry: twice the tokens of page the reply model's measured window leaves a result
    (search.py's page room), between the least able model's part and the most a print gives."""
    return max(STATE_MAX, min(STATE_MOST, 2 * int(search.page_room(agent))))


def _part(args: dict) -> dict:
    """The part of a place a look asks the app for."""
    return {k: args[k] for k in ("ref", "filter", "find", "from") if args.get(k) not in (None, "")}


def _pictures(agent, args: dict) -> bool:
    """A picture goes along only when asked and the reply model was measured to take pictures (model/abilities.py)."""
    if args.get("picture") is not True or not agent.shows_pictures():
        return False
    url, _ = agent.models.endpoint_for(agent.llm_dm_model)
    return (abilities.record(agent.models.runtime, url, agent.llm_dm_model) or {}).get("pictures") == "yes"


def _closing(out: dict, args: dict, picture: bool) -> str:
    lines = [f"Omitted: {out['omitted']}"] if out.get("omitted") else []
    if args.get("picture") is True and not picture:
        lines.append("Omitted: no picture: their model is not measured to take pictures")
    if out.get("noticed"):
        lines.append(f"Noticed: {out['noticed']}. You judge what it asks of them.")
    return "\n".join(lines)


async def _place_of(home, conversation: str, ident: str, window=None):
    """The place a call names, else the page they have in front in their browser, else the window `window` finds (look's: the
    program's window in front), else the place last shown to them: the Place, or the line the call answers with when there
    is none."""
    listed = "; ".join(p.line() for p in places.all_of(conversation)) or "none"
    if ident:
        return places.get(conversation, ident) or f"Error: there is no place {ident[:20]}. The open places: {listed}"
    near = WORKS_PAGES and not schedule_tool.only_reads()
    if near:
        found = await _front_page(home, conversation) or (window and await window(False))
        if found:
            return found
    shown = next((p for p in places.all_of(conversation) if p.shown), None)
    # With the programs switch off its question comes only now, when nothing else answers.
    found = shown or (near and window and await window(True))
    return found or (f"Nothing is in front of them that can be read, and nothing was shown in this chat. The open places: {listed}. "
                     "open what they mean first, or ask them which.")


async def _front_page(home, conversation: str) -> places.Place | None:
    """The page they have in front in their browser as a place, None for none."""
    front = await _desk(home, "page_front", 20, conversation=conversation)
    if front.get("status") != "ok":
        return None
    return places.add(conversation, "page", front["hwnd"], front.get("title") or "", urlsplit(front.get("url") or "").hostname or "",
                      shown=True, tab=str(front.get("tab") or ""))


async def _window_front(agent, home, lookups, ask: bool):
    """The program's window in front of them as a place, through the grants and the never lists as any window: read while the
    programs switch is on, or, `ask`ed, after its question while it is off. None when there is none to read (no other program's
    window in front, the turn not theirs); else the line the call answers with: a never-listed program, a no, no answer."""
    off = "programs" in await asyncio.to_thread(turnon.off, home)
    if off is not ask:
        return None
    refusal = off and await turnon.use(agent, "programs", lookups)
    if refusal:
        return refusal
    out = await _desk(home, "place_open", 60, conversation=lookups.conversation, program="", lang=i18n.step_lang(home))
    if out.get("status") in ("refused", "declined", NO_ANSWER):
        return unanswered(out, reads=True) or f"Error: not read: {out.get('line')}. Tell them in a sentence; do not try another way."
    if out.get("status") != "ok":
        return None
    # A browser that shows no page of the web, or a private one, says so when it is looked at: it is not read another way.
    return places.add(lookups.conversation, "page" if out.get("page") else "window", out["hwnd"], out.get("title") or "",
                      out.get("program") or "", shown=True)


async def look(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    place = await _place_of(home, lookups.conversation, str(args.get("place") or "").strip(),
                            lambda ask: _window_front(agent, home, lookups, ask))
    if isinstance(place, str):
        return place
    if place.kind in ("window", "page"):
        refusal = await _programs_on(agent, home, lookups)
        return refusal or await (_look_page if place.kind == "page" else _look_window)(agent, home, place, args, lookups)
    return await _use_file(agent, str(place.handle), place.kind, lookups)


async def _look_page(agent, home, place: places.Place, args: dict, lookups, after: bool = False) -> str:
    """`after`: the look an act ends with, which stands on the reading the act's last step left where the page is as it was then."""
    lookups.at_work = True
    picture = _pictures(agent, args)
    lookups.doing("look", place.title[:80] or place.where)
    out = await _desk(home, "page_look", 120, conversation=lookups.conversation, hwnd=place.handle, tab=place.tab, most=_most(agent),
                      picture=picture, lang=i18n.step_lang(home), after=after, **_part(args))
    _moved(place, out)
    if out.get("status") == "gone":
        places.drop(lookups.conversation, place.id)
        return GONE.format(id=place.id)
    if out.get("status") != "ok":
        return unanswered(out, reads=True) or _not_done(out, lookups, "read")
    lookups.trace.append({"tool": "look", "what": place.title[:80] or place.where})
    return _page_said(home, place, out, args, picture, lookups)


def _page_said(home, place: places.Place, out: dict, args: dict, picture: bool, lookups) -> str:
    """What a look at a page brought: its words are outside material, read as the person, who may be signed in there."""
    url = str(out.get("url") or "")
    place.title, place.where = out.get("title") or place.title, urlsplit(url).hostname or place.where
    lookups.crossing.saw(crossing.OUTSIDE, f"{crossing.SIGNED_IN}: {crossing.place_of(url)}", str(out.get("state") or ""))
    if out.get("picture"):
        lookups.pictures.append(f"data:image/jpeg;base64,{out['picture']}")
    return (f"Place {place.id} · page · {url} · snapshot {out.get('snapshot', 1)}\n{fence_pages(out.get('state') or '')}\n"
            f"{_closing(out, args, picture)}").rstrip()


async def _look_window(agent, home, place: places.Place, args: dict, lookups) -> str:
    from mibo.desk import operate  # noqa: PLC0415 start: off the engine path
    picture = _pictures(agent, args)
    step = _in_window(home, place.where, "looked")
    lookups.doing("desk", step["what"])
    out = await _desk(home, "place_look", 120, conversation=lookups.conversation, hwnd=place.handle,
                      most=_most(agent), picture=picture, lang=i18n.step_lang(home),
                      **_part(args))
    status = out.get("status")
    if status == "gone":
        places.drop(lookups.conversation, place.id)
        return f"Error: place {place.id} is closed: its window is gone."
    if status != "ok":
        return unanswered(out, reads=True) or f"Error: the window could not be looked at: {out.get('line') or status}."
    lookups.crossing.saw(crossing.LOCAL, f"{crossing.WINDOW}: {place.where}", str(out.get("state") or ""))
    lookups.crossing.untyped.append(f"{crossing.WINDOW}: {place.where}")
    lookups.trace.append(step)
    if out.get("picture"):
        lookups.pictures.append(f"data:image/jpeg;base64,{out['picture']}")
    head = (f"Place {place.id} · window · {place.where} · {'in front' if place.shown else 'where it was'} · "
            f"snapshot {out.get('snapshot', 1)}")
    return f"{head}\n{operate.fence(out.get('state') or '')}\n{_closing(out, args, picture)}".rstrip()


def look_in(name: str, args: dict, text: str) -> context.Look | None:
    """The look a result of open, look, act or show ends with, for the fit (model/context.py); a look by ref, of found lines, from
    a line or of the controls alone is a part, as pagehands.look and panel's _peek take it."""
    head = _HEAD.search(text)
    if head is None:
        return None
    part = name == "look" and (args.get("ref") is not None or args.get("filter") == "interactive" or args.get("find") or args.get("from"))
    return context.Look(head[1], head[2], int(head[3]), head.end(), not part)


# ---------------------------------------------------------------- act

def _named(path: str, lookups) -> bool:
    """A file the person named in their message, or that this turn's file tools showed or made: the only files an
    upload may give a page. No text a tool returned names one."""
    want = one_path(os.path.normpath(path))
    shown = [*getattr(lookups, "found", ()), *getattr(lookups, "files", ()), *getattr(lookups, "outputs", {}).values()]
    return (want in one_path(lookups.said.replace("/", os.sep))
            or want in {one_path(os.path.normpath(p)) for p in shown})


def file_floor(steps: list[dict], lookups) -> str:
    """Why the steps may not run when one gives a page a file (an upload_file, or any step carrying `file`) that is
    not a full path to an existing file the person named or a tool found this turn; "" when they may."""
    for step in steps:
        if step.get("do") == "upload_file" or step.get("file"):
            path = str(step.get("file") or "")
            # A share they did not name is not looked at.
            unread = names_share(path) and not _named(path, lookups)
            if not (os.path.isabs(path) and (unread or os.path.isfile(path))):
                return f"Error: invalid arguments: upload_file needs the full path of a file that exists, not {path!r}"
            if not _named(path, lookups):
                return (f"Error: {path} was neither named by them nor found by a tool this turn; nothing was done. "
                        f"Find the file first (list_files or search_files), or ask them which file.")
    return ""


def _invalid(steps: list) -> str:
    """Why the steps are no steps, "" when they are (loop.invalid does not check ACT's minItems and its items)."""
    if not steps or not all(isinstance(step, dict) for step in steps):
        return "Error: invalid arguments: steps must be a list of one or more step objects"
    verbs = _STEP["properties"]["do"]["enum"]
    for n, step in enumerate(steps, 1):
        if step.get("do") not in verbs:
            wrong = f"`do` {str(step['do'])[:20]!r} is no step" if step.get("do") else "`do` is missing"
            return (f"Error: invalid arguments: {wrong} (step {n}); it is one of {', '.join(verbs)}; "
                    "nothing was done")
        # A type with no text would empty the field, a select_option with no values the choice.
        if (step.get("do") == "type" and step.get("text") is None) or (
                step.get("do") == "select_option" and not step.get("values")):
            field = "text" if step["do"] == "type" else "values"
            return f"Error: invalid arguments: {field} is required for {step['do']} (step {n}); nothing was done"
    return ""


def _groups(steps: list[dict]) -> list[list[dict]]:
    """A read step goes alone, read by the reply model; the steps between reads go to the app together."""
    groups: list[list[dict]] = []
    for step in steps:
        if step.get("do") == "read" or not groups or groups[-1][-1].get("do") == "read":
            groups.append([step])
        else:
            groups[-1].append(step)
    return groups


async def _read_step(agent, home, place: places.Place, step: dict, lookups) -> dict:
    """A read step: the page's whole text read for its question by the reply model (web/pagetext.py), more of the page
    loaded only when the answer needs it."""
    from mibo.web import pagetext  # noqa: PLC0415 start: off the window path

    async def ask_model(system: str, messages: list[dict]) -> str:
        with purpose("operate"):
            return await agent.models.ask(system, messages, agent.llm_dm_model, max_tokens=READ_ANSWER,
                                          disable_thinking=True, temperature=0.2, json_object=True)

    async def text(more: str = "") -> dict:
        return await _act_on(home, place, [{"do": "read", "what": str(step.get("what") or ""), "more": more}], lookups)
    out = await text()
    found = (out.get("texts") or [None])[0]
    if out.get("status") != "ok" or found is None:
        return out

    async def more(how: str) -> tuple[str, bool]:
        got = ((await text(how)).get("texts") or [{}])[0]
        return str(got.get("text") or ""), bool(got.get("goes_on"))
    part = step.get("section")
    question = str(step.get("question") or "")
    reading = await pagetext.answer(ask_model, question, found["text"], search.page_room(agent), more=more, goes_on=found["goes_on"],
                                    look_for=str(step.get("look_for") or ""), part=part if type(part) is int else -1)
    lookups.crossing.saw(crossing.OUTSIDE, f"{crossing.SIGNED_IN}: {crossing.place_of(str(out.get('url') or ''))}", found["text"])
    return {**out, "lines": [*out["lines"], f"{reading.get('found') or 'answer'}: {reading.get('answer') or ''} ({reading.get('read')})"]}


async def _act_on(home, place: places.Place, steps: list[dict], lookups) -> dict:
    op = "page_act" if place.kind == "page" else "window_act"
    out = await _desk(home, op, 1200, conversation=lookups.conversation, hwnd=place.handle, tab=place.tab, steps=steps,
                      lang=i18n.step_lang(home))
    _moved(place, out)
    return out


def _moved(place: places.Place, out: dict) -> None:
    """A page whose tab stood behind the one the person looks at was opened anew in a window of its own: the place is that page now."""
    if out.get("moved"):
        place.handle, place.tab = out["hwnd"], str(out.get("tab") or "")


async def act(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    refusal = await _programs_on(agent, home, lookups)
    if refusal:
        return refusal
    place = await _place_of(home, lookups.conversation, str(args.get("place") or "").strip())
    if isinstance(place, str):
        return place
    if place.kind not in ("page", "window"):
        return f"Error: act works in pages and programs' windows; place {place.id} is a {place.kind}."
    if lookups.desk_held:
        return f"(nothing more is done this turn: {lookups.desk_held}. Tell them how far it got.)"
    steps = list(args.get("steps") or [])
    refused = _invalid(steps) or file_floor(steps, lookups)
    for step in steps if not refused else ():
        if step.get("do") == "go":
            step["url"] = given.as_opened(step.get("url"))
            refused = refused or await given.opens(agent, step["url"], lookups)
    if refused:
        return refused
    lookups.at_work = True
    what = next((str(s.get("what") or "") for s in steps if s.get("what")), "")[:80] or place.title[:80]
    lookups.doing("operate", what)
    lines, noticed, out = [], [], {}
    groups = _groups(steps)
    for i, group in enumerate(groups):
        out = await _away(lookups, _read_step(agent, home, place, group[0], lookups) if group[0].get("do") == "read" else
                          _act_on(home, place, group, lookups))
        lines += out.get("lines") or ([out["line"]] if out.get("line") else [])
        noticed += [out["noticed"]] if out.get("noticed") else []
        # Steps the app left undone are planned anew from the look below, the reads after them too.
        if out.get("status") != "ok" or out.get("left"):
            rest = sum(len(g) for g in groups[i + 1:])
            if rest and out.get("status") in ("ok", "failed", "refused"):
                lines.append(f"[not done] the {rest} later step(s) of this act, reads included: plan them from the look below")
            break
    status, url = str(out.get("status") or "no_app"), str(out.get("url") or "")
    if status in ("no_app", "off", "unwatched", "locked"):
        return _not_done(out, lookups, "done")
    if place.kind == "page":
        # Where the page is now, after its own redirects, is given (safety/given.py).
        lookups.took(url)
        place.title, place.where = out.get("title") or place.title, urlsplit(url).hostname or place.where
        lookups.crossing.saw(crossing.OUTSIDE, f"{crossing.SIGNED_IN}: {crossing.place_of(url)}", "\n".join([*lines, *noticed]))
    else:
        lookups.crossing.saw(crossing.LOCAL, f"{crossing.WINDOW}: {place.where}", "\n".join(lines))
    if status == "gone":
        places.drop(lookups.conversation, place.id)
        said = "\n".join([GONE.format(id=place.id), *([fence_pages("\n".join(lines))] if lines else [])])
        # They closed it on their turn: the task goes on from what is in front of them now.
        front = await _front_page(home, lookups.conversation) if out.get("theirs") else None
        return f"{said}\nIn front of them now:\n{await _look_page(agent, home, front, {}, lookups)}" if front else said
    lookups.trace.append({"tool": "operate", "what": what, "out": "\n".join(lines), "status": status})
    body = "\n".join([f"Place {place.id} · {place.kind} · {url or place.where}", fence_pages("\n".join(lines))]
                     + ([f"Noticed: {'; '.join(noticed)}. You judge what it means."] if noticed else []))
    if status in ("stopped", "paused"):
        # How the person ended it: no new act until they ask.
        lookups.desk_held = "they stopped it themselves" if status == "stopped" else "they are using the window themselves"
        lookups.unfinished += 1
    if status in ("failed", "refused") or (status == "ok" and (out.get("left") or steps[-1].get("do") != "read")):
        # What the steps left, as Playwright MCP answers each action with its snapshot: the next act takes its refs from
        # here with no look between. One that ended short has it though a read was to come: its lines say to plan from it.
        now = await (_look_page(agent, home, place, {}, lookups, after=True) if place.kind == "page" else _look_window(agent, home, place, {}, lookups))
        body += f"\nWhat it shows now:\n{now}"
    if status == "declined":
        # A step the app or the person turned down is not tried another way (as a refused command, shell/tool.py).
        return (f"Error: not done (declined): the step marked [declined] was not done and is not tried another way "
                f"this turn. Tell them how far it got.\n{body}")
    if status == NO_ANSWER:
        # The steps after the lines above were sent and got no answer: they may have been done (apppage._ask). The
        # line leads, as in every result that is not done, so the call is marked as one.
        return f"{SENT_NO_ANSWER}\n{body}"
    return body if status == "ok" else f"Error: not done ({status}).\n{body}"
