"""The page's side of the app map (engine/appmap.py): the character's look-ups, openings and changes of the app's own
settings, made through the page's own routes in this process; and how the page was left, kept with those settings."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

from mibo import guards
from mibo.engine.appmap import BY_ID, ITEMS, OWN, UNREAD, Here, Item, page_of, selected, shown, value_words, where
from mibo.panels.page import WINDOW_HEADER
from mibo.safety import crossing
from mibo.safety.cardwait import Card
from mibo.store.appfiles import TOKEN_HEADER, app_settings, save_app_settings
from mibo.text import i18n
from mibo.text.chatlangs import CODES

logger = logging.getLogger("agent.tools")
# How the page was left, for its next start: the newest main message seen, the sidebar as the person folded it, and
# whether the chat stands beside a web page. The window keeps no storage of its own (window/app.py private_mode).
PAGE = {"read": lambda v: type(v) is int and v >= 0, "side": lambda v: v in ("open", "collapsed"),
        "beside": lambda v: v in ("open", "closed")}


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

    async def listing(name: str, lang: str) -> dict:
        here = Here(get, workspace)
        return {"status": "ok", "items": [
            {"id": item.id, "where": where(item, lang), "about": item.about,
             "now": shown(await now(item, here)) if item.now is not None else "",
             "change": "no" if item.parse is None else "asks" if item.widens is not None else "yes"}
            for item in selected(name)]}

    async def change(item: Item, text: str, conversation: str) -> dict:
        try:
            value = item.parse(text)
        except ValueError as problem:
            return {"status": "invalid", "takes": str(problem)}
        here = Here(get, workspace)
        was = await now(item, here)
        if value == was:
            return {"status": "same", "now": shown(value)}
        said = item.words(value) if item.words else None
        stands = crossing.said_in(workspace, said) if said is not None else ""
        if said is not None and not stands:
            return {"status": "not_said", "now": shown(was)}
        names = item.named(value, was) if item.named else [i18n.t(item.label, code, count=0) for code in CODES]
        older, asks = guards.older("mind"), False
        if item.widening(value, was) and stands == crossing.SENTENCE and not item.always:
            # One sentence of a longer message may be a pasted mail's: asked in both sets (review M7).
            guards.mark("mind.rule_sentence", "asked")
            asks = True
        elif item.widening(value, was) and stands == crossing.WHOLE and not item.always:
            # Their whole message of this turn: asked after outside material in the full set alone.
            asks = bool(older.rule_after_material(workspace, names))
        elif item.widening(value, was):
            asks = item.always or crossing.widening_in(workspace, {"names": names})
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
        async with client(True) as page:
            answer = await page.post(item.route, json=item.body(value, whole))
        if answer.status_code != 200:
            # The page's own code for it (an error route's {"error"}), else the status.
            error = str((answer.json() if "json" in answer.headers.get("content-type", "") else {}).get("error")
                        or answer.status_code)
            logger.info("[Agent] settings %s -> %s", item.id, error)
            return {"status": "failed", "error": error, "now": shown(was)}
        logger.info("[Agent] settings %s changed", item.id)
        return {"status": "changed", "was": shown(was), "now": shown(value)}

    async def open_at(item: Item, at_item: bool, lang: str) -> dict:
        """Settings opened for the person at the item, or with `at_item` false at its page."""
        window = getattr(app.state, "window", None)
        place, shown_as = (item.place, where(item, lang)) if at_item else (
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
        save_app_settings(workspace.desktop, page={**page_left(workspace.desktop), **change})
        return {"ok": True}

    @app.post("/api/settings")
    async def settings_do(request: Request):
        """From the character's turn (appmap.use): {"do": list | open | change, "item", "value", "conversation"}."""
        payload = await body(request)
        do, name = payload.get("do"), page_of(str(payload.get("item") or "").strip().strip("/"))
        lang = i18n.lang(await asyncio.to_thread(workspace.config))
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
        return {**await change(item, str(payload.get("value") or ""), conversation), "where": where(item, lang)}

    @app.get("/api/settings/card")
    async def settings_card():
        """The gate's reading of the question waiting, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": cards.card}
