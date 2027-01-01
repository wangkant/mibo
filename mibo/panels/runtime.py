"""The runtime panel: keep running behind the window, the app window's bar, whether a new release is out, the
update to it (updates.py), and the licences of what this copy carries (notices.py)."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo import __version__, notices, updates
from mibo.model import usage
from mibo.panels.look import color, pet_figure
from mibo.panels.page import WINDOW_HEADER
from mibo.store.appfiles import app_settings, save_app_settings
from mibo.system import shown
from mibo.window.app import ACTIONS

# Error codes this panel raises as ValueError, which the page may show.
ERRORS: frozenset[str] = frozenset({"background_unavailable", "window_unavailable", "update_unsupported",
                                    "update_gone", "update_running", "notices_unavailable"})


def mount(app, workspace, body) -> None:
    desktop = workspace.home / "runtime" / "desktop"

    def summary() -> dict:
        window = getattr(app.state, "window", None)
        can_hide = bool(window is not None and window.can_hide)
        last = updates._read(workspace.home)
        how = updates.way()
        checked = last.get("checked")
        return {
            "version": __version__,
            # Where closing can leave the app running it does, unless the person turned that off.
            "background": bool(app_settings(desktop).get("background", can_hide)),
            "canHide": can_hide,
            # A notification when a reply finishes away from the window, and the computer kept awake meanwhile: on unless
            # turned off (chatroutes.tell_done, system/awake.py).
            "notifyDone": bool(app_settings(desktop).get("notify_done", True)),
            "awake": bool(app_settings(desktop).get("awake", True)),
            "update": updates.notice(workspace.home, always=True),
            # How this copy is updated, the command for the ways it does not update itself, the update under way,
            # and what became of the one the last run began.
            "how": how,
            "command": updates.command(how),
            "job": updates.job(workspace.home),
            "updated": updates.outcome(workspace.home),
            "checked": checked if isinstance(checked, (int, float)) else None,
            # The last attempt did not reach the release page: "up to date" would be a guess.
            "checkFailed": bool(last.get("failed")),
            "usage": usage.read_summary(usage_file()),
        }

    def usage_file() -> Path:
        # Beside the memory file, where the character keeps its tally.
        memory = Path(str(workspace.config().get("MEMORY_FILE") or "memory.json"))
        memory = memory if memory.is_absolute() else workspace.home / "runtime" / memory
        return memory.with_name(usage.USAGE_FILE)

    @app.get("/api/runtime")
    async def runtime():
        return await asyncio.to_thread(summary)

    @app.post("/api/runtime/notices")
    async def third_party(request: Request):
        """Settings › About: the licences of the software this copy carries, opened in the system's own text program."""
        await body(request)
        try:
            await asyncio.to_thread(lambda: shown.open_path(notices.document(desktop)))
        except OSError:
            raise ValueError("notices_unavailable") from None
        return {"ok": True}

    @app.post("/api/runtime/background")
    async def background(request: Request):
        on = bool((await body(request)).get("on"))
        window = getattr(app.state, "window", None)
        if on and not (window is not None and window.can_hide):
            raise ValueError("background_unavailable")
        save_app_settings(desktop, background=on)
        return await asyncio.to_thread(summary)

    @app.post("/api/runtime/notify")
    async def notify_done(request: Request):
        save_app_settings(desktop, notify_done=bool((await body(request)).get("on")))
        return await asyncio.to_thread(summary)

    @app.post("/api/runtime/awake")
    async def stay_awake(request: Request):
        save_app_settings(desktop, awake=bool((await body(request)).get("on")))
        return await asyncio.to_thread(summary)

    def own_window(request: Request):
        """The app window, for the page inside it and nobody else: a browser
        tab on the same address draws no window bar and is sent nowhere by the pet."""
        window = getattr(app.state, "window", None)
        if window is None or not window.is_own_page(request.headers.get(WINDOW_HEADER, "")):
            return None
        return window

    def frame(window, goto: str = "") -> dict:
        figure = window.figure() if window is not None else pet_figure(desktop, workspace.config())
        # Without a title bar of its own the window leaves the bar and its buttons to the page.
        return {"frameless": bool(window is not None and window.frameless),
                "maximized": bool(window is not None and window.maximized),
                "front": window is None or window.front,
                # A browser tab draws the figure the pet would be.
                "figure": figure, "color": color(workspace.home, figure),
                "goto": goto}

    @app.get("/api/window")
    async def window_frame(request: Request):
        window = own_window(request)
        if window is None:
            return await asyncio.to_thread(frame, None)
        window.frame_seen()
        # Where the pet sent the page goes out once. The figure is read from the settings file.
        return await asyncio.to_thread(frame, window, window.take_goto())

    @app.post("/api/window")
    async def window_control(request: Request):
        action = str((await body(request)).get("action") or "")
        window = own_window(request)
        if window is None or not window.frameless or action not in ACTIONS:
            raise ValueError("window_unavailable")
        if not await asyncio.to_thread(window.control, action):
            raise ValueError("window_unavailable")
        return frame(window)

    @app.post("/api/runtime/check")
    async def check(request: Request):
        await body(request)
        await asyncio.to_thread(updates.check, workspace.home, 10.0)
        return await asyncio.to_thread(summary)

    @app.post("/api/runtime/update")
    async def update(request: Request):
        """Download, check and install the version the app's own check found. A press on the app's own page, as
        /api/confirm takes it (safety/cardwait.py): no tool and no model reaches this, and nothing in the request is
        read: no version, address or file name comes from the page."""
        window = getattr(app.state, "window", None)
        if window is not None and not window.is_own_page(request.headers.get(WINDOW_HEADER, "")):
            return JSONResponse({"error": "local_only"}, status_code=403)
        await body(request)
        try:
            updates.start(workspace.home, leave=lambda: app.state.shutdown(),
                          waits=workspace.character.busy)
        except updates.Refused as refused:
            raise ValueError(str(refused)) from None
        return await asyncio.to_thread(summary)

    @app.post("/api/runtime/later")
    async def later(request: Request):
        """"Later" on the main screen's word of a new version."""
        await body(request)
        await asyncio.to_thread(updates.later, workspace.home)
        return await asyncio.to_thread(summary)

    @app.post("/api/runtime/updated")
    async def updated(request: Request):
        """The line about the last update was read."""
        await body(request)
        await asyncio.to_thread(updates.dismiss, workspace.home)
        return await asyncio.to_thread(summary)
