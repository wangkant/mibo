"""What the chat's "+" offers besides pictures and files: a screenshot, the window that was in front as the keys brought
the small chat up, the clipboard, finds.

GET /api/compose says which of them can work now and reads none of them; the other routes take the pictures, read the
clipboard and bring one find.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import ctypes
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path

from fastapi import Request

from mibo import consoles
from mibo.feed.sources import catalog
from mibo.home import CHECKOUT
from mibo.panels.feedpage import Feed
from mibo.panels.page import own_page
from mibo.safety.acting import Modes
from mibo.text import i18n, langs
from mibo.window import macchat

ERRORS: frozenset[str] = frozenset({"compose_unavailable"})
# How long a screenshot may wait for the person's drag or click.
SNIP_S = 300
# Clipboard text up to this many characters is offered whole.
CLIP_MAX = 20_000
DWMWA_CLOAK = 13
MACOS = sys.platform == "darwin"
# A Mac's names for what its clipboard may hold (Uniform Type Identifiers).
MAC_TEXT, MAC_PICTURES = "public.utf8-plain-text", {"public.png", "public.tiff"}


def _own_windows() -> list[int]:
    """This process's visible top-level windows: the app window, the pet."""
    from mibo.system import win32  # noqa: PLC0415 platform
    return [hwnd for hwnd in win32.top_windows()
            if win32.pid_of(hwnd) == os.getpid() and win32.user32.IsWindowVisible(hwnd)]


def _cloak(windows: list[int], on: bool) -> None:
    from mibo.system import win32  # noqa: PLC0415 platform
    flag = ctypes.c_int(1 if on else 0)
    for hwnd in windows:
        win32.dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_CLOAK, ctypes.byref(flag), 4)


_ready: dict = {"snip": None}


def _snipper() -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "mibo.snip", "--wait"], stdin=subprocess.PIPE,
                            text=True, cwd=CHECKOUT, **consoles.handed_output())


def warm() -> None:
    """Starts the screenshot's process when the menu opens, so it comes up at once when picked."""
    if _ready["snip"] is None or _ready["snip"].poll() is not None:
        _ready["snip"] = _snipper()


def snip(lang: str) -> bytes | None:
    """The person's screenshot as PNG, with the app's own windows out of the way meanwhile; None when cancelled."""
    from mibo.system import win32  # noqa: PLC0415 platform
    user32 = win32.user32
    old = user32.SetThreadDpiAwarenessContext(win32.PER_MONITOR_V2)
    box = [user32.GetSystemMetrics(n) for n in (76, 77, 78, 79)]
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
    own = _own_windows()
    folder = tempfile.mkdtemp(prefix="mibo-snip-")
    out = Path(folder) / "snip.png"
    process, _ready["snip"] = _ready["snip"], None
    if process is None or process.poll() is not None:
        process = _snipper()
    _cloak(own, True)
    try:
        # The screen is redrawn without them before it is pictured.
        time.sleep(0.25)
        process.stdin.write("\t".join([str(out), *map(str, box), lang]) + "\n")
        process.stdin.close()
        return out.read_bytes() if process.wait(SNIP_S) == 0 and out.exists() else None
    except subprocess.TimeoutExpired:
        process.kill()
        return None
    finally:
        _cloak(own, False)
        if own:
            win32.give_back(own[0])
        with contextlib.suppress(OSError):
            out.unlink()
            os.rmdir(folder)


def window_picture(hwnd: int) -> bytes:
    """The window as it draws itself, as PNG, whatever lies over it."""
    from mibo.see import capture  # noqa: PLC0415 platform
    from mibo.system import win32  # noqa: PLC0415 platform
    with capture.aware():
        picture, _ = win32.capture(hwnd)
    out = BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def _mac_board(read):
    """What `read` gives of a Mac's clipboard, on the app window's thread: elsewhere two reads at once end the app."""
    from AppKit import NSPasteboard  # noqa: PLC0415 platform
    return macchat.wait(lambda: read(NSPasteboard.generalPasteboard()))


def clipboard_kind() -> str:
    """"text", "picture" or "" for what the clipboard holds, without reading it."""
    if MACOS:
        kinds = _mac_board(lambda board: set(map(str, board.types())))
        return "text" if MAC_TEXT in kinds else "picture" if kinds & MAC_PICTURES else ""
    from mibo.system import win32  # noqa: PLC0415 platform
    user32 = win32.user32
    if user32.IsClipboardFormatAvailable(13):
        return "text"
    return "picture" if user32.IsClipboardFormatAvailable(8) or user32.IsClipboardFormatAvailable(2) else ""


def clipboard_text() -> str:
    if MACOS:
        return _mac_board(lambda board: str(board.stringForType_(MAC_TEXT) or ""))
    from mibo.system import win32  # noqa: PLC0415 platform
    user32, kernel32 = win32.user32, win32.kernel32
    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(13)
        pointer = kernel32.GlobalLock(handle) if handle else None
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def clipboard_picture() -> bytes | None:
    from PIL import Image, ImageGrab  # noqa: PLC0415 heavy
    picture = ImageGrab.grabclipboard()
    if not isinstance(picture, Image.Image):
        return None
    out = BytesIO()
    picture.convert("RGBA" if picture.mode in ("RGBA", "LA", "P") else "RGB").save(out, "PNG")
    return out.getvalue()


def mount(app, workspace, body) -> None:
    desktop = Path(workspace.home) / "runtime" / "desktop"

    def own_window(request: Request):
        return getattr(app.state, "window", None)

    def board(request: Request) -> bool:
        """Whether the clipboard can be read here; on a Mac in the app's own window."""
        return os.name == "nt" or (MACOS and getattr(own_window(request), "summon", None) is not None)

    def computer() -> bool:
        return Modes(desktop).mode() != "off"

    def facts(request: Request) -> dict:
        window = own_window(request)
        windows = os.name == "nt" and window is not None
        return {
            "capture": windows and importlib.util.find_spec("tkinter") is not None,
            "window": windows and bool(getattr(window, "front_window", 0)),
            "clipboard": clipboard_kind() if board(request) else "",
            # Its work on this computer: the person's files on every system, other programs on Windows alone.
            "files": computer(),
            "computer": os.name == "nt" and computer(),
        }

    @app.get("/api/compose")
    async def compose_facts(request: Request):
        found = await asyncio.to_thread(facts, request)
        # Asked as the menu opens: the screenshot gets ready meanwhile.
        if found["capture"] and request.query_params.get("warm"):
            await asyncio.to_thread(warm)
        return found

    @app.post("/api/compose/capture")
    async def compose_capture(request: Request):
        payload = await body(request)
        if own_window(request) is None or os.name != "nt":
            raise ValueError("compose_unavailable")
        # The hint over the screen in the page's language, else the interface's.
        lang = langs.normalize(payload.get("lang")) or i18n.lang(workspace.config())
        data = await asyncio.to_thread(snip, lang)
        return {"picture": base64.b64encode(data).decode() if data else ""}

    @app.post("/api/compose/window")
    async def compose_window(request: Request):
        await body(request)
        front = getattr(own_window(request), "front_window", 0)
        if not front or not own_page(request):
            raise ValueError("compose_unavailable")
        return {"picture": base64.b64encode(await asyncio.to_thread(window_picture, front)).decode()}

    @app.get("/api/compose/clipboard")
    async def compose_clipboard(request: Request):
        if not board(request):
            raise ValueError("compose_unavailable")
        kind = await asyncio.to_thread(clipboard_kind)
        if kind == "text":
            return {"kind": "text", "text": (await asyncio.to_thread(clipboard_text))[:CLIP_MAX]}
        data = await asyncio.to_thread(clipboard_picture) if kind == "picture" else None
        return {"kind": "picture", "picture": base64.b64encode(data).decode()} if data else {"kind": ""}

    @app.post("/api/compose/recommend")
    async def compose_recommend(request: Request):
        """One find into the main chat now, as the pet's menu brings one to its card: one kept for the person
        first, said with the sentence that says the fact about them it was kept on (the character's own where
        one passes its check, written now if it was not), else the ranking's first, said with its sentence."""
        await body(request)
        # Before the chat is held: a first find may wait for the sources to be read.
        await catalog.fresh(workspace.runtime())
        async with workspace.chat_lock:
            await workspace.teller.lines()
            kept = (await Feed(workspace).kept_next())["item"]
            if kept:
                item = await asyncio.to_thread(workspace.library().get, kept["id"])
                return await workspace.share([item], {item.id: kept})
            chosen = await workspace.chooser.take(written=True)
            if chosen is None:
                return {"count": 0}
            shaped, item = chosen
            return await workspace.share([item], {item.id: shaped})
