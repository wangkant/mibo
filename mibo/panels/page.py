"""Whether a request comes from the app window's own page, and the answers every area's routes share."""
from __future__ import annotations

import hmac
import os
import socket
import sys
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.shell.answers import Unanswered, looked

# The key the app window's own page sends to draw and use the window's bar.
WINDOW_HEADER = "X-Mibo-Window"
# Bytes; a chat message may be 8000 characters, three bytes each in Chinese.
MAX_BODY = 32_768


class Refused(ValueError):
    """An error whose sentence in the catalog names something: {"error": code, "slots": ...}."""

    def __init__(self, code: str, **slots):
        super().__init__(code)
        self.slots = slots


def _end(near: str, far: str) -> list[str]:
    """The columns of the connection's end at `near` in the kernel's own list (proc(5), /proc/net/tcp), else []."""
    for table in Path("/proc/net").glob("tcp*"):
        for row in table.read_text().splitlines()[1:]:
            columns = row.split()
            if columns[1].endswith(near) and columns[2].endswith(far):
                return columns
    return []


def another_user(request: Request) -> bool:
    """On Linux, whether the caller is another user of this computer, or hung up before that could be told. A browser is
    started with an address every user can read there, the one-time code or a sign-in's state in it. Root is let through:
    it reads all of the person's anyway, and carries WSL's connections from Windows."""
    if not sys.platform.startswith("linux"):
        return False
    caller, server = (f"{int.from_bytes(socket.inet_aton(host), sys.byteorder):08X}:{port:04X}"
                      for host, port in (request.scope["client"], request.scope["server"]))
    end = _end(caller, server)
    if end:
        # An end its program has closed has no inode, and is listed as root's.
        return end[9] == "0" or int(end[7]) not in (0, os.getuid())
    # Not listed: gone, unless this end still stands (01, established), as with a caller on WSL's Windows side.
    return bool(_end(server, "00000000:0000")) and _end(server, caller)[3:4] != ["01"]


def error_response(code: str, status: int) -> JSONResponse:
    """An error answer other than the 400 a raised ValueError(code) gets (bad_value)."""
    return JSONResponse({"error": code}, status_code=status)


async def seen(work, *args):
    """What `work` finds (answers.looked); a place that does not answer is said as any other failure."""
    try:
        return await looked(work, *args)
    except Unanswered:
        raise ValueError("generic") from None


def own_page(request: Request) -> bool:
    """The app's own page on this computer, in its window, the pet's small chat or the pill (window/pill.py), the only place a
    press that lets the character do more comes from, never the service or another tab; with no window (a page in a
    browser on this computer), the page there. The window's bar and its browser take the window's own key alone."""
    window = getattr(request.app.state, "window", None)
    if window is None:
        return True
    key = request.headers.get(WINDOW_HEADER, "")
    small = [one for one in (getattr(window, name, "") for name in ("compact_key", "pill_key")) if one]
    return window.is_own_page(key) or any(hmac.compare_digest(key.encode(), one.encode()) for one in small)
