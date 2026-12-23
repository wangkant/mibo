"""The app's local page: setup, settings and chat, behind its own token. No
account is needed to open it. `create_app` builds the page and its boundary,
each area's routes mounted from their own module; `main` starts it, in its own
window or in the browser."""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import functools
import hashlib
import importlib
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from keyring.errors import KeyringError

from mibo import __version__, guards, updates
from mibo import home as homes
from mibo.app import chatroutes, pagefiles, running
from mibo.app.workspace import Workspace
from mibo.config import setup_wizard as sw
from mibo.engine import mcp_offer
from mibo.feed import foryou, life
from mibo.panels import addressgiven, appsettings, confirm, desk, look, modelbar, standing, turnon
from mibo.panels import rules as rulespage
from mibo.panels import shell as shell_routes
from mibo.panels import skills as skills_panel
from mibo.panels.look import pet_figure
from mibo.panels.page import MAX_BODY, Refused, error_response
from mibo.see import when
from mibo.store import settingsfile
from mibo.store.appfiles import ASSETS as ASSETS  # re-export: floors read welcome.ASSETS
from mibo.store.appfiles import (
    CODE_HEADER,
    CODE_ROUTE,
    PERSONA_LIMIT,
    TOKEN_HEADER,
    app_settings,
    page_info,
    save_app_settings,
    settings_to_change,
)
from mibo.store.homeperms import secure_home
from mibo.store.library import item_id
from mibo.store.storage import FileLock, atomic_write_text
from mibo.system import quiet
from mibo.text import i18n, langs
from mibo.text.clock import DESKTOP_ENV
from mibo.window import app as appwindow
from mibo.window import autostart, cocoa, notifier

# Parts of the page beyond its four first views. Each is a module in
# mibo/panels with `mount(app, workspace, body)`, drawn by the app
# page's own files (setup.js and its sections, chat.js).
PANELS = ("runtime", "desk", "tuning", "detect", "signin", "feedpage", "sources", "look", "profile", "quiet", "remarks",
          "browser", "vrm", "compose", "links", "modelbar", "signins", "tools", "pet", "schedule", "search",
          "agents", "suggest")
# The import map in pet.html and app.html, byte for byte: where vrmview.js and the vendored three-vrm find the bare
# `three` their imports name (NOTICE), so the vendored files stay as released. Allowed in the CSP by its hash
# (CSP Level 3, hash-source), which allows that text and nothing else.
IMPORT_MAP = '{"imports":{"three":"/assets/vendor/three/three.module.js"}}'
IMPORT_MAP_HASH = "sha256-" + base64.b64encode(hashlib.sha256(IMPORT_MAP.encode("utf-8")).digest()).decode("ascii")
# The error codes a refused request names to the page; any other is "generic". Each panel adds its ERRORS.
ERRORS = frozenset({
    "busy", "invalid_provider", "key_required", "invalid_url", "https_required", "model_required",
    "invalid_character", "key_rejected", "model_limited", "model_unreachable", "model_no_balance", "model_not_found",
    "model_window_small", "model_context", "model_refused", "key_malformed", "key_again", "name_required",
    "invalid_message", "invalid_chat", "stopped",
    "activity_unavailable", "activity_changed", "memory_secret", "memory_not_instructions", "memory_paused",
    "memory_health_off", "memory_too_long", "memory_undo_expired", "avatar_type", "avatar_too_large", "item_gone", "invalid_title", "attach_too_many",
    "picture_type", "picture_too_large", "file_type", "file_too_large", "file_unreadable"})

# The page listens here only: it is this computer's alone.
PAGE_HOST = "127.0.0.1"
# Seconds a stop waits for the requests under way and for the connections to close (uvicorn's
# timeout_graceful_shutdown, which waits without end when unset): what Windows gives an app to close
# (WaitToKillAppTimeout, 5000 ms). On Windows the asyncio of Python 3.12 keeps counting a connection whose peer
# reset it as it closed (a fetch the page aborted), so without the limit the server waits for it and the app never ends.
STOP_S = 5
LOOPBACK = ("localhost", "127.0.0.1", "::1")
FORWARDED = ("x-forwarded-host", "forwarded", "x-forwarded-for")
# Where a page opened with a one-time code gets the token for it, and how long a code holds.
CODE_PATH = "/token"
CODE_S = 60


class Codes:
    """The one-time codes a browser is started with in place of the page's token (running.open_page)."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.until: dict[str, float] = {}

    def new(self) -> str:
        code = secrets.token_urlsafe(32)
        self.until[code] = time.monotonic() + CODE_S
        return code

    def spend(self, code: str) -> str:
        """The token for a code not used before and not older than CODE_S, "" for any other."""
        return self.token if time.monotonic() < self.until.pop(code, 0.0) else ""


def _judge(request: Request, token: str) -> JSONResponse | None:
    """None when the request may go on: addressed to a loopback name, and to the API only with the token; there and
    where a code is spent, only from the page's own origin, through no proxy."""
    try:
        host = urlsplit("//" + request.headers.get("host", "")).hostname
    except ValueError:
        return error_response("forbidden", 403)
    if host not in LOOPBACK:
        return error_response("forbidden", 403)
    api = request.url.path.startswith("/api/")
    if api and not secrets.compare_digest(request.headers.get(TOKEN_HEADER, "").encode(), token.encode()):
        return error_response("forbidden", 403)
    if api or request.url.path == CODE_PATH:
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
            return error_response("forbidden", 403)
        if any(request.headers.get(key) for key in FORWARDED):
            return error_response("forbidden", 403)
    return None


async def _body(request: Request, limit: int = MAX_BODY) -> dict:
    """The request's JSON object, read up to `limit` bytes."""
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            raise HTTPException(413, "too_large")
    try:
        value = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "invalid_json") from None
    if not isinstance(value, dict):
        raise HTTPException(400, "invalid_json")
    return value


def _lifespan(workspace: Workspace):
    @asynccontextmanager
    async def lifespan(app):
        # The character, with its own loops: its memory, the visitor browser, the follow-up of a plan.
        await workspace.character.start()
        # The saved model measured once when nothing is kept for it, before the first reply (engine/loop.py waits for it).
        modelbar.check_at_start(workspace)
        settle_keeping(workspace.desktop)
        later = [asyncio.create_task(loop) for loop in (
            # What the last run found is gone through once for what to keep for the person (feed/foryou.py).
            workspace.keep(),
            # Games and fullscreen in front: the background loops wait and the pet hides (system/quiet.py).
            quiet.watch(workspace.runtime),
            # The public sources need no model: they are read while finds are of use to the person (catalog.Rounds).
            app.state.sources.loop(),
            # The person's MCP servers run with the page and stop with it (connectors/mcp_hub.py).
            app.state.mcp.run(),
            # Scheduled tasks run when due, whether or not the window is open (panels/schedule.py).
            app.state.schedule.loop(),
            # What the app itself keeps for a time goes when it is over, in an app that runs for weeks too (panels/shell.py).
            shell_routes.tidy_daily(workspace),
            # Now and then a line about what the person is doing (feed/remarks.py).
            app.state.remarks.loop())]
        try:
            yield
        finally:
            await workspace.character.end_jobs()
            for task in later:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            for stop in app.state.closers:
                await asyncio.to_thread(stop)
            await workspace.character.close()
            workspace.close()
    return lifespan


def create_app(home: Path, token: str, *, workspace: Workspace | None = None) -> FastAPI:
    """The page, for this computer alone: a loopback address, and the token for the API."""
    workspace = workspace or Workspace(home)
    app = FastAPI(lifespan=_lifespan(workspace), docs_url=None, redoc_url=None, openapi_url=None)
    app.state.workspace = workspace
    # What a panel started and must stop; called before the character stops.
    app.state.closers = []

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        # The turn record names the guardrail set for the gates (guards.now); their notes go back in a header.
        with guards.serving(workspace) as marks:
            response = _judge(request, token) or await call_next(request)
        if marks:
            response.headers[guards.HEADER] = json.dumps(marks)
        # Only the portraits set their own: they never change while the page runs.
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # media-src: the page plays only a video the person picked, from the blob it made of it, to take its
        # pictures (attach.js); nothing from the network.
        # script-src: the page's own scripts, and the one inline import map by its hash (IMPORT_MAP).
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; script-src 'self' '{IMPORT_MAP_HASH}'; style-src 'self'; img-src 'self' data: blob:; media-src blob:; "
            "connect-src 'self'; frame-src " + " ".join(f"https://{host}" for host in life.PLAYER_HOSTS) + "; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        return response

    panels = [importlib.import_module(f"mibo.panels.{name}") for name in PANELS]
    known = ERRORS.union(*(panel.ERRORS for panel in panels))

    @app.exception_handler(ValueError)
    async def bad_value(request, exc):
        error = str(exc)
        slots = {"slots": exc.slots} if isinstance(exc, Refused) else {}
        return JSONResponse({"error": error if error in known else "generic", **slots}, status_code=400)

    _mount_areas(app, workspace, token, panels)
    return app


def _mount_codes(app: FastAPI, token: str) -> None:
    codes = app.state.codes = Codes(token)

    @app.post(CODE_ROUTE)
    async def new_code():
        """A second start's (running.show): a code for the page it opens in the browser."""
        return {"code": codes.new()}

    @app.get(CODE_PATH)
    async def spend_code(request: Request):
        found = codes.spend(request.headers.get(CODE_HEADER, ""))
        return {"token": found} if found else error_response("forbidden", 403)


def _mount_areas(app: FastAPI, workspace: Workspace, token: str, panels: list) -> None:
    pagefiles.mount(app, workspace)
    _mount_codes(app, token)
    _mount_setup(app, workspace)
    chatroutes.mount(app, workspace, _body)
    _mount_controls(app)
    for panel in panels:
        panel.mount(app, workspace, _body)
    # A turn's MCP tools come from the hub the tools panel made (engine/mcp_offer.py).
    mcp_offer.offer_source = app.state.mcp.offer
    # Commands on this computer: their questions, Settings' section and the log (panels/shell.py).
    shell_routes.mount(app, workspace, _body)
    # The question that turns a switched-off ability on from the chat (panels/turnon.py).
    turnon.mount(app, workspace, _body)
    # Whether an address the character composed after reading outside material is given (panels/addressgiven.py).
    addressgiven.mount(app, workspace, _body)
    # The person's typed yes to a step waiting in the chat, for every place that asks (panels/confirm.py).
    confirm.mount(app, workspace, _body)
    # The app's own settings and abilities, looked up, opened and changed by the character (panels/appsettings.py).
    appsettings.mount(app, workspace, _body, token)
    # The person's standing rules, read by the reviewer, listed and removed in Settings (safety/standing.py).
    standing.mount(app, workspace, _body)
    # The one table of the person's permission rules, listed, changed and deleted in Settings (panels/rules.py).
    rulespage.mount(app, workspace, _body)
    # Skills: Settings' section, adding and removing them (panels/skills.py).
    skills_panel.mount(app, workspace, _body)
    # Other programs' windows, on Windows: their questions, their part of Settings and the log (panels/programs.py).
    if os.name == "nt":
        from mibo.panels import programs  # noqa: PLC0415 platform
        programs.mount(app, workspace, _body)


def _mount_setup(app: FastAPI, workspace: Workspace) -> None:
    """The setup's routes: what is saved, the services and characters to choose from, and the character's picture."""
    @app.get("/api/state")
    async def state():
        summary = await asyncio.to_thread(workspace.summary)
        summary["modelUnreachable"] = workspace.character.model_unreachable()
        # What the last failed call was answered with, until the model answers again (setup/model.js).
        summary["modelProblem"] = await asyncio.to_thread(workspace.model_problem)
        summary["page"] = appsettings.page_left(workspace.desktop)
        # How long the page waits for a reply before it gives up (chat.js).
        summary["turnS"] = workspace.turn_s()
        return summary

    @app.get("/api/catalog")
    async def catalog(request: Request):
        values = await asyncio.to_thread(workspace.config)
        # The saved language, else the one this computer's browser asks for: DeepSeek leads for Chinese.
        lang = langs.normalize(values.get("AGENT_LANG")) or request.headers.get("accept-language", "")
        # Names and notes in the interface's language.
        words = i18n.words("catalog", i18n.lang(values))["providers"]
        return {"providers": [{"id": p.key, "name": words[p.key]["name"], "baseUrl": p.base_url,
                               "model": p.model, "keyUrl": p.key_url, "note": words[p.key].get("note", ""),
                               "local": not p.needs_key, "free": p.key in sw.STANDING_FREE}
                              for p in sw.providers_for(lang)],
                # What the start screen opens on (start.js).
                "start": sw.start_for(lang),
                "characters": [{"id": c.key,
                                # By the character's language; ownNames adds the names it had before.
                                "defaultNames": {code: c.name_in(code) for code in sw.LANGS} if c.stem else None,
                                "ownNames": sorted(c.own_names),
                                "avatar": f"/assets/characters/{c.key}.webp" if sw.portrait(c.key) else None}
                               for c in sw.CHARACTERS],
                "ownAvatarLimit": sw.MAX_OWN_AVATAR, "personaLimit": PERSONA_LIMIT}

    @app.post("/api/config")
    async def config(request: Request):
        saved = await asyncio.to_thread(workspace.save, await _body(request))
        # The chooser said where page text, window pictures and file text go before this save (setup/modelpick.js).
        await asyncio.to_thread(when.tell, workspace.home / "runtime" / "desktop", when.host_of(workspace.config()))
        return saved

    @app.get("/api/model/notice")
    async def model_notice():
        """The model service's host the person was last told about, so the chooser says it once per host."""
        return {"host": await asyncio.to_thread(when.told, workspace.home / "runtime" / "desktop")}

    @app.get("/api/avatar")
    async def own_avatar():
        path = sw.own_avatar(workspace.home)
        if path is None:
            raise HTTPException(404)
        return FileResponse(path, media_type=sw.OWN_AVATAR_TYPES[path.suffix[1:]])

    @app.post("/api/avatar")
    async def save_own_avatar(request: Request):
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > sw.MAX_OWN_AVATAR:
            raise ValueError("avatar_too_large")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > sw.MAX_OWN_AVATAR:
                raise ValueError("avatar_too_large")
        return await asyncio.to_thread(workspace.save_own_avatar, bytes(raw))

    @app.post("/api/avatar/remove")
    async def remove_own_avatar(request: Request):
        await _body(request)
        return await asyncio.to_thread(workspace.remove_own_avatar)


def _mount_controls(app: FastAPI) -> None:
    """The app itself: its window brought to the front, and the app closed."""
    @app.post("/api/show")
    async def show(request: Request):
        await _body(request)
        callback = getattr(app.state, "show", None)
        return {"ok": True, "window": bool(callback and await asyncio.to_thread(callback))}

    @app.post("/api/exit")
    async def exit_app(request: Request):
        await _body(request)
        callback = getattr(app.state, "shutdown", None)
        if callback:
            callback()
        return {"ok": True}


def settle_keeping(desktop: Path) -> None:
    """Whether finds are kept for the person (foryou.SWITCH), set once: on in a home that had a model connected
    before the switch existed, where finds came by themselves; off on a new install."""
    # A file another program holds all the while is asked at the next start.
    with contextlib.suppress(PermissionError):
        settings = settings_to_change(desktop)
        if foryou.SWITCH not in settings:
            save_app_settings(desktop, **{foryou.SWITCH: bool(settings.get("toured"))})


def _app_window(app: FastAPI, url: str, desktop: Path, hidden: bool) -> appwindow.AppWindow:
    """The page's window, with the pet, its menus and the app's link choice; the workspace tells it what changed."""
    workspace = app.state.workspace

    def words() -> dict:
        # The notification-area icon's menu and the pet's own.
        return i18n.words("tray", i18n.lang(workspace.config()))

    def figures() -> list[tuple[str, str, Path | None]]:
        return [(row["key"], row["name"], look.face(desktop, row["key"])) for row in look.names(workspace, "")]

    def choose(key: str) -> None:
        # The pet's menu chooses a whole character, as the app's pickers do.
        look.choose_figure(workspace, key)

    def parting() -> str:
        # Closing ends the schedules where the app cannot stay in the background: said the first time.
        if app_settings(desktop).get("endsTold") or not app.state.schedule.active():
            return ""
        save_app_settings(desktop, endsTold=True)
        return words()["ends"]

    def still() -> str:
        # Closing leaves the app running: said the first time.
        if app_settings(desktop).get("told_still"):
            return ""
        save_app_settings(desktop, told_still=True)
        return words()["still"]

    window = appwindow.AppWindow(
        url, storage=desktop / "webview", words=words,
        background=lambda: app_settings(desktop).get("background") is not False,
        # Hidden only makes sense where closing can hide too; on macOS it waits in the Dock.
        start_hidden=hidden and (sys.platform == "darwin" or (
            sys.platform == "win32" and app_settings(desktop).get("background") is not False)),
        pet=True, figure=lambda: pet_figure(desktop, workspace.config()), figures=figures,
        choose=choose,
        # Links open in the browser inside the app window unless the person chose the system's
        # (panels/browser.py), where a find's reading is timed: the library knows a find by its address.
        links=lambda: app_settings(desktop).get("links", "app"),
        find=lambda address: getattr(workspace.library().get(item_id(address)), "id", ""),
        address=lambda ident: getattr(workspace.library().get(ident), "url", ""), parting=parting, still=still)
    # The window's pages are told of a chat or a figure that changed, or of something found, and need not keep asking.
    workspace.chat_changed = lambda: window.chats_changed()
    workspace.figure_changed = lambda: window.refigure()
    workspace.news = lambda: window.pet_look()
    workspace.busy = lambda doing: window.pet_busy(doing)
    return window


def page_server(app: FastAPI, port: int = 0):
    """The server of the page: this computer's own address, and a stop that ends within STOP_S."""
    return uvicorn.Server(uvicorn.Config(app, host=PAGE_HOST, port=port, log_level="warning",
                                         timeout_graceful_shutdown=STOP_S))


def _serve_in_window(app: FastAPI, server, sockets: list, url: str, desktop: Path,
                     hidden: bool = False) -> None:
    """The page in its own window on this thread, the server behind it on another."""
    window = _app_window(app, url, desktop, hidden)
    app.state.window = window

    def stop() -> None:
        server.should_exit = True
        window.close()

    def serve() -> None:
        try:
            server.run(sockets=sockets)
        finally:
            window.close()

    app.state.shutdown = stop
    app.state.show = window.bring
    serving = threading.Thread(target=serve, name="mibo-page")

    def quit_by_system() -> None:
        # The process ends as this returns: what the character still holds is written first, after a reply under way
        # (the server's STOP_S) and the connectors' programs (as long again at most) have ended.
        server.should_exit = True
        notifier.handed_over(STOP_S)
        serving.join(2 * STOP_S)

    if sys.platform == "darwin":
        cocoa.on_quit(quit_by_system)
    serving.start()
    try:
        # No error and no window: it was closed before it finished opening.
        if not window.run() and window.error:
            app.state.show = None
            print(i18n.t("start.noWindow", i18n.lang(app.state.workspace.config()))
                  + f" ({window.error})", flush=True)
            running.open_page(url, app.state.codes.new())
            while serving.is_alive():
                serving.join(0.5)
    except KeyboardInterrupt:
        # Ctrl+C closed the window; the signal itself may land only here.
        pass
    finally:
        stop()
        serving.join()


def main(argv: list[str] | None = None, prog: str = "mibo start", lock: FileLock | None = None) -> int:
    """The app, started; `lock` is the home's lock when the start already holds it (running.main)."""
    lang = i18n.lang()
    args = running.parser(prog, lang).parse_args(argv)
    home = homes.find_home()
    # Before anything is written in it: app.log and welcome.json hold the page's token link.
    secure_home(home)
    desktop = home / "runtime" / "desktop"
    log, refuse = running.output(desktop)
    try:
        return _start(args, home, refuse, log, lock)
    except Exception:
        if log is None:
            raise
        return running.broken(desktop, lang)


def _start(args: argparse.Namespace, home: Path, refuse: Callable[[str], int], log=None,
           lock: FileLock | None = None) -> int:
    # The desktop app keeps this computer's clock (clock.default_tz_offset).
    os.environ[DESKTOP_ENV] = "1"
    i18n.speak_here()
    info = page_info(home)
    lang = i18n.lang()
    if lock is None:
        lock = running.take_or_wait(home, args.restart)
    if lock is None:
        return running.show(args, info, refuse, lang)
    if log:
        # This start is the one that runs: its log begins here.
        log.truncate(0)
    sockets: list[socket.socket] = []
    try:
        port = args.port or _page_port(home)
        if port is None:
            return refuse(i18n.t("start.pagePortBad", lang))
        desk.apply_pending(home)
        try:
            sockets = [_listen(port)]
        except OSError:
            if args.port:
                return refuse(i18n.t("start.portFlagBusy", lang, port=args.port))
            return refuse(i18n.t("start.portBusy", lang, port=port))
        try:
            # The system may ask the person before it gives the keys: here once, before any window.
            settingsfile.values(home)
        except KeyringError as error:
            return refuse(i18n.t("start.keysRefused", lang) + f" ({error})")
        return _serve(args, home, sockets, info, lang)
    finally:
        for sock in sockets:
            sock.close()
        info.unlink(missing_ok=True)
        lock.release()


def _serve(args: argparse.Namespace, home: Path, sockets: list[socket.socket], info: Path, lang: str) -> int:
    """The page on the socket bound, its link written to `info`, in its own window or the browser until closed."""
    token = secrets.token_urlsafe(32)
    port = sockets[0].getsockname()[1]
    url = f"http://{PAGE_HOST}:{port}/#token={token}"
    atomic_write_text(info, json.dumps({"url": url}))
    windowed = not (args.browser or args.no_browser) and appwindow.available()
    print(i18n.t("start.inWindow" if windowed else "start.inTerminal", lang, version=__version__, url=url), flush=True)
    # What became of an update the run before began (updates.settle): the page says it once.
    updates.settle(home)
    found = updates.notice(home)
    if found:
        print(i18n.t("start.update", lang, **found), flush=True)
    app = create_app(home, token)
    app.state.relaunch = functools.partial(relaunch, home, args)
    server = page_server(app, port)
    if windowed:
        _serve_in_window(app, server, sockets, url, home / "runtime" / "desktop", hidden=args.background)
        return 0
    if not args.no_browser:
        # The socket already listens, so an early request waits its turn.
        timer = threading.Timer(0, lambda: running.open_page(url, app.state.codes.new()))
        timer.daemon = True
        timer.start()
    app.state.shutdown = lambda: setattr(server, "should_exit", True)
    server.run(sockets=sockets)
    return 0


def relaunch(home: Path, args: argparse.Namespace) -> None:
    """Start the app again as it was started, to take the home over once this one has closed."""
    command = [sys.executable, "start"] if autostart.frozen() else [sys.executable, "-m", "mibo", "start"]
    command += ["--home", str(home), "--restart"]
    if args.port:
        command += ["--port", str(args.port)]
    if args.no_browser or args.browser:
        command.append("--no-browser" if args.no_browser else "--browser")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    subprocess.Popen(command, stdin=subprocess.DEVNULL, close_fds=True, creationflags=flags,
                     start_new_session=os.name != "nt")


def _page_port(home: Path) -> int | None:
    """PAGE_PORT, the environment over the home's settings: 0 when blank, None when it is no port."""
    raw = (os.environ.get("PAGE_PORT") or settingsfile.values(home, keys=False).get("PAGE_PORT") or "").strip()
    if not raw:
        return 0
    return int(raw) if raw.isdigit() and 0 < int(raw) < 65536 else None


def _listen(port: int) -> socket.socket:
    """The page's socket, on this computer only. OSError when it cannot bind."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((PAGE_HOST, port))
        sock.listen(128)
    except (OSError, OverflowError):
        sock.close()
        raise OSError("bind") from None
    return sock
