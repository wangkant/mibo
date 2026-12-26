"""What the browser that versions before 0.6.0 had in the app left in a home. The first start without it says so once in the
chat, with the tabs still open there as links; its sign-ins, saved passwords and history stay as they are until the person
has them deleted, there or in Settings › General. A site they said no for stays closed, now by a row of the rule table, and
what their reading taught the recommender stays."""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from mibo.safety.rules import EVERY, Rules
from mibo.store import db
from mibo.store.appfiles import app_settings, json_to_change, read_json, save_app_settings
from mibo.store.library import Library
from mibo.store.storage import LAST, remove
from mibo.text import i18n
from mibo.web.gate import web

FOLDER = "browser"
# How its reading of a site was refused, for one site and for every one.
REFUSED = ("here", "task")
SITES, EVERY_SITE = "signins.json", "signin_general.json"
FILES = (SITES, EVERY_SITE, "browser-walls.json", "messages-seen.json", "browsed.jsonl")
# The mark of a page read there, on its item in the library.
READ_THERE = "browsed"
# app.json: the first start without it is over.
TOLD = "past_browser_told"


def tabs(desktop: Path) -> list[dict]:
    """The tabs left open, in their order: {"url", "title"}."""
    kept = read_json(desktop / FOLDER / "kept.json")
    # "last": the one page the earliest versions kept.
    rows = kept.get("tabs") or [kept.get("last")]
    return [{"url": str(row["url"]), "title": str(row.get("title") or "")[:200]}
            for row in rows if isinstance(row, dict) and web(row.get("url") or "")]


def keep_refusals(desktop: Path) -> None:
    entries = {EVERY: json_to_change(desktop / EVERY_SITE), **json_to_change(desktop / SITES)}
    for site, entry in entries.items():
        if isinstance(entry, dict) and any(entry.get(how) is False for how in REFUSED):
            Rules(desktop).put({"kind": "site", "key": site, "decision": "deny", "by": "earlier"})


def left(desktop: Path, runtime: Path) -> bool:
    return any((desktop / name).exists() for name in (FOLDER, *FILES)) or bool(db.at(runtime).read(
        "SELECT 1 FROM sqlite_master WHERE name = 'browsed' UNION SELECT 1 FROM library WHERE via = ? LIMIT 1", (READ_THERE,)))


def clear(desktop: Path, runtime: Path) -> None:
    """All of it deleted, no byte of the pages left in the database; what another program holds is left (`left`)."""
    shutil.rmtree(desktop / FOLDER, ignore_errors=True)
    remove(desktop / f"{name}{end}" for name in FILES for end in ("", LAST))
    store = db.at(runtime)
    with store.write() as conn:
        conn.execute("DROP TABLE IF EXISTS browsed")
    Library(runtime).drop(lambda item: item.via == READ_THERE)
    store.scrubbed()


async def settle(workspace) -> None:
    """The first start without it."""
    desktop, runtime = workspace.desktop, workspace.runtime()
    if app_settings(desktop).get(TOLD) or not await asyncio.to_thread(left, desktop, runtime):
        return
    await asyncio.to_thread(keep_refusals, desktop)
    if (desktop / FOLDER).is_dir():
        found = await asyncio.to_thread(tabs, desktop)
        text = i18n.t("chat.pastTabs" if found else "chat.pastBrowser", i18n.lang(workspace.config()))
        async with workspace.chat_lock:
            workspace._append([{"role": "assistant", "text": text, "pastBrowser": True, **({"tabs": found} if found else {})}])
            workspace._save_chat()
    save_app_settings(desktop, **{TOLD: True})


def mount(app, workspace, body) -> None:
    def here() -> dict:
        return {"left": left(workspace.desktop, workspace.runtime())}

    @app.get("/api/pastbrowser")
    async def look():
        return await asyncio.to_thread(here)

    @app.post("/api/pastbrowser/delete")
    async def delete():
        await asyncio.to_thread(clear, workspace.desktop, workspace.runtime())
        return await asyncio.to_thread(here)
