"""Whether a request comes from the app window's own page."""
from __future__ import annotations

from fastapi import Request

# The key the app window's own page sends to draw and use the window's bar.
WINDOW_HEADER = "X-Mibo-Window"


def own_page(request: Request) -> bool:
    """The app window's own page on this computer, the only place a press that lets the character do more comes
    from, never the service or another tab; with no window (a page in a browser on this computer), the page there."""
    window = getattr(request.app.state, "window", None)
    return window is None or window.is_own_page(request.headers.get(WINDOW_HEADER, ""))
