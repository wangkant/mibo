"""The web search service the person brings, with its key (Settings › Privacy, static/welcome/setup/privacy.js).

GET /api/search is the service in use ("" for the keyless engines). POST /api/search {search, key} keeps "brave" or
"tavily" with its key once the service took it (search.key_taken), in the system's credential store
(search.SEARCH_KEY); {search: ""} removes it. The key is never sent back.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import Request

from mibo.engine import search
from mibo.store import secretstore

ERRORS: frozenset[str] = frozenset({"search_invalid", "search_key"})
KEY_MAX = 400


def mount(app, workspace, body) -> None:
    def view() -> dict:
        return {"search": search.search_api(workspace.home)[0]}

    @app.get("/api/search")
    async def search_view():
        return await asyncio.to_thread(view)

    @app.post("/api/search")
    async def search_change(request: Request):
        payload = await body(request)
        api, key = payload.get("search"), payload.get("key")
        if not isinstance(api, str) or (api and (api not in search.SEARCH_APIS or not isinstance(key, str)
                                                or not key.strip() or len(key) > KEY_MAX)):
            raise ValueError("search_invalid")
        key = key.strip() if api else ""
        # A key the service turns down is not kept: the person sees it at once, not at the next search.
        if api and not await search.key_taken(api, key):
            raise ValueError("search_key")
        await asyncio.to_thread(secretstore.put, workspace.home, search.SEARCH_KEY,
                                json.dumps({"api": api, "key": key}) if api else "")
        return await asyncio.to_thread(view)
