"""The app's routes for commands and files (/api/shell...): Settings' section, the character's steps, a turn's changes
and the files it gave. What they ask of is the gate in shell/panel.py; here a request is checked and passed on."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from mibo import guards as guardrails
from mibo.panels import desk as desk_panel
from mibo.panels.page import error_response, own_page
from mibo.recall import tooltrace
from mibo.safety.acting import MODES, Modes
from mibo.shell import checkpoint, library, made, scratch, words
from mibo.shell import read as reading
from mibo.shell import run as running
from mibo.shell.grants import norm
from mibo.shell.panel import LIMITS, Shell, set_limits
from mibo.system import shown as shown_to_them

logger = logging.getLogger("agent")

# A turn's name as the character's side makes it (shell/tool.py), which names its folder of checkpoints.
TURN = re.compile(r"[\w-]{1,64}")
# The characters of a running command the code view is given, as its step's record keeps (tool.CMD_KEPT).
CMD_KEPT = 4000


def _batch(payload: dict) -> int:
    value = payload.get("batch")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


async def _reveal(place: str) -> None:
    if os.environ.get("SHELL_OPEN_DRY"):
        return
    try:
        await asyncio.to_thread(shown_to_them.reveal, place)
    except OSError:
        # The page says that it did not go through.
        raise ValueError("generic") from None


def tidy(workspace) -> None:
    """At the start and once a day: what a temporary chat left when the app was ended before it closed, the scratch
    folders nothing changed in for a while and the undo copies past their time. What fails is tried again the next time."""
    for step in (workspace.forget_private, scratch.prune, checkpoint.Checkpoints(workspace.home).prune):
        try:
            step()
        except OSError:
            logger.warning("[shell] the app's own files were not all tidied", exc_info=True)


async def tidy_daily(workspace) -> None:
    while True:
        await asyncio.sleep(24 * 3600)
        await asyncio.to_thread(tidy, workspace)


def mount(app, workspace, body) -> None:
    def shell() -> Shell:
        if getattr(app.state, "shell", None) is None:
            app.state.shell = Shell(app, workspace)
        return app.state.shell

    # The PowerShells kept for reading and for running commands end with the app.
    app.state.closers += [running.SPARE.close, reading.PARSER.close]
    threading.Thread(target=tidy, args=(workspace,), name="tidy", daemon=True).start()
    settings(app, shell, body)
    commands(app, shell, body)
    changes(app, workspace, shell, body)
    made_files(app, shell, body)
    under_way(app, workspace, shell)


def settings(app, shell, body) -> None:
    """Settings › Privacy & security: the mode, the folders, the rules, Windows' limits and the log."""
    @app.get("/api/shell")
    async def shell_view():
        return await asyncio.to_thread(shell().view)

    @app.post("/api/shell")
    async def shell_change(request: Request):
        """Settings › Privacy & security: the one acting mode (off, read only, automatic review), a folder granted (a
        read-only one made sortable, or one set to read only) or taken back, an always-allow rule taken back, and
        Windows' limits. Turning off, taking back and tightening need no more than this computer; raising the mode or
        lowering the limits needs the app's own page."""
        payload = await body(request)
        grants = shell().grants
        if payload.get("mode") in MODES:
            mode = payload["mode"]
            if MODES.index(mode) > MODES.index(shell().mode()) and not own_page(request):
                return error_response("local_only", 403)
            await asyncio.to_thread(Modes(shell().desktop).set, mode)
            desk = getattr(app.state, "desk", None)
            if mode == "off" and desk is not None:
                # Off stops every place the character acts in: a program task under way ends here.
                await desk.end("stopped", "turned off in Settings")
        elif isinstance(payload.get("forget"), dict):
            rule = payload["forget"]
            await asyncio.to_thread(grants.forget, str(rule.get("program") or ""), str(rule.get("folder") or ""))
        elif isinstance(payload.get("add"), str) and payload["add"].strip():
            # "read_only": true grants it, or sets one granted already, the person's own folders too, to read only.
            place, read_only = os.path.expandvars(payload["add"].strip().strip('"')), payload.get("read_only") is True
            # A folder granted, or made sortable, is a rule that lets it do more: the app's own page alone (panels/rules.py).
            if await asyncio.to_thread(grants.decision, norm(place), not read_only) != "allow" and not own_page(request):
                return error_response("local_only", 403)
            why = await asyncio.to_thread(grants.add, place, read_only)
            if why:
                return error_response(f"folder_{why}", 400)
            await asyncio.to_thread(grants.log, {"granted": payload["add"].strip(), "outcome": "granted_in_settings"})
        elif isinstance(payload.get("remove"), str):
            await asyncio.to_thread(grants.remove, payload["remove"])
        elif payload.get("limits") in LIMITS and sys.platform == "win32":
            level, now = payload["limits"], await asyncio.to_thread(shell().limits)
            if LIMITS.index(level) < LIMITS.index(now["level"]) and not own_page(request):
                return error_response("local_only", 403)
            failed = await asyncio.to_thread(set_limits, shell().home, shell().desktop, level, now)
            if failed:
                return error_response(f"hardening_{failed}", 400)
        else:
            raise ValueError("generic")
        return await asyncio.to_thread(shell().view)

    @app.post("/api/shell/pick")
    async def shell_pick():
        """Settings' “Choose a folder”: the system's folder dialog over the app window (pywebview's FileDialog.FOLDER), and the
        folder picked granted. What the person picks there is their choice; cancelled, nothing changes."""
        window = getattr(app.state, "window", None)
        if window is None:
            return error_response("no_window", 400)
        picked = await asyncio.to_thread(window.pick_folder)
        if picked:
            why = await asyncio.to_thread(shell().grants.add, picked)
            if why:
                return error_response(f"folder_{why}", 400)
            await asyncio.to_thread(shell().grants.log, {"granted": picked, "outcome": "granted_in_settings"})
        return await asyncio.to_thread(shell().view)

    @app.get("/api/shell/log")
    async def shell_log(n: int = 40):
        return {"rows": await asyncio.to_thread(shell().grants.log_rows, max(1, min(n, 200)))}

    @app.post("/api/shell/log")
    async def shell_log_clear(request: Request):
        if (await body(request)).get("clear") is not True:
            raise ValueError("generic")
        await asyncio.to_thread(shell().grants.clear_log)
        return {"rows": []}


def commands(app, shell, body) -> None:
    """The character's steps: a command read and done, a file tool, turning commands on, files given."""
    @app.post("/api/shell/read")
    async def shell_read(request: Request):
        """The plain words for a command before it is judged: the step log's line while it runs. The reading is kept
        for the /api/shell/do that follows, and a PowerShell is made ready to run it meanwhile."""
        payload = await body(request)
        command = payload.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("generic")
        if shell().mode() != "off":
            await asyncio.to_thread(running.SPARE.warm)
        place = shell().cwd_for(str(payload.get("folder") or ""), str(payload.get("conversation") or ""))[0]
        cwd = place or os.environ.get("USERPROFILE", "")
        read_ = await asyncio.to_thread(reading.read, command, cwd)
        shell().kept_read = (command, cwd, time.monotonic(), read_)
        return words.each(lambda lang: {"ing": words.summary(read_, lang, "ing"),
                                        "ed": words.summary(read_, lang, "ed")})

    @app.post("/api/shell/enable")
    async def shell_enable(request: Request):
        """turn_on for commands and files from the character's turn (engine/turnon.py): the one question that turns them
        on and grants the folder named. Waits for the person's yes."""
        payload = await body(request)
        conversation = payload.get("conversation")
        if not isinstance(conversation, str):
            raise ValueError("generic")
        return await shell().enable(str(payload.get("folder") or "").strip(), conversation)

    @app.post("/api/shell/do")
    async def shell_do(request: Request):
        """One command from the character's turn: judged, asked about, run, refused. Waits for the person's yes."""
        payload = await body(request)
        command, conversation, turn = payload.get("command"), payload.get("conversation"), payload.get("turn")
        if not isinstance(command, str) or not command.strip() or not isinstance(conversation, str) or \
                not isinstance(turn, str) or not TURN.fullmatch(turn):
            raise ValueError("generic")
        limit = payload.get("limit")
        limit_s = float(limit) if isinstance(limit, (int, float)) and not isinstance(limit, bool) else running.TIME_LIMIT_S
        return await shell().do(command.strip(), conversation, str(payload.get("folder") or ""),
                                max(5.0, min(limit_s, guardrails.limits("local").time_max_s)), turn, payload.get("said_no") is True,
                                payload.get("from_outside") is True, _batch(payload))

    @app.post("/api/shell/file")
    async def shell_file(request: Request):
        """One file tool from the character's turn (read, list, search, write, edit, open, move, delete), through
        the same gate as a command. Waits for the person's yes."""
        payload = await body(request)
        op, args, conversation, turn = payload.get("op"), payload.get("args"), payload.get("conversation"), payload.get("turn")
        if not isinstance(op, str) or not isinstance(args, dict) or not isinstance(conversation, str) or \
                not isinstance(turn, str) or not TURN.fullmatch(turn):
            raise ValueError("generic")
        return await shell().file(op, args, conversation, str(payload.get("folder") or ""), turn,
                                  payload.get("said_no") is True, payload.get("from_outside") is True,
                                  payload.get("skill_first") is True, payload.get("look") is not False, _batch(payload))

    @app.post("/api/shell/present")
    async def shell_present(request: Request):
        """present_files from the character's turn: the files it gives the person, a card each under its reply."""
        payload = await body(request)
        paths, conversation, turn = payload.get("paths"), payload.get("conversation"), payload.get("turn")
        if not isinstance(paths, list) or not all(isinstance(x, str) and x.strip() for x in paths) or not paths or \
                not isinstance(conversation, str) or not isinstance(turn, str) or not TURN.fullmatch(turn):
            raise ValueError("generic")
        return await asyncio.to_thread(shell().present, [x.strip() for x in paths], conversation,
                                       str(payload.get("folder") or ""), turn)


def changes(app, workspace, shell, body) -> None:
    """A turn's changes to files: shown, undone, a changed file shown in its folder."""
    @app.get("/api/shell/changes")
    async def shell_changes(turn: str = ""):
        """A turn's changes to files, for the fold “Changes in this reply” under its reply (activity.js)."""
        if not TURN.fullmatch(turn) or not shell().checkpoints.has(turn):
            return error_response("generic", 404)
        return await asyncio.to_thread(lambda: shell().checkpoints.turn(turn).view())

    @app.post("/api/shell/undo")
    async def shell_undo(request: Request):
        """“Undo these changes”: the person's press on the app's own page puts the turn's files back, never the service's.
        Not while a command or a file tool is at work."""
        if not own_page(request):
            return error_response("local_only", 403)
        turn = (await body(request)).get("turn")
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not shell().checkpoints.has(turn):
            raise ValueError("generic")
        kept = shell().checkpoints.turn(turn)
        if kept.state["undone"] or kept.state.get("expired"):
            raise ValueError("generic")
        async with shell().busy:
            done = await asyncio.to_thread(kept.undo)
        await asyncio.to_thread(shell().grants.log, {"outcome": "undone", "turn": turn, **done})
        # The developers' tool record says the turn's changes were taken back (recall/tooltrace.py).
        await asyncio.to_thread(tooltrace.undone, workspace.runtime(), turn)
        return {**done, **(await asyncio.to_thread(kept.view))}

    @app.post("/api/shell/reveal")
    async def shell_reveal(request: Request):
        """A changed file shown in its folder in the file manager, from the fold; the person's own click."""
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        turn, n = payload.get("turn"), payload.get("n")
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not shell().checkpoints.has(turn) or \
                not isinstance(n, int) or isinstance(n, bool):
            raise ValueError("generic")
        items = shell().checkpoints.turn(turn).state["items"]
        if not 0 <= n < len(items) or items[n]["op"] in ("deleted", "removed"):
            raise ValueError("generic")
        place = items[n].get("dest") or items[n]["path"]
        if not os.path.lexists(place):
            return error_response("gone", 404)
        await _reveal(place)
        return {"ok": True}


def made_files(app, shell, body) -> None:
    """The files a turn gave the person: listed, shown, and shown in a folder, saved, opened or copied on a press."""
    def made_place(turn, n) -> tuple[str, str, bool] | None:
        """File `n` the turn `turn` gave the person as library.place finds it now: its real path, its name and
        whether it is the library's copy; None for anything else, and for a turn whose changes were taken back."""
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not isinstance(n, int) or isinstance(n, bool):
            return None
        if shell().checkpoints.has(turn) and shell().checkpoints.turn(turn).state["undone"]:
            return None
        return library.place(shell().home, turn, n, shell().grants.places)

    async def made_pressed(request: Request) -> tuple[tuple, tuple[str, str, bool]] | JSONResponse:
        """The row a press in the panel names, (turn, n), and its file now, from the app's own page; the refusal
        otherwise."""
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        row = (payload.get("turn"), payload.get("n"))
        found = await asyncio.to_thread(made_place, *row)
        return (row, found) if found else error_response("gone", 404)

    @app.get("/api/shell/made/list")
    async def shell_made_list(turn: str = ""):
        """The files a turn gave the person that are still there, a card each under its reply (madefiles.js)."""
        if not TURN.fullmatch(turn) or (shell().checkpoints.has(turn) and shell().checkpoints.turn(turn).state["undone"]):
            return {"files": []}
        return {"files": await asyncio.to_thread(library.listed, shell().home, turn, shell().grants.places)}

    @app.get("/api/shell/made")
    async def shell_made(turn: str = "", n: int = -1):
        """One of them for the panel beside the chat: its kind and size, and its text or whether its picture shows."""
        found = await asyncio.to_thread(made_place, turn, n)
        try:
            return await asyncio.to_thread(made.view, found[0], found[1], found[2]) if found else error_response("gone", 404)
        except OSError:
            return error_response("gone", 404)

    @app.post("/api/shell/made/reveal")
    async def shell_made_reveal(request: Request):
        """“Show in folder” for a file given where it is, in the file manager; the person's own click. A library
        copy has no folder of theirs to show."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        real, _, kept = pressed[1]
        if kept:
            return error_response("generic", 403)
        await _reveal(real)
        return {"ok": True}

    @app.get("/api/shell/made/picture")
    async def shell_made_picture(turn: str = "", n: int = -1):
        """A picture among them, its bytes as they are, for the panel's <img> (a blob the page makes)."""
        found = await asyncio.to_thread(made_place, turn, n)
        try:
            shown = found and await asyncio.to_thread(made.picture, found[0])
        except OSError:
            shown = None
        return Response(shown[0], media_type=shown[1]) if shown else error_response("gone", 404)

    @app.post("/api/shell/made/save")
    async def shell_made_save(request: Request):
        """“Save a copy”: the system's Save As dialog over the app window, the file's name in it (pywebview's
        FileDialog.SAVE, where Windows asks before a file is replaced), and a copy where the person chose; cancelled,
        nothing is written. The file is looked at again once the dialog closes."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        row, (_, name, _) = pressed
        window = getattr(app.state, "window", None)
        if window is None:
            return error_response("no_window", 400)
        target = await asyncio.to_thread(window.pick_save, name)
        if not target:
            return {"saved": False}
        found = await asyncio.to_thread(made_place, *row)
        if not found:
            return error_response("gone", 404)
        try:
            await asyncio.to_thread(made.save_copy, found[0], target)
        except OSError:
            raise ValueError("generic") from None
        return {"saved": True}

    @app.post("/api/shell/made/open")
    async def shell_made_open(request: Request):
        """“Open”: the file in its own program, the person's own click; never a file that runs code when opened."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        _, (real, name, _) = pressed
        if not made.opens(name):
            return error_response("generic", 403)
        if not os.environ.get("SHELL_OPEN_DRY"):
            try:
                await asyncio.to_thread(desk_panel.open_path, Path(real))
            except OSError:
                # No program is set to open this kind of file.
                raise ValueError("generic") from None
        return {"ok": True}

    @app.post("/api/shell/made/copy")
    async def shell_made_copy(request: Request):
        """“Copy file”: the file on the clipboard as a file, to be pasted into a mail or another chat (Windows)."""
        if sys.platform != "win32":
            return error_response("generic", 404)
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        if not os.environ.get("SHELL_OPEN_DRY"):
            try:
                await asyncio.to_thread(made.to_clipboard, pressed[1][0])
            except OSError:
                # Another program holds the clipboard.
                raise ValueError("generic") from None
        return {"copied": True}


def under_way(app, workspace, shell) -> None:
    """What is under way now: the command running and the step waiting for the person's yes."""
    @app.get("/api/shell/running")
    async def shell_running(turn: str | None = None, run: str = "", after: int = 0):
        """The command running now: seconds so far and the last line it printed, for the waiting row; for the code
        view of the turn that runs it (`turn`), the command too and the lines it printed, those after line `after`
        when the page already follows this run (`run`)."""
        now = shell().running
        if not now:
            return {}

        def shown(text: str) -> str:
            # Masked as the step's record will be once it is kept (pagechat.MASKED_STEP).
            return words.visible(workspace.page_text(now.get("conversation"), text))
        said = {"seconds": round(time.monotonic() - now["started"]), "last": shown(now.get("last", "")[:120])}
        if turn is None or "live" not in now or turn != now["turn"]:
            return said
        count, lines = now["live"].since(max(after, 0) if run == now["run"] else 0)
        return {**said, "run": now["run"], "command": shown(now["command"][:CMD_KEPT]), "cwd": words.visible(now["cwd"]),
                "lang": "powershell" if sys.platform == "win32" else "bash", "count": count,
                "lines": [shown(words.printed(line)) for line in lines]}

    @app.get("/api/shell/card")
    async def shell_card():
        """The gate's reading of the step waiting for the person's yes, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": shell().cards.card}
