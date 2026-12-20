"""What the app's page sends with each ask: its token always, and its window's key only to the paths only the window's
own page may use (the window, among them), and only when the window gave it one."""
from __future__ import annotations

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("frame", ["stand-in", ""])
def test_the_window_key_goes_only_to_the_windows_own_paths(app, browser, frame):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    p.evaluate("(frame) => frame ? sessionStorage.setItem('mibo-frame', frame) : sessionStorage.removeItem('mibo-frame')",
               frame)
    asked = {}
    p.on("request", lambda request: asked.setdefault(request.url.split("?")[0].rsplit("/api/", 1)[-1],
                                                      request.headers) if "/api/" in request.url else None)
    page.reload()
    p.locator(".chat-empty .chat-input:visible").wait_for()
    token = p.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert token
    own = {"content-type": "application/json", "x-mibo-setup-token": token, **({"x-mibo-window": frame} if frame else {})}
    plain = {"content-type": "application/json", "x-mibo-setup-token": token}
    shown = {path: {k: v for k, v in asked[path].items() if k in ("content-type", "x-mibo-setup-token", "x-mibo-window")}
             for path in ("window", "state", "chats")}
    assert shown == {"window": own, "state": plain, "chats": plain}
    assert page.errors == []
