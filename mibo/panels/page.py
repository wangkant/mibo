"""Whether a request comes from the app window's own page, and the answers every area's routes share."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

# The key the app window's own page sends to draw and use the window's bar.
WINDOW_HEADER = "X-Mibo-Window"
# Bytes; a chat message may be 8000 characters, three bytes each in Chinese.
MAX_BODY = 32_768


def error_response(code: str, status: int) -> JSONResponse:
    """An error answer other than the 400 a raised ValueError(code) gets (bad_value)."""
    return JSONResponse({"error": code}, status_code=status)


def own_page(request: Request) -> bool:
    """The app window's own page on this computer, the only place a press that lets the character do more comes
    from, never the service or another tab; with no window (a page in a browser on this computer), the page there."""
    window = getattr(request.app.state, "window", None)
    return window is None or window.is_own_page(request.headers.get(WINDOW_HEADER, ""))
