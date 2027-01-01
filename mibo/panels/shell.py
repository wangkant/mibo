"""The app's routes for commands and files (/api/shell...): Settings' section, the character's steps, a turn's changes
and the files it gave. What they ask of is the gate in shell/panel.py; here a request is checked and passed on."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import sys
import threading
import time
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from mibo import guards as guardrails
from mibo.panels import desk as desk_panel
from mibo.panels.page import error_response, own_page, seen
from mibo.recall import tooltrace
from mibo.safety.acting import MODES, Modes
from mibo.shell import checkpoint, jobs, library, made, pictures, posixrun, scratch, words
from mibo.shell import read as reading
from mibo.shell import run as running
from mibo.shell.answers import Unanswered, looked
from mibo.shell.grants import Grants, norm, under
from mibo.shell.output import TIME_LIMIT_S
from mibo.shell.panel import LIMITS, Shell, set_limits
from mibo.store.appfiles import read_json
from mibo.store.storage import atomic_write_text
from mibo.system import shown as shown_to_them

logger = logging.getLogger("agent")

# A turn's name as the character's side makes it (shell/tool.py), which names its folder of checkpoints.
TURN = re.compile(r"[\w-]{1,64}")
# The characters of a running command the code view is given, as its step's record keeps (tool.CMD_KEPT).
CMD_KEPT = 4000
DAY_S = 24 * 3600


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


def _settled(desktop, now: float) -> float:
    """The time by which what is old is told: the clock's `now`, but no later than it said the last time it was looked at a
    day or more before. A clock that is wrong for a while, a year ahead say, then makes nothing old."""
    seen = read_json(desktop / "tidied.json")
    at, before = seen.get("at", now), seen.get("before", now)
    if now < at:
        at = before = now
    elif now - at >= DAY_S:
        at, before = now, at
    with contextlib.suppress(OSError):
        atomic_write_text(desktop / "tidied.json", json.dumps({"at": at, "before": before}))
    return min(now, before)


def tidy(workspace) -> None:
    """At the start and once a day: what a temporary chat left when the app was ended before it closed, the changes to files
    it stopped in the middle of, the scratch folders nothing changed in for a while and the undo copies past their time.
    What fails is tried again the next time."""
    kept, now = checkpoint.Checkpoints(workspace.home), _settled(workspace.desktop, time.time())

    def finish() -> None:
        cut, workspace.cut_turns = workspace.cut_turns, set()
        for turn in kept.finish(cut):
            Grants(workspace.desktop, workspace.home).carry(turn.moved)
            workspace.cut_short(turn.state.get("chat") or "", turn.dir.name)

    for step in (workspace.forget_private, finish, lambda: scratch.prune(now), lambda: kept.prune(now)):
        try:
            step()
        except OSError:
            logger.warning("[shell] the app's own files were not all tidied", exc_info=True)


async def tidy_daily(workspace) -> None:
    # Once the character is there, which was told of the turns the app closed on (workspace.tell_cut_off).
    threading.Thread(target=tidy, args=(workspace,), name="tidy", daemon=True).start()
    while True:
        await asyncio.sleep(DAY_S)
        await asyncio.to_thread(tidy, workspace)


def mount(app, workspace, body) -> None:
    making = threading.Lock()

    def shell() -> Shell:
        with making:
            if getattr(app.state, "shell", None) is None:
                app.state.shell = Shell(app, workspace)
            return app.state.shell

    # What a check of a scheduled task looks at a folder through (panels/checks.py).
    app.state.open_shell = shell

    async def made() -> None:
        # Making it looks at the person's folders, which may not answer: never on the page's own thread.
        if getattr(app.state, "shell", None) is None:
            await seen(shell)

    # The jobs in the background and the command under way end with the app, and the PowerShells kept for reading and for
    # running commands.
    app.state.closers += [jobs.close, posixrun.close, running.close, reading.PARSER.close]
    routes = APIRouter(dependencies=[Depends(made)])
    settings(app, routes, shell, body)
    commands(routes, shell, body)
    changes(routes, workspace, shell, body)
    made_files(app, routes, shell, body)
    under_way(routes, workspace, shell)
    app.include_router(routes)


def settings(app, routes, shell, body) -> None:
    """Settings › Privacy & security: the mode, the folders, the rules, Windows' limits and the log."""
    @routes.get("/api/shell")
    async def shell_view():
        return await seen(shell().view)

    @routes.post("/api/shell")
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
            await seen(grants.forget, str(rule.get("program") or ""), str(rule.get("folder") or ""))
        elif isinstance(payload.get("add"), str) and payload["add"].strip():
            # "read_only": true grants it, or sets one granted already, the person's own folders too, to read only.
            place, read_only = os.path.expandvars(payload["add"].strip().strip('"')), payload.get("read_only") is True
            # A folder granted, or made sortable, is a rule that lets it do more: the app's own page alone (panels/rules.py).
            if await seen(lambda: grants.decision(norm(place), not read_only)) != "allow" and not own_page(request):
                return error_response("local_only", 403)
            why = await seen(grants.add, place, read_only)
            if why:
                return error_response(f"folder_{why}", 400)
            await asyncio.to_thread(grants.log, {"granted": payload["add"].strip(), "outcome": "granted_in_settings"})
        elif isinstance(payload.get("remove"), str):
            await seen(grants.remove, payload["remove"])
        elif payload.get("limits") in LIMITS and sys.platform == "win32":
            level, now = payload["limits"], await asyncio.to_thread(shell().limits)
            if LIMITS.index(level) < LIMITS.index(now["level"]) and not own_page(request):
                return error_response("local_only", 403)
            failed = await asyncio.to_thread(set_limits, shell().home, shell().desktop, level, now)
            if failed:
                return error_response(f"hardening_{failed}", 400)
        else:
            raise ValueError("generic")
        return await seen(shell().view)

    @routes.post("/api/shell/pick")
    async def shell_pick():
        """Settings' “Choose a folder”: the system's folder dialog over the app window (pywebview's FileDialog.FOLDER), and the
        folder picked granted. What the person picks there is their choice; cancelled, nothing changes."""
        window = getattr(app.state, "window", None)
        if window is None:
            return error_response("no_window", 400)
        picked = await asyncio.to_thread(window.pick_folder)
        if picked:
            why = await seen(shell().grants.add, picked)
            if why:
                return error_response(f"folder_{why}", 400)
            await asyncio.to_thread(shell().grants.log, {"granted": picked, "outcome": "granted_in_settings"})
        return await seen(shell().view)

    @routes.get("/api/shell/log")
    async def shell_log(n: int = 40):
        return {"rows": await asyncio.to_thread(shell().grants.log_rows, max(1, min(n, 200)))}

    @routes.post("/api/shell/log")
    async def shell_log_clear(request: Request):
        if (await body(request)).get("clear") is not True:
            raise ValueError("generic")
        await asyncio.to_thread(shell().grants.clear_log)
        return {"rows": []}


def commands(routes, shell, body) -> None:
    """The character's steps: a command read and done, a file tool, files given."""
    @routes.post("/api/shell/read")
    async def shell_read(request: Request):
        """The plain words for a command before it is judged: the step log's line while it runs. The reading is kept
        for the /api/shell/do that follows, and on Windows a PowerShell is made ready to run it meanwhile."""
        payload = await body(request)
        command = payload.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("generic")
        if shell().mode() != "off" and sys.platform == "win32":
            await asyncio.to_thread(running.SPARE.warm)

        def told() -> dict:
            place = shell().cwd_for(str(payload.get("folder") or ""), str(payload.get("conversation") or ""), command=True)[0]
            cwd = place or os.path.expanduser("~")
            read_ = reading.read(command, cwd)
            shell().kept_read = (command, cwd, time.monotonic(), read_)
            # Which looks at the places too: a folder is not said as a file is.
            return words.each(lambda lang: {"ing": words.summary(read_, lang, "ing"),
                                            "ed": words.summary(read_, lang, "ed")})

        return await seen(told)

    @routes.post("/api/shell/do")
    async def shell_do(request: Request):
        """One command from the character's turn: judged, asked about, run, refused. Waits for the person's yes."""
        payload = await body(request)
        command, conversation, turn = payload.get("command"), payload.get("conversation"), payload.get("turn")
        if not isinstance(command, str) or not command.strip() or not isinstance(conversation, str) or \
                not isinstance(turn, str) or not TURN.fullmatch(turn):
            raise ValueError("generic")
        limit = payload.get("limit")
        limit_s = float(limit) if isinstance(limit, (int, float)) and not isinstance(limit, bool) else TIME_LIMIT_S
        return await shell().do(command.strip(), conversation, str(payload.get("folder") or ""),
                                max(5.0, min(limit_s, guardrails.limits("local").time_max_s)), turn, payload.get("said_no") is True,
                                payload.get("from_outside") is True, _batch(payload), payload.get("in_material"))

    @routes.post("/api/shell/file")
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
                                  payload.get("guide_first") is True, payload.get("look") is not False, _batch(payload))

    @routes.post("/api/shell/make")
    async def shell_make(request: Request):
        """run_python from the character's turn: a script of the model's in this chat's scratch folder."""
        payload = await body(request)
        name, code, show, conversation, turn, limit = (payload.get(key) for key in (
            "file", "code", "show", "conversation", "turn", "limit"))
        if not all(isinstance(one, str) for one in (name, code, conversation, turn)) or not TURN.fullmatch(turn) or not (
                isinstance(show, list) and all(isinstance(one, str) for one in show)) or not isinstance(limit, (int, float)):
            raise ValueError("generic")
        return await shell().make(name, code, show, conversation, turn, max(5.0, min(float(limit), guardrails.limits("local").time_max_s)),
                                  payload.get("look") is not False)

    async def waited(job: jobs.Job, seconds: float, model: bool) -> dict:
        """The job once what it did is listed or `seconds` have passed, with what it printed since the model's last read and,
        once it ended, what came of it; given to the `model`, its end is told so."""
        until = time.monotonic() + seconds
        while job.outcome is None and time.monotonic() < until:
            await asyncio.sleep(0.25)
        job.told = job.told or (model and job.outcome is not None)
        return {**job.row(), "out": job.new_output() if model else "", "outcome": job.outcome}

    @routes.post("/api/shell/job/read")
    async def shell_job_read(request: Request):
        """read_job: one of the chat's jobs (jobs.py), waited for up to `wait` seconds; with no job, the chat's list."""
        payload = await body(request)
        conversation, wait = payload.get("conversation"), payload.get("wait")
        if not isinstance(conversation, str):
            raise ValueError("generic")
        if not payload.get("job"):
            return {"jobs": [job.row() for job in jobs.listed(conversation)]}
        job = jobs.get(str(payload["job"]), conversation)
        seconds = min(max(float(wait), 0.0), jobs.WAIT_MAX_S) if isinstance(wait, (int, float)) else 0.0
        return await waited(job, seconds, True) if job else {}

    @routes.post("/api/shell/job/stop")
    async def shell_job_stop(request: Request):
        """stop_job, or the person's Stop in the panel beside the chat: the job and all it started end. Stopping takes nothing
        the person allowed, so it needs no more than this computer, as turning off does."""
        payload = await body(request)
        by, conversation = payload.get("by"), payload.get("conversation")
        if by not in ("model", "person") or not isinstance(payload.get("job"), str) or (
                not own_page(request) if by == "person" else not isinstance(conversation, str)):
            raise ValueError("generic")
        job = jobs.get(payload["job"], conversation if by == "model" else None)
        if job is None:
            return {}
        jobs.stop(job, by)
        return await waited(job, jobs.STOP_WAIT_S, by == "model")

    @routes.post("/api/shell/job/untold")
    async def shell_job_untold(request: Request):
        """The chat's jobs that ended and whose end the model was not given yet, each with the output it has not read when
        that fits a notice (jobs.INLINE_CHARS, else None); and how many still run."""
        conversation = (await body(request)).get("conversation")
        if not isinstance(conversation, str):
            raise ValueError("generic")

        def told(job: jobs.Job) -> dict:
            unread = "\n".join(job.live.since(job.read)[1])
            return {**job.row(), "outcome": job.outcome, "out": job.new_output() if len(unread) <= jobs.INLINE_CHARS else None}
        return {"ended": [told(job) for job in jobs.untold(conversation)],
                "running": sum(job.running() for job in jobs.listed(conversation))}

    @routes.post("/api/shell/present")
    async def shell_present(request: Request):
        """present_files from the character's turn: the files it gives the person, a card each under its reply."""
        payload = await body(request)
        paths, conversation, turn = payload.get("paths"), payload.get("conversation"), payload.get("turn")
        if not isinstance(paths, list) or not all(isinstance(x, str) and x.strip() for x in paths) or not paths or \
                not isinstance(conversation, str) or not isinstance(turn, str) or not TURN.fullmatch(turn):
            raise ValueError("generic")
        try:
            return await looked(shell().present, [x.strip() for x in paths], conversation, str(payload.get("folder") or ""), turn)
        except Unanswered as e:
            return {"status": "refused", "shown": [], "refused": [e.told()]}


def changes(routes, workspace, shell, body) -> None:
    """A turn's changes to files: shown, undone, a changed file shown in its folder."""
    def told(turn: str) -> dict:
        """The turn's changes, `chat` for one in the chat's own folder, which is no place of the person's, and `given` when
        the reply gives every one of them. A script of run_python's, and what it made on the way to a file that was given, is
        no file of theirs and is left out; `n` is the place in the whole list."""
        view = shell().checkpoints.turn(turn).view()
        own, workings = norm(scratch.root(shell().home)), {norm(path) for path in shell().checkpoints.turn(turn).state.get("workings", [])}
        listed = [({**item, "n": n}, item.get("dest") or item["path"]) for n, item in enumerate(view["items"])]
        listed = [(item, place) for item, place in listed if norm(place) not in workings or library.gave(shell().home, turn, [place])
                  or (not place.lower().endswith(".py") and not library.gives(shell().home, turn))]
        places = [place for _, place in listed]
        items = [{**item, "chat": under(norm(place), own)} for item, place in listed]
        return {**view, "items": items, "given": library.gave(shell().home, turn, places)}

    @routes.get("/api/shell/changes")
    async def shell_changes(turn: str = ""):
        """A turn's changes to files, for the fold “Changes in this reply” under its reply (activity.js)."""
        if not TURN.fullmatch(turn) or not shell().checkpoints.has(turn):
            return error_response("generic", 404)
        return await seen(told, turn)

    @routes.post("/api/shell/undo")
    async def shell_undo(request: Request):
        """“Undo”: the person's press on the app's own page puts the turn's files back, never the service's.
        Not while a command or a file tool is at work."""
        if not own_page(request):
            return error_response("local_only", 403)
        turn = (await body(request)).get("turn")
        if not isinstance(turn, str) or not TURN.fullmatch(turn) or not shell().checkpoints.has(turn):
            raise ValueError("generic")
        if shell().checkpoints.turn(turn).state["undone"] or shell().checkpoints.turn(turn).state.get("expired"):
            raise ValueError("generic")
        done = await undo(shell(), workspace, turn)
        return {**done, **(await seen(told, turn))}

    async def undo_left(turn: str) -> dict:
        # A request edited and sent again (workspace._take_edited): what its reply changed that is still there to undo.
        made = await seen(shell)
        kept = made.checkpoints.turn(turn) if made.checkpoints.has(turn) else None
        if kept is None or kept.state["undone"] or kept.state.get("expired"):
            return {}
        return await undo(made, workspace, turn)

    workspace.undo_turn = undo_left

    async def jobs_left(conversation: str, ids: list[str]) -> None:
        made = await seen(shell)
        turns = {job.turn for job in jobs.listed(conversation) if job.id in ids}
        for turn in turns:
            await made.stop_jobs(turn)
        # The turn is gone from what the model reads: so is the notice of how its jobs ended.
        for job in jobs.listed(conversation):
            if job.turn in turns:
                job.told = True

    workspace.end_jobs = jobs_left

    @routes.post("/api/shell/reveal")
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
        if not await asyncio.to_thread(os.path.lexists, place):
            return error_response("gone", 404)
        await _reveal(place)
        return {"ok": True}


async def undo(shell: Shell, workspace, turn: str) -> dict:
    """A turn's files put back, not while a command or a file tool is at work."""
    # What the turn's jobs in the background did is part of the turn: they end first, and it is listed.
    await shell.stop_jobs(turn)
    kept = shell.checkpoints.turn(turn)
    async with shell.busy:
        done = await asyncio.to_thread(kept.undo)
        for move in kept.moved:
            await asyncio.to_thread(shell.grants.carry, [move])
    await asyncio.to_thread(shell.grants.log, {"outcome": "undone", "turn": turn, **done})
    # The developers' tool record says the turn's changes were taken back (recall/tooltrace.py).
    await asyncio.to_thread(tooltrace.undone, workspace.runtime(), turn)
    return done


def made_files(app, routes, shell, body) -> None:
    """The files a turn gave the person: listed, shown, and on a press downloaded, shown in a folder, opened, saved elsewhere
    or copied."""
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
        found = await seen(made_place, *row)
        return (row, found) if found else error_response("gone", 404)

    def put(saved: str) -> dict:
        return {"saved": True, "name": os.path.basename(saved)}

    async def theirs(row: tuple, found: tuple[str, str, bool]) -> tuple[str, dict]:
        """The file in a folder of the person's: where it is, or for one kept only here its copy put into Downloads, which
        a program they change it in then saves to; and what to tell of that (`put`), {} for nothing new."""
        real, _, kept = found
        if not kept:
            return real, {}
        try:
            saved = await asyncio.to_thread(made.to_downloads, real)
            await asyncio.to_thread(library.saved, shell().home, *row, saved)
        except OSError:
            raise ValueError("generic") from None
        return saved, {**put(saved), "folder": os.path.dirname(saved)}

    @routes.get("/api/shell/made/list")
    async def shell_made_list(turn: str = ""):
        """The files a turn gave the person, a card each under its reply (madefiles.js)."""
        if not TURN.fullmatch(turn) or (shell().checkpoints.has(turn) and shell().checkpoints.turn(turn).state["undone"]):
            return {"files": []}
        return {"files": await seen(library.listed, shell().home, turn, shell().grants.places)}

    @routes.get("/api/shell/made")
    async def shell_made(turn: str = "", n: int = -1):
        """One of them for the panel beside the chat: its kind and size, and its text or whether its picture shows."""
        found = await seen(made_place, turn, n)
        try:
            return await asyncio.to_thread(made.view, found[0], found[1], found[2]) if found else error_response("gone", 404)
        except OSError:
            return error_response("gone", 404)

    @routes.get("/api/shell/made/first")
    async def shell_made_first(turn: str = "", n: int = -1):
        """A deck's first slide or a document's first page, drawn small on its row; {} for any other file."""
        found = await seen(made_place, turn, n)
        try:
            return await asyncio.to_thread(made.first, found[0], found[1]) if found else error_response("gone", 404)
        except OSError:
            return error_response("gone", 404)

    @routes.post("/api/shell/made/reveal")
    async def shell_made_reveal(request: Request):
        """“Show in folder”: the file in the file manager; the person's own click."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        real, told = await theirs(*pressed)
        await _reveal(real)
        return {"ok": True, **told}

    @routes.get("/api/shell/made/picture")
    async def shell_made_picture(turn: str = "", n: int = -1):
        """A picture among them, its bytes as they are, for the page's <img> (madepictures.js); an SVG under a policy that
        lets nothing in it run or reach out, wherever its answer is opened."""
        found = await seen(made_place, turn, n)
        try:
            shown = found and await asyncio.to_thread(pictures.drawn, found[0])
        except OSError:
            shown = None
        if not shown:
            return error_response("gone", 404)
        held = {"Content-Security-Policy": pictures.SVG_POLICY} if shown[1] == pictures.SVG_TYPE else {}
        return Response(shown[0], media_type=shown[1], headers=held)

    @routes.get("/api/shell/made/deck")
    async def shell_made_deck(turn: str = "", n: int = -1):
        """A deck among them, for the frame that draws its slides (made.deck)."""
        found = await seen(made_place, turn, n)
        try:
            data = found and await asyncio.to_thread(made.deck, found[0])
        except (OSError, zipfile.BadZipFile):
            data = None
        return Response(data, media_type="application/octet-stream") if data else error_response("gone", 404)

    @routes.get("/api/shell/made/pages")
    async def shell_made_pages(turn: str = "", n: int = -1):
        """A PDF among them, for the frame the webview draws its pages in (made.pdf)."""
        found = await seen(made_place, turn, n)
        try:
            data = found and await asyncio.to_thread(made.pdf, found[0])
        except OSError:
            data = None
        return Response(data, media_type="application/pdf") if data else error_response("gone", 404)

    @routes.post("/api/shell/made/save")
    async def shell_made_save(request: Request):
        """“Save as”: the system's Save As dialog over the app window, the file's name in it (pywebview's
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
        found = await seen(made_place, *row)
        if not found:
            return error_response("gone", 404)
        try:
            await asyncio.to_thread(made.save_copy, found[0], target)
        except OSError:
            raise ValueError("generic") from None
        return {"saved": True}

    @routes.post("/api/shell/made/download")
    async def shell_made_download(request: Request):
        """“Download”: the file in the person's Downloads folder at once, with no dialog, as a browser saves one; of a file
        in another folder of theirs, a copy."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        real, told = await theirs(*pressed)
        if not told:
            try:
                told = put(await asyncio.to_thread(made.to_downloads, real))
            except OSError:
                raise ValueError("generic") from None
        return told

    @routes.post("/api/shell/made/open")
    async def shell_made_open(request: Request):
        """“Open”: the file in its own program, the person's own click; never a file that runs code when opened."""
        pressed = await made_pressed(request)
        if isinstance(pressed, JSONResponse):
            return pressed
        if not made.opens(pressed[1][1]):
            return error_response("generic", 403)
        real, told = await theirs(*pressed)
        if not os.environ.get("SHELL_OPEN_DRY"):
            try:
                await asyncio.to_thread(desk_panel.open_path, Path(real))
            except OSError:
                # No program is set to open this kind of file.
                raise ValueError("generic") from None
        return {"ok": True, **told}

    @routes.post("/api/shell/made/copy")
    async def shell_made_copy(request: Request):
        """“Copy file to clipboard”: the file there as a file, to be pasted into a mail or another chat (Windows)."""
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


def under_way(routes, workspace, shell) -> None:
    """What is under way now: the command running and the step waiting for the person's yes."""
    @routes.get("/api/shell/running")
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
                "lang": now.get("lang") or ("powershell" if sys.platform == "win32" else "bash"), "count": count,
                "lines": [shown(words.printed(line)) for line in lines]}

    @routes.get("/api/shell/jobs")
    async def shell_jobs(job: str = "", after: int = 0):
        """The jobs in the background (jobs.py), for the panel beside the chat, newest first; with `job`, that one and the lines
        it printed after line `after`, as the code view follows a command running."""
        def shown(found: jobs.Job, text: str) -> str:
            return words.visible(workspace.page_text(found.conversation, text))

        def row(found: jobs.Job) -> dict:
            return {**found.row(), "command": shown(found, found.command[:CMD_KEPT]), "cwd": words.visible(found.cwd)}
        if not job:
            return {"jobs": [row(found) for found in reversed(jobs.listed())]}
        found = jobs.get(job)
        if found is None:
            return error_response("gone", 404)
        count, lines = found.live.since(max(after, 0))
        return {**row(found), "count": count, "lines": [shown(found, words.printed(line)) for line in lines]}

    @routes.get("/api/shell/card")
    async def shell_card():
        """The gate's reading of the step waiting for the person's yes, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": shell().cards.card}
