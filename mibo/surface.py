"""open and look: one way to every place the character works on, a page of the app's browser, another program's
window, a file or a folder (tool-layer-design.json, one_surface; places.py keeps them by id).

open finds what the person named (resolve.py) and opens it either for them to look at (show true: the window raised,
the file in its own program, a page in a tab of the app's browser that the turn's box in the chat brings to the
front), or out of sight for the character to work on (a page in a tab behind the others, a window read where it
is). The app's browser never comes up by itself for a page the character opens or acts in. Opening a site or a program
they named is free; a file opens through the commands and files gate as before (shell/panel.py), and a program on
the never lists is refused (desk/panel.py).

look reads a place as it is now, in the snapshot form the page tools converged on (Playwright MCP's
browser_snapshot and browser_find, Chrome DevTools MCP's take_snapshot, Claude in Chrome's read_page and find,
OpenAI's BrowserToolset read_page, read_page_scoped and find): a text accessibility tree with a ref in brackets on
each control, one grammar for a page and a window; ref reads one part (read_page's ref_id, read_page_scoped's
root), filter interactive keeps the controls, find returns up to twenty lines with refs for words, and an Omitted
line says what was left out and why (BrowserReadV1's omitted: report_limit, private). A Noticed line gives what
the app spotted (a sign-in box, a check for people, a password field, a drawn canvas): hints, never a verdict.
Nothing on the page or in the window is pressed.

act does steps in a page place, out of sight or in the middle, with the verbs the page tools converged on
(Playwright MCP's browser_click, browser_type, browser_select_option, browser_press_key, browser_hover,
browser_drag, browser_wait_for, browser_file_upload, browser_navigate): each step through web/operate.Hands in the
app, so the gate, the reviewer, the watch of what a press sends and the questions in the chat hold as before. The
result is the step lines, what changed, and a Noticed line (what a press sent: method, host, status; the address
and title after; the page's own dialogs), then the page as the steps left it, as Playwright MCP answers each
action with its snapshot. The reply model decides when the task is done; no loop inside the call. A read
step reads the page for a question (web/pagetext.py) with the reply model.
"""
from __future__ import annotations

import asyncio
import os
import time
from urllib.parse import urlsplit

from mibo import places, resolve, search, today
from mibo.model.llm import purpose
from mibo.safety import given
from mibo.web.browsed import NO_ANSWER, SENT_NO_ANSWER, unanswered

# What a read step's reader may answer in, in tokens.
READ_ANSWER = 2000
# A page place whose tab is gone (panels/browser.py's "gone"): closed by them or by its page, or its page could not
# start in the app's browser.
GONE = ("Error: place {id} is closed: its tab is no longer open (it was closed, or its page could not start). Open "
        "the page again if it is still needed.")

OPEN = {"type": "function", "function": {
    "name": "open",
    "description": (
        "Open what they name, as they would find it: a program, a desktop shortcut, a file, a folder, a page or a "
        "site (\"open YouTube\", \"grok bot on my desktop\", \"back to Notepad\"). show true brings it to the middle "
        "for them to see (a page waits behind a box in the chat); left out, it opens out of sight for you to read or "
        "work on. Returns the place id, the candidates when names tie, and a first look of one opened out of sight."),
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
        "See a page, a window, a file or a folder as it is now. With no place: the page in front of them in the "
        "app's browser (\"this page\"), else the place last shown to them. A page or a window comes as lines, each "
        "control with its ref in brackets [12], tables as rows; a long one in parts (from). ref reads one part "
        "whole, filter interactive only the controls, find the lines with these words. A file comes as its text, a "
        "folder as its list, and a Noticed line gives what the app spotted. Nothing is pressed."),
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
                                      "scroll_to", "wait_for", "upload_file", "go", "back", "read"]},
    "what": {"type": "string", "description": "what this step does, in a few words of their language; a question to "
                                              "them shows it"},
    "ref": {"type": "integer", "description": "the control's ref from the latest look"},
    "text": {"type": "string", "description": "type: the text; click, hover or drag without a ref: the words it "
                                              "shows; select_text: the words to select (left out: all of it); "
                                              "scroll_to: scroll until these words show; wait_for: until they show"},
    "submit": {"type": "boolean", "description": "type: press Enter after"},
    "add": {"type": "boolean", "description": "type: add to what the field holds instead of replacing it"},
    "values": {"type": "array", "items": {"type": "string"}, "description": "select_option: the option or options"},
    "keys": {"type": "string", "description": "key: as Playwright names keys, such as Enter, ArrowLeft, Control+A"},
    "double": {"type": "boolean"}, "right": {"type": "boolean"},
    "x": {"type": "number", "description": "click, hover, drag: a point; with ref, from its top left, else on the "
                                           "picture"},
    "y": {"type": "number"},
    "to": {"type": "integer", "description": "drag: the ref it is dropped on"},
    "to_x": {"type": "number", "description": "drag: where it is let go, from to's top left, else as x is"},
    "to_y": {"type": "number"},
    "route": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
              "description": "drag: [x, y] points on the way (drawing a shape), measured as x is"},
    "up": {"type": "boolean", "description": "scroll_to: up instead of down"},
    "gone": {"type": "string", "description": "wait_for: until these words are gone"},
    "file": {"type": "string", "description": "upload_file: the full path of a file they named or a tool found"},
    "url": {"type": "string", "description": "go: the address"},
    "question": {"type": "string", "description": "read: what to find out from the page's whole text"},
    "look_for": {"type": "string"}, "section": {"type": "integer"}},
    "required": ["do", "what"]}
ACT = {"type": "function", "function": {
    "name": "act",
    "description": (
        "Do steps in a page place, by the refs of your latest look of it; drag is for sliders, sorting and "
        "drawing, read for a question on the page's whole text. Each step answers in one line with what changed; "
        "then come what the app noticed (what a press sent, the address and title now, the page's own dialogs) and "
        "the page now, whose refs the next act takes. You decide whether the task is done."),
    "parameters": {"type": "object", "properties": {
        "place": {"type": "string", "description": "the place id; left out for the page in front"},
        # [own choice] Eight steps a call.
        "steps": {"type": "array", "items": _STEP, "minItems": 1, "maxItems": 8}},
        "required": ["steps"]}}}
TOOLS = [OPEN, LOOK, ACT]


def _in_window(home, where: str, key: str) -> dict:
    """A step done in a window (`key`: opened or looked), "where: what was done", for the step log in the page's
    language (i18n.step_lang), and as `told` in English where that differs, which the model reads (dm.py)."""
    from mibo.text import i18n
    page = i18n.step_lang(home)

    def said(code: str) -> str:
        return i18n.t("steplog.desk.inProgram", code, program=where, task=i18n.t(f"steplog.desk.{key}", code))
    what, told = said(page), said("en")
    return {"tool": "desk", "status": "done", "what": what, **({"told": told} if told != what else {}),
            "program": [where], "task": i18n.t(f"steplog.desk.{key}", page)}


def _ask(home, path: str, timeout: float, fields: dict) -> dict:
    from mibo.web.browsed import _ask as ask
    return ask(home, "POST", path, json=fields, timeout=timeout) or {"status": "no_app"}


async def _browser(home, op: str, timeout: float = 60, **fields) -> dict:
    return await asyncio.to_thread(_ask, home, "/api/browser/op", timeout, {"op": op, **fields})


async def _desk(home, op: str, timeout: float = 90, **fields) -> dict:
    return await asyncio.to_thread(_ask, home, "/api/programs/op", timeout, {"op": op, **fields})


async def run(agent, called: dict, args: dict, lookups) -> str:
    if called["name"] == "open":
        return await open_place(agent, args, lookups)
    if called["name"] == "act":
        return await act(agent, args, lookups)
    return await look(agent, args, lookups)


async def _programs_on(agent, home, lookups) -> str:
    """"" when other programs' windows may be read (turnon.py's programs switch, its question asked here), else the
    Error line the call answers with."""
    from mibo import turnon
    if "programs" not in await asyncio.to_thread(turnon.off, home):
        return ""
    return await turnon.use(agent, "programs", "", lookups)


# ---------------------------------------------------------------- open

async def open_place(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    name = " ".join(str(args.get("name") or "").split())[:300]
    show = args.get("show") is True
    if not name:
        return "Error: invalid arguments: name is required"
    tabs = (await _browser(home, "tabs", 15)).get("tabs") or []
    found = await asyncio.to_thread(resolve.find, name, str(args.get("near") or "").strip(), str(args.get("as") or ""),
                                    [t for t in tabs if not t.get("private")])
    if found.kind == "several":
        return (f"Not opened yet: “{name}” could be any of: {' | '.join(found.candidates)}. Call open again with the "
                f"full name of the one they mean, or ask them which.")
    if found.kind == "none":
        listed = f" Programs open now: {', '.join(found.candidates)}." if found.candidates else ""
        return (f"Error: nothing called “{name}” was found: no open tab or window, no file there, no program or "
                f"shortcut in Start or on the Desktop, and no site the app knows.{listed} If a website does what they "
                f"asked, open its address and go on; otherwise ask them where it is.")
    if found.kind == "page" and resolve.address(name):
        # An address it wrote, not a site the app knows by name (safety/given.py).
        refused = await given.opens(agent, str(found.target), lookups)
        if refused:
            return refused
    if found.kind in ("page", "tab"):
        return await _open_page(agent, home, found, show, lookups)
    if found.kind in ("window", "program"):
        return await _open_window(agent, home, found, show, lookups)
    return await _open_file(agent, found, show, lookups)


async def _open_page(agent, home, found: resolve.Resolved, show: bool, lookups) -> str:
    """A page in a tab out of sight, the tab in front and the window left as they are, with show true too: the pane
    comes up only by the person's press on the turn's box in the chat (`_worked`), as Manus says "Manus is using
    Browser" in the conversation and shows its computer when that line is clicked."""
    from mibo.web import signin
    if found.kind == "tab":
        tabs = (await _browser(home, "tabs", 30)).get("tabs") or []
        tab = next((t for t in tabs if t["id"] == found.target), None)
    else:
        url = str(found.target)
        if not show and not signin.chose(home / "runtime" / "desktop", url, "task"):
            return ("Error: they turned off your opening this site on your own. Ask them, or open it with show true "
                    "for them to see.")
        tab = await _browser(home, "place", 60, url=url)
        if unanswered(tab):
            return unanswered(tab)
    if not tab or not tab.get("id"):
        return ("Error: the app's browser is not open, so nothing was opened. For a public page, read_page reads it "
                "without the browser.")
    url = str(tab.get("url") or found.target)
    lookups.took(url)
    place = places.add(lookups.conversation, "page", tab["id"], tab.get("title") or found.title,
                       urlsplit(url).hostname or "")
    await _worked(home, lookups, place)
    if show:
        return (f"Opened {url} for them as place {place.id}, in a tab out of sight: a box in the chat brings it to "
                f"the front when they press it. look with place {place.id} reads it.")
    first = await _look_page(agent, home, place, {}, lookups)
    # The page has loaded by now: the turn's box keeps its own title.
    lookups.browsed(place.where, place.title)
    return f"Opened {url} out of sight as place {place.id}.\n{first}"


async def _worked(home, lookups, place: places.Place) -> None:
    """The turn works in the page of `place`: the app learns its tab for the turn's box in the chat, which a press
    brings to the front (/api/browser/turn), and the box names the page and its site (lookups.ChatLookups.browsed)."""
    await _browser(home, "worked", 15, tab=place.handle, turn=lookups.turn)
    lookups.browsed(place.where, place.title)


async def _open_window(agent, home, found: resolve.Resolved, show: bool, lookups) -> str:
    from mibo.desk import operate
    if not show:
        refusal = await _programs_on(agent, home, lookups)
        if refusal:
            return refusal
    from mibo.text import i18n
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
    place = places.add(lookups.conversation, "window", out["hwnd"], title or program, program, shown=show)
    lookups.trace.append(_in_window(home, program, "opened"))
    if show:
        return (f"{program} is in front of them as place {place.id} ({operate.fence(title)}). look with place "
                f"{place.id} reads its window.")
    first = await _look_window(agent, home, place, {}, lookups)
    return f"{program} is open as place {place.id}, not brought to the front.\n{first}"


async def _open_file(agent, found: resolve.Resolved, show: bool, lookups) -> str:
    from mibo.shell import tool as shell_tool
    path = str(found.target)
    place = places.add(lookups.conversation, found.kind, path, found.title, os.path.dirname(path), shown=show)
    if not show:
        # The first look open promises, read through the same gate as look's: a read that was not done (a no on the
        # folder's question, a file that cannot be read) is told under the place line, so the model keeps the id.
        first = await shell_tool.use_file(agent, "list_files" if found.kind == "folder" else "read_file",
                                          {"path": path}, lookups)
        return f"{path} is place {place.id} ({found.kind}). look with place {place.id} reads it.\n{first}"
    # A file this reply made or changed, or one in the chat's scratch folder where the chat makes its files, is given
    # to the person with present_files, a card under the reply that opens it in the app and has its own Open
    # (shell/library.py): its program is not started over their screen for them, as Claude.ai presents the files it
    # made in the conversation and leaves opening them to the person.
    home = today.runtime_of(agent).parent
    if _made_now(home, lookups.turn, path) or _in_scratch(home, lookups.conversation, path):
        return (f"Not opened: {path} is a file made in this chat; give it to them with present_files, a card under "
                f"your reply that opens it in the app. It is place {place.id}; look with place {place.id} reads it.")
    opened = await shell_tool.use_file(agent, "open", {"path": path}, lookups)
    return f"{opened}\nIt is place {place.id}."


def _in_scratch(home, conversation: str, path: str) -> bool:
    """Whether `path` is in the chat's scratch folder (shell/scratch.py)."""
    from mibo.shell import scratch
    from mibo.shell.grants import norm
    return bool(conversation) and scratch.inside(norm(path), norm(scratch.folder(home, conversation)), True)


def _made_now(home, turn: str, path: str) -> bool:
    """Whether the turn `turn` made, changed or moved the file at `path` (its checkpoints, shell/checkpoint.py)."""
    from mibo.shell.checkpoint import Checkpoints
    kept = Checkpoints(home)
    if not turn or not kept.has(turn):
        return False
    target = os.path.normcase(os.path.realpath(path))
    return any(item["op"] in ("created", "changed", "moved") and os.path.normcase(os.path.realpath(item.get("dest") or item["path"])) == target
               for item in kept.turn(turn).state["items"])


# ---------------------------------------------------------------- look

def _most(agent) -> int:
    """Characters one look may carry: twice the tokens of page the reply model's measured window leaves a result
    (search.py's page room), between the least able model's part and the most a print gives."""
    from mibo.web.pageprint import STATE_MAX, STATE_MOST
    return max(STATE_MAX, min(STATE_MOST, 2 * int(search.page_room(agent))))


def _part(args: dict) -> dict:
    """The part of a place a look asks the app for."""
    return {k: args[k] for k in ("ref", "filter", "find", "from") if args.get(k) not in (None, "")}


def _pictures(agent, args: dict) -> bool:
    """A picture goes along only when asked and the reply model was measured to take pictures (model/abilities.py)."""
    from mibo.model import abilities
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


async def _place_of(home, conversation: str, ident: str):
    """The place a call names, else the page in front, else the place last shown to them: the Place, or the line
    the call answers with when there is none."""
    if ident:
        place = places.get(conversation, ident)
        if place is None:
            listed = "; ".join(p.line() for p in places.all_of(conversation)) or "none"
            return f"Error: there is no place {ident[:20]}. The open places: {listed}"
        return place
    tabs = (await _browser(home, "tabs", 15)).get("tabs") or []
    # A tab in front with no address yet (a new tab, Ctrl+T) has no page to read.
    front = next((t for t in tabs if t.get("front") and t.get("url")), None)
    if front is not None:
        if front.get("private"):
            return ("Error: the page in front is in a private tab: it is not read. Tell them; they can open it in "
                    "an ordinary tab.")
        return places.add(conversation, "page", front["id"], front.get("title") or "",
                          urlsplit(front.get("url") or "").hostname or "", shown=True)
    place = next((p for p in places.all_of(conversation) if p.shown), None)
    if place is None:
        listed = "\n".join(p.line() for p in places.all_of(conversation))
        return ("No page is open in the app's browser and nothing was shown to them in this chat. "
                + (f"The open places:\n{listed}" if listed else "open what they mean first, or ask them which."))
    return place


async def look(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    place = await _place_of(home, lookups.conversation, str(args.get("place") or "").strip())
    if isinstance(place, str):
        return place
    if place.kind == "page":
        return await _look_page(agent, home, place, args, lookups)
    if place.kind == "window":
        refusal = await _programs_on(agent, home, lookups)
        return refusal or await _look_window(agent, home, place, args, lookups)
    from mibo.shell import tool as shell_tool
    return await shell_tool.use_file(agent, "list_files" if place.kind == "folder" else "read_file",
                                     {"path": str(place.handle)}, lookups)


async def _look_page(agent, home, place: places.Place, args: dict, lookups) -> str:
    from mibo.text.textproc import fence_pages
    from mibo.web import signin
    picture = _pictures(agent, args)
    lookups.doing("look", place.title[:80] or place.where)
    out = await _browser(home, "place_look", 120, tab=place.handle, most=_most(agent), picture=picture, **_part(args))
    status = out.get("status")
    if status == "gone":
        places.drop(lookups.conversation, place.id)
        return GONE.format(id=place.id)
    if status == "private":
        return "Error: that tab is private: it is not read."
    if status == "failed":
        return (f"Error: place {place.id} did not answer the look ({out.get('why') or 'no reason given'}); nothing "
                f"came of it. Look again, or open the page again.")
    if status != "ok":
        return unanswered(out, reads=True) or "Error: the app's browser is not open, so the page could not be looked at."
    url = str(out.get("url") or "")
    if not signin.chose(home / "runtime" / "desktop", url, "here" if place.shown else "task"):
        return "Error: they turned off your reading this site on your own. Ask them; do not read it another way."
    place.title = out.get("title") or place.title
    lookups.trace.append({"tool": "look", "what": place.title[:80] or urlsplit(url).hostname or ""})
    if out.get("picture"):
        lookups.pictures.append(f"data:image/jpeg;base64,{out['picture']}")
    head = (f"Place {place.id} · page · {url} · {'in the middle' if place.shown else 'out of sight'} · snapshot "
            f"{out.get('snapshot', 1)}")
    return f"{head}\n{fence_pages(out.get('state') or '')}\n{_closing(out, args, picture)}".rstrip()


async def _look_window(agent, home, place: places.Place, args: dict, lookups) -> str:
    from mibo.desk import operate
    from mibo.text import i18n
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
    lookups.trace.append(step)
    if out.get("picture"):
        lookups.pictures.append(f"data:image/jpeg;base64,{out['picture']}")
    head = (f"Place {place.id} · window · {place.where} · {'in front' if place.shown else 'where it was'} · "
            f"snapshot {out.get('snapshot', 1)}")
    return f"{head}\n{operate.fence(out.get('state') or '')}\n{_closing(out, args, picture)}".rstrip()


# ---------------------------------------------------------------- act

def _named(path: str, lookups) -> bool:
    """A file the person named in their message, or that a file tool's result gave this turn (loop.FINDS_FILES): the
    only files an upload may give a page."""
    want = os.path.normcase(os.path.normpath(path))
    texts = [lookups.said, *lookups.results]
    return any(want in os.path.normcase(text.replace("/", os.sep)) for text in texts)


def file_floor(steps: list[dict], lookups) -> str:
    """Why the steps may not run when one gives a page a file (an upload_file, or any step carrying `file`) that is
    not a full path to an existing file the person named or a tool found this turn; "" when they may."""
    for step in steps:
        if step.get("do") == "upload_file" or step.get("file"):
            path = str(step.get("file") or "")
            if not (os.path.isabs(path) and os.path.isfile(path)):
                return f"Error: invalid arguments: upload_file needs the full path of a file that exists, not {path!r}"
            if not _named(path, lookups):
                return (f"Error: {path} was neither named by them nor found by a tool this turn; nothing was done. "
                        f"Find the file first (list_files or search_files), or ask them which file.")
    return ""


class _Reading:
    """A read step's Hands, for operate.read_page: each read (and each load of more) is one step in the app."""

    def __init__(self, home, tab, lang: str) -> None:
        self.home, self.tab, self.lang = home, tab, lang

    async def act(self, action: dict) -> dict:
        step = {"do": "read", "what": str(action.get("what") or ""), **(
            {"more": action["more"]} if action.get("more") in ("step", "all") else {})}
        out = await _browser(self.home, "place_act", 120, tab=self.tab, steps=[step], lang=self.lang)
        text = (out.get("texts") or [{}])[0]
        return {"status": out.get("status") or "failed", "line": "\n".join(out.get("lines") or []),
                "text": text.get("text", ""), "goes_on": bool(text.get("goes_on"))}


def _groups(steps: list[dict]) -> list[list[dict]]:
    """A read step goes alone, read by the reply model; the steps between reads go to the app together."""
    groups: list[list[dict]] = []
    for step in steps:
        if step.get("do") == "read" or not groups or groups[-1][-1].get("do") == "read":
            groups.append([step])
        else:
            groups[-1].append(step)
    return groups


async def _read_step(agent, home, place: places.Place, step: dict, lang: str) -> tuple[str, str]:
    """A read step, the page's whole text read for its question by the reply model: its status and line."""
    from mibo.web import operate

    async def ask_model(system: str, messages: list[dict]) -> str:
        # The reader of a read step (web/pagetext.py): one JSON answer a call.
        with purpose("operate"):
            return await agent.models.ask(system, messages, agent.llm_dm_model, max_tokens=READ_ANSWER,
                                          disable_thinking=True, temperature=0.2, json_object=True)
    reading = await operate.read_page(ask_model, _Reading(home, place.handle, lang), step,
                                      str(step.get("question") or ""), search.page_room(agent))
    status = str(reading.get("status") or "failed")
    line = str(reading.get("line") or "")
    if status == "ok":
        line += f"\n{reading.get('found') or 'answer'}: {reading.get('answer') or ''} ({reading.get('read')})"
    return status, line


async def _do_steps(agent, home, place: places.Place, steps: list[dict], what: str,
                    lookups) -> tuple[str, str, list[str], list[str]] | str:
    """The steps done in the page, until one does not end ok: (status, the address after, the step lines, what the
    app noticed), or the line the call answers with when the tab or the browser is gone."""
    from mibo.text import i18n
    # The column beside the page and the app's questions in the interface's language.
    lang = i18n.step_lang(home)
    lines: list[str] = []
    noticed: list[str] = []
    status, url = "ok", ""
    for group in _groups(steps):
        if group[0].get("do") == "read":
            status, line = await _read_step(agent, home, place, group[0], lang)
            if status == "gone":
                places.drop(lookups.conversation, place.id)
                return "\n".join([GONE.format(id=place.id), *lines])
            lines.append(line)
        else:
            out = await _browser(home, "place_act", 600, tab=place.handle, steps=group, lang=lang, what=what)
            status = str(out.get("status") or "")
            if status in ("gone", "private", "no_app", ""):
                if status == "gone":
                    places.drop(lookups.conversation, place.id)
                    # The steps done before it closed, theirs and this call's, stand as their lines say.
                    return "\n".join([GONE.format(id=place.id), *lines, *(out.get("lines") or [])])
                return {"private": "Error: that tab is private: nothing is done in it."}.get(
                    status, "Error: the app's browser is not open, so nothing was done.")
            lines += out.get("lines") or []
            if out.get("noticed"):
                noticed.append(out["noticed"])
            url = str(out.get("url") or url)
            place.title = out.get("title") or place.title
        if status != "ok":
            break
    return status, url, lines, noticed


async def act(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    place = await _place_of(home, lookups.conversation, str(args.get("place") or "").strip())
    if isinstance(place, str):
        return place
    if place.kind != "page":
        return f"Error: act works in pages; place {place.id} is a {place.kind}."
    steps = list(args.get("steps") or [])
    if not steps or not all(isinstance(step, dict) for step in steps):
        # ACT's minItems and its items' type, which loop.invalid does not check.
        return "Error: invalid arguments: steps must be a list of one or more step objects"
    for n, step in enumerate(steps, 1):
        # A type with no text would empty the field, a select_option with no values the choice.
        if (step.get("do") == "type" and step.get("text") is None) or (
                step.get("do") == "select_option" and not step.get("values")):
            field = "text" if step["do"] == "type" else "values"
            return f"Error: invalid arguments: {field} is required for {step['do']} (step {n}); nothing was done"
    refused = file_floor(steps, lookups)
    for step in steps:
        if not refused and step.get("do") == "go":
            refused = await given.opens(agent, str(step.get("url") or "").strip(), lookups)
    if refused:
        return refused
    what = next((str(s.get("what") or "") for s in steps if s.get("what")), "")[:80] or place.title[:80]
    lookups.doing("operate", what)
    await _worked(home, lookups, place)
    lookups.away_since = time.monotonic()
    try:
        done = await _do_steps(agent, home, place, steps, what, lookups)
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None
    if isinstance(done, str):
        return done
    status, url, lines, noticed = done
    # Where the page is now, after its own redirects, is given (safety/given.py); the turn's box names the site it is on.
    lookups.took(url)
    if host := urlsplit(url).hostname:
        lookups.browsed(host, place.title)
    if status in ("stopped", "paused", "declined"):
        # How the person ended it: no new act until they ask.
        lookups.errand_held = status
    lookups.trace.append({"tool": "operate", "what": what, "out": "\n".join(lines), "status": status})
    head = f"Place {place.id} · page · {url or place.where} · {'in the middle' if place.shown else 'out of sight'}"
    body = "\n".join([head, *lines] + ([f"Noticed: {'; '.join(noticed)}. You judge what it means."] if noticed else []))
    if status in ("ok", "failed") and steps[-1].get("do") != "read":
        # The page as the steps left it, as Playwright MCP answers each action with its snapshot: the next act
        # takes its refs from here with no look between.
        from mibo.text.textproc import fence_pages
        # Only its print is read: no page judge is asked for what it notices.
        now = await _browser(home, "place_look", 120, tab=place.handle, most=_most(agent), noticed=False)
        if now.get("status") == "ok":
            body += f"\nThe page now · snapshot {now.get('snapshot', 1)}\n{fence_pages(now.get('state') or '')}"
    if status == "declined":
        # A step the app or the person turned down is not tried another way (as a refused command, shell/tool.py).
        return (f"Error: not done (declined): the step marked [declined] was not done and is not tried another way "
                f"this turn. Tell them how far it got.\n{body}")
    if status == NO_ANSWER:
        # The steps after the lines above were sent and got no answer: they may have been done (browsed._ask). The
        # line leads, as in every result that is not done, so the call is marked as one.
        return f"{SENT_NO_ANSWER}\n{body}"
    return body if status in ("ok", "waiting", "paused") else f"Error: not done ({status}).\n{body}"
