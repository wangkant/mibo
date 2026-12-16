"""Where links from the app open: the browser inside the app window (browser.py),
or the system's browser. Kept in the app's settings as "links"; the Settings page
reads and changes it here. The app window's own page also places the browser's
pane and presses its bar's buttons here.

The privacy switch (browsed.SHARE_KEY), the person's history and clearing it are
here too, and what the character's tools ask of the browser (a page read with
the person's session, the pages read lately): from this computer alone, and
nothing while the switch is off.

And the character acting in the pane's tabs for the person (surface.py's act,
web/operate.py): the service's loop sends each act call to /api/browser/op,
where `Operating` keeps a Hands for each tab acted in this turn, every step
through the gate; an action with an effect outside is said in the chat in
the app's own words and waits for the person's yes typed in the app window's
chat box (cardwait.py, /api/confirm), never the service's or the page's words;
the column beside the page shows what waits (/api/browser/confirm). One
question at a time, and one whose time ran out stays answerable after the
turn ends waiting on it (`left`): the person's next message beside the page
answers it, a yes when read as one against its question (answered.py) and
anything else as a no, and the answer is kept for the next turn (`kept`). The
kinds the person let through per site are listed and revoked at
/api/browser/allowed, and the person's mode for the pane
(acting.py) is read and set at /api/browser/acting. What the person types in
the chat beside the page is a chat message like any other, marked for the page
by its turn choice (turns.TURN_CHOICES)."""
from __future__ import annotations

import asyncio
import contextlib
import re
import sys
import time
from urllib.parse import quote_plus, urlsplit

from fastapi import Request

from mibo.asked import amount_of
from mibo.text import i18n

ERRORS: frozenset[str] = frozenset({"invalid_links", "browse_invalid", "browse_window", "browse_none", "browse_busy"})
CHOICES = ("app", "system")
# How long a look waits for a page just opened to load.
LOAD_S = 20.0
# Words typed in the pane's bar open a search on Bing, by Bing's own query parameters: `setlang` the language its
# page is shown in, `cc` the two-letter country of the person's region
# (https://learn.microsoft.com/en-us/bing/search-apis/bing-web-search/reference/query-parameters).
SEARCH = "https://www.bing.com/search?q={q}&setlang={lang}"
# What the bar takes as a site: localhost, an IP, or dotted names ending in a name of letters; a port may follow.
_SITE = re.compile(r"(localhost|\[[0-9a-f:.]+\]|(\d{1,3}\.){3}\d{1,3}|([^\W_]([\w-]*[^\W_])?\.)+([^\W\d_]{2,63}|xn--[a-z0-9-]+))"
                   r"(:\d{1,5})?", re.IGNORECASE)
# Settings lists this many sites read lately, besides those with something kept.
SITES_LATELY = 8
# The newest turns whose box in the chat still brings their tab to the front [own choice: a few hundred bytes].
TURNS_KEPT = 200
# A turn's token as the service makes it (lookups.ChatLookups.turn).
TURN = re.compile(r"[0-9a-f]{16}")
# The acts a card is about, by the gate's structural kind or the cost the reviewer read: each has its words in the
# locales (browser.acts.<kind>, and browser.acts.<kind>To with whom or what it goes to), for when the reviewer did
# not name the act (act_of). The column's own lines are browser.steps.*.
ACTS = ("outward", "order", "delete", "account", "grant", "bind", "submit", "upload", "download", "dialog", "leave",
        "press")


def address_of(text: str, lang: str, region: str = "") -> tuple[str, bool]:
    """What the bar's text opens, as every browser's address bar reads it: the site it names (https:// added when
    it names no scheme), else a search for the words in `lang`, for `region` (ISO 3166-1 alpha-2) when it is known.
    (address, whether it is a search)"""
    text = text.strip()
    parts = urlsplit(text if "://" in text else f"https://{text}")
    if parts.scheme in ("http", "https") and _SITE.fullmatch(parts.netloc):
        return parts.geturl(), False
    return SEARCH.format(q=quote_plus(text), lang=lang) + (f"&cc={region}" if region else ""), True


def act_of(card: dict, lang: str) -> str:
    """What a card asks about, as a person says it: the reviewer's reading of the act (like this video), else the gate's
    own words for its kind (Submit “Book an appointment”)."""
    kind = card.get("kind") if card.get("kind") in ACTS else "submit"
    to = " ".join(str(card.get("to") or "").split())[:40]
    button = " ".join(str(card.get("button") or "").split())[:30]
    said = " ".join(str(card.get("does") or "").split()) or i18n.t(
        f"browser.acts.{kind}To" if to else f"browser.acts.{kind}", lang, to=to, button=button)
    # What a payment costs, as the page shows it beside the control, when it reads as an amount.
    amount = amount_of(card)
    return i18n.t("browser.acts.withAmount", lang, act=said, amount=amount) if amount else said


def _number(value) -> bool:
    # A bool is an int to Python, never a number the page sends.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _pixels(value) -> bool:
    return _number(value) and 0 <= value < 100000


def _scale(value) -> bool:
    return _number(value) and 0.25 <= value <= 8


def switch_feed(runtime, key: str, on: bool, home: str, chosen: bool = False) -> None:
    """A site's feed read in the background, on or off: the person's switch in Settings or their word to the
    character, or with `chosen` turned on for a platform they chose (feed.read_chosen). Read at the address it has,
    else where the site's hint says its feed reads as a list, else `home`. The platform's row keeps whether its
    choice turned it on (feed_platforms.fed), so the person's own switch takes it over."""
    from mibo.store import db
    from mibo.web import signin, sites

    def switch(card: dict) -> None:
        feed = card.setdefault("feed", {})
        feed.update(on=on, url=feed.get("url") or signin.hint(key).get("feed") or home)
        feed.pop("stopped", None)
    sites._change(runtime, key, switch)
    with db.at(runtime).write() as conn:
        conn.execute("UPDATE feed_platforms SET fed = ? WHERE key = ?", (chosen, key))


class Operating:
    """The character's acts in the pane's tabs (surface.py's act): one Hands a tab, kept for the turn so its refs,
    its request watch and what it typed hold from one act call to the next, and closed when the turn ends; the
    card waiting for the person, if any. A tab worked on out of sight stays out of sight; the column beside the
    page shows a card, so the tab a card is about comes to the middle for it, and the work goes on there in view."""

    def __init__(self, window, desktop, workspace):
        from mibo.acting import Modes
        from mibo.web import gate
        self.window = window
        self.workspace = workspace
        self.allowed = gate.Allowed(desktop)
        self.modes = Modes(desktop)
        self.card: dict | None = None
        self.answer: asyncio.Future | None = None
        # The interface language's code as the service's act call gives it; English until one came.
        self.lang = "en"
        # The question answered last in this turn, for the chat's one line about it: {"id", "yes", "said"}.
        self.answered: dict | None = None
        # The answers to this turn's acts (operate.Hands.kept); the card a turn ended waiting on, still answerable,
        # its answer kept for the next turn; one card at a time.
        self.kept: dict = {}
        self.left: dict | None = None
        self.one = asyncio.Lock()
        # The pages looked at and acted in, one per tab, so refs hold between looks and acts; the page words the
        # model was shown from each (no address to another site carries them, opcarry.words_carried); the turn's Hands.
        self.pages: dict = {}
        self.seen: dict[int, list[str]] = {}
        self.places: dict = {}
        self.busy = asyncio.Lock()
        # The column beside the page shows this turn's steps (a tab acted in while in front, or brought there for a
        # card); the person stopped the turn.
        self.showing = False
        self.stopping = False
        # The tab each turn opened or acted in last, by the turn's token (lookups.ChatLookups.turn), newest last: the
        # chat's box of that turn brings it to the front (/api/browser/turn). For this run of the app alone, as the
        # tabs' numbers are.
        self.turns: dict[str, int] = {}

    def worked(self, turn: str, tab: int) -> None:
        self.turns.pop(turn, None)
        self.turns[turn] = tab
        for older in list(self.turns)[:-TURNS_KEPT]:
            del self.turns[older]

    def _page(self, ident: int):
        from mibo.web.pageops import Page
        from mibo.web.tabs import PaneTab
        page = self.pages.get(ident)
        if page is None:
            page = self.pages[ident] = Page(PaneTab(self.window.pane, ident))
        return page

    async def look_at(self, tab: dict, payload: dict) -> dict:
        """A look at tab `tab` ({"id", "private", ...} as Pane.tabs gives it): once its page has loaded, its print
        or the part `payload` asks for (ref, filter, find, from), and a picture when asked; what it notices with the
        page judge on the person's model unless `noticed` is false. A page still being made is waited for in the
        call (webview2.call_devtools); one whose tab closed meanwhile raises PageClosed at once."""
        from mibo import browsed
        from mibo.web.operate import look_at
        from mibo.web.tabs import PageClosed
        pane = self.window.pane
        page = self._page(tab["id"])
        began = time.monotonic()
        while time.monotonic() - began < LOAD_S:
            web = browsed.web(await asyncio.to_thread(pane.address, page.tab.tab))
            try:
                state = await page.tab.evaluate("() => document.readyState")
                # Its page is there: what it asks for from here on is counted for the first look.
                await page.watch_network()
            except PageClosed:
                raise
            except RuntimeError:
                state = ""
            if web and state in ("interactive", "complete"):
                break
            await asyncio.sleep(0.3)
        ref, start, most = payload.get("ref"), payload.get("from") or 0, payload.get("most")
        if not (isinstance(most, int) and (ref is None or isinstance(ref, int)) and isinstance(start, int)):
            raise ValueError("browse_invalid")
        # An act's snapshot of the page after its steps reads only the print (`noticed` false): no judge for it.
        found = await look_at(page, most, ref=ref, interactive=payload.get("filter") == "interactive",
                              find=str(payload.get("find") or "")[:200], start=start,
                              picture=payload.get("picture") is True,
                              judge=self.judge() if payload.get("noticed") is not False else None, lang=self.lang)
        self.seen.setdefault(tab["id"], []).append(str(found.get("state") or ""))
        return {**found, "snapshot": page.looks}

    def judge(self):
        """The run's model for the page judge of a look (operate.wall_seen): the person's own model as the app's
        settings name it, as the sign-in wait asks it (panels/signins.py); None while none is set, so a look asks
        none, and in the lean set, where the main model reads the page (web/older.py)."""
        from mibo import acting, guards, profile
        if not profile.configured(self.workspace.config()):
            return None
        return guards.older("web").judge(lambda system, messages: acting.reviewer(self.workspace)(system, messages))

    def held(self) -> str:
        """"stopped" once the person stopped the turn; with the column showing, how the person holds it there
        (paused when they took the page over or went to another tab)."""
        if self.stopping:
            return "stopped"
        if not self.showing:
            return ""
        op = self.window.pane.op if self.window.pane is not None else None
        return "stopped" if op is None else op.get("held") or ""

    async def place_act(self, tab: dict, steps: list, lang: str, what: str) -> dict:
        """One act call on tab `tab`: its steps (the act tool's verbs, operate.action_of) through the tab's Hands,
        every one through the gate; what Hands.steps gives."""
        from mibo import acting
        from mibo.text import langs
        from mibo.web.operate import Hands, action_of, shut
        pane = self.window.pane
        if self.modes.mode() == "off":
            return {"status": "acting_off", "lines": ["[off] the person turned acting in the app's browser off"]}
        closed = await asyncio.to_thread(shut, self.allowed, str(tab.get("url") or ""))
        if closed:
            # A tab already on a site the person shut: nothing is done in it, whatever the steps are.
            return {"status": "refused", "lines": [f"[refused] {closed}; nothing was done in this tab. Ask them"]}
        try:
            actions = [action_of(step) for step in steps]
        except ValueError as unknown:
            return {"status": "invalid", "lines": [f"[failed] no step {str(unknown)[:20]!r}"]}
        words = " ".join(m["text"] for m in await asyncio.to_thread(acting.asked, self.workspace))
        async with self.busy:
            self.lang = langs.normalize(lang) or "en"
            self.answered = None
            hands = self.places.get(tab["id"])
            if hands is None:
                loop = asyncio.get_running_loop()

                def tell(line: str) -> None:
                    # The step about to happen, in the column beside the page when it shows (never waited for).
                    if self.showing:
                        loop.run_in_executor(None, pane.op_said, line)
                page = self._page(tab["id"])
                hands = Hands(page.tab, ask=lambda card: self.ask(card, tab["id"]), allowed=self.allowed,
                              attended=self.window.attended, held=self.held, tell=tell, lang=self.lang,
                              downloads=lambda: (pane.op or {}).pop("downloads", []) if self.showing else [],
                              mode=self.modes.mode, review=self.review, kept=self.kept, page=page,
                              judge=self.judge)
                hands.read = self.seen.setdefault(tab["id"], [])
                self.places[tab["id"]] = hands
            hands.said = lambda: words
            # What its hand does shows over the page while the tab is the one in front (never in the page itself).
            hands.page.cues = (lambda kind, *at: pane.cue(tab["id"], kind, *at)) if tab.get("front") else None
            if tab.get("front") and not self.showing:
                # In view: the column shows the steps, and the person's own moves in the pane pause them.
                await asyncio.to_thread(pane.operate, what or words[:200])
                self.showing = True
            return await hands.steps(actions)

    async def place_done(self, stopped: bool) -> None:
        """The turn ended (or the person stopped it): each tab's Hands closes, a stopped turn putting back what it
        typed and never let out, and the column says how it ended."""
        self.stopping = stopped
        if self.answer is not None and not self.answer.done():
            self.answer.set_result(None)
        async with self.busy:
            for hands in self.places.values():
                await hands.close(restore=stopped)
            self.places = {}
            self.seen = {}
            self.kept = {}
            pane = self.window.pane
            if self.showing and pane is not None:
                # A download the page began after the last step was never put to the person: it is not saved.
                for left in (pane.op or {}).pop("downloads", []):
                    await asyncio.to_thread(left["answer"], False)
                await asyncio.to_thread(pane.op_end, "waiting" if self.left else "stopped" if stopped else "done", "",
                                        i18n.t("browser.steps.unfinished", self.lang))
            self.showing = self.stopping = False

    async def review(self, action: dict):
        """The reviewer on one action: the person's own messages of the turn under way, never the page. In a scheduled
        run of a standing request, its stored scope decides in the reviewer's place (schedule_tool.standing)."""
        from mibo import acting, review, standing
        from mibo.crossing import turn_read
        board = self.workspace.schedule
        kept = await asyncio.to_thread(acting.kept, self.workspace)
        if board is not None and board.running:
            verdict = await board.standing(action, self.lang, acting.reviewer(self.workspace), kept)
            if verdict is not None:
                return verdict
        from mibo.cardwait import turn_of
        request = await asyncio.to_thread(acting.asked, self.workspace)
        return await review.decide("browser", request, action, ask=acting.reviewer(self.workspace),
                                   attended=self.window.attended(), lang=self.lang, read=turn_read(self.workspace),
                                   rules=await asyncio.to_thread(standing.rules, self.workspace), kept=kept,
                                   turn=await asyncio.to_thread(turn_of, self.workspace))

    async def ask(self, card: dict, tab: int) -> dict | None:
        """The act is said in the chat and shown beside the page, its control ringed on the page, until the person
        answers in the chat, the turn stops or time is up; one at a time, so a second never takes the place of one
        the person is reading. A yes earlier in the turn that reaches its kind (cardwait.reaches) lets it go with
        no question. A tab worked on out of sight comes to the middle for it. Time up with the question still up:
        {"waiting": the act}, and it stays (`left`). An upload with no file named opens the system's Open dialog
        on their yes: the files they choose there are the answer."""
        from mibo.cardwait import CROSS, RULE, UNREAD, asking, risk_of, turn_of
        from mibo.web.operate import CARD_S
        pane = self.window.pane
        everyone, turn = asking(self.workspace), turn_of(self.workspace)
        # A file of this computer handed to a page is asked for that site; a costly act every time, and one the
        # reviewer gave no full reading of (opoutside.costly_read) on its own (cardwait.reaches).
        risk = CROSS + str(card.get("site") or "") if card.get("kind") == "upload" else UNREAD if card.get(
            "unread") else risk_of(str(card.get("kind") or ""))
        if risk in ("act", UNREAD) and card.get("site") and self.allowed.decision(str(card["site"])) == "ask":
            # The person's Ask every time for this site (rules.py): asked each time, no earlier yes reaching it.
            risk = RULE
        if card.get("kind") != "upload" and everyone.carried(turn, risk):
            return {"yes": True}
        async with self.one:
            if not self.showing:
                await asyncio.to_thread(self.window.show)
                await asyncio.to_thread(pane.front, tab)
                await asyncio.to_thread(pane.operate, card.get("what") or act_of(card, self.lang))
                self.showing = True
            # A new card stands for the act now asked: one left from before goes.
            self.left = None
            act = act_of(card, self.lang)
            shown = {k: card.get(k) for k in ("id", "kind", "site", "to", "text", "button", "skippable", "what")}
            self.card, self.answer = card, asyncio.get_running_loop().create_future()

            async def settle(yes: bool) -> bool | None:
                if self.card is not card or self.answer.done():
                    return None
                files: list[str] = []
                if yes and card.get("kind") == "upload" and not card.get("text"):
                    files = await asyncio.to_thread(self.window.pick_files, bool(card.get("many")))
                    yes = bool(files)
                if self.card is not card or self.answer.done():
                    return None
                self.answer.set_result({"yes": yes, "never": False, **({"files": files} if files else {})})
                return yes
            # Said in the chat as the character's message, in the app's words for the act (cardwait.Asking.put).
            question = everyone.put(self.workspace, card["id"], turn[0], turn, risk, card, settle, self.lang)
            await asyncio.to_thread(pane.op_card, {**shown, "ringed": card.get("node") is not None},
                                    i18n.t("browser.steps.wait", self.lang, act=act))
            page = self._page(tab)
            if card.get("node") is not None:
                await page.hold_ring(card["node"])
            answer = None
            try:
                began = asyncio.get_running_loop().time()
                while asyncio.get_running_loop().time() - began < CARD_S and not self.held():
                    done, _ = await asyncio.wait({self.answer}, timeout=0.5)
                    if done:
                        answer = self.answer.result()
                        return answer
                if not self.held() and card.get("act"):
                    answer = {"waiting": act}
                    self.left = {**card, "said": act, "question": question}
                return answer
            finally:
                everyone.close(card["id"], "left" if answer and answer.get("waiting") else "unanswered")
                self.card = self.answer = None
                yes = bool(answer and answer.get("yes"))
                if card.get("node") is not None and not yes:
                    with contextlib.suppress(Exception):
                        await page.hold_ring(None)
                if answer is None or not answer.get("waiting"):
                    told = i18n.t(f"browser.steps.{'yes' if yes else 'no' if answer else 'none'}", self.lang, act=act)
                    self.answered = {"id": card["id"], "yes": yes, "said": told}
                    if self.window.pane is not None:
                        await asyncio.to_thread(self.window.pane.op_answered, "done" if yes else "cancelled", told)

    def keep(self, yes: bool) -> bool:
        """The person's answer to the question a turn ended waiting on, from their next message in the chat beside
        the page (a yes as answered.py read it, or a no), kept for its act. A yes to a costly act is marked so: it is
        spent on the next try of that act alone, and any later one is asked again (cardwait.reaches); a no stands."""
        from mibo.cardwait import costly
        left = self.left
        if left is None:
            return False
        self.left = None
        self.kept[left["act"]] = {"yes": yes, **({"costly": True} if costly(str(left.get("kind") or "")) else {})}
        # Their message itself is the answer in the chat; the question is marked with it.
        self.workspace.answer_said(left["id"], "yes" if yes else "no")
        if self.window.pane is not None:
            self.window.pane.op_kept(yes)
        return True


def mount(app, workspace, body) -> None:
    from mibo import browsed
    from mibo.browser import ACTIONS
    from mibo.panels.runtime import WINDOW_HEADER
    from mibo.store.appfiles import app_settings, save_app_settings

    desktop = workspace.home / "runtime" / "desktop"

    def view() -> dict:
        chosen = app_settings(desktop).get("links")
        # The app's own browser is there only in the Windows app window; elsewhere links go to the system's.
        return {"links": chosen if chosen in CHOICES else "app",
                "builtin": sys.platform == "win32" and getattr(app.state, "window", None) is not None,
                "shared": browsed.shared(desktop)}

    def choose(changes: dict) -> dict:
        desktop.mkdir(parents=True, exist_ok=True)
        save_app_settings(desktop, **changes)
        return view()

    @app.get("/api/browser")
    async def browser_view():
        return await asyncio.to_thread(view)

    @app.post("/api/browser")
    async def browser_choose(request: Request):
        payload = await body(request)
        changes = {}
        if "links" in payload:
            if payload["links"] not in CHOICES:
                raise ValueError("invalid_links")
            changes["links"] = payload["links"]
        if "shared" in payload:
            if not isinstance(payload["shared"], bool):
                raise ValueError("browse_invalid")
            changes[browsed.SHARE_KEY] = payload["shared"]
        if not changes:
            raise ValueError("invalid_links")
        return await asyncio.to_thread(choose, changes)

    def address(url) -> bool:
        return isinstance(url, str) and browsed.web(url) and len(url) <= 2000

    def window_or_none():
        window = getattr(app.state, "window", None)
        if window is None:
            raise ValueError("browse_none")
        return window

    @app.post("/api/browser/read")
    async def browser_read(request: Request):
        payload = await body(request)
        url, start = payload.get("url"), payload.get("from", 0)
        if not (address(url) and isinstance(start, int) and not isinstance(start, bool) and 0 <= start < 10_000_000):
            raise ValueError("browse_invalid")
        return await asyncio.to_thread(window_or_none().browse_read, url, start)

    @app.get("/api/browser/history")
    async def browser_history(q: str = "", before: float | None = None):
        """The person's history in the app's browser, for Settings: a page of entries, newest first."""
        return await asyncio.to_thread(browsed.history, desktop, q[:200], before)

    @app.post("/api/browser/history")
    async def browser_history_delete(request: Request):
        """One entry of the history deleted: a page's visits of one day."""
        payload = await body(request)
        url, day = payload.get("url"), payload.get("day")
        if not (isinstance(url, str) and browsed.web(url) and isinstance(day, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", day)):
            raise ValueError("browse_invalid")
        await asyncio.to_thread(browsed.delete, desktop, url, day)
        return {"ok": True}

    @app.post("/api/browser/clear")
    async def browser_clear(request: Request):
        """The history of the last hour, day or all of it; sign-ins and saved passwords stay (panels/signins.py)."""
        back = browsed.RANGES.get((await body(request)).get("range"))
        if back is None:
            raise ValueError("browse_invalid")
        since = time.time() - back if back else 0.0
        window = getattr(app.state, "window", None)
        if window is None:
            await asyncio.to_thread(browsed.clear, desktop, since)
        else:
            await asyncio.to_thread(window.browse_clear, since)
        return {"ok": True}

    @app.get("/api/browser/permissions")
    async def browser_permissions():
        """The site permissions decided in the app's browser (camera, microphone, location ...), by site."""
        return {"sites": await asyncio.to_thread(window_or_none().browse_permits)}

    @app.post("/api/browser/permissions")
    async def browser_permission_off(request: Request):
        """One taken back ({origin, kind}): the site is asked again next time."""
        from mibo.paneasks import ASKED, origin_of
        payload = await body(request)
        origin, kind = payload.get("origin"), payload.get("kind")
        if not (isinstance(origin, str) and browsed.web(origin) and origin_of(origin) == origin
                and kind in ASKED.values()):
            raise ValueError("browse_invalid")
        window = window_or_none()
        await asyncio.to_thread(window.browse_unpermit, origin, kind)
        return {"sites": await asyncio.to_thread(window.browse_permits)}

    def own_window(request: Request):
        # The app window's page alone: a browser tab on the same address has no pane to place.
        window = getattr(app.state, "window", None)
        if window is None or not window.is_own_page(request.headers.get(WINDOW_HEADER, "")):
            raise ValueError("browse_window")
        return window

    @app.post("/api/browser/place")
    async def browser_place(request: Request):
        window = own_window(request)
        payload = await body(request)
        box, scale, cuts = payload.get("box"), payload.get("scale"), payload.get("cuts", [])
        rects = [box, *cuts] if isinstance(cuts, list) and len(cuts) <= 4 else [None]
        if not (all(isinstance(r, list) and len(r) == 4 and all(map(_pixels, r)) for r in rects) and _scale(scale)):
            raise ValueError("browse_invalid")
        return {"ok": window.browse_place([float(v) for v in box], float(scale), [[float(v) for v in r] for r in cuts])}

    @app.post("/api/browser/room")
    async def browser_room(request: Request):
        """The pane came to the front and its page says how wide a window the site and the chat beside it want,
        and the least that keeps the two side by side, in its CSS px; 0 when the pane left the front. From the app
        window's own page alone."""
        window = own_window(request)
        payload = await body(request)
        wide, least, scale = payload.get("wide"), payload.get("least"), payload.get("scale")
        if not (_pixels(wide) and _pixels(least) and _scale(scale)):
            raise ValueError("browse_invalid")
        return {"ok": window.browse_room(float(wide), float(least), float(scale))}

    def operating() -> Operating:
        window = window_or_none()
        if getattr(app.state, "operating", None) is None:
            app.state.operating = Operating(window, desktop, workspace)
        return app.state.operating

    def lang() -> str:
        from mibo.text import langs
        return langs.normalize(workspace.config().get("AGENT_LANG")) or "en"

    def region() -> str:
        from mibo.store import situation
        return situation.value(desktop.parent, "region")

    def typed(text) -> str:
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("browse_invalid")
        return text

    @app.get("/api/browser/suggest")
    async def browser_suggest(q: str = ""):
        """What the pane's bar offers as the person types: what Enter opens, and the pages they read that match."""
        url, search = address_of(typed(q), await asyncio.to_thread(lang), await asyncio.to_thread(region))
        return {"go": {"url": url, "search": search}, "pages": await asyncio.to_thread(browsed.suggest, desktop, q)}

    @app.post("/api/browser/go")
    async def browser_go(request: Request):
        """What the person typed in the pane's bar, or a suggestion they chose: from the app window's own page alone."""
        window = own_window(request)
        url, _ = address_of(typed((await body(request)).get("text")), await asyncio.to_thread(lang),
                            await asyncio.to_thread(region))
        if window.pane is None:
            raise ValueError("browse_invalid")
        await asyncio.to_thread(window.show)
        await asyncio.to_thread(window.pane.go, url)
        return {"ok": True}

    @app.post("/api/browser/op")
    async def browser_op(request: Request):
        """One step of the character's run in the pane, from the service's loop."""
        payload = await body(request)
        op, run = payload.get("op"), operating()
        if op == "keep":
            # The person's own message in the chat, typed beside the page, answers the question a turn ended waiting
            # on (loop._beside_page): read against it by the reviewer's model (answered.py), a yes only when read so.
            text, left = payload.get("text"), run.left
            if not isinstance(text, str):
                raise ValueError("browse_invalid")
            if left is None:
                return {"status": "none"}
            from mibo import acting, answered
            yes = await answered.read(left["question"], text, ask=acting.reviewer(workspace)) is True
            # A new question asked meanwhile stands in its place, and this answer is not its.
            return {"status": "ok", "said": left["said"]} if run.left is left and run.keep(yes) else {"status": "none"}
        if op == "place_done":
            await run.place_done(payload.get("stopped") is True)
            return {"status": "ok"}
        if op == "show":
            # A page the character opens for the person to see (a shell open of a web address, shell/panel.py): in the pane, in
            # a new tab when the one in front has a page, with the window brought out.
            url = payload.get("url")
            window = window_or_none()
            if not address(url):
                raise ValueError("browse_invalid")
            if window.pane is None:
                return {"status": "no_app"}
            await asyncio.to_thread(window.show)
            await asyncio.to_thread(window.pane.open, url)
            return {"status": "ok"}
        if op == "where":
            # The address in the pane's bar, which a message may name: "" for none, in private or with
            # sharing off.
            pane = window_or_none().pane
            url = await asyncio.to_thread(pane.bar_address) if pane is not None else ""
            shown = browsed.web(url) and not pane.private and browsed.shared(desktop)
            return {"status": "ok", "url": url if shown else ""}
        if op in ("tabs", "place", "worked", "place_look", "place_act"):
            return await place_op(op, payload, run)
        raise ValueError("browse_invalid")

    async def place_op(op: str, payload: dict, run: Operating) -> dict:
        """The character's places in the pane (surface.py): its tabs, a page opened out of sight, the tab a turn
        works in (for the turn's box in the chat), a look at one, an act in one. None of them brings the pane up.
        A tab that closed under a look or an act is {"status": "gone"}, a look the page did not answer
        {"status": "failed", "why"}: results the model reads, never a fault of the route."""
        from mibo.web.tabs import PageClosed
        pane = window_or_none().pane
        if pane is None:
            return {"status": "no_app"}
        if op == "place":
            url = payload.get("url")
            if not address(url):
                raise ValueError("browse_invalid")
            return {"status": "ok", **await asyncio.to_thread(pane.place_page, url)}
        tabs = await asyncio.to_thread(pane.tabs)
        if op == "tabs":
            return {"status": "ok", "tabs": tabs}
        tab = next((t for t in tabs if t["id"] == payload.get("tab")), None)
        if tab is None:
            return {"status": "gone"}
        if op == "worked":
            turn = payload.get("turn")
            if not (isinstance(turn, str) and TURN.fullmatch(turn)):
                raise ValueError("browse_invalid")
            run.worked(turn, tab["id"])
            return {"status": "ok"}
        if tab["private"]:
            return {"status": "private"}
        if op == "place_look":
            try:
                return await run.look_at(tab, payload)
            except PageClosed:
                return {"status": "gone"}
            except RuntimeError as fault:
                # The page did not answer in time, or refused a call: a look changed nothing.
                return {"status": "failed", "why": " ".join(str(fault).split())[:200]}
        from mibo.web.operate import STEPS_MAX
        steps = payload.get("steps")
        if not (isinstance(steps, list) and 0 < len(steps) <= STEPS_MAX and all(isinstance(x, dict) for x in steps)):
            raise ValueError("browse_invalid")
        try:
            done = await run.place_act(tab, steps, str(payload.get("lang") or "")[:8],
                                       str(payload.get("what") or "")[:200])
        except PageClosed:
            # Closed before its first step (operate.Hands.steps keeps the lines of a tab closed under its steps).
            return {"status": "gone", "lines": [], "tab": tab}
        return {**done, "tab": tab}

    @app.get("/api/browser/turn")
    async def browser_turn_view(request: Request, turn: str = ""):
        """What the chat's box of a turn shows (browsechip.js): the title, address and picture of the tab that turn
        worked in, as it stands now, the way ChatGPT agent and Claude in Chrome show the browser at work in the
        conversation. From the app window's own page alone; {"ok": false} when the tab is gone or the turn is from an
        earlier run of the app. A page that gives no picture in time is told by its title and address."""
        window = own_window(request)
        ident = operating().turns.get(turn)
        if ident is None or window.pane is None:
            return {"ok": False}
        tab = next((t for t in await asyncio.to_thread(window.pane.tabs) if t["id"] == ident), None)
        if tab is None:
            return {"ok": False}
        picture = ""
        # The view as it is, with no `clip`: a clipped or scaled capture lays the page out anew for the picture, which
        # a page being worked in must not be [own choice]. Time as a card's picture has (opasks.py).
        with contextlib.suppress(Exception):
            picture = (await asyncio.to_thread(window.pane.cdp, "Page.captureScreenshot",
                                               {"format": "jpeg", "quality": 60}, 3, tab=ident))["data"]
        return {"ok": True, "title": tab["title"], "url": tab["url"], "picture": picture}

    @app.post("/api/browser/turn")
    async def browser_turn(request: Request):
        """The person pressed a turn's box in the chat: the tab that turn worked in comes to the front of the pane,
        and the pane up beside the chat (Pane.front). From the app window's own page alone; {"ok": false} when the
        tab is gone or the turn is from an earlier run of the app."""
        window = own_window(request)
        turn = (await body(request)).get("turn")
        if not isinstance(turn, str):
            raise ValueError("browse_invalid")
        tab = operating().turns.get(turn)
        if tab is None or window.pane is None:
            return {"ok": False}
        return {"ok": await asyncio.to_thread(window.pane.front, tab)}

    @app.get("/api/browser/confirm")
    async def browser_card():
        """The act waiting for the person's yes in the chat, if any, and the one answered last, for the column."""
        run = getattr(app.state, "operating", None)
        return {"card": run.card if run is not None else None, "answered": run.answered if run is not None else None}

    @app.get("/api/browser/acting")
    async def browser_acting():
        from mibo.acting import Modes
        return {"modes": {"browser": await asyncio.to_thread(Modes(desktop).mode)}}

    @app.post("/api/browser/acting")
    async def browser_acting_set(request: Request):
        """The person's one acting mode (acting.py), from the app window's own page alone: it holds from the run's
        next step in every place the character acts."""
        from mibo.acting import MODES, Modes
        own_window(request)
        payload = await body(request)
        if payload.get("mode") not in MODES:
            raise ValueError("browse_invalid")
        return {"modes": {"browser": await asyncio.to_thread(Modes(desktop).set, payload["mode"])}}

    @app.get("/api/browser/allowed")
    async def browser_allowed():
        from mibo.web import gate
        return {"sites": await asyncio.to_thread(gate.Allowed(desktop).all)}

    @app.post("/api/browser/allowed")
    async def browser_allow_off(request: Request):
        """Settings takes a site's always-allow back; letting a site through is only ever done from a card."""
        from mibo.web import gate
        payload = await body(request)
        site = payload.get("site")
        if not isinstance(site, str) or payload.get("on") is not False:
            raise ValueError("browse_invalid")
        allowed = getattr(app.state, "operating", None)
        allowed = allowed.allowed if allowed is not None else gate.Allowed(desktop)
        return {"sites": await asyncio.to_thread(allowed.set, site, False)}

    def site_rows() -> list[dict]:
        """Per site, what Settings shows: the kinds let through, its feed read in the background (its own switch,
        else the general one: signin.background); the sites read lately come first, so a feed can be turned on for
        one of them."""
        from mibo.web import gate, signin, sites
        runtime = desktop.parent
        cards = sites.load(runtime)
        allowed: dict[str, list] = {}
        for site, kinds in gate.Allowed(desktop).all().items():
            allowed.setdefault(sites.key_of(f"http://{site}"), []).extend({"site": site, "kind": k} for k in kinds)
        keys = list(dict.fromkeys(
            [sites.key_of(row["url"]) for row in browsed.recent(desktop, 200)][:SITES_LATELY]
            + [key for key, card in cards.items() if isinstance(card, dict)
               and card.get("feed")]
            + list(allowed)))
        rows = []
        for key in keys:
            card = cards.get(key) if isinstance(cards.get(key), dict) else {}
            feed = card.get("feed") or {}
            rows.append({"site": key, "allowed": allowed.get(key, []),
                         "feed": {"on": signin.background(desktop, f"https://{key}/"), "stopped": feed.get("stopped", "")},
                         "learned": bool(card.get("search"))})
        return rows

    def change_site(key: str, payload: dict) -> list[dict]:
        from mibo.web import gate, sites
        runtime = desktop.parent
        if "feed" in payload:
            on = payload["feed"]
            # Where the feed is read: the address of that site read last, else its home page.
            seen = next((row["url"] for row in browsed.recent(desktop, 200) if sites.key_of(row["url"]) == key), "")
            parts = urlsplit(seen)
            switch_feed(runtime, key, on, f"{parts.scheme}://{parts.netloc}/" if seen else f"https://{key}/")
        elif payload.get("forget") == "all":
            # What the person switched off or a wall stopped is not learned of the site: forgetting keeps it.
            feed = (sites.load(runtime).get(key) or {}).get("feed") or {}
            sites.forget(runtime, f"https://{key}/")
            if feed and not feed.get("on"):
                sites._change(runtime, key, lambda card: card.update(feed=feed))
            allowed = gate.Allowed(desktop)
            for site in allowed.all():
                if sites.key_of(f"http://{site}") == key:
                    allowed.set(site, False)
        return site_rows()

    @app.get("/api/browser/sites")
    async def browser_sites():
        return {"sites": await asyncio.to_thread(site_rows)}

    @app.post("/api/browser/sites")
    async def browser_site_change(request: Request):
        """Settings: a site's feed read in the background on or off, or everything learned of it forgotten. Turning a feed on is the person's own switch, with the site's terms said beside it."""
        payload = await body(request)
        key = payload.get("site")
        if (not isinstance(key, str) or not key or len(key) > 300
                or not (("feed" in payload and isinstance(payload["feed"], bool))
                        or payload.get("forget") == "all")):
            raise ValueError("browse_invalid")
        return {"sites": await asyncio.to_thread(change_site, key, payload)}

    @app.post("/api/browser/do")
    async def browser_do(request: Request):
        window = own_window(request)
        payload = await body(request)
        action, tab = payload.get("action"), payload.get("tab", 0)
        if action not in ACTIONS or not isinstance(tab, int) or isinstance(tab, bool):
            raise ValueError("browse_invalid")
        return {"ok": window.browse_do(action, tab)}
