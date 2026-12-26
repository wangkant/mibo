"""The page's side of the app map (engine/appmap.py): the character's look-ups, openings and changes of the app's own
settings, made through the page's own routes in this process, each with its Undo; and how the page was left, kept with
those settings."""
from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

from mibo import guards
from mibo.connectors import mcp_market
from mibo.engine import kepthelpers
from mibo.engine.appmap import (
    BY_ID,
    CHOICES_MOST,
    ITEMS,
    OWN,
    UNREAD,
    Choice,
    Here,
    Item,
    page_of,
    picked,
    selected,
    shown,
    value_words,
    where,
)
from mibo.panels.page import WINDOW_HEADER, error_response, own_page
from mibo.safety import acting, crossing
from mibo.safety.cardwait import Card
from mibo.store.appfiles import TOKEN_HEADER, app_settings, save_app_settings
from mibo.text import i18n
from mibo.text.chatlangs import CODES
from mibo.text.textproc import clip

logger = logging.getLogger("agent.tools")
# How the page was left, for its next start: the newest main message seen, and the sidebar as the person folded it.
# The window keeps no storage of its own (window/app.py private_mode).
PAGE = {"read": lambda v: type(v) is int and v >= 0, "side": lambda v: v in ("open", "collapsed")}


# [own choice] The changes kept for their Undo, the latest; and an agent's instructions as its row shows them.
UNDOS, TOLD_CHARS = 50, 160


@dataclass(frozen=True)
class Undo:
    """A change made from the chat: what it is of (an item, an agent's id), what stood before, what it made, and the request
    that takes away what it added besides (Item.adds)."""
    of: Item | str
    was: Any
    now: Any
    added: tuple[str, dict] | None = None


def other_look(was: dict | None, now: dict | None) -> bool:
    return bool(was and now) and was["look"] != now["look"]


class Changed:
    """What the replies changed of the app's settings and of their agents: the rows under the reply under way, and until
    the app closes what each one's Undo puts back."""

    def __init__(self, workspace) -> None:
        self.workspace, self.rows, self.undos = workspace, [], {}
        # Goes up with each change, so that a page that is open reads the app's settings again (app.js).
        self.count = 0

    def note(self, name: str, about: str, undo: Undo | None) -> None:
        ident = secrets.token_hex(8)
        if undo is not None:
            self.undos[ident] = undo
            for old in list(self.undos)[:-UNDOS]:
                del self.undos[old]
        self.rows.append({"id": ident, "name": name, "about": about, **({"undo": True} if undo else {})})
        self.seen_again()

    def seen_again(self) -> None:
        self.count += 1
        self.workspace.chat_changed()

    def agent(self, was: dict | None, now: dict | None) -> None:
        """An agent the reply made (`was` None), deleted (`now` None), renamed or gave other instructions or another look
        (kepthelpers.py)."""
        lang = i18n.lang(self.workspace.config())
        if other_look(was, now):
            about = " · ".join(i18n.t(f"agents.looks.{part}.{now['look'][of]}", lang)
                               for of, part in (("kind", "kinds"), ("colour", "colours"), ("finish", "finishes")))
        else:
            about = now["name"] if was and now and was["name"] != now["name"] else " ".join((now or was)["task"].split())
        self.note(i18n.t(f"schedulechat.states.{'made' if not was else 'changed' if now else 'deleted'}", lang,
                         title=(was or now)["name"]),
                  clip(about, TOLD_CHARS), Undo((now or was)["id"], was, now))

    def attach(self, entries: list[dict]) -> None:
        """Under the reply's last words what this turn changed (chatthread.js draws it)."""
        texts = [entry for entry in entries if entry.get("text")]
        if self.rows and texts:
            texts[-1]["settings"], self.rows = self.rows, []
            # What a reply under way held back, a page in another language (app.js).
            self.count += 1


def page_left(desktop: Path) -> dict:
    kept = app_settings(desktop).get("page")
    return {k: v for k, v in kept.items() if k in PAGE and PAGE[k](v)} if isinstance(kept, dict) else {}


def mount(app, workspace, body, token: str) -> None:
    cards = Card(workspace, lambda: getattr(app.state, "window", None))

    def client(own: bool) -> httpx.AsyncClient:
        """The page's own routes, called in this process. `own`: a change past the gate below, made as a press on
        the app's own page makes it."""
        window = getattr(app.state, "window", None)
        headers = {TOKEN_HEADER: token, **({WINDOW_HEADER: window.frame_key} if own and window is not None else {})}
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://127.0.0.1", headers=headers, timeout=60)

    async def get(route: str) -> dict:
        async with client(False) as page:
            answer = await page.get(route)
            answer.raise_for_status()
            return answer.json()

    async def now(item: Item, here: Here) -> Any:
        """The item's value now; UNREAD when the page could not read it (a part this computer lacks)."""
        try:
            return await item.now(here)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return UNREAD

    async def before(item: Item, here: Here, value: Any) -> Any:
        """The item's value now in the shape of `value`, a new one."""
        if item.was is None:
            return await now(item, here)
        try:
            return await item.was(here, value)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return UNREAD

    async def listing(name: str, lang: str) -> dict:
        here = Here(get, workspace)
        rows = [{"id": item.id, "where": where(item, lang), "about": item.about,
                 "now": shown(await now(item, here)) if item.now is not None else "",
                 "change": "no" if item.parse is None else "asks" if item.widens is not None else "yes"}
                for item in selected(name)]
        if name in BY_ID and (item := BY_ID[name]).choices is not None:
            rows[0]["whole"] = offered(await item.choices(here))
        return {"status": "ok", "items": rows}

    def offered(choices: list[Choice]) -> str:
        """The choices as the model picks one, those past CHOICES_MOST by a part of their name."""
        more = len(choices) - CHOICES_MOST
        return "\n".join([*("- " + " | ".join(v for v in (one.value, one.name if one.name != one.value else "", one.about) if v)
                            for one in choices[:CHOICES_MOST]),
                          *([f"and {more} more: change with a part of a name lists those that hold it"] if more > 0 else [])])

    async def asked_for(item: Item, to: str) -> bool:
        """Whether what they typed asks for this change, to the value named `to`, where the turn took in anything else;
        nobody asks in a scheduled run."""
        if guards.doing(workspace).get("run"):
            return False
        return not crossing.not_typed(workspace, acting.asked(workspace)) or await workspace.character.asked_for(
            f"In the assistant app's settings, sets “{i18n.t(item.label, 'en', count=0)}” to {to} ({item.about})")

    async def change(item: Item, text: str, conversation: str, lang: str) -> dict:
        try:
            value = item.parse(text)
        except ValueError as problem:
            return {"status": "invalid", "takes": str(problem)}
        if not item.here():
            return {"status": "not_here"}
        here = Here(get, workspace)
        names: dict[str, str] = {}
        if item.choices is not None and (choices := await item.choices(here)):
            one = value["name"] if isinstance(value, dict) else value
            fit = picked(one, choices)
            if len(fit) != 1:
                return {"status": "which", "choices": offered(fit or choices)}
            value = {**value, "name": fit[0].value} if isinstance(value, dict) else fit[0].value
            names = {choice.value: choice.name for choice in choices if choice.value}
        was = await before(item, here, value)
        if value == was:
            return {"status": "same", "now": shown(value)}
        said = item.words(value) if item.words else None
        stands = crossing.said_in(workspace, said) if said is not None else ""
        if said is not None and not stands:
            return {"status": "not_said", "now": shown(was)}
        called = item.named(value, was) if item.named else [i18n.t(item.label, code, count=0) for code in CODES]
        older, asks = guards.older("mind"), False
        if item.widening(value, was) and stands == crossing.SENTENCE and not item.always:
            # One sentence of a longer message may be a pasted mail's: asked in both sets (review M7).
            guards.mark("mind.rule_sentence", "asked")
            asks = True
        elif item.widening(value, was) and stands == crossing.WHOLE and not item.always:
            # Their whole message of this turn: asked after outside material in the full set alone.
            asks = bool(older.rule_after_material(workspace, called))
        elif item.widening(value, was):
            asks = item.always or crossing.widening_in(workspace, {"names": called})
        elif item.words is None and not await asked_for(item, (isinstance(value, str) and names.get(value)) or shown(value)):
            return {"status": "not_asked"}
        if asks:
            card = {"type": "setting", **{code: {
                "title": i18n.t(item.question(value) if callable(item.question) else item.question, code,
                                name=i18n.t(item.label, code, count=0),
                                value=item.shows(value, was) if item.shows else value_words(item, value, code)),
                "lines": [i18n.t("appmap.widens", code), *([i18n.t(item.warn, code)] if item.warn else [])]}
                for code in CODES}}
            yes = await cards.ask(card, conversation, {code: card[code]["title"] for code in ("zh", "en")},
                                  risk="widen")
            if not yes:
                return {"status": "declined" if yes is False else "unanswered", "now": shown(was)}
        whole = await here.get(item.route) if item.merged else {}
        first = await item.adds(here, value) if item.adds else None
        async with client(True) as page:
            for route, asked in [*([first[0]] if first else []), (item.route, item.body(value, whole))]:
                answer = await page.post(route, json=asked)
                if answer.status_code != 200:
                    break
        if answer.status_code != 200:
            # The page's own code for it (an error route's {"error"}), else the status.
            error = str((answer.json() if "json" in answer.headers.get("content-type", "") else {}).get("error")
                        or answer.status_code)
            logger.info("[Agent] settings %s -> %s", item.id, error)
            return {"status": "failed", "error": error, "now": shown(was)}
        logger.info("[Agent] settings %s changed", item.id)
        # As the page took it, which an undo finds it by.
        stands_now = await before(item, Here(get, workspace), value)
        undo = Undo(item, was, stands_now, first and first[1]) if item.undo and UNREAD not in (was, stands_now) else None

        of, states = [i18n.t(item.label, lang, count=0)], [was, value] if undo else [value]
        if isinstance(value, dict) and "on" in value:
            of, states = [*of, names.get(value["name"], value["name"])], [state["on"] for state in states]
        told = [(isinstance(state, str) and names.get(state)) or value_words(item, state, lang) for state in states]
        workspace.changed.note(" · ".join(of), " → ".join(dict.fromkeys(told)), undo)
        return {"status": "changed", "was": shown(was), "now": shown(value), "undo": undo is not None}

    async def put_back(undo: Undo) -> bool:
        """What a change replaced, back in its place; False where it was changed again since."""
        if isinstance(undo.of, Item):
            here = Here(get, workspace)
            if await before(undo.of, here, undo.was) != undo.now:
                return False
            requests = [(undo.of.route, undo.of.body(undo.was, await here.get(undo.of.route) if undo.of.merged else {}))]
            requests += [undo.added] if undo.added else []
        else:
            runtime = workspace.helpers_folder()
            held, look = kepthelpers.by_id(runtime, undo.of), other_look(undo.was, undo.now)
            if not kepthelpers.same(held, undo.now) or (look and other_look(held, undo.now)):
                return False
            if undo.now is None:
                if kepthelpers.named(runtime, undo.was["name"]):
                    return False
                kepthelpers.put_back(runtime, undo.was)
                return True
            requests = [("/api/agents/delete", {"id": undo.of}) if undo.was is None
                        else ("/api/agents/look", {"id": undo.of, **undo.was["look"]}) if look
                        else ("/api/agents/edit", {"id": undo.of, "name": undo.was["name"], "task": undo.was["task"],
                                                   "readsOnly": undo.was.get("reads_only") is True})]
        async with client(True) as page:
            for route, asked in requests:
                if (await page.post(route, json=asked)).status_code != 200:
                    return False
        return True

    async def open_at(item: Item, at_item: bool, lang: str, inner: str = "") -> dict:
        """Settings opened for the person at the item, or with `at_item` false at its page; `inner`: a place in it."""
        window = getattr(app.state, "window", None)
        place, shown_as = (item.place + inner, where(item, lang)) if at_item else (
            f"setup/{item.page}", i18n.t(f"setup.names.{item.page}", lang))
        if window is None:
            return {"status": "no_window", "where": shown_as}
        await asyncio.to_thread(window.open_at, place)
        return {"status": "opened", "where": shown_as}

    @app.post("/api/page")
    async def page_keep(request: Request):
        """Some of PAGE's values, as the page now stands."""
        change = await body(request)
        if any(k not in PAGE or not PAGE[k](v) for k, v in change.items()):
            raise ValueError("generic")
        kept = page_left(workspace.desktop)
        if "read" in change:
            # A second window may tell late of an older one.
            change["read"] = max(change["read"], kept.get("read", 0))
        save_app_settings(workspace.desktop, page={**kept, **change})
        return {"ok": True}

    @app.post("/api/page/fault")
    async def page_fault(request: Request):
        """A failure in the page's own scripts, which nobody sees there: what it was and where (kit.js `fault`)."""
        logger.error("[Page] %s", str((await body(request)).get("said") or "")[:2000])
        return {"ok": True}

    @app.post("/api/settings")
    async def settings_do(request: Request):
        """From the character's turn (appmap.use): {"do": list | open | change, "item", "value", "conversation"}."""
        payload = await body(request)
        do, name = payload.get("do"), page_of(str(payload.get("item") or "").strip().strip("/"))
        lang = i18n.lang(await asyncio.to_thread(workspace.config))
        if do == "open" and name.startswith(mcp_market.PLACE):
            # A connector the app can add, as find_tools named it (mcp_offer._addable): its own page.
            ident, tools = name.removeprefix(mcp_market.PLACE), BY_ID["abilities/tools"]
            if not any(one["id"] == ident for one in mcp_market.shipped()["servers"]):
                return {"status": "unknown"}
            return await open_at(tools, True, lang, f"/market/{ident}")
        if do == "list":
            return await listing(name, lang) if selected(name) else {"status": "unknown"}
        # An item by its id, else a page by its name.
        item = BY_ID.get(name) or next((one for one in ITEMS if one.page == name), None)
        if do not in ("open", "change") or item is None:
            return {"status": "unknown"}
        if do == "open":
            if item.page in OWN:
                return {"status": "own", "where": where(item, lang)}
            return await open_at(item, name in BY_ID, lang)
        if name not in BY_ID or item.parse is None:
            return {"status": "theirs", "where": where(item, lang)}
        conversation = payload.get("conversation")
        if not isinstance(conversation, str):
            return JSONResponse({"error": "generic"}, status_code=400)
        return {**await change(item, str(payload.get("value") or ""), conversation, lang), "where": where(item, lang)}

    @app.post("/api/settings/undo")
    async def settings_undo(request: Request):
        """Undo on a row under a reply: {"id"}. A press on the app's own page alone, as it may give back what was asked."""
        if not own_page(request):
            return error_response("local_only", 403)
        ident = str((await body(request)).get("id") or "")
        undo = workspace.changed.undos.pop(ident, None)
        if undo is None or not await put_back(undo):
            raise ValueError("generic")
        workspace.settings_undone(ident)
        return {"ok": True}

    @app.get("/api/settings/card")
    async def settings_card():
        """The gate's reading of the question waiting, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": cards.card}
