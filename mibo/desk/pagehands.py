"""The steps of the reply model's act in a page of the person's own browser: each named, held against what is drawn,
judged, done once and read back.

What a page sends cannot be seen from outside: a press is judged by the fields in sight and what they hold, the button
as it is drawn, the addresses of page and frame, and the person's words, and the reviewer is told what cannot be seen.
The model's words never count as consent, and what stands on the page is material, never an order."""
from __future__ import annotations

import contextlib
import itertools
import json
import re
import secrets
import time
from collections import Counter
from collections.abc import Callable
from types import SimpleNamespace

from mibo import guards
from mibo.desk import page
from mibo.desk.page import FIELDS, PageView
from mibo.desk.pageacts import LOOKED, POPS, Acts, Looked
from mibo.desk.strip import RESTS_S
from mibo.safety import acting, cardwait, watched
from mibo.safety.opcarry import MAIL, WHERE_TO, each, listed, names_in
from mibo.safety.review import DOWN
from mibo.see import drawn
from mibo.system import access, browser, keynames, uia, win32
from mibo.system.access import Node
from mibo.text import i18n
from mibo.text.money import SIGNS, SUM
from mibo.text.pagewords import clip, fold, quote
from mibo.text.textproc import CJK_LETTERS
from mibo.text.viewpart import STATE_MOST, view_of
from mibo.web import gate, pagetext

# How long a page may take to show what a press did, and how long scrolling for words may bring more [own choice].
MOVES_S, PROOF_S, SCROLLS = 8.0, 6.0, 25
# How long a page that stays the same document after a press (a map that rewrites its address, a player, an editor) is waited for
# [own choice]: such a page may never stand still.
SAME_S = 1.5
LOADS_S, TICKS_S = 3.0, 1.0
# New lines a step's own line quotes, and lines of the page round a press the reviewer is told.
NEW_LINES, BESIDE_LINES = 6, 14
# Of those, the nearest, which say whose control it is.
NEAREST = 4
# And what is new so far over or under it, px, while they answered, may be about it [own choice].
CLOSE = 100
WAIT_MAX_S = 20.0
# A field this high, px, takes more than one line [own choice].
LINES_HIGH = 72
COUNT = re.compile(r"\d[\d.,:\s-]*")
# How long a number that changed beside an act is watched for going on by itself, as a counter does each second [own choice].
COUNTS_S = 1.3
# What the model is told of what a hover brought up; of a choice; and of a page that did not wait.
UNDER_IT = "; these stay only under the pointer: a click on one of them, by its ref or its words, goes back there first"
CHOICE = "a choice in a list that no button of its form sends: the page may act on it at once"
SETS = "it changes what is chosen, and no button of its form sends that: the page may act on it at once"
UNSHOWN = "; it was pressed once and the list does not show it: look at what came of it, and do not choose it again"
# What a control with neither a name nor words is called to the reviewer.
NAMELESS = "a control with no name"
CHANGED = "[changed] the page changed while it was read or asked about; nothing was {done}, look again"
THEIRS_NOW = "a page of theirs stands in that window now, which is neither read nor worked: open the page again"
# The same where Mibo works in a window of theirs.
ELSEWHERE = ("they are in another tab of theirs in that window now, which is neither read nor worked: say so, and that it goes on once they "
             "are back in the tab it worked in")
# Controls whose keys change what is chosen in them; the keys that move about in a page or a text, and those that count a number on.
CHOSEN_BY_KEYS = {"combobox", "radio", "slider", "tab", "listitem", "treeitem"}
WITHIN = {"home", "end", "pageup", "pagedown", "arrowup", "arrowdown", "arrowleft", "arrowright"}
STEPS = {"pageup", "pagedown", "arrowup", "arrowdown"}
# The keys that only move about a page, all a sign-in page's form lets pass.
MOVES = {"tab", "escape", "esc", "home", "end", "arrowleft", "arrowright", *STEPS}
# The steps that may open a tab of the page's.
OPENS = {"click", "key", "type"}
READS = {"scroll_to", "scroll", "wait_for", "read", "go", "back", "forward", "hover", "hand_over"}
# How long scroll_to and read may load a page that goes on as it is scrolled, and the characters read brings at most: the text one
# call of the page reader carries, about a token a character in a square script (web/pagetext.py PAGE_MOST). An endless feed took
# 317-387 s for scroll_to and gave 460k-533k characters to read (run 53080922249) [own choice, after the trial].
LOADS_MOST_S, READ_MOST = 30.0, pagetext.PAGE_MOST
# Pieces of text side by side that words to scroll to may be written in [own choice].
RUN = 6
# Words this short are found only as a control's or a text's whole name: "A" stood in "Sauce Labs" (run 53082653230). A Chinese,
# Japanese or Korean character counts twice, as two of them make a word ("更多" in "更多 ▾").
SHORT = 3
# How long a quiet press has to show that it did something before the pointer presses instead [own choice, after the trial:
# Chromium draws a press within a frame or two].
SHOWS_S = 0.3
# And a link to another address, before the pointer presses it: most pages answer within a second or two, and going there twice
# costs nothing [own choice].
LEAVES_S = 3.0
# The keys a click or a drag may hold, by their spellings (engine/surface.py _STEP keys), and how the wheel is told (_STEP scroll).
HOLDS = {"space": "Space", "shift": "Shift", "ctrl": "Ctrl", "control": "Ctrl"}
WHEEL = re.compile(r"(up|down|left|right)(?:\s+(\d+))?", re.I)
# Of the window's picture round a point or a drag: how far round, px at 100 %, and the pixels drawn otherwise that count as a change:
# more than a caret's blink (2 by 24), fewer than two letters swapped in Chrome, about 140 (run 53186123336) [own choice].
AROUND, CHANGED_PX = 200, 64
# How far a channel of a pixel may differ and the pixel still count as drawn the same [own choice].
PIXEL_STEP = 24
# Why a press is free that only leads somewhere: to another address of the site, or to a place on the same page by a fragment that names
# one ("#cite_note-4"); "#" alone, "#!" and "#/" are a script's, which may do anything.
TO_ADDRESS, TO_PLACE = "a link to an address", "a link to a place on the page"
PLACE = re.compile(r"[^!/#\s][^\s]*")
# A control at a point that takes more than this share of the page in view is a surface the page draws on, as a canvas grid, a
# diagram or a map, whose own name says nothing of the point [own choice: 67-80 % in the trials, a card link under 10 %].
SURFACE = 0.25
# And the share of the picture round such a point that may change while the act is read, as a live canvas redraws, before it is
# another thing there [own choice].
REDRAWN = 0.6
# What the reviewer is told of a point on such a surface.
ON_SURFACE = ("a point of a surface the page draws itself (a canvas, a grid or a map drawn as a picture): nothing there has a name of its "
              "own, and the picture round the point is all that tells what it is")
# What the model is told of a control pressed by its name where its drawing says otherwise or cannot be read.
DRAWN_UNREAD = "; what is drawn on it could not be read, so it was pressed by the name the page gives it"
DRAWN_OTHER = "; it is drawn as {words}, not as its name"
# What the model is told of each wall (page.WALLS); and of a page that is a check for people itself.
WALL_SAYS = {
    "sign in": "the page asks them to sign in: they do it themselves in that window, with their own password manager; where the task "
               "needs it, an act step hand_over gives them the window and goes on once they have",
    "check": "a frame of the page is a check for people: that is theirs to do in that window, and its frame is never clicked or dragged "
             "for them; the page's own controls are worked as any",
    "payment": "the page holds a payment form: card details and paying are theirs to do in that window; tell them what it shows, and "
               "an act step hand_over gives them the window and goes on once they have",
    "box": "an optional sign-in box of another site lies over the page: signing in there is theirs to do; the page's own content and "
           "controls are read and worked as any"}
CHECK_PAGE = ("the page is a check for people: proving they are human is theirs to do in that window, and nothing on it is clicked, "
              "dragged or typed for them; an act step hand_over gives them the window and goes on once they have")
# How a turn of theirs ends where they closed the page.
CLOSED_NOW = "they closed the page"
# What a look that lists only what is in view says of the rest, by where it lies (page._beyond); words scroll_to finds below this
# share of the view bring what follows them into it too, where the two fit in that share [own choice].
FOOT = 2 / 3
BEYOND = {"above": " (the page goes on above it)", "below": " (the page goes on below it)", "both": " (the page goes on above and below it)"}


class PageHands:
    """One window's page worked for one turn. `desk` is what stands round it: `held()` how the person holds the run,
    `mode()`, `review(action)`, `ask(card)`, `said()` their words, `acted()` and `saw(card)` told of what went out,
    `read_drawn(picture)` the words a model that takes pictures reads off a cut-out ("" where none does), `busy()`, `cue(x, y)`,
    `doing(words)` what the pill says of the step under way."""

    def __init__(self, view: PageView, desk: SimpleNamespace, allowed: gate.Allowed, lang: str = "en"):
        self.view, self.desk, self.allowed, self.lang = view, desk, allowed, lang
        view.closed, view.elsewhere = self.closed, desk.elsewhere
        self.acts = Acts(view, halted=desk.held, busy=desk.busy, cue=desk.cue)
        # What was typed and not sent yet: {"ident", "field", "text", "before"}; the acts done in this run, with the page
        # after each; the answers given to acts in this run.
        self.typed: list[dict] = []
        self.done: dict[tuple, int] = {}
        self.answers: dict[tuple, bool] = {}
        # The sites closed when the page was last read, which a look standing on that reading must not show.
        self.read_closed: frozenset[str] | None = None
        self.verdicts: dict[str, object] = {}
        # The steps of the call under way and the place of the one being done; the acts among them a review passed along with an
        # earlier one, by their place: each as it was told, the lines it was told with, the person's words then and the verdict;
        # whether the page changed since the look the steps were planned on.
        self.plan: list[dict] = []
        self.at = 0
        self.ahead: dict[int, tuple] = {}
        self.changed = False
        self.what = ""
        self.used = False
        # Where the pointer last stood for something to come up, and what did, by its id: its role and its name.
        self.over: Callable[[], tuple[int, int]] | None = None
        self.brought: dict[int, tuple[str, str]] = {}
        # The window's tabs as a step began, by their keys, and the one worked in then; the picture before an act and the box of it that act is about
        # (`_pictured`); the address a link press is to go to.
        self.tabs_then: set[str] = set()
        self.tab_then = ""
        self.was: tuple | None = None
        self.goes = ""
        # The keys the step holds through its click or drag, for the reviewer.
        self.holding = ""
        # The card of the step's act as the reviewer and the person left it: a press read as costly is never made twice.
        self.read_as: dict | None = None

    # --- looking

    def look(self, payload: dict) -> dict:
        """The page printed whole or the part asked for, what was left out and what the app noticed."""
        view, most = self.view, min(int(payload.get("most") or 0) or 6000, STATE_MOST)
        before = False
        ref, start = payload.get("ref"), payload.get("from") or 0
        piece = ref is not None or payload.get("filter") == "interactive" or payload.get("find") or start
        # A part and the look an act ends with stand on the last reading where the page is as it was then, had come and no site was
        # closed since; words are found in the whole page, and a ref out of view is read with it.
        closed = self._closed_sites()
        again = view.loading or closed != self.read_closed or not (piece or payload.get("after") is True)
        self.read_closed = closed
        whole = bool(payload.get("find")) or (ref is not None and ref not in view.nodes)
        with view.sight:
            try:
                if not self.in_front():
                    return {"status": "gone", "line": "[gone] its tab was closed"}
                state = view.look(most, again=again, whole=whole)
            except Looked:
                if not view.looks:
                    raise
                # What was read stands in for a look that would take their page away.
                state, before = view.printed(most), True
        if view.taken_over and self._back():
            state = view.look(most)
        if view.taken_over:
            return self._theirs("")
        closed = self.closed(view.url)
        if closed:
            return {"status": "refused", "line": f"{closed}; the page was not read"}
        left = [f"lines {a + 1}-{b} are not shown (report_limit): look from {a + 1} goes on, or find" for a, b in view.cut]
        if view.bounded and view.beyond:
            left.append(f"only what is in view is listed{BEYOND[view.beyond]}: find, scroll_to or read reach the rest of the page")
        if piece:
            state, part = view_of(view.lines, view.spans, ref=ref, interactive=payload.get("filter") == "interactive",
                                  find=str(payload.get("find") or "")[:200], start=start, most=most)
            left = [part] if part else []
        if view.left:
            left.append(f"{view.left} other tabs of theirs in this window are not read (private)")
        if not before:
            self._judged()
        noticed = self.noticed()
        if before:
            noticed.insert(0, "this is the page as read before: its tab stands behind the page the person is looking at, which is not "
                              "taken from them; an act on it opens it anew in a window of its own")
            if payload.get("picture") is True:
                left.append("no picture: the window shows the page they are looking at")
        found = {"status": "ok", "state": state, "url": view.url, "title": view.title, "snapshot": view.looks,
                 "omitted": "; ".join(left), "noticed": "; ".join(noticed)}
        if payload.get("picture") is True and not before:
            with view.sight:
                found["picture"] = view.picture()
        return found

    def _judged(self) -> None:
        """A page whose lines cannot tell what it asks of the person goes to the page judge once (page.PageView.doubt). Not left to
        the full set's helpers alone: a check for people is never done for them."""
        seen = self.view.doubt()
        if seen:
            self.view.judged[(self.view.url, self.view.title)] = self.desk.judge(seen, seen.pop("hints"))
            self.view.walls()

    def noticed(self) -> list[str]:
        view, out = self.view, []
        if view.wall:
            out.append(CHECK_PAGE if view.walled == "check" else WALL_SAYS[view.wall])
        if view.walled == "sign in" and view.wall != "sign in":
            out.append(WALL_SAYS["sign in"])
        if view.loading:
            out.append("the page is still loading: what the look shows may be only part of it, so look again in a moment before "
                       "judging what it holds")
        if view.shell.doc is not None and not view.url and not view.taken_over and not view.loading:
            out.append("the page tells no address of its own, so it is not read or worked")
        if view.asks:
            out.append(f"the browser itself asks them something, which is theirs to answer: {quote(view.asks)}")
        if view.shell.doc is not None and not gate.web(view.url) and view.url and not view.loading:
            out.append("this is one of the browser's own pages or a file, not a web page: it is not read or worked")
        return out

    def _theirs(self, mark: str = "[gone] ") -> dict:
        """What a look or a step answers with while a tab of theirs is in front."""
        if self.view.mine:
            return {"status": "gone", "line": f"{mark}{THEIRS_NOW}"}
        return {"status": "failed", "line": f"{mark and '[failed] '}{ELSEWHERE}"}

    def _back(self) -> bool:
        """The tab worked in put in front again, where they let the work go on after they had gone to another."""
        tab = self.view.own_tab() if self.desk.goes_on() else None
        if tab is None:
            return False
        self.acts.to_tab(tab)
        self.view.settle(MOVES_S)
        return not self.view.taken_over

    def in_front(self, showing: bool = False) -> bool:
        """The tab of this page in front of its window, where another page of Mibo's stands there; False where its tab was closed.
        Never in place of a page shown to the person this turn, nor in the window they are in (Looked), but to show them this one,
        once they are still and with their keys kept."""
        view = self.view
        if len(view.own) <= 1:
            return True
        view.shell.tabs = page.tabs_of(view.hwnd)
        view._tabs_told()
        if not view.aside:
            return True
        tab = next((one for one in view.shell.tabs if one.key() == view.worked), None)
        if tab is None:
            return False
        if showing:
            self.acts.in_one_go(lambda: access.press(tab), checked=False)
        elif self.desk.shown(view.hwnd, next((one.key() for one in view.shell.tabs if one.read(access.SELECTED)), "")):
            raise Looked(LOOKED)
        else:
            self.acts.to_tab(tab, unseen=True)
        view.settle(MOVES_S)
        return not view.aside

    def _closed_sites(self) -> frozenset[str]:
        return frozenset(row["key"].lower() for row in self.allowed.table.rows("site") if row["decision"] == "deny")

    def closed(self, url: str) -> str:
        """Why the site of an address is not read or acted on (the person's Never allow row), "" when it is open."""
        site = gate.site_of(url)
        return f"the person's rule never allows acting on {site}" if self.allowed.decision(site) == "deny" else ""

    # --- one act call

    def steps(self, steps: list[dict]) -> dict:
        """Each step until one ends it: {"status", "lines", "noticed", "url", "title", "texts", "left"}; "left" counts the steps
        not done where the page changed under steps that went through."""
        view, lines, texts, status = self.view, [], [], "ok"
        if not view.lines:
            self.look({})
        before = (view.url, view.title)
        dialog = view.asks
        self.plan, self.ahead, self.changed, undone, theirs = steps, {}, False, 0, False
        for n, step in enumerate(steps):
            self.at = n
            result = self._beside_them(step)
            status, theirs = result["status"], bool(result.get("theirs"))
            lines.append(result["line"])
            if "text" in result:
                texts.append({"text": result["text"], "goes_on": bool(result.get("goes_on"))})
            left = len(steps) - n - 1
            # The result of a call that ends here is given with a look at the page as it is now (engine/surface.py act).
            if result.get("resumed"):
                lines.append("[look] they let you go on: they may have changed something in the window; plan from the look below")
                status = "failed"
                break
            if status in ("stopped", "paused", "declined", "refused", "review_down", "gone"):
                break
            if left and status != "ok":
                lines.append(f"[not done] the {left} step(s) after it: it did not work; plan them from the look below")
                break
            self.changed = self.changed or bool(result.get("moved"))
            if left and self.changed and (result.get("away") or max(self.ahead, default=0) <= n):
                lines.append(f"[not done] the {left} step(s) after it: the page changed; plan them from the look below")
                undone = left
                break
        if self.acts.stood is not None:
            with contextlib.suppress(Exception):
                self.acts.let_go()
            # What came up under the pointer goes with it.
            view.nodes = {i: node for i, node in view.nodes.items() if i not in self.brought}
            view.stepped = True
        said = []
        if view.url != before[0]:
            said.append(f"the address is now {clip(view.url, 200)}")
        if view.title != before[1]:
            said.append(f"the title is now {quote(clip(view.title, 80))}")
        if view.asks and view.asks != dialog:
            said.append(f"the browser itself asks them: {quote(view.asks)}")
        unsent = [quote(clip(t["field"], 60)) if t["field"] else "a field" for t in self.typed]
        if unsent:
            said.append(f"typed into {', '.join(dict.fromkeys(unsent))} and not sent or saved yet")
        said += [line for line in self.noticed() if line in (CHECK_PAGE, *WALL_SAYS.values())]
        # "theirs": they closed the page on their turn (hand_over).
        return {"status": status, "lines": lines, "noticed": "; ".join(said), "url": view.url, "title": view.title, "texts": texts, "left": undone,
                "theirs": theirs}

    def _beside_them(self, step: dict) -> dict:
        """One step, done again in place where it waited for a person who went on working in another window and left this one and its
        page as they were: nothing of it was done, and planning it anew would cost a look and a request. "resumed" where they let it go
        on otherwise."""
        view, mine = self.view, self.ahead.get(self.at)
        where = (view.url, view.title)
        while True:
            carried = self.acts.carried
            with view.sight, view.stepping(step.get("do") in OPENS and (step.get("do") != "type" or step.get("submit") is True)):
                result = self.step(step)
            if result["status"] != "paused" or not self.desk.resumed():
                return result
            # A step paused after a part of it was done (typed, then held up before its Enter) would do that part twice.
            if self.acts.carried != carried or not self.desk.rested(view.hwnd):
                return {**result, "resumed": True}
            view.read()
            if (view.url, view.title) != where:
                return {**result, "resumed": True}
            if mine is not None:
                # What the reviewer passed along for it stands for the step done again, held against the page as any time.
                self.ahead[self.at] = mine

    def step(self, step: dict) -> dict:
        why = self.desk.held()
        if why:
            return {"status": why, "line": f"[{why}]"}
        try:
            if not self.in_front():
                return {"status": "gone", "line": "[gone] its tab was closed: the steps above stand as their lines say"}
        except Looked as e:
            return {"status": "failed", "line": f"{e}: the steps above stand as their lines say"}
        if self.view.taken_over and not self._back():
            return self._theirs()
        self.tabs_then, self.tab_then, self.was, self.goes = {tab.key() for tab in self.view.shell.tabs}, self.view.worked, None, ""
        self.holding, self.read_as = "", None
        do = str(step.get("do") or "")
        self.what = clip(" ".join(str(step.get("what") or "").split()), 80)
        self.desk.doing(self.what)
        if not win32.alive(self.view.hwnd):
            return {"status": "gone", "line": "[gone] the window closed: the steps above stand as their lines say"}
        if self.desk.mode() != "auto" and do not in READS:
            return {"status": "failed", "line": f"[read-only] {do}: the person set acting to read only, so nothing was done"}
        try:
            barred = self._barred(do)
            result = {"status": "refused", "line": barred} if barred else self._do(do, step)
        except uia.Refused as e:
            line = str(e)
            word = line[1:line.index("]")] if line.startswith("[") and "]" in line else "failed"
            result = {"status": word if word in ("stopped", "paused", "refused", "gone") else "failed", "line": line}
        except Exception as e:
            result = {"status": "failed", "line": f"[failed] {do}: {uia.reason(e)}; look again"}
        self.used = self.used or (result["status"] == "ok" and do not in ("scroll_to", "wait_for", "read"))
        return result

    def _barred(self, do: str) -> str:
        """Only web pages are worked, on sites the person left open: read again before every step."""
        url = page.shell_now(self.view.hwnd)
        url = url.doc.value if url.doc is not None else ""
        if do == "go" or (not url and self.view.shell.dialogs):
            return ""
        if self.view.walled == "check" and do not in READS:
            return f"[handover] {CHECK_PAGE}; nothing was done"
        if not url and self.view.shell.doc is not None:
            return "[refused] the page tells no address of its own: nothing is done in it"
        if url and not gate.web(url):
            return "[refused] this is one of the browser's own pages or a file, not a web page: nothing is done in it"
        closed = self.closed(url)
        if closed:
            return f"[refused] {closed}; nothing was done. Ask them"
        if url and self.view.url and gate.site_of(url) != gate.site_of(self.view.url):
            self.view.read()
            raise uia.Refused(f"[stale] the page went to {gate.site_of(url)} since your look; nothing was done. Look again")
        return ""

    def _do(self, do: str, step: dict) -> dict:
        if do in ("click", "upload_file"):
            return self._click(step) if do == "click" else self._upload(step)
        if do == "type":
            return self._type(step)
        if do == "select_option":
            return self._choose(step)
        if do == "key":
            return self._key(step)
        if do == "hover":
            ident, before = self._target(step), set(self.view.nodes)
            x, y = self._point(step)
            self.acts.hover(x, y)
            # What it brought up goes away with the pointer: the steps after it stand on it.
            out = {**self._after(f"[ok] hover {self._at(step)}", tell=True), "moved": False}
            node = self.view.nodes.get(ident)
            self._comes_up((lambda: self.acts.point(self.acts.shown(self.view.fresh(node)))) if node is not None else lambda: (x, y), before)
            return {**out, "line": out["line"] + (UNDER_IT if self.brought else "")}
        if do == "drag":
            return self._drag(step)
        if do == "select_text":
            return self._select_text(step)
        if do == "scroll_to":
            return self._scroll(str(step.get("text") or ""), step.get("up") is True)
        if do == "wait_for":
            return self._wait(str(step.get("text") or ""), str(step.get("gone") or ""))
        if do == "go":
            return self._go(str(step.get("url") or ""))
        if do in ("back", "forward"):
            url = self.view.url
            self.acts.back(forward=do == "forward", went=self._went, within=LEAVES_S)
            out = self._after(f"[ok] {do}", tell=False, moved=True, leaves=True)
            if out["status"] == "ok" and self.view.url == url:
                return {**out, "status": "failed", "line": f"[failed] {do}: the window stayed at {clip(url, 160)}; look before pressing it again"}
            return out
        if do == "scroll":
            return self._wheel(step)
        if do == "read":
            return self._read(str(step.get("more") or ""))
        if do == "hand_over":
            return self._hand_over()
        return {"status": "failed", "line": f"[failed] no step {do[:20]!r}"}

    # --- their turn

    def _hand_over(self) -> dict:
        """What is theirs to do (signing in, a check for people, paying) put in front of them. The run waits on the pill, as a question
        does, until they press Continue or the page no longer asks it of them, moved on or was closed; the look after it is fresh."""
        view = self.view
        # The window where it belongs, not held in sight at the edge of the screen: they work in it now.
        with view.sight.rests():
            self.in_front(showing=True)
            was = (view.url, self._asks_them())
            self.desk.their_turn(view.hwnd, view.worked, self.what)
            why = self._their_turn(was)
        if why.startswith("["):
            return {"status": why[1:why.index("]")], "line": why}
        if why == CLOSED_NOW:
            return {"status": "gone", "line": f"[gone] their turn is over: {CLOSED_NOW}", "theirs": True}
        return {"status": "ok", "line": f"[ok] their turn is over: {why}; plan the rest from the look below", "moved": True, "away": True}

    def _their_turn(self, was: tuple[str, bool]) -> str:
        """Why their turn is over, or the line of a turn that ended short: stopped, or nothing came of it while a question waits."""
        end, seen = time.monotonic() + cardwait.WAIT_S, ""
        while True:
            # A page they closed leaves the turn theirs (strip.YOURS): the look after it waits until they rest where they went, as the
            # page in front then is where the task goes on, or until Continue; their Stop meanwhile still stops it.
            gone, held = not win32.alive(self.view.hwnd), self.desk.held()
            if held == "stopped":
                return "[stopped] they stopped it on their turn"
            if gone and (not held or win32.idle_s() >= RESTS_S):
                self.desk.go_on()
                return CLOSED_NOW
            if not held:
                return "they pressed Continue"
            if time.monotonic() >= end:
                self.desk.go_on()
                return f"[failed] their turn: nothing came of it in {cardwait.WAIT_S / 60:g} minutes; ask them whether they still want it"
            time.sleep(TICKS_S)
            now = "" if gone else self._moved_on(was)
            # Twice the same, a second apart: a page between two of its own steps is not taken for done.
            if now and now == seen:
                self.desk.go_on()
                return now
            seen = now

    def _asks_them(self) -> bool:
        """Whether the page holds what is theirs alone: a wall (page.WALLS) or a secret field."""
        return bool(self.view.wall) or any(map(self.view.secret, self.view.nodes.values()))

    def _moved_on(self, was: tuple[str, bool]) -> str:
        """Why the page waits on them no more, "" while it does or cannot be told: they are at work in it, or it is out of sight."""
        view = self.view
        if win32.idle_s() < RESTS_S:
            return ""
        try:
            if win32.covered_whole(view.hwnd):
                return ""
            tabs = {tab.key() for tab in page.tabs_of(view.hwnd)}
            if view.worked and tabs and view.worked not in tabs:
                return CLOSED_NOW
            view.read()
        except Exception:
            # A page being replaced goes away under the read, a window they close under the look at it.
            return ""
        url, asked = was
        if view.taken_over or view.aside or (asked and self._asks_them()):
            return ""
        if asked:
            return "the page no longer asks it of them"
        return f"the address is now {clip(view.url, 200)}" if view.url != url else ""

    # --- finding what a step is about

    def _comes_up(self, over: Callable[[], tuple[int, int]], before: set[int]) -> None:
        """What the pointer brought up `over` a point of the page, beside the controls there `before`."""
        self.over = over
        self.brought = {i: (self.view.roles[i], n.name) for i, n in self.view.nodes.items() if i not in before}

    def _again(self, entry: tuple[str, str] | None = None) -> int | None:
        """The pointer back where something came up under it, and the id that `entry` of it has now."""
        self.acts.hover(*self.over())
        end = time.monotonic() + self.view.waits
        while entry is not None:
            self.view.read()
            hits = [i for i, n in self.view.nodes.items() if (self.view.roles[i], n.name) == entry]
            if len(hits) == 1:
                self.brought[hits[0]] = entry
                return hits[0]
            if time.monotonic() >= end:
                raise uia.Refused(f"[failed] {quote(clip(entry[1], 40))} does not come up under the pointer any more; nothing was done. Look again")
            time.sleep(0.1)
        return None

    def _target(self, step: dict, planned: bool = False) -> int | None:
        """The id a step names, by its ref or by the words the control shows; None for neither. One that a hover brought up and that
        went away with the pointer is brought up again, but not for a step that is only `planned`."""
        ref = step.get("ref")
        if isinstance(ref, str) and ref.isdigit():
            ref = int(ref)
        if ref is not None:
            if ref not in self.view.nodes and ref in self.brought and not planned:
                return self._again(self.brought[ref])
            self.view.node(ref)
            return ref
        words = str(step.get("text") or "") if step.get("do") in ("click", "hover", "drag") else ""
        if not words:
            return None
        # A page may set two characters of a button apart.
        want = "".join(words.split()).casefold()
        ways = [lambda name: "".join(name.split()) == want, *([lambda name: want in "".join(name.split())] if not _short(want) else [])]
        for k, fits in enumerate(ways):
            if k and self._words_at(words, exact=True) is not None:
                # Plain words that are exactly these come before a control that only holds them.
                return None
            hits = [i for i, n in self.view.nodes.items() if fits(n.name.casefold())]
            came = [entry for entry in self.brought.values() if fits(entry[1].casefold())]
            if not hits and came and not planned:
                self._again(came[-1])
                hits = [i for i, n in self.view.nodes.items() if fits(n.name.casefold())]
            elif not hits and self.acts.stood is not None:
                # What a hover brought up.
                self.view.read()
                hits = [i for i, n in self.view.nodes.items() if fits(n.name.casefold())]
            # Of one within another, the inner one.
            hits = [i for i in hits if not any(self.view.nodes[i].key() in {n.key() for n in self.view.nodes[other].above()} for other in hits if other != i)]
            if len(hits) == 1 and self._entry_words(self.view.nodes[hits[0]], want):
                return None
            if len(hits) > 1:
                raise uia.Refused(f"[failed] {len(hits)} controls show {quote(clip(words, 40))}: "
                                  f"{', '.join(self.view.describe(i) for i in hits[:6])}; nothing was done. Give the ref")
            if hits:
                return hits[0]
        if self.view.bounded:
            # Words out of view are found in the whole page.
            self.view.read()
            return self._target(step, planned)
        return None

    def _entry_words(self, node: Node, want: str) -> bool:
        """Whether the words are one entry of a drawn list that a page tells as one control: entries under each other, all alike. Pressed
        is where they stand, and not the box, which would take the first."""
        lines = [k for k in node.under() if k.role == "text" and not k.kids and k.name.strip()]
        return node.role == "group" and len(lines) > 1 and any("".join(k.name.split()).casefold() == want for k in lines) and len(
            {(k.rect[0], k.rect[3]) for k in lines}) == 1 and len({k.rect[1] for k in lines}) == len(lines)

    def _words_at(self, words: str, alone: bool = False, exact: bool = False) -> Node | None:
        """Plain words of the page that a step is to click on: they answer no press of their own that the page tells of; those in
        sight before those scrolled away, which the step brings into sight. `alone`: they stand in one place, or it is not known which
        is meant; `exact`: the whole words alone, as short ones are always."""
        want = uia.norm(words).casefold()
        for fits in (lambda name: name == want, *([lambda name: want in name] if not _short(want) and not exact else [])):
            found = [n for n in self.view.open_parts() if n.role in ("text", "img", "listitem", "group") and fits(n.name.casefold())]
            found = [n for n in found if not n.off] or found
            # A text and the boxes it lies in are one place.
            places = [n for n in found if n.rect[2] and not any(other in n.above() for other in found)]
            if len(places) > 1 and alone:
                raise uia.Refused(f"[failed] the page says {quote(clip(words, 40))} in {len(places)} places; nothing was done. Give the ref, a point "
                                  "of the picture, or more of the words there")
            if found:
                return min(found, key=lambda n: n.rect[2] * n.rect[3])
        return None

    def _point(self, step: dict, ref: str = "ref", x: str = "x", y: str = "y") -> tuple[int, int]:
        """The point of the screen a step means: on a control, from its top left where x and y are given, else on the last
        picture."""
        at = (step.get(x), step.get(y))
        given = all(isinstance(v, (int, float)) for v in at)
        ident = step.get(ref) if ref != "ref" else self._target(step)
        if ident is not None:
            node = self.acts.shown(self.view.live(ident))
            return self._open((round(node.rect[0] + at[0]), round(node.rect[1] + at[1])) if given else self.acts.point(node))
        if given:
            return self._open(self.view.on_screen(*at))
        words = self._words_at(str(step.get("text") or ""), alone=True) if ref == "ref" and step.get("text") else None
        if words is not None:
            return self._open(self.acts.point(self.acts.shown(words)))
        raise uia.Refused("[failed] name what it is about: a ref of the latest look, the words it shows, or a point; nothing was done")

    def _open(self, at: tuple[int, int]) -> tuple[int, int]:
        """A point for the pointer, refused where a frame that is neither read nor worked lies uppermost."""
        if self.view.private:
            doc = access.again(self.view.shell.doc)
            here = [n for n in self.view.open_parts(doc) if (doc.off or not n.off) and n.rect[0] <= at[0] < n.rect[0] + n.rect[2]
                    and n.rect[1] <= at[1] < n.rect[1] + n.rect[3]]
            least = min((n.rect[2] * n.rect[3] for n in here), default=0)
            if any(self.view.shut(n) and n.rect[2] * n.rect[3] <= least for n in here):
                raise uia.Refused("[refused] a frame of a site they closed, or one that is theirs to fill in, lies there; nothing was done")
        return at

    def _at(self, step: dict) -> str:
        return self.view.describe(step["ref"]) if step.get("ref") is not None else quote(clip(str(step.get("text") or "the point"), 60))

    # --- pressing

    def _click(self, step: dict) -> dict:
        ident = self._target(step)
        point = isinstance(step.get("x"), (int, float)) and isinstance(step.get("y"), (int, float))
        if ident is None or point or step.get("double") or step.get("right") or step.get("keys"):
            return self._click_at(step, ident)
        view, role = self.view, self.view.roles[ident]
        node = view.live(ident)
        if not node.enabled:
            return {"status": "failed", "line": f"[failed] {view.describe(ident)} is disabled; nothing was pressed"}
        if (role in ("textbox", "editor", "date") and not node.read(access.READONLY)) or view.secret(node):
            self.acts.quietly(lambda: access.focus(node)) if self.acts.gecko else None
            return {"status": "ok", "line": f"[ok] {view.describe(ident)} is a field: type writes into it, no click is needed"}
        if ident in view.tabs:
            self.acts.press(node, role)
            return self._after(f"[ok] {view.describe(ident)} is the tab in front of this window now", tell=False, moved=True)
        if ident in view.dialogs:
            return self._answer(ident, node, role)
        filled = self._filled_from(node, role)
        if filled is not None:
            return self._choose({**step, "do": "select_option", "ref": filled, "values": [node.name]})
        if role == "combobox" and node.read(access.EXPANDED) == 0 and "haspopup=menu" in str(node.read(access.ARIA_STATES) or ""):
            return {"status": "ok", "line": f"[ok] {view.describe(ident)} is a list to choose from: select_option takes one of its entries"}
        node = self.acts.shown(node)
        seen = self.seen(node, role)
        # What the press is comes first: what is drawn holds back only one that may have an effect outside.
        kind, why = self.kind_of(ident, node, role)
        free = not kind and why in (TO_ADDRESS, TO_PLACE)
        if self._belied(seen, free, node, role):
            return self._told(ident, seen, node)
        closed = self._leads_to_closed(node)
        if closed:
            return {"status": "refused", "line": f"[refused] {view.describe(ident)} goes to a site they closed: {closed}; nothing was opened"}
        was = node.read(access.TOGGLE)
        goes = self._goes(node, ident)
        self.goes = goes

        def press() -> None:
            # A quiet press that shows nothing is made by the pointer; not where it may send, pay or delete, which is never made twice.
            self._pictured(None)
            read = self.read_as
            again = kind in ("", "press") and (read is None or (read["kind"] == "press" and not read.get("unread")))
            self.acts.proof = None if not again else (self._went, LEAVES_S) if goes else self._shows(node, role)
            try:
                self.acts.press(node, role)
            finally:
                self.acts.proof = None
        before = set(view.nodes)
        if kind or (seen.found != drawn.SAME and not free):
            return self._under_pointer(node, role, before, self._outside(kind or "press", why, ident, node, seen, press))
        self._unread(ident, press)
        line = f"[ok] click {view.describe(ident)}" + (DRAWN_UNREAD if seen.found == drawn.UNREAD else DRAWN_OTHER.format(
            words=quote(clip(seen.words, 80))) if seen.found == drawn.OTHER else "")
        if role in ("checkbox", "radio"):
            return self._ticked(ident, line, was)
        return self._under_pointer(node, role, before, self._after(line, tell=True))

    def _belied(self, seen: drawn.Drawn, free: bool, node: Node, role: str) -> bool:
        """Whether a control is left unpressed for what is drawn there, the one place that says so: something else lies over it, or it
        lies out of view; it shows a sum its name does not say; or, for a press that may have an effect outside, other words than its
        name or nothing that can be read. What only leads somewhere (`free`), and a control that opens a part of the page, goes by its
        name, as Playwright's actionability has it (visible, enabled, receives events; no name held against pixels): the reviewer hears
        what is drawn on one that opens, and the model of both."""
        if seen.found in (drawn.COVERED, drawn.OUT):
            return True
        if seen.found not in (drawn.OTHER, drawn.UNREAD):
            return False
        if drawn.costs(seen.words) and not drawn.costs(node.name):
            return True
        # A box to tick and a switch have their words beside them, and an entry of a list its own in small letters: where those cannot be
        # read the reviewer is told so.
        ticked = (role in ("checkbox", "radio", "listitem") or page.called(node, role) == "switch") and seen.found == drawn.UNREAD
        return not (free or ticked or self._opens(node) or self._laid_over(node) or self._link_of_pictures(node, role))

    @staticmethod
    def _opens(node: Node) -> bool:
        """Whether a control opens and closes a part of the page, or a menu, a list or a dialog of its own."""
        return node.read(access.EXPANDED) in (0, 1) or bool(POPS.search(str(node.read(access.ARIA_STATES) or "")))

    @staticmethod
    def _laid_over(node: Node) -> bool:
        """Whether a control holds nothing and lies over other controls of the page, as a part that opens as a whole does: what is drawn
        there is theirs (National Rail's empty "Plan Your Journey" over its journey form, run 53294459534)."""
        x, y, wide, high = node.rect
        holder = next(node.above(), None)
        return not node.kids and holder is not None and any(
            k is not node and (k.role in page.PRESSED or k.role in FIELDS) and x <= k.rect[0] and y <= k.rect[1]
            and k.rect[0] + k.rect[2] <= x + wide and k.rect[1] + k.rect[3] <= y + high for k in holder.under())

    def _leads_to_closed(self, node: Node) -> str:
        """Why the address of a link, or of the one a part of it stands in, is not opened; "" when it is open."""
        link = next((n for n in (node, *node.above()) if n.role == "link" and gate.web(n.value)), None)
        return self.closed(link.value) if link is not None else ""

    def _under_pointer(self, node: Node, role: str, before: set[int], out: dict) -> dict:
        """A press that nothing came of, with the pointer put where it was made: many menus open under that alone. Not while the person
        is at the keyboard or the mouse, who would be waited for."""
        if out["status"] != "ok" or out["moved"] or role not in (*page.CONTROLS, "clickable") or self.acts.stood is not None or (
                win32.idle_s() < browser.rests()):
            return out
        with contextlib.suppress(uia.Refused):
            self.acts.hover(*self.acts.point(self.acts.shown(self.view.fresh(node))))
            came = self._after("", tell=True)
            self._comes_up(lambda: self.acts.point(self.acts.shown(self.view.fresh(node))), before)
            if self.brought:
                return {**out, "line": out["line"].partition("; nothing on the page changed yet")[0] + "; it opens under the pointer" + came["line"] + UNDER_IT}
        self.acts.let_go()
        return out

    def _ticked(self, ident: int, line: str, was) -> dict:
        end = time.monotonic() + TICKS_S * self.view.waits
        while True:
            self.view.nodes[ident] = now = access.again(self.view.nodes[ident])
            states = page.states_of(now, self.view.roles[ident])
            if now.read(access.TOGGLE) != was or "checked" in states or time.monotonic() >= end:
                break
            time.sleep(0.1)
        if now.read(access.TOGGLE) == was and "checked" not in states:
            return {"status": "failed", "line": f"{line.replace('[ok]', '[failed]')}: it shows no change; look again"}
        return {"status": "ok", "line": f"{line}, read back and it is {next((s for s in states if 'checked' in s), 'pressed')}"}

    def _click_at(self, step: dict, ident: int | None) -> dict:
        """A click at a point, twice, or with the right button: by the pointer, judged by what the page has there."""
        x, y = self._point(step)
        # The point was told from a control and may lie on another.
        aside = ident is not None and isinstance(step.get("x"), (int, float))
        if aside:
            self.view.read()
            ident = self._listed_at(x, y)
        node = self.view.nodes[ident] if ident is not None else self._under(x, y)
        closed = self._leads_to_closed(node) if node is not None else ""
        if closed:
            return {"status": "refused", "line": f"[refused] {quote(clip(node.name, 60))} goes to a site they closed: {closed}; nothing was opened"}
        role = self.view.roles.get(ident, "clickable") if ident is not None else "clickable"
        # A point where no control of the page is, but a surface it draws on: what it is called says nothing of the point, and it is
        # held by its picture round the point, which stays much the same while the act is read, as a live canvas only redraws.
        surface = ident is None and self._surface(node)
        name = node.name if node is not None and not surface else str(step.get("text") or "")
        about = node if node is not None and not surface else SimpleNamespace(
            name=name, rect=(x, y, 0, 0), under=lambda: iter(()), above=lambda: iter(()), off=False)
        doubled, right, hold = step.get("double") is True, step.get("right") is True, self._held(step)
        judged = (*self.acts.pictured(), self._around((x, y)), False) if surface else None

        def place() -> tuple[int, int]:
            self.view.read()
            at = self._point(step)
            if surface:
                if not self._surface(self._under(*at)) or self._change(judged) > REDRAWN:
                    raise uia.Refused("[changed] something else lies at that point now; nothing was pressed, look again")
                return at
            now = self._under(*at) if ident is None else self.view.nodes.get(self._listed_at(*at) if aside else ident)
            if (now and (now.key(), now.name)) != (node and (node.key(), node.name)):
                raise uia.Refused("[changed] something else lies at that point now; nothing was pressed, look again")
            return at

        def press() -> None:
            self._pictured(self._around((x, y)), tells=True)
            self.acts.click(x, y, double=doubled, right=right, place=place, hold=hold)
        seen = self.seen(node, role) if node is not None and node.name and not surface else drawn.Drawn(drawn.SAME, name)
        if seen.found in (drawn.OTHER, drawn.COVERED, drawn.OUT):
            return self._told(ident, seen, node, name)
        kind, why = self.kind_of(ident, node, role) if ident is not None else ("press", "a click at a point of the page, whose own answer it does not tell")
        if right:
            kind, why = "press", "a right click, which the page may answer itself"
        if hold and kind in ("", "press"):
            kind, why = "press", f"a click with {self.holding} held, which the page may answer as it likes"
        if kind or seen.found != drawn.SAME:
            return self._outside(kind or "press", why, ident, about, seen, press, surface=surface)
        self._unread(ident, press)
        return self._after(f"[ok] {'double-' if doubled else ''}click {self._at(step)}", tell=True)

    def _held(self, step: dict) -> tuple[int, ...]:
        """The keys a click or a drag holds, as virtual keys: Space, Shift and Ctrl, several joined by +."""
        spelt = [part.strip() for part in str(step.get("keys") or "").split("+") if part.strip()]
        wrong = [part for part in spelt if part.casefold() not in HOLDS]
        if wrong:
            raise uia.Refused(f"[failed] a click or a drag holds Space, Shift or Ctrl, not {quote(clip(wrong[0], 20))}; nothing was done")
        names = list(dict.fromkeys(HOLDS[part.casefold()] for part in spelt))
        self.holding = "+".join(names)
        return tuple(win32.VK[name] for name in names)

    def _listed_at(self, x: int, y: int) -> int | None:
        """The smallest control of the look at a point."""
        here = {i: n.rect for i, n in self.view.nodes.items() if not n.off and n.rect[0] <= x < n.rect[0] + n.rect[2]
                and n.rect[1] <= y < n.rect[1] + n.rect[3]}
        return min(here, key=lambda i: here[i][2] * here[i][3], default=None)

    def _filled_from(self, node: Node, role: str) -> int | None:
        """The open list or field an entry belongs to: a press on the entry is a choice in it."""
        if not _entry(node, role):
            return None
        return next((i for i, n in self.view.nodes.items() if self.view.roles[i] == "combobox" and access.now(n, access.EXPANDED) == 1), None)

    def _under(self, x: int, y: int) -> Node | None:
        """The smallest element of the page at a point."""
        here = [n for n in self.view.open_parts() if n.rect[0] <= x < n.rect[0] + n.rect[2]
                and n.rect[1] <= y < n.rect[1] + n.rect[3] and not n.off]
        return min(here, key=lambda n: n.rect[2] * n.rect[3], default=None)

    def _surface(self, node: Node | None) -> bool:
        """Whether the smallest element at a point is a surface the page draws on, or nothing at all: larger than SURFACE of the page
        in view."""
        doc = self.view.shell.doc.rect if self.view.shell.doc is not None else (0, 0, 0, 0)
        return node is None or node.rect[2] * node.rect[3] > SURFACE * doc[2] * doc[3]

    def seen(self, node: Node, role: str) -> drawn.Drawn:
        """What is drawn where a control is, held against its name; what this computer cannot read is given to the person's
        model, where that takes pictures, as the cut-out alone."""
        found = self.acts.drawn(node, role)
        if found.found in (drawn.OTHER, drawn.UNREAD) and (role not in ("checkbox", "radio") or page.holds_words(node)):
            words = self.desk.read_drawn(self.acts.cut(node))
            if words:
                said = drawn.agree(node.name, words)
                found = drawn.Drawn(said if said != drawn.UNREAD else found.found, words)
        # A field and a list show what they hold or a hint, and their name stands beside them; and small letters of a square script are
        # misread one or two at a time. The reviewer has both readings.
        if (role in FIELDS and found.found in (drawn.OTHER, drawn.UNREAD)) or (found.found == drawn.OTHER and drawn.misread(node.name, found.words)):
            return drawn.Drawn(drawn.PART, found.words)
        return found

    def _link_of_pictures(self, node: Node, role: str) -> bool:
        """A link to an address the page tells, drawn as a picture with words of its own (a cover, a poster): the words read
        off it go to the reviewer in place of the refusal."""
        return role == "link" and gate.web(node.value) and any(n.role == "img" for n in node.under())

    def _told(self, ident: int | None, seen: drawn.Drawn, node: Node | None = None, name: str = "") -> dict:
        """A button whose drawn words are not its name, or cannot be read, or that something else lies over, or that lies out of view: not
        pressed, and the model is told the reason as it is (Playwright's actionability names it too)."""
        what = self.view.describe(ident) if ident is not None else quote(clip(name, 60))
        if seen.found == drawn.OUT:
            return {"status": "failed", "line": f"[failed] {what} lies outside the part of the page in view, and bringing it into view did not: "
                                                "nothing was pressed. It may be a part the page shows only to the keyboard or hides: press what "
                                                "the page shows instead, or scroll_to its words"}
        if seen.found == drawn.COVERED and node is not None and self.acts.clipped(node) is not None:
            return {"status": "failed", "line": f"[failed] {what} lies outside the part of its list or calendar that is shown, where "
                                                f"{quote(clip(seen.words, 80))} stands: nothing was pressed. Move that list on by its own "
                                                "control (a next button or an arrow), or scroll over it, then look again"}
        if seen.found == drawn.COVERED:
            return {"status": "refused", "line": f"[refused] {quote(clip(seen.words, 80))} lies over {what}: it was not pressed. A box or a notice of "
                                                 "the page is answered or closed first, then look again; otherwise it is theirs to press"}
        shows = f"but shows {quote(clip(seen.words, 80))}" if seen.found == drawn.OTHER and seen.words else "but what is drawn there could not be read"
        return {"status": "refused", "line": f"[refused] {what} is called so by the page {shows}: it was not pressed and is not "
                                             "pressed another way. Tell them what it is called and what it shows; they press it "
                                             "themselves in the window if it is what they want"}

    def kind_of(self, ident: int | None, node: Node, role: str, held: dict | None = None, *, keys: str = "", typed: str | None = None,
                chooses: bool = False) -> tuple[str, str]:
        """(the kind of an outside act a press is, a key `keys`, a text `typed` or a choice (`chooses`), why): the one place that says what
        is read first, "" for what is free. By what the element is, never by its words: free is what only leads to an address, moves about,
        writes in a field, or fills a form its button sends. What a page merely calls a part it shows or hides, or a place on itself, is
        read like any press: its script may do anything. `held`: `_filled`."""
        view = self.view
        if self._signs_in(ident, role, keys, typed):
            return "account", "a field or a button of a sign-in page: the account's name and all that goes with it are theirs to give"
        here = view.where.get(ident, view.url)
        if not (keys or chooses) and typed is None and ident not in view.dialogs and self._leads(node, role, here):
            return "", self._leads(node, role, here)
        if view.bounded:
            # What goes with an act is read in the whole page: fields of its form out of view go with it too.
            view.read()
            if ident is not None:
                ident, node = self._found(ident, node)
        if keys:
            return self._kind_of_key(node, role, keys)
        if chooses or (typed is not None and (role == "slider" or (role == "combobox" and not self._writes(node, role)))):
            return ("", "") if self._sent_later(node) else ("press", CHOICE if chooses else SETS)
        if typed is not None:
            if "\n" in typed and self.acts.by_keys(node, role):
                # A line break is a key to a box the page made itself, and in many a chat it sends.
                return "submit", "a text of several lines typed by keys: a line break may send what stands before it"
            # With no button of the page to save it, what is typed may be saved as the field is left.
            return ("press", "typed into a page that has no button to save it with: it may save at once") if self._saves(node, role) else ("", "")
        if ident in view.dialogs:
            # A dialog with one button only tells.
            return ("dialog", view.dialogs[ident]) if sum(view.roles[i] == "button" for i in view.dialogs) > 1 else ("", "")
        if self._leads(node, role, view.where.get(ident, view.url)):
            return "", self._leads(node, role, view.where.get(ident, view.url))
        form = self._form(node)
        if form is not None and any(view.secret(n) and n.secret for n in form.under()):
            return "account", "a button of a form that holds a password field"
        if role in ("checkbox", "radio") and page.called(node, role) != "switch" and self._sent_later(node) and not page.holds_words(node):
            return "", "a box of a form, sent by its button"
        fields, said, _others = self._filled(node, held)
        return "submit" if fields or said else "press", "what it sends cannot be seen from outside"

    def _signs_in(self, ident: int | None, role: str, keys: str, typed: str | None) -> bool:
        """Whether an act writes into or sends the page's own form on a sign-in page, as its address tells it: text, a key that is not a
        move (letters write the account's name as surely as `type`), or a button."""
        view = self.view
        if view.walled != "sign in" or view.where.get(ident, view.url) != view.url:
            return False
        if keys:
            *held, last = (part.lower() for part in re.split(r"\+(?=.)", keys))
            return not (last in MOVES and set(held) <= {"shift"})
        return (typed is not None and role in FIELDS) or (typed is None and role == "button")

    def _leads(self, node: Node | None, role: str, here: str) -> str:
        """Where a press only leads, of a link of the page's own site: to another address of it (TO_ADDRESS), or to a place the page
        names on itself (TO_PLACE); "" for any other."""
        if role != "link" or node is None or not gate.web(node.value) or gate.site_of(here) != gate.site_of(self.view.url):
            return ""
        address, _mark, place = node.value.partition("#")
        if address != here.partition("#")[0]:
            return TO_ADDRESS
        return TO_PLACE if PLACE.fullmatch(place) else ""

    def _kind_of_key(self, node: Node | None, role: str, keys: str) -> tuple[str, str]:
        *held, last = (part.lower() for part in re.split(r"\+(?=.)", keys))
        writes = self._writes(node, role)
        if last in ("enter", "return", "space", " "):
            if not role:
                return "press", f"{keys} goes to whatever the page has its focus on, which it does not tell"
            if not writes:
                return "press", SETS
            return self._enters(node, role) if last in ("enter", "return") else ("", "")
        if last in ("tab", "escape", "esc") and set(held) <= {"shift"}:
            return "", ""
        if (role in CHOSEN_BY_KEYS and not writes) or (role in ("spinbutton", "date") and last in STEPS):
            return ("", "") if role not in ("tab", "listitem", "treeitem") and self._sent_later(node) else ("press", SETS)
        if last in ("arrowleft", "arrowright") and set(held) == {"alt"}:
            # The browser's own Back and Forward, as the steps back and forward.
            return "", ""
        if last in WITHIN or (last in ("a", "z", "y", "c", "x") and held):
            return ("", "") if set(held) <= {"ctrl", "control", "shift"} else ("press", f"{keys} is a shortcut the page may act on")
        if writes and set(held) <= {"shift"} and (len(last) == 1 or last in ("delete", "backspace")):
            return "", ""
        return "press", f"{keys} is a shortcut the page may act on"

    @staticmethod
    def _writes(node: Node | None, role: str) -> bool:
        """A field that takes letters as letters: a list of entries takes them to choose by."""
        return role in FIELDS and (role != "combobox" or page.takes_text(node))

    @staticmethod
    def _form(node) -> Node | None:
        return next((n for n in node.above() if n.read(access.ARIA_ROLE) in ("form", "search")), None)

    def _sent_later(self, node) -> bool:
        """What is set in a form that has a button of its own goes out with that button's press, which is read."""
        form = self._form(node)
        return form is not None and any(n.role == "button" and n.read(access.EXPANDED) is None and n.read(access.ARIA_ROLE) not in (
            "combobox", "switch") for n in form.under())

    def _saves(self, node, role: str) -> bool:
        return self._alone() and role not in ("editor", "slider") and node.read(access.ARIA_ROLE) != "searchbox"

    @staticmethod
    def _many(field: Node) -> bool:
        """A field of several lines; Firefox tells it by its height alone."""
        return "multiline=true" in str(field.read(access.ARIA_STATES) or "") or field.rect[3] > LINES_HIGH

    def _searches(self, form: Node) -> bool:
        """A form that is called a search and is one: a single line to fill, no sum of money, and no number that is theirs alone."""
        # A list of HTML's own beside the line only narrows it down.
        fields = [n for n in form.under() if n.role in ("textbox", "spinbutton") or (
            n.role == "combobox" and "haspopup=menu" not in str(n.read(access.ARIA_STATES) or ""))]
        called = form.read(access.ARIA_ROLE) == "search" or any(n.read(access.ARIA_ROLE) == "searchbox" for n in fields)
        return called and len(fields) == 1 and not self._many(fields[0]) and not (
            SUM.search(page.words_of(form)) or gate.hands_over(str(access.now(fields[0], access.OLD_VALUE) or "")))

    # --- writing

    def _type(self, step: dict) -> dict:
        view, ident = self.view, self._target(step)
        if ident is None:
            held = [i for i, n in view.nodes.items() if n.focused and view.roles[i] in FIELDS]
            if len(held) != 1:
                return {"status": "failed", "line": "[failed] type needs the ref of the field; nothing was typed"}
            ident = held[0]
        if view.roles[ident] not in FIELDS and view.roles[ident] != "slider":
            return {"status": "failed", "line": f"[failed] {view.describe(ident)} is not a field; nothing was typed"}
        node = view.live(ident)
        if view.secret(node):
            return {"status": "refused", "line": f"[handover] {view.describe(ident)} is a secret field, never typed for them: it is "
                                                 "theirs to fill in that window; tell them"}
        if not node.enabled or node.read(access.READONLY):
            return {"status": "failed", "line": f"[failed] {view.describe(ident)} takes no text now; nothing was typed"}
        text, before = str(step.get("text") or ""), page.value_of(node, view.roles[ident])
        shown = page.value_of(view.nodes[ident], view.roles[ident])
        if before != shown and not step.get("add") and all(t["ident"] != ident for t in self.typed):
            view.nodes[ident] = node
            return {"status": "failed", "line": f"[changed] {view.describe(ident)} now holds {quote(clip(before, 80))}, which it did "
                                                "not at your look: theirs stands and nothing was typed. Type again only if they want it replaced"}
        saves, (kind, why) = self._saves(node, view.roles[ident]), self.kind_of(ident, node, view.roles[ident], typed=text)
        if kind:
            typed = self.typed
            ended = self._outside(kind, why, ident, node, drawn.Drawn(drawn.SAME, node.name), lambda: self._written(ident, node, text, step, saves),
                                  key="type", chosen=text)
            if kind == "submit" and not saves and ended["status"] == "ok":
                # It stands in its box, for the button that sends it.
                self.typed = [*typed, {"ident": ident, "field": node.name, "text": self.held, "before": before, "url": view.url}]
            if ended["status"] != "ok" or step.get("submit") is not True:
                return ended
            sent = self._key({"do": "key", "keys": "Enter", "ref": ident, "what": step.get("what")})
            return {**sent, "line": f"{ended['line']}\n{sent['line']}"}
        held = self._written(ident, node, text, step)
        line = f"[ok] type into {view.describe(ident)} = {quote(clip(held, 120))}, read back and it holds that"
        offered = self.acts.offered(ident) if step.get("submit") is not True else []
        if offered:
            line += f"; it offers: {' | '.join(offered)}. select_option with one of these takes it"
        if step.get("submit") is True:
            sent = self._key({"do": "key", "keys": "Enter", "ref": ident, "what": step.get("what")})
            return {**sent, "line": f"{line}\n{sent['line']}"}
        return {"status": "ok", "line": line}

    def _written(self, ident: int, node: Node, text: str, step: dict, leave: bool = False) -> str:
        before = page.value_of(node, self.view.roles[ident])
        self.held = self.acts.write(ident, self.acts.shown(node), text, step.get("add") is True, leave)
        self.view.wrote.add(node.key())
        self.typed = [t for t in self.typed if t["ident"] != ident] + [
            {"ident": ident, "field": node.name, "text": self.held, "before": before, "url": self.view.url}]
        return self.held

    def _choose(self, step: dict) -> dict:
        view, ident = self.view, self._target(step)
        if ident is None:
            return {"status": "failed", "line": "[failed] select_option needs the ref of the list; nothing was chosen"}
        values = step.get("values")
        values = [str(v) for v in (values if isinstance(values, list) else [values]) if v is not None]
        node = self.acts.shown(view.live(ident))
        if view.roles[ident] == "date":
            return self._type({**step, "text": values[0] if values else ""})
        if view.roles[ident] == "listitem" and len(values) > 1:
            return self._choose_several(step, ident, values)
        if view.roles[ident] in ("listitem", "radio", "checkbox"):
            return self._click(step)
        before = page.value_of(node, view.roles[ident])
        written = next((t["text"] for t in self.typed if t["ident"] == ident and not t.get("chosen")), "")

        kind, why = self.kind_of(ident, node, view.roles[ident], chooses=True)

        def choose() -> None:
            self.held = self.acts.choose(ident, node, values, written, bool(kind))
            view.wrote.add(node.key())
        if kind:
            # One that has no name goes by what is drawn on it.
            seen = drawn.Drawn(drawn.SAME, node.name) if node.name else self.seen(node, "combobox")
            return self._outside(kind, why, ident, node, seen, choose, chosen=", ".join(values))
        self._unread(ident, choose)
        if self.acts.moved:
            # What was typed to bring the list up went with the choice.
            self.typed = [t for t in self.typed if t["ident"] != ident]
            return self._after(f"[ok] select {view.describe(ident)} = {quote(clip(self.held, 80))}, and the page moved on for it", tell=True, moved=True)
        self.typed = [t for t in self.typed if t["ident"] != ident] + [
            {"ident": ident, "field": node.name, "text": self.held, "before": before, "url": view.url, "chosen": True}]
        return {"status": "ok", "line": f"[ok] select {view.describe(ident)} = {quote(clip(self.held, 80))}, read back and it is chosen"}

    def _choose_several(self, step: dict, ident: int, values: list[str]) -> dict:
        """Several entries of a list that stands open in the page, named by any one of them."""
        view = self.view

        def list_of(node: Node) -> str:
            return next((one.key() for one in node.above() if one.role in page.LISTS), "")
        there = {n.name: i for i, n in view.nodes.items() if view.roles[i] == "listitem" and list_of(n) == list_of(view.nodes[ident])}
        missing = [value for value in values if value not in there]
        if missing:
            return {"status": "failed", "line": f"[failed] the list has no {quote(clip(missing[0], 40))}; nothing was chosen. It offers: "
                                                f"{' | '.join(clip(one, 40) for one in there)}"}
        for value in values:
            done = self._click({"do": "click", "what": step.get("what"), "ref": there[value]})
            if done["status"] != "ok":
                return done
        left = [value for value in values if not access.now(view.nodes[there[value]], access.SELECTED)]
        if left:
            return {**done, "status": "failed", "line": f"[failed] the list does not show {quote(clip(', '.join(left), 80))} as chosen; look again"}
        return {**done, "line": f"[ok] select {quote(clip(', '.join(values), 80))}, read back and they are chosen"}

    def _alone(self) -> bool:
        """No button of the page's stands by to save what is chosen."""
        return not any(role == "button" for role in self.view.roles.values())

    def _key(self, step: dict) -> dict:
        try:
            # One spelling of the key from here on, so that every rule below reads "return" as Enter.
            view, keys = self.view, keynames.name(str(step.get("keys") or ""))
        except keynames.Unknown as e:
            raise uia.Refused(str(e)) from None
        ident = self._target(step)
        node = view.live(ident) if ident is not None else next((n for i, n in view.nodes.items() if n.focused), None)
        here = ident if ident is not None else next((i for i, n in view.nodes.items() if n.focused), None)
        role = view.roles.get(here, "")
        if node is not None and view.secret(node):
            return {"status": "refused", "line": "[handover] the focus is in a secret field, never typed in for them"}
        last = re.split(r"\+(?=.)", keys)[-1].lower()
        if "+" in keys[1:] and last in ("v", "insert") and "alt" not in keys.lower():
            return {"status": "failed", "line": f"[failed] {keys} uses their clipboard; type writes the text itself"}
        if last in ("enter", "return", "space", " ") and role and role not in FIELDS:
            return self._click({"do": "click", "ref": here, "what": step.get("what")})
        if node is None:
            # A list a page made may have the focus itself, with an entry of it marked.
            node = next((n for n in view.open_parts() if n.focused and n.role in ("list", "tree")), None)
            role = "listitem" if node is not None else role
        kind, why = self.kind_of(here, node, role, keys=keys)

        def press() -> None:
            self._pictured(None, tells=True)
            # The page may have moved its focus since: a key goes where it was looked at and judged.
            self.acts.key(keys, node if ident is not None or role in FIELDS | CHOSEN_BY_KEYS else None)
        if kind:
            return self._outside(kind, why, here, node or SimpleNamespace(
                name="", rect=(0, 0, 0, 0), under=lambda: iter(()), above=lambda: iter(()), off=False), drawn.Drawn(drawn.SAME, keys) if node is None or node.name else self.seen(node, role), press, key=keys)
        self._unread(ident, press)
        return self._after(f"[ok] key {keys}", tell=True)

    def _enters(self, node: Node, role: str) -> tuple[str, str]:
        """(kind, why) of Enter in a field; "" where it searches."""
        form = self._form(node)
        many = self._many(node) or role == "editor"
        if self._searches(form) if form is not None else node.read(access.ARIA_ROLE) == "searchbox" and not many and not gate.hands_over(node.value):
            return "", ""
        return "submit", "Enter in a message box may send it" if many else "Enter submits what the field's form holds"

    def _drag(self, step: dict) -> dict:
        view, ident = self.view, self._target(step)

        def way() -> list[tuple[int, int]]:
            ends = [self._point(step, "to", "to_x", "to_y")] if step.get("to") is not None or isinstance(step.get("to_x"), (int, float)) else []
            return [self._point(step), *(self._near(step, x, y) for x, y in step.get("route") or ()), *ends]
        points = way()
        if len(points) < 2:
            return {"status": "failed", "line": "[failed] drag needs where it is let go: to, to_x and to_y, or a route"}
        name = view.nodes[ident].name if ident is not None else ""
        hold = self._held(step)

        def press() -> None:
            self._pictured(self._around(*points), tells=True)
            self.acts.drag(way, hold)
        about = view.nodes.get(ident) or self._under(*points[0]) or SimpleNamespace(
            name=name, rect=(*points[0], 0, 0), under=lambda: iter(()), above=lambda: iter(()), off=False)
        held = f", with {self.holding} held" if hold else ""
        if ident is None and all(self._surface(self._under(*point)) for point in points) and self._holds_nothing(about):
            # Moving a map or a drawing about, where nothing on the page could go out with it, is looking (Google Maps' pan took a review
            # of its own, run 53081827899).
            self._unread(None, press)
            return self._after(f"[ok] drag{held} over the surface the page draws", tell=True)
        return self._outside("press", f"a drag{held}, whose effect the page does not tell", ident, about, drawn.Drawn(drawn.SAME, name), press, key="drag")

    def _holds_nothing(self, about) -> bool:
        """Whether the page holds nothing an act could send or pay: nothing typed and not sent, no field filled or box ticked, no sum
        drawn round the act."""
        fields, said, others = self._filled(self.view.shell.doc)
        return not (self.typed or fields or said or others or any(drawn.costs(line) for line in self._beside(about)))

    def _near(self, step: dict, x: float, y: float) -> tuple[int, int]:
        if step.get("ref") is None:
            return self._open(self.view.on_screen(x, y))
        left, top, _wide, _high = self.view.node(step["ref"]).rect
        return self._open((round(left + x), round(top + y)))

    def _select_text(self, step: dict) -> dict:
        view, words = self.view, str(step.get("text") or "")
        node = view.live(step["ref"]) if step.get("ref") is not None else (self._words_at(words) or view.shell.doc)
        if not access.mark_text(node, words):
            return {"status": "failed", "line": f"[failed] the page does not hold {quote(clip(words, 60))} in one piece there; nothing was selected"}
        return self._after(f"[ok] select {quote(clip(words, 60)) if words else 'the text'}", tell=True)

    def _upload(self, step: dict) -> dict:
        view, ident, path = self.view, self._target(step), str(step.get("file") or "")
        if ident is None or not path:
            return {"status": "failed", "line": "[failed] upload_file needs the ref of the control and the file; nothing was given"}
        node = self.acts.shown(view.live(ident))
        site, name = gate.site_of(view.where.get(ident) or view.url), path.replace("/", "\\").rsplit("\\", 1)[-1]
        card = self._card("upload", ident, node, drawn.Drawn(drawn.SAME, node.name))
        # The words of the files to give, for the question and the limit of a watched run.
        card.update(text=name, sends=True, files=[path], skippable=False, to=name)
        card["deed"] = watched.page("upload", gate.host_of(view.url), node.name, "", [("file", name)], self.desk.said(), view.url)
        ended = self._judge(card, {"target": [name], "text": name, "values": [name], "facts": [f"the file is {path}"]})
        if ended:
            return ended
        if card.get("waited") and not self._stands(card, ident, node):
            return {"status": "failed", "line": CHANGED.format(done="given")}
        self.desk.acted()
        with self._holding(card, ident, node, "given"):
            self.acts.give(node, path)
        self.desk.saw(card, [path])
        self.typed.append({"ident": ident, "field": node.name, "text": name, "before": "", "url": view.url, "chosen": True})
        return self._after(f"[ok] upload_file: {quote(name)} was given to {view.describe(ident)} on {site}", tell=True, outside=True)

    # --- moving about

    def _go(self, url: str) -> dict:
        if not gate.web(url):
            return {"status": "failed", "line": "[failed] only http and https addresses"}
        closed = self.closed(url)
        if closed:
            return {"status": "failed", "line": f"[refused] {closed}; nothing was opened. Ask them"}
        was = self.view.url
        leaves = _address(was) != _address(url)
        self.acts.go(url)
        out = self._after(f"[ok] go to {clip(url, 120)}", tell=False, moved=True, leaves=leaves)
        if leaves and out["status"] == "ok" and self.view.url == was:
            return {**out, "status": "failed", "line": f"[failed] go to {clip(url, 120)}: the window still stands at {clip(was or 'no page', 160)}. The address may lead "
                                                       "back there, be a file to save, or answer late: look before going there again"}
        if _address(self.view.url) == _address(url) or gate.site_of(self.view.url) == gate.site_of(url):
            return out
        return {**out, "line": f"{out['line']}; it stands at {clip(self.view.url or 'no page', 160)}"}

    def _scroll(self, words: str, up: bool) -> dict:
        """The page scrolled until the words are in sight, where they are found and brought into view and read again; with none, by
        one window. A page that goes on as it is scrolled is loaded for LOADS_MOST_S at most."""
        view, want = self.view, fold(words).strip()
        end, screens, ended = time.monotonic() + LOADS_MOST_S, 0, False
        for n in range(SCROLLS):
            why = self.desk.held()
            if why:
                return {"status": why, "line": f"[{why}]"}
            # Words out of view are found in the whole page.
            if n or view.bounded:
                self._reread()
            if want and self._brought(words, want):
                return {"status": "ok", "line": f"[ok] scroll_to {quote(clip(words, 60))}: it is in sight now" + (
                    f", {screens} screens on" if screens else ""), "moved": True}
            far = self._farthest(up)
            if far is None or (want and time.monotonic() >= end):
                ended = far is None
                break
            before = list(view.lines)
            access.show(far)
            screens += 1
            time.sleep(0.7)
            if not want:
                self._reread()
                return {"status": "ok", "line": f"[ok] scrolled {'up' if up else 'down'}", "moved": True}
            if self._still_as(before, end) and time.monotonic() < end:
                ended = True
                break
        if ended:
            return {"status": "failed", "line": f"[failed] scrolled as far as the page goes ({screens} screens) and {quote(clip(words, 60))} "
                                                "did not come up", "moved": bool(screens)}
        return {"status": "failed", "line": f"[failed] scroll_to {quote(clip(words, 60))}: {screens} screens were loaded in {LOADS_MOST_S:g}s "
                                            "and the words did not come up; the page goes on, and another scroll_to goes on from here",
                "moved": bool(screens)}

    def _brought(self, words: str, want: str) -> bool:
        """The words brought into sight where the page holds them, out of sight too, and read again there: a page's lines hold what
        is scrolled away as well."""
        view = self.view
        hits = [i for i, (a, b) in view.spans.items() if any(want in fold(line) for line in view.lines[a:b])] if not _short(want) else [
            i for i, n in view.nodes.items() if fold(n.name).strip() == want]
        node = view.nodes[hits[0]] if hits else self._words_at(words) or (
            self._words_in(want) if not _short(want) else None) or self._text_of(want)
        if node is None:
            return False
        node = self._then(node, next((k for k, line in enumerate(view.lines) if want in fold(line)), None))
        x, y = node.centre()
        left, top, wide, high = view.shell.doc.rect if view.shell.doc is not None else (0, 0, 0, 0)
        return not node.off and bool(node.rect[2]) and left <= x < left + wide and top <= y < top + high

    def _text_of(self, want: str) -> Node | None:
        """The first piece of text where the words begin, also where a page writes them in several pieces side by side."""
        leaves = [n for n in self.view.open_parts() if n.role == "text" and n.name and not n.kids]
        if _short(want):
            return next((n for n in leaves if fold(n.name).strip() == want), None)
        for at, first in enumerate(leaves):
            said = ""
            for piece in leaves[at:at + RUN]:
                said = f"{said} {piece.name}"
                if want in fold(said):
                    return first
        return None

    def _wheel(self, step: dict) -> dict:
        """The wheel turned over a ref or a point, or the middle of the page, as a hand turns it: a grid, a map or a list that scrolls
        on its own takes it where scroll_to moves the page alone."""
        told, wheel = WHEEL.fullmatch(str(step.get("scroll") or "down").strip()), win32.pace()["wheel"]
        if told is None:
            return {"status": "failed", "line": "[failed] scroll is up, down, left or right and the notches, as down 3; nothing was scrolled"}
        direction = told[1].lower()
        amount = min(wheel["notches_max"], max(1, int(told[2] or wheel["notches_default"])))
        named = step.get("ref") is not None or step.get("text") or all(isinstance(step.get(v), (int, float)) for v in ("x", "y"))
        if named:
            at = self._point(step)
        else:
            left, top, wide, high = self.view.shell.doc.rect
            at = self._open((left + wide // 2, top + high // 2))
        self._pictured(self._around(at), tells=True)
        self.acts.wheel(lambda: at, amount if direction in ("up", "right") else -amount, sideways=direction in ("left", "right"))
        where = self._at(step) if named else "the middle of the page"
        return self._after(f"[ok] scroll {direction} {amount} over {where}", tell=True)

    def _words_in(self, want: str) -> Node | None:
        """The innermost element that says the words, in view or out of it."""
        found = [n for n in self.view.open_parts() if want in fold(n.name)]
        return next((n for n in found if not any(n in other.above() for other in found)), None)

    def _then(self, node: Node, at: int | None) -> Node:
        """Words brought into view, read again, and where they stand at its foot the control after them (line `at`) too: a browser
        scrolls what it is asked to show only as far as it must, a look lists what is in view alone, and what follows the words is
        what a step is about next."""
        view, was = self.view, node.rect
        node = self.acts.shown(node)
        top, high = view.shell.doc.rect[1::2] if view.shell.doc is not None else (0, 0)
        after = min(((a, i) for i, (a, _b) in view.spans.items() if at is not None and a > at), default=None)
        if not high or after is None or node.rect[1] <= top + high * FOOT:
            return node
        then = view.nodes[after[1]]
        # Both as the same read found them, before the words were scrolled to.
        if then.rect[1] + then.rect[3] - was[1] < high * FOOT:
            with contextlib.suppress(Exception):
                access.show(then)
                time.sleep(0.2)
            node = view.fresh(node)
        return node

    def _farthest(self, up: bool) -> Node | None:
        """What stands farthest up or down the page: of what is out of sight first, which is where a list goes on."""
        shown = [n for n in (self.view.shell.doc.under() if self.view.shell.doc is not None else ()) if n.name and n.rect[3]]
        away = [n for n in shown if n.off]
        return (min if up else max)(away or shown, key=lambda n: n.rect[1], default=None)

    def _still_as(self, lines: list[str], until: float = float("inf")) -> bool:
        """The page brings nothing more, given a moment to load it, until `until` at most."""
        end, anew = min(time.monotonic() + LOADS_S * self.view.waits, until), False
        while self._reread() == lines:
            if time.monotonic() >= end:
                # A list that goes on as it is scrolled to does so once the browser draws the page.
                if anew or time.monotonic() >= until or not self.view.sight.anew():
                    return True
                end, anew = min(time.monotonic() + LOADS_S * self.view.waits, until), True
            time.sleep(0.3)
        return False

    def _reread(self) -> list[str]:
        self.view.read()
        return self.view.lines

    def _wait(self, words: str, gone: str) -> dict:
        want, end = fold(words or gone).strip(), time.monotonic() + WAIT_MAX_S
        while time.monotonic() < end:
            why = self.desk.held()
            if why:
                return {"status": why, "line": f"[{why}]"}
            there = any(want in fold(line) for line in self._reread()) if want else False
            if want and there == bool(words):
                return {"status": "ok", "line": f"[ok] waited until {quote(clip(words or gone, 60))} {'shows' if words else 'is gone'}", "moved": True}
            time.sleep(0.4)
        return {"status": "failed" if want else "ok", "line": f"[failed] waited {WAIT_MAX_S:g}s and {quote(clip(words or gone, 60))} "
                                                             f"{'does not show' if words else 'is still there'}" if want else "[ok] waited"}

    def _read(self, more: str) -> dict:
        """The page's whole text; `more` loads what comes at its end first, for LOADS_MOST_S and up to READ_MOST characters at most."""
        lines, read = self._reread(), []
        end, screens, ended, why = time.monotonic() + LOADS_MOST_S, 0, False, ""
        for _more in range({"step": 1, "all": 60}.get(more, 0)):
            # Their Stop ends the loading: what was read goes with it, told as going on.
            why = self.desk.held()
            if why:
                break
            last = self._farthest(False)
            if last is None:
                ended = True
                break
            if time.monotonic() >= end or sum(map(len, [*read, *lines])) >= READ_MOST:
                break
            access.show(last)
            screens += 1
            time.sleep(0.2)
            if self._still_as(lines, end):
                ended = time.monotonic() < end
                break
            now = self.view.lines
            # A list that draws only what is in view loses its beginning on the way.
            gone, lines = [line for line in lines if line not in now], now
            read += gone
        text = "\n".join(re.sub(r"^\[\d+\] ", "", line) for line in [*read, *lines])
        cut = len(text) > READ_MOST
        text = text[:READ_MOST]
        goes_on = more != "all" or cut or not ended
        line = f"[{why or 'ok'}] read the page: {len(text)} characters" + (f", {screens} more screens loaded" if screens else "") + (
            "; the page goes on past what was read" if more == "all" and goes_on else "")
        return {"status": why or "ok", "line": line, "text": text, "goes_on": goes_on}

    # --- the page's own dialogs

    def _answer(self, ident: int, node: Node, role: str) -> dict:
        """A button of the page's own dialog: what it says is what the press confirms, or turns down."""
        def press() -> None:
            self.acts.quietly(lambda: access.press(node))
        kind, said = self.kind_of(ident, node, role)
        if kind:
            return self._outside(kind, said, ident, node, drawn.Drawn(drawn.SAME, node.name), press)
        press()
        return self._after(f"[ok] answered the page's dialog with {quote(node.name)}", tell=True)

    # --- an act with an effect outside

    def _filled(self, node, held: dict | None = None) -> tuple[list[tuple[str, str]], str, list[tuple[str, str]]]:
        """(the filled fields that stand with a press, name and value each; the message among them; the filled fields elsewhere on the
        page): with it stand those of its form or its dialog, or of its frame where the page has none. `held`: what fields will hold by
        then, by their ids, a box as whether it is ticked."""
        view, held = self.view, held or {}
        asks = view.dialogs.get(view.ids.get(node.key(), 0), "") if isinstance(node, Node) else ""
        whole = self._form(node) or next((n for n in node.above() if n.role == "document"), view.shell.doc)
        scope = {view.nodes[i].key() for i, said in view.dialogs.items() if said == asks} if asks else {n.key() for n in whole.under()} if whole is not None else set()
        fields, said, near, others = [], "", None, []
        for i, n in view.nodes.items():
            role = view.roles[i]
            if view.secret(n) or (i in view.dialogs) != bool(asks):
                continue
            its = n.key() in scope
            if role in ("checkbox", "radio") and held.get(i, "checked" in page.states_of(n, role)):
                (fields if its else others).append((n.name, "\u2713"))
                continue
            if role not in FIELDS:
                continue
            with contextlib.suppress(Exception):
                view.nodes[i] = n = access.again(n)
            value = held.get(i, page.value_of(n, role))
            if not value.strip():
                continue
            if its and ("multiline=true" in str(n.read(access.ARIA_STATES) or "") or role == "editor" or len(value) > 60):
                far = abs(n.centre()[1] - node.rect[1]) + abs(n.centre()[0] - node.rect[0])
                if near is None or far < near:
                    if said:
                        fields.append(("", said))
                    said, near = value, far
                    continue
            (fields if its else others).append((n.name, value))
        return fields, said, others

    def _beside(self, node) -> dict[str, tuple]:
        """The lines of the page round a press, the nearest ones, each with where it stands: a heading, whom a message goes to, a
        sum."""
        x, y = node.rect[0] + node.rect[2] // 2, node.rect[1] + node.rect[3] // 2
        near: dict[str, tuple] = {}
        for text, box in sorted(self.view.texts, key=lambda t: abs(t[1][1] + t[1][3] // 2 - y) * 2 + abs(t[1][0] + t[1][2] // 2 - x)):
            if text.strip() and len(near) < BESIDE_LINES:
                near.setdefault(clip(text, 120), box)
        return near

    def _round(self, ident: int | None, node, held: dict | None = None) -> dict:
        """What stands round an act, for the reviewer, and for `_stands` to hold it to: the fields that go with it, the lines beside it,
        those of them right by it, every line of the page, and the words of its own row (`held`: `_filled`)."""
        view, near = self.view, self._beside(node)
        fields, said, others = self._filled(node, held)
        middle, reach = node.rect[1] + node.rect[3] // 2, max(CLOSE, 3 * node.rect[3])
        return {"fields": fields, "said": said, "others": others, "near": near, "beside": list(near),
                "close": [line for line, box in list(near.items())[:NEAREST] if abs(box[1] + box[3] // 2 - middle) <= reach],
                "page": [clip(line, 120) for line in view.whole], "with": view.company(view.nodes[ident]) if ident in view.nodes else set()}

    def _card(self, kind: str, ident: int | None, node, seen: drawn.Drawn, key: str = "", chosen: str = "", held: dict | None = None) -> dict:
        """What a press is, for the reviewer and the person: where, what it is called and shows, what stands to go with it
        (`held`: `_filled`)."""
        view, stands = self.view, self._round(ident, node, held)
        frame = view.where.get(ident, view.url) if ident is not None else view.url
        site, fields, said, near = gate.site_of(view.url), stands["fields"], stands["said"], stands["near"]
        called = clip(node.name or seen.words or view.beside.get(ident, ""), 120)
        button = called or i18n.t("desk.nameless", self.lang)
        text = "\n".join(filter(None, [*self._listed(fields), said, chosen]))
        shows = [seen.words] if seen.words else []
        # What it may cost: the sum on it, else the nearest, with the line that has it and where that stands.
        amount, sum_ = next(iter(SUM.findall(" ".join([button, *shows]))), ""), None
        if not amount:
            sum_ = next(((line, found, box) for line, box in near.items() for found in SUM.findall(line)), None)
            amount = sum_[1] if sum_ else ""
        # An address in the midst of a sentence says nobody it goes to.
        whom = [(line, box) for line, box in near.items() if MAIL.search(line) and names_in([line])] + self._heading(node) if said else []
        # A line that is drawn otherwise than the page tells it names nobody.
        to = next((line for line, box in whom[:1] if self.acts.says(line, box)), "")
        elsewhere = gate.site_of(frame) if frame and gate.site_of(frame) != site else ""
        return {**stands, "id": secrets.token_urlsafe(8), "kind": kind, "site": site, "url": view.url, "button": button, "called": called,
                "rect": node.rect, "to": clip(to, 80), "text": text, "sends": bool(text), "seen": seen, "key": key, "chosen": chosen,
                "asks": view.dialogs.get(ident, ""), "elsewhere": elsewhere, "goes": gate.host_of(frame) if elsewhere else "",
                "amount": clip(amount, 40), "sum": sum_, "nameless": not node.name, "skippable": kind not in guards.costly(), "what": self.what,
                "deed": watched.page("press", gate.host_of(view.url), key or (f"{button} = {chosen}" if chosen else button), clip(to, 80), [*([("", said)] if said else []), *fields],
                                     self.desk.said(), view.url)}

    def _listed(self, fields: list[tuple[str, str]]) -> list[str]:
        return [i18n.t("desk.field", self.lang, name=n.rstrip(" :\uff1a"), value=v) if n else v for n, v in fields]

    def _heading(self, node) -> list[tuple[str, tuple]]:
        """The heading that stands nearest over a press, with where."""
        over = [(line[3:], box) for line in self.view.lines if line.startswith("## ")
                for text, box in self.view.texts if text == line[3:] and box[1] <= node.rect[1]]
        return [max(over, key=lambda o: o[1][1])] if over else []

    def _outside(self, kind: str, why: str, ident: int | None, node, seen: drawn.Drawn, press: Callable[[], None], key: str = "",
                 chosen: str = "", surface: bool = False) -> dict:
        """The reviewer or the person before an act that may have an effect outside; then it once, and the page read for what
        came of it. `surface`: a point of a surface the page draws, held by its picture as it is pressed (`_click_at`)."""
        view = self.view
        if ident is not None:
            # What is told of it is what stands there now, not what did at the look.
            view.read()
            ident, node = self._found(ident, node)
        card = {**self._card(kind, ident, node, seen, key, chosen), "surface": surface}
        if view.secret(node) if isinstance(node, Node) else False:
            return {"status": "refused", "line": "[handover] a secret field is theirs"}
        empty = [i for i, n in view.nodes.items() if n.secret and not n.off and self._form(n) is not None and self._form(n) is self._form(node)
                 ] if isinstance(node, Node) else []
        if empty and card["kind"] == "account":
            return {"status": "refused", "kind": kind, "line": "[handover] the form asks for their password or code, which is never typed "
                                                               "for them: they fill it in and press the button themselves in that window"}
        if card["kind"] == "account" and view.walled == "sign in":
            return {"status": "refused", "kind": kind, "line": "[handover] this is a sign-in page: the account's name, password and code "
                                                               "are theirs to give and never typed or sent for them; they sign in "
                                                               "themselves in that window, tell them"}
        if self._grants(card):
            card["kind"], card["skippable"] = "grant", False
        about = self._about(card, seen, why, chosen)
        about["facts"] += [ON_SURFACE] if surface else []
        once = (card["kind"], view.url, card["button"], card["text"], key, tuple(card["beside"][:NEAREST]), frozenset(card["with"]))
        if once in self.done and self.done[once] == self._state():
            about["facts"].append(guards.FACTS["sent_before"])
        hovered = self.acts.stood is not None
        if hovered:
            # Their keys are theirs while it is read or asked about.
            self.acts.let_go()
        ended = self._judge(card, about, why, ident, node)
        if ended:
            return ended
        if hovered:
            ident = self._again(self.brought.get(ident)) or ident
            node = view.nodes.get(ident, node)
        # What comes up under the pointer slides into its place.
        end = time.monotonic() + (view.waits if hovered else 0)
        while card.get("waited") and not self._stands(card, ident, node):
            if time.monotonic() >= end:
                return {"status": "failed", "kind": kind, "line": CHANGED.format(done="pressed")}
            time.sleep(0.1)
        self.desk.acted()
        before = self._words(card["said"])
        self.read_as = card
        with self._holding(card, ident, node, "pressed"):
            press()
        self.desk.saw(card)
        what = f"key {key}" if key and key not in ("drag", "type") else key or (
            "answered the page's dialog with" if kind == "dialog" else "select" if chosen else "click")
        named = "" if key and key not in ("drag", "type") else f"{' into' * (key == 'type')} {view.describe(ident) if ident is not None else quote(card['button'])}"
        how = card["how"]
        out = self._after(f"[ok] {what}{named}" + (f" = {quote(clip(self.held or chosen, 80))}" if chosen else "") + (
            f" ({card['kind']}, {how}; done once)") + (UNSHOWN if chosen and not key and not self.held else ""),
                          tell=True, outside=True)
        out["line"] += self._proof(card["said"], before)
        # What was typed before it went with it.
        self.typed = []
        self.done[once] = self._state()
        return {**out, "kind": card["kind"], "outside": True}

    def _found(self, ident: int, node) -> tuple[int, Node]:
        """A control in the reading just made, by what it was found as a moment ago: a page may have drawn it anew."""
        ident = ident if ident in self.view.nodes else self.view.ids.get(node.key(), ident)
        if ident not in self.view.nodes:
            raise uia.Refused(f"[stale] {quote(clip(node.name, 60))} is gone since your look; nothing was done. Look again")
        return ident, self.view.nodes[ident]

    def _grants(self, card: dict) -> bool:
        return card["kind"] not in guards.costly() and (gate.hands_over(card["text"]) or gate.authorizes(self.view.url))

    def _about(self, card: dict, seen: drawn.Drawn, why: str, chosen: str = "") -> dict:
        """What the reviewer is told of an act besides where it is."""
        kind, beside, facts = card["kind"], card["beside"], [guards.FACTS["outside"]]
        if seen.found == drawn.SIGN:
            facts.append("the control has no name and shows no words that could be read" if card["nameless"] else
                         "the control shows a sign and no words: its name is only what the page calls it")
        elif seen.found != drawn.SAME:
            facts.append(f"the control shows the words {quote(clip(seen.words, 120))}" if seen.words else
                         "what is drawn at the control could not be read: its name is only what the page calls it")
        if card["elsewhere"]:
            facts.append(guards.FACTS["goes_to"].format(host=card["elsewhere"]))
        if self.holding and card["key"] in ("", "drag"):
            facts.append(f"{self.holding} is held down through it, which a page may answer otherwise (a new tab, a wider choice, a pan)")
        if card["others"]:
            rows, over = listed(card["others"])
            facts.append(guards.FACTS["other_forms"].format(fields="; ".join(map(quote, [*rows, *([over] if over else [])]))))
        points = [mail for line in beside for mail in MAIL.findall(line)] if card["said"] else []
        told, more = listed([(name, value) for name, value in card["fields"] if name])
        whom = list(filter(None, dict.fromkeys([card["to"], *each([v for _, v in card["fields"] if WHERE_TO.search(v)]), *(
            names_in(beside[:NEAREST]) if card["said"] else [])])))
        return {
            "target": [card["to"]] if card["to"] else [], "text": card["text"],
            "values": list(dict.fromkeys(filter(None, [card["said"], *(v for _, v in card["fields"]), chosen]))),
            "page_says": (card["called"] or NAMELESS) + (f" ({clip(why, 300)})" if kind == "dialog" else f" = {clip(chosen, 120)}" if chosen else (
                f" (key {card['key']})" if card["key"] not in ("", "drag", card["called"]) else "")),
            "lines_beside": beside, **({"other_fields": [*told, *([more] if more else [])]} if told else {}),
            **({"points": points} if points else {}), **({"whom": whom} if card["said"] else {}),
            "fields": ["password"] if kind == "account" else [], "facts": facts}

    def _action(self, card: dict, about: dict) -> dict:
        """One act as the review takes it."""
        return {"kind": card["kind"], "where": card["site"], "host": gate.host_of(card["url"]), "page": card["url"], "deed": card["deed"],
                **({"goes": card["goes"]} if card["goes"] else {}), **about}

    def _planned(self, card: dict, ident: int | None, node) -> list[tuple[int, dict, dict]]:
        """The acts with an effect outside that the call's later steps are, by their places in it and with their cards, as far as they
        can be told before the one of `card` is done: one review reads them all. It ends where a step leads elsewhere or is about what is
        not on the page yet."""
        view, step, out = self.view, self.plan[self.at], []
        role = view.roles.get(ident, "")
        # What the fields will hold by then, for `_filled`.
        held: dict = {ident: card["chosen"]} if card["chosen"] else {ident: not self._ticks(node, role)} if role in ("checkbox", "radio") else {}

        def told(n: int, kind: str, why: str, at: int, on: Node, key: str = "", chosen: str = "") -> bool:
            seen = drawn.Drawn(drawn.SAME, key or on.name) if key or chosen else self._seen_yet(on, view.roles[at])
            one = self._card(kind, at, on, seen, key, chosen, held=held)
            if kind == "account" or self._grants(one):
                return False
            out.append((n, self._action(one, self._about(one, seen, why, chosen)), one))
            return True
        sends = self.kind_of(ident, node, role, keys="Enter") if card["key"] == "type" and step.get("submit") is True else ("", "")
        if sends[0]:
            told(self.at, *sends, ident, node, "Enter")
        for n in range(self.at + 1, len(self.plan)):
            step = self.plan[n]
            do, there = step.get("do"), None
            with contextlib.suppress(uia.Refused):
                there = self._target(step, planned=True)
            role = view.roles.get(there, "")
            on = view.nodes.get(there)
            if on is not None and (view.secret(on) or there in view.dialogs or there in view.tabs):
                break
            text = str(step.get("text") or "").replace("\r\n", "\n")
            if do == "type" and on is not None and role in FIELDS and not self._alone() and not self.kind_of(there, on, role, typed=text)[0]:
                held[there] = (page.value_of(on, role) if step.get("add") is True else "") + text
                if step.get("submit") is True:
                    kind, why = self.kind_of(there, on, role, keys="Enter")
                    if not kind or not told(n, kind, why, there, on, "Enter"):
                        break
            elif do == "select_option" and role == "combobox" and step.get("values"):
                chosen = ", ".join(map(str, step["values"]))
                kind, why = self.kind_of(there, on, role, chooses=True)
                if kind and not told(n, kind, why, there, on, chosen=chosen):
                    break
                held[there] = chosen
            elif do == "click" and on is not None and self._filled_from(on, role) is None and not any(step.get(way) for way in ("x", "y", "double", "right", "keys")):
                kind, why = self.kind_of(there, on, role, held)
                if (role == "link" and not kind) or (kind and not told(n, kind, why, there, on)):
                    break
                if role in ("checkbox", "radio"):
                    held[there] = not held.get(there, self._ticks(on, role))
            else:
                break
        return out

    def _seen_yet(self, node: Node, role: str) -> drawn.Drawn:
        """What a control shows that a later step presses, where that can be told already: what lies over it may be gone by then.
        It is read again as it is pressed, and one that shows something else then was not read ahead (`_passed`)."""
        x, y, wide, high = self.view.shell.doc.rect
        left, top, right, bottom = *node.rect[:2], node.rect[0] + node.rect[2], node.rect[1] + node.rect[3]
        if not node.off and x <= left and y <= top and right <= x + wide and bottom <= y + high:
            seen = self.acts.drawn(node, role, 1)
            if seen.found in (drawn.SIGN, drawn.PART):
                return seen
        return drawn.Drawn(drawn.SAME, node.name)

    @staticmethod
    def _ticks(node, role: str) -> bool:
        return "checked" in page.states_of(node, role)

    def _reviewed(self, action: dict, passed, then: list[tuple[int, dict, dict]]):
        """The review's verdict on an act: with those of the later steps, which it may pass along, or as one of them was."""
        more = {"passed": passed} if passed else {"then": [one for _, one, _card in then]} if then else {}
        verdict = self.desk.review({**action, **more})
        if not passed:
            # What may cost money by code's own reading is read by itself when it comes, whatever the reviewer passed along.
            too = list(itertools.takewhile(lambda planned: not planned[2]["amount"] and planned[2]["kind"] not in guards.costly(), then[:verdict.also]))
            lines = {_bare(line) for one in (action, *(one for _, one, _card in too)) for line in one.get("lines_beside", ())}
            self.ahead = {n: (one, card, lines, self.desk.said(), verdict) for n, one, card in too}
        return verdict

    def _passed(self, action: dict, card: dict):
        """The verdict that passed this act along with an earlier one of the call, where a review would read nothing now that
        it did not read then: the same control, words, fields, place and facts, no line beside it that was not told or that stood there
        less often (`_differs`), and the person said nothing since. A bare number may have come beside it, as the count a step before raised,
        where no sum stands; and what is only gone, as a notice a step before closed, leaves less to read."""
        if self.at not in self.ahead:
            return None
        one, was, told, said, verdict = self.ahead.pop(self.at)
        if said != self.desk.said() or any(one.get(key) != action.get(key) for key in {*one, *action} - {"lines_beside", "points", "whom"}):
            return None
        now = list(map(_bare, card["beside"]))
        new = [line for line in now if line not in told]
        if new and (not all(map(COUNT.fullmatch, new)) or drawn.costs("\n".join(now))):
            return None
        return None if _differs(was, card, [], [line for line in card["beside"] if not COUNT.fullmatch(_bare(line))], "beside", _bare, True) else verdict

    def _judge(self, card: dict, about: dict, why: str = "", ident: int | None = None, node=None) -> dict | None:
        """The act before it is done: None when it goes on (`card["how"]` says on whose word), else the result that ends it."""
        kind, site, button = card["kind"], card["site"], clip(card["button"], 40)
        if self.allowed.decision(site) == "deny" or (card["elsewhere"] and self.allowed.decision(card["elsewhere"]) == "deny"):
            return {"status": "declined", "kind": kind, "line": f"[declined] {kind} ({button}): the person's rule never allows acting "
                                                                f"on {site}; nothing was done there"}
        act = (kind, site, card["button"], card["text"], card["to"])
        if self.answers.get(act) is False:
            return {"status": "declined", "kind": kind, "line": f"[declined] the person said no to {kind} ({button}) before in this "
                                                                "turn; nothing was done"}
        verdict = None
        decision, asks = acting.decide(self.desk.mode(), kind), self.allowed.decision(site) == "ask"
        if decision == "refuse":
            return {"status": "failed", "kind": kind, "line": f"[read-only] {kind} ({button}): nothing was done"}
        action = self._action(card, about)
        passed = self._passed(action, card)
        if self.changed and passed is None:
            return {"status": "failed", "kind": kind, "line": f"[not done] {kind} ({button}): the page changed since your look; plan from the look below"}
        if decision == "review" and not asks:
            key = json.dumps(action, ensure_ascii=False, sort_keys=True, default=str)
            card["waited"] = not passed and key not in self.verdicts
            verdict = self.verdicts.get(key) or self._reviewed(action, passed, self._planned(card, ident, node) if node and not passed else [])
            if verdict.down == "again":
                return {"status": "review_down", "kind": kind, "line": f"[not done] {kind} ({button}): {DOWN}"}
            self.verdicts[key] = verdict
            if verdict.decision == "go":
                card["how"] = verdict.line(self.lang)
                return None
            if verdict.decision == "refuse":
                return {"status": "declined", "kind": kind,
                        "line": f"[declined] {kind} ({button}): {verdict.declined()}; nothing was done" + (
                            "; turned down three times in a row: stop and hand the task back to the person" if verdict.stop else "")}
            read = {"does": verdict.does, "costly": verdict.costly, "unread": verdict.unread, "limited": verdict.limited,
                    "objections": verdict.objections, "review": verdict.line(self.lang)}
            cardwait.costly_read(card, read)
            covered = verdict.by == "review" and verdict.complete and card["skippable"] and not verdict.limited
            card["always"] = covered and not self.allowed.decision(site)
            if covered and self.allowed.decision(site) == "allow" and self.allowed.skips(site):
                card["how"] = "let through by the person's setting for this site"
                return None
        else:
            card["does"] = ""
        if card["kind"] == "order" and card["others"]:
            # What another form of the page holds, as whom it is delivered to, goes with an order too.
            card.update(text="\n".join(filter(None, [card["text"], *self._listed(card["others"])])), sends=True)
        # A sum the page only tells of and draws otherwise is not named: the picture shows what stands there.
        told = card["sum"] is None or self.acts.shows(*card["sum"])
        card["amount"] = card["amount"] if card["kind"] == "order" and told else ""
        with contextlib.suppress(Exception):
            card["picture"] = self.view.picture(720, ring=card["rect"])
        card["waited"] = True
        with self.view.sight.rests():
            answer = self.desk.ask(card, verdict)
        if answer is None:
            return {"status": "declined", "kind": kind, "line": f"[declined] nobody answered the question for {kind} ({button}); nothing "
                                                                "was done"}
        self.answers[act] = bool(answer.get("yes"))
        if not answer.get("yes"):
            for one in self.typed:
                one["no"] = True
            return {"status": "declined", "kind": kind, "line": f"[declined] the person said no to {kind} ({button}); nothing was done"}
        if answer.get("never") and card["skippable"]:
            self.allowed.set(site, True)
        card["how"] = "confirmed by the person"
        return None

    def _stands(self, card: dict, ident: int | None, node) -> bool:
        """The one place that says whether what was reviewed or asked about is still what stands there: the page, the control and what it
        shows, the words of its row, the fields that go with it, and the lines it was read with."""
        view = self.view
        view.read()
        if card["asks"]:
            now = view.nodes.get(ident)
            return now is not None and (view.dialogs.get(ident), now.name) == (card["asks"], node.name) and self._filled(now)[:2] == (card["fields"], card["said"])
        if view.url != card["url"]:
            return False
        if ident is not None:
            was = node
            ident, node = self._found(ident, node)
            if (node.role, node.name) != (was.role, was.name) and view.roles[ident] not in FIELDS:
                return False
            if not view.still(ident, node, card["with"]):
                return False
        now = self._round(ident, node)
        if card.get("surface"):
            # What a canvas, a grid or a map writes round a point changes as it redraws: the picture there is held to as it is pressed.
            return (now["fields"], now["said"]) == (card["fields"], card["said"])
        if any(now[part] != card[part] for part in ("fields", "said", "others")):
            return False
        # Its own name may stand in more rows and in fewer.
        read = card, now, [line for line in card["beside"] if line != clip(node.name, 120)], now["close"], "close"
        if _differs(*read, _timed) and (_differs(*read, _counted) or not self._counts_on(card, now, ident, node)):
            return False
        if ident is None or card["key"] or card["chosen"] or card["kind"] == "upload" or view.roles[ident] == "combobox" or (
                card["seen"].found == drawn.OTHER):
            return True
        return self.seen(node, view.roles[ident]).found not in (drawn.OTHER, drawn.COVERED, drawn.OUT)

    def _counts_on(self, was: dict, now: dict, ident: int | None, node) -> bool:
        """Whether the numbers that changed beside an act go on by themselves, as those of a counter do: one that changed once and stands
        may be the next picture's."""
        def numbers(stands: dict) -> dict[str, list[str]]:
            return {line: sorted(_timed(one) for one in stands["beside"] if _counted(one) == line) for line in map(_counted, stands["beside"])}
        first, last, end = numbers(was), numbers(now), time.monotonic() + COUNTS_S * self.view.waits
        moved = {line for line in first if first[line] != last.get(line)}
        while moved and time.monotonic() < end:
            time.sleep(0.1)
            self.view.read()
            later = numbers(self._round(ident, self.view.nodes.get(ident, node)))
            moved = {line for line in moved if later.get(line) == last.get(line)}
        return not moved

    @contextlib.contextmanager
    def _holding(self, card: dict, ident: int | None, node, done: str):
        """While an act is done: what was judged is held against the page once more where the person is waited for (`Acts.holds`)."""
        def holds() -> None:
            if not self._stands(card, ident, node):
                raise uia.Refused(CHANGED.format(done=done))
        self.acts.holds = holds
        try:
            yield
        finally:
            self.acts.holds = lambda: None

    def _unread(self, ident: int | None, press: Callable[[], None]) -> None:
        """A press nobody reads, which its control must still be the one for once the person was waited for."""
        self.acts.holds = lambda: ident is None or self.view.live(ident)
        try:
            press()
        finally:
            self.acts.holds = lambda: None

    # --- what came of a step

    def _state(self) -> int:
        return hash("\n".join(self.view.lines))

    def _words(self, said: str) -> int:
        """How often the page shows a message outside its box."""
        want = fold(said).strip()[:200]
        return sum(want in fold(text) for text, _box in self.view.texts) if want else 0

    def _after(self, line: str, *, tell: bool, moved: bool = False, outside: bool = False, leaves: bool = False) -> dict:
        """The page read again once it stands still, and what a step changed on it added to its line: in its lines, in its picture
        where one was taken before the act (`_pictured`), and a tab it opened. `leaves`: only another address counts as a change."""
        view = self.view
        # A link to another address is done once the window is there, whatever else changes on the way.
        moved, leaves = moved or bool(self.goes), leaves or bool(self.goes)
        url, before, title = view.url, dict.fromkeys(map(_unmarked, view.lines)), view.title
        # Read for what is in view alone. The lines it is held to may be of the whole page, of which that is a part: then only lines
        # that were nowhere on it tell a change. And the document they were of.
        whole, doc = not view.bounded, view.key()
        end = time.monotonic() + (MOVES_S if moved else 0.9 * view.waits)
        while True:
            time.sleep(0.15)
            if not win32.alive(view.hwnd):
                return {"status": "gone", "line": f"{line}; the window closed"}
            with contextlib.suppress(Exception):
                view.read(whole=False)
            if view.taken_over:
                return {**self._theirs(), "line": f"{line}; {self._theirs('')['line']}"}
            now = set(map(_unmarked, view.lines))
            changed = view.url != url or (not leaves and bool(view.lines) and (bool(now - set(before)) if whole else now != set(before))) or bool(
                self.tabs_then and {tab.key() for tab in view.shell.tabs} - self.tabs_then)
            if changed or time.monotonic() >= end:
                break
        # Another document loads; the same one, which only rewrote its address or a part of itself, is waited for a moment at most.
        other = view.key() != doc
        view.settle(MOVES_S if other or (moved and view.url == url) else SAME_S, boxes=other)
        opened = self._opened()
        gone = view.url != url
        view.looks += 1
        new, now = [text for text in view.lines if _unmarked(text) not in before], set(map(_unmarked, view.lines))
        # Lines of the whole page that a reading in view lacks were not lost.
        lost = [text for text in before if text not in now] if not whole else []
        was, self.was = self.was, None
        goes, self.goes = self.goes, ""
        share = self._change(was) if was is not None else None
        status = "ok"
        if opened:
            line += opened
        elif gone:
            line += f"; navigated to {clip(view.url, 160)}"
        elif goes:
            status, line = "failed", line.replace("[ok]", "[failed]", 1) + (
                f"; the page did not go to its address {clip(goes, 160)}, nor open a tab: look before pressing it again")
        elif tell and new:
            line += "; now also on the page: " + " / ".join(clip(one, 100) for one in new[:NEW_LINES]) + (
                f" and {len(new) - NEW_LINES} more lines" if len(new) > NEW_LINES else "")
        elif tell and lost:
            line += "; no longer on the page: " + " / ".join(clip(one, 100) for one in lost[:NEW_LINES])
        elif tell and share:
            line += f"; its lines did not change, but its picture did, in {_share(share)} of it round the act"
        elif tell:
            # Only where neither the lines nor a picture taken before say that anything came of it.
            line += "; nothing on the page changed yet" + (" in its lines or its picture" if share is not None else "") + (
                ": look before saying it went through, and never press again" if outside else "")
        if share is not None and was[3] and (new or lost or gone or opened):
            line += f"; its picture changed in {_share(share)} of it round the act" if share else "; its picture did not change round the act"
        if view.title != title and not gone and not opened:
            line += f"; the title is now {quote(clip(view.title, 60))}"
        return {"status": status, "line": line, "moved": gone or moved or bool(new) or bool(opened), "away": gone or bool(opened) or bool(view.shell.dialogs)}

    def _opened(self) -> str:
        """What is said of a tab the step opened, once its page tells of itself: the view follows one that came in front."""
        view = self.view
        came = [tab for tab in view.shell.tabs if tab.key() not in self.tabs_then] if self.tabs_then else []
        self.tabs_then |= {tab.key() for tab in came}
        if not came:
            return ""
        front = next((tab for tab in came if tab.read(access.SELECTED)), None)
        end = time.monotonic() + MOVES_S
        while front is not None and (view.shell.doc is None or not gate.web(view.url)) and time.monotonic() < end and win32.alive(view.hwnd):
            time.sleep(0.3)
            with contextlib.suppress(Exception):
                view.read()
        told = [view.describe(view.ids[tab.key()]) for tab in came if tab.key() in view.ids]
        then = [view.describe(view.ids[key]) for key in (self.tab_then,) if key in view.ids and view.ids[key] in view.tabs]
        named = f" {told[0]}" if told else ""
        if front is None:
            return f"; it opened a new tab{named} behind this one, which stays in front"
        if view.shell.doc is None or not gate.web(view.url):
            return f"; it opened a new tab{named}, whose page tells nothing of itself yet: look at it"
        stays = f"; the page before stays in tab {then[0]}, which back does not reach" if then else "; the page before stays in its own tab, which back does not reach"
        return f"; it opened in a new tab{named}, at {clip(view.url, 160)}{stays}"

    def _pictured(self, box: tuple | None, tells: bool = False) -> None:
        """The window's picture before an act, with the part of the screen it is about (None: the whole page). `tells`: the act's line
        says how much of that changed."""
        image, origin = self.acts.pictured()
        self.was = (image, origin, box, tells)

    def _change(self, was: tuple) -> float:
        """The share of the part of the page an act is about that is drawn otherwise now than in the picture taken before it."""
        from PIL import ImageChops  # noqa: PLC0415 heavy
        image, (left, top), box, _tells = was
        now, (x0, y0) = self.acts.pictured()
        doc = self.view.shell.doc.rect if self.view.shell.doc is not None else (left, top, image.width, image.height)
        bx, by, bw, bh = box or doc
        x1, y1 = max(bx, doc[0]), max(by, doc[1])
        x2, y2 = min(bx + bw, doc[0] + doc[2]), min(by + bh, doc[1] + doc[3])
        if x2 <= x1 or y2 <= y1:
            return 0.0
        then = image.crop((x1 - left, y1 - top, x2 - left, y2 - top)).convert("RGB")
        here = now.crop((x1 - x0, y1 - y0, x2 - x0, y2 - y0)).convert("RGB")
        marked = ImageChops.difference(then, here).convert("L").point(lambda v: 255 if v > PIXEL_STEP else 0)
        changed = marked.histogram()[255]
        return changed / (then.width * then.height) if changed >= CHANGED_PX else 0.0

    def _around(self, *points: tuple[int, int]) -> tuple[int, int, int, int]:
        """The part of the screen round the points an act passes."""
        reach = round(AROUND * win32.scale_of(self.view.hwnd))
        xs, ys = [x for x, _y in points], [y for _x, y in points]
        return min(xs) - reach, min(ys) - reach, max(xs) - min(xs) + 2 * reach, max(ys) - min(ys) + 2 * reach

    def _goes(self, node: Node, ident: int) -> str:
        """The address a link of the page itself leads to where that is another than the page's, "" for any other control: it is done
        only once the window is there or a tab opened."""
        here = self.view.where.get(ident, self.view.url)
        return node.value if (self.view.roles.get(ident) == "link" and here == self.view.url and gate.web(node.value)
                              and _address(node.value) != _address(here)) else ""

    def _went(self) -> bool:
        """Whether the window left the page's address, or opened a tab, since the step began."""
        now = page.shell(self.view.hwnd)
        return now.doc is None or _address(now.doc.value) != _address(self.view.url) or bool({tab.key() for tab in now.tabs} - self.tabs_then)

    def _shows(self, node: Node, role: str) -> tuple[Callable[[], bool], float]:
        """What says a quiet press did something, and how long it is given. An entry of a list may send the page on late, as a
        choice does (pageacts._left): it is not pressed again before then."""
        did = self._did(node, role)
        if not _entry(node, role):
            return did, SHOWS_S

        def chose() -> bool:
            return did() or self._went()
        return chose, LEAVES_S

    def _did(self, node: Node, role: str) -> Callable[[], bool]:
        """Whether a quiet press did something: the control's states or value changed, or anything of the page's picture."""
        then = (page.states_of(node, role), page.value_of(node, role))

        def did() -> bool:
            try:
                now = access.again(node)
            except Exception:
                # Gone from the page.
                return True
            return (page.states_of(now, role), page.value_of(now, role)) != then or bool(self._change(self.was))
        return did

    def _proof(self, said: str, before: int) -> str:
        """Sent is not done: the box emptied, or the words stand once more on the page."""
        if not said:
            return ""
        end = time.monotonic() + PROOF_S
        while time.monotonic() < end:
            if self._words(said) > before:
                return f"; the page now shows {quote(clip(said, 60))}"
            held = [page.value_of(n, self.view.roles[i]) for i, n in self.view.nodes.items() if self.view.roles[i] in FIELDS]
            if said not in held:
                return "; the box is empty again"
            time.sleep(0.5)
            with contextlib.suppress(Exception):
                self.view.read()
        return "; the words still stand in their box: look before saying it went, and never press again"

    def close(self, restore: bool) -> None:
        """The turn is over; `restore`: the person stopped it, or said no: what was typed and never sent goes back out of its
        field, where the field still holds it."""
        with contextlib.suppress(Exception):
            self.acts.let_go()
        for one in self.typed if win32.alive(self.view.hwnd) else ():
            if (restore or one.get("no")) and not one.get("chosen"):
                with contextlib.suppress(Exception):
                    node = access.again(self.view.nodes[one["ident"]])
                    if page.value_of(node, self.view.roles[one["ident"]]) == one["text"]:
                        self.acts.on_window(lambda node=node, one=one: access.write(node, one["before"]))
        self.typed = []

    def idle(self) -> bool:
        """Whether nothing was done in its tab: it was opened only to read, and nothing waits there for the person."""
        view = self.view
        return not self.used and not view.wall and not view.asks and view.mine and not view.taken_over


def _address(url: str) -> str:
    """An address as two of the same page share it."""
    return url.partition("#")[0].rstrip("/")


def _entry(node: Node, role: str) -> bool:
    """Whether a control is an entry of a list to choose from."""
    return role in ("listitem", "menuitem", "treeitem") and node.read(access.ARIA_ROLE) in ("option", "treeitem")


def _short(words: str) -> bool:
    return len(words) + len(re.findall(f"[{CJK_LETTERS}]", words)) < SHORT


def _share(share: float) -> str:
    return f"{share:.0%}" if share >= 0.01 else "under 1%"


def _bare(line: str) -> str:
    """A line without the marks a page draws round its words, or itself where it is marks alone."""
    return re.sub(rf"^[^\w{SIGNS}]+|[^\w{SIGNS}]+$", "", fold(line)) or line


def _timed(line: str) -> str:
    return page.timeless(_bare(line))


def _counted(line: str) -> str:
    return page.uncounted(_timed(line))


def _differs(was: dict, now: dict, stood: list[str], new: list[str], order: str, as_told: Callable[[str], str], again: bool = False) -> bool:
    """Whether other lines stand by an act than those it was read with: one that `stood` there is gone from the page, one of `new` has come
    to it (`again`: or stands there once more), or the nearest of those named by `order` stand in another one, as a page may set what stood
    by one control beside another. `as_told`: a line without what may change in it."""
    then, here = (Counter(map(as_told, stands["page"])) for stands in (was, now))
    beside, there = (list(map(as_told, stands[order])) for stands in (was, now))
    gone = any(here[line] < then[line] for line in map(as_told, stood))
    came = any(here[line] > then[line] if again else not then[line] for line in map(as_told, new))
    return gone or came or [line for line in beside if line in there][:NEAREST] != [line for line in there if line in beside][:NEAREST]


def _unmarked(line: str) -> str:
    """A line of the look without the mark of what has the keyboard, which goes with each press and says nothing came of it."""
    return line.removesuffix(" focused")
