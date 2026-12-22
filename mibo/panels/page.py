"""Whether a request comes from the app window's own page, and the answers every area's routes share."""
from __future__ import annotations

import hmac

from fastapi import Request
from fastapi.responses import JSONResponse

# The key the app window's own page sends to draw and use the window's bar.
WINDOW_HEADER = "X-Mibo-Window"
# Bytes; a chat message may be 8000 characters, three bytes each in Chinese.
MAX_BODY = 32_768


class Refused(ValueError):
    """An error whose sentence in the catalog names something: {"error": code, "slots": ...}."""

    def __init__(self, code: str, **slots):
        super().__init__(code)
        self.slots = slots


def error_response(code: str, status: int) -> JSONResponse:
    """An error answer other than the 400 a raised ValueError(code) gets (bad_value)."""
    return JSONResponse({"error": code}, status_code=status)


def own_page(request: Request) -> bool:
    """The app's own page on this computer, in its window or the pet's small chat (window/petchat.py), the only place a
    press that lets the character do more comes from, never the service or another tab; with no window (a page in a
    browser on this computer), the page there. The window's bar and its browser take the window's own key alone."""
    window = getattr(request.app.state, "window", None)
    if window is None:
        return True
    key = request.headers.get(WINDOW_HEADER, "")
    small = getattr(window, "compact_key", "")
    return window.is_own_page(key) or (bool(small) and hmac.compare_digest(key.encode(), small.encode()))
