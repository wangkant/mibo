"""The app page's routes for the chats, what the character knows of the person, and what it found
(`mount`, called by welcome.create_app)."""
from __future__ import annotations

import asyncio
import contextlib
import functools
import secrets

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from mibo.app.chatrefer import PATH_LONGEST
from mibo.app.workspace import Workspace, chat_failure
from mibo.engine.chatmedia import ATTACH_ROOM
from mibo.engine.pagechat import MAIN_CHAT
from mibo.panels.appsettings import page_left
from mibo.panels.page import MAX_BODY, own_page
from mibo.recall.memstore import MemoryFileDamaged
from mibo.safety import acting
from mibo.safety.cardwait import Card, asking
from mibo.shell import winwall
from mibo.store.appfiles import app_settings
from mibo.store.media import PICTURE_TYPES
from mibo.system import awake
from mibo.text.textproc import unmarked

# The largest draft taken, with what waits behind a reply: it is read for secrets at each change [own choice].
DRAFT_MAX = 100_000
# [own choice] Seconds a page has to draw the chat it read.
DRAWN_S = 1
LIBRARY_PICTURE_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _number(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def mount(app: FastAPI, workspace: Workspace, body) -> None:
    _mount_chat(app, workspace, body)
    _mount_chats(app, workspace, body)
    _mount_person(app, workspace, body)
    _mount_finds(app, workspace)


def _mount_chat(app: FastAPI, workspace: Workspace, body) -> None:
    @app.post("/api/chat")
    async def chat(request: Request):
        # Room for what is attached: pictures go as base64.
        payload = await body(request, MAX_BODY + ATTACH_ROOM)
        mark = str(payload.get("mark") or "") or secrets.token_hex(8)
        # Done by the time the turn's first command is there, which waits for none of it; no message waits for a held file.
        with contextlib.suppress(PermissionError):
            if await asyncio.to_thread(acting.Modes(workspace.desktop).mode) != "off":
                winwall.begin()
        own = own_page(request)

        room = str(payload.get("chat") or MAIN_CHAT)

        async def work():
            workspace.busy("thinking")
            try:
                with awake.held(awake.wanted(workspace.desktop)):
                    done = await workspace.chat(str(payload.get("text") or ""), _number(payload.get("after")),
                                                _number(payload.get("retry")), room,
                                                str(payload.get("reply_to") or ""), payload.get("attachments"),
                                                **{key: payload[key] for key in ("choices", "pasted") if payload.get(key)},
                                                answering=_number(payload.get("answering")), mark=mark, own=own,
                                                edit=_number(payload.get("edit")), refs=payload.get("refs"))
            finally:
                workspace.busy("")
            # The switch as it stands when the reply finishes, not when the notification's thread gets to it.
            if await asyncio.to_thread(lambda: app_settings(workspace.desktop).get("notify_done", True)):
                asyncio.get_running_loop().run_in_executor(None, functools.partial(tell_done, done, room))
            return done
        job = workspace.send(mark, work())
        # The page asks to be told when the message has to wait, and asks for the answer itself once it need not.
        return await answered(workspace.answer(mark) if payload.get("wait") is False else job)

    def tell_done(done: dict, room: str) -> None:
        """A reply that came while the app was not in front, as a system notification a press on which opens its chat:
        Codex's agent-turn-complete, Claude Code desktop's "Get notified when a session finishes". Switched in Settings."""
        window = getattr(app.state, "window", None)
        if done.get("stopped") or not done.get("reply") or not hasattr(window, "notify"):
            return
        window.notify(unmarked(done["reply"]), to="chat" if room == MAIN_CHAT else f"chat/{room}", away=True)

    async def answered(waiting):
        try:
            return await waiting
        except ValueError:
            raise
        except Exception as error:
            return JSONResponse({"error": chat_failure(error)}, status_code=502)

    @app.get("/api/chat/answer")
    async def chat_answer(mark: str):
        # A message sent before, by this page or by the one it was before it was loaded again.
        return await answered(workspace.answer(mark))

    @app.get("/api/chat/doing")
    async def chat_doing(after: int | None = None):
        # The line above the pet's head: whether a reply is on its way, the main chat's step, whether a
        # question there waits for the person's answer, and its last message's number; with `after`, the
        # last words the character said since (the bubble of a reply that came in after its compact chat
        # was put away). Nothing shared.
        view = workspace.history(1 << 30 if after is None else after)
        said = [m.get("text") for m in view.get("messages") or [] if m.get("role") != "user" and m.get("text")]
        main = workspace.main_chat.conversation
        return {"busy": workspace.chat_lock.locked(), "doing": view.get("doing"),
                "asked": any(w["turn"][0] == main for w in asking(workspace).open.values()),
                "last": view["last"], "said": said[-1] if after is not None and said else ""}

    @app.get("/api/chat/thinking")
    async def chat_thinking(chat: str = MAIN_CHAT):
        # The reasoning and the words of the reply under way, as they come (workspace.writing, activity.js).
        return StreamingResponse(workspace.writing(chat), media_type="text/event-stream")

    @app.post("/api/chat/stop")
    async def stop(request: Request):
        payload = await body(request)
        turn = str(payload.get("turn") or "")
        # A scheduled run's turn is in no chat (workspace._holder).
        chat = str(payload.get("chat") or ("" if turn else MAIN_CHAT))
        return await workspace.stop_chat(chat, str(payload.get("why") or "stopped"), str(payload.get("mark") or ""), turn)

    @app.post("/api/chat/steer")
    async def steer(request: Request):
        # A message typed while a reply is under way, for that reply (workspace.steer); `withdraw` takes one back.
        payload = await body(request)
        pasted = payload.get("pasted")
        return workspace.steer(str(payload.get("chat") or MAIN_CHAT), str(payload.get("mark") or ""),
                               str(payload.get("text") or ""), str(payload.get("id") or "")[:64],
                               pasted if isinstance(pasted, list) else None, payload.get("withdraw") is True)

    @app.post("/api/chat/reset")
    async def reset(request: Request):
        await body(request)
        async with workspace.chat_lock:
            workspace.reset_chat()
        return {"ok": True}

    @app.post("/api/chat/forget")
    async def forget(request: Request):
        await body(request)
        return await workspace.forget_chat()

    @app.get("/api/chat/context")
    async def chat_context(chat: str = MAIN_CHAT):
        # On the loop the character runs on: the gauge reads its turns as they are between two awaits.
        return workspace.chat_context(chat)

    @app.post("/api/chat/compact")
    async def compact_chat(request: Request):
        return await workspace.compact_chat(str((await body(request)).get("chat") or MAIN_CHAT))

    @app.post("/api/chat/clear")
    async def clear_context(request: Request):
        return await workspace.clear_context(str((await body(request)).get("chat") or MAIN_CHAT))

    def drawn() -> None:
        app.state.page_up.set()
        workspace.page_drawn()

    @app.get("/api/chat/history")
    async def history(after: int | None = None, chat: str = MAIN_CHAT, mark: str = "", before: int | None = None,
                      most: int | None = None, reach: int | None = None):
        if after is None and before is None:
            # A page opens on it (welcome._lifespan).
            asyncio.get_running_loop().call_later(DRAWN_S, drawn)
        # With the newest message of the main chat they have read, in whichever window, for what is new since (chat.js).
        read = page_left(workspace.desktop).get("read") if chat == MAIN_CHAT else None
        return {**workspace.history(after, chat, mark, before, most, reach, read), **({} if read is None else {"read": read})}

    @app.get("/api/chat/refer")
    async def refer(words: str = "", chat: str = MAIN_CHAT):
        # The @ picker's rows (chatrefer.js): the granted folders are the shell's (panels/shell.py), which may not answer.
        roots = await asyncio.to_thread(lambda: app.state.open_shell().grants.folders())
        return await asyncio.to_thread(workspace.refer, words[:PATH_LONGEST], chat, roots)

    @app.get("/api/chat/draft")
    async def draft(chat: str = MAIN_CHAT, box: str = "window"):
        return workspace.draft(chat, box)

    @app.post("/api/chat/draft")
    async def keep_draft(request: Request):
        payload = await body(request, DRAFT_MAX)
        workspace.keep_draft(str(payload.get("chat") or MAIN_CHAT), str(payload.get("box") or ""), payload.get("said") or [])
        return {"ok": True}

    @app.post("/api/chat/bring")
    async def bring(request: Request):
        return await workspace.bring(await body(request))

    @app.get("/api/chat/picture/{name}")
    async def chat_picture(name: str):
        path = workspace.media.picture(name)
        if path is None:
            raise HTTPException(404)
        # Not cached: a picture removed since must show as removed.
        return FileResponse(path, media_type=PICTURE_TYPES[path.suffix[1:]])

    @app.get("/api/chat/file/{name}")
    async def chat_file(name: str):
        path = workspace.media.file(name)
        if path is None:
            raise HTTPException(404)
        # Stored as UTF-8 text whatever it was written in; never run or shown as a page.
        return FileResponse(path, media_type="text/plain; charset=utf-8")


def _mount_chats(app: FastAPI, workspace: Workspace, body) -> None:
    @app.get("/api/chats")
    async def chats():
        return workspace.chats()

    @app.post("/api/chats")
    async def new_chat(request: Request):
        return await workspace.new_chat((await body(request)).get("private") is True)

    @app.post("/api/chats/search")
    async def search_chats(request: Request):
        return await workspace.search_chats(str((await body(request)).get("words") or ""))

    @app.post("/api/chats/rename")
    async def rename_chat(request: Request):
        return await workspace.rename_chat(await body(request))

    @app.post("/api/chats/delete")
    async def delete_chat(request: Request):
        return await workspace.delete_chat(await body(request))

    # The conversations of the main chat (pagechat.talks): “New topic”, a name, a deletion and its undo.
    @app.post("/api/talks/new")
    async def new_talk(request: Request):
        await body(request)
        return await workspace.new_talk()

    @app.post("/api/talks/rename")
    async def rename_talk(request: Request):
        return await workspace.rename_talk(await body(request))

    @app.post("/api/talks/delete")
    async def delete_talk(request: Request):
        return await workspace.delete_talk(await body(request))

    @app.post("/api/talks/undo")
    async def undo_talk(request: Request):
        return await workspace.undo_talk(await body(request))


def _mount_person(app: FastAPI, workspace: Workspace, body) -> None:
    # A forget typed in the chat is asked here first (recall/memory.py), as every step that deletes is (safety/cardwait.py).
    cards = workspace.character.cards = Card(workspace, lambda: getattr(app.state, "window", None))

    @app.get("/api/person/card")
    async def person_card():
        """The question waiting before a forget, if any (said in the chat; /api/confirm answers it)."""
        return {"card": cards.card}

    @app.get("/api/person")
    async def person_view():
        try:
            return await asyncio.to_thread(workspace.character.person_view)
        except MemoryFileDamaged:
            raise ValueError("activity_unavailable") from None

    @app.post("/api/person/{action}")
    async def person_write(request: Request, action: str):
        return await workspace.person_write(action, await body(request))


def _mount_finds(app: FastAPI, workspace: Workspace) -> None:
    @app.get("/api/home")
    async def home_now():
        # With how many finds were kept for the person since they last looked: the app's and the pet's own
        # polls of this carry it, so the entry and the mark need none of their own.
        return await asyncio.to_thread(lambda: {**workspace.now(), "foryou": workspace.kept()["count"]})

    @app.get("/api/library/picture/{ident}")
    async def library_picture(ident: str):
        path = workspace.library_picture(ident)
        if path is None or path.suffix not in LIBRARY_PICTURE_TYPES:
            raise HTTPException(404)
        return FileResponse(path, media_type=LIBRARY_PICTURE_TYPES[path.suffix])
