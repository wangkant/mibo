"""Open the real app window on a scratch home and check that the page runs in it.

    python tools/window_smoke.py [--home DIR] [--at X,Y]

For the platforms tools/window_driver.py cannot reach (macOS, and Linux with
`mibo[app]`), and for Windows too: it runs `mibo start` in this
process against a stand-in model, connects it on the start screen as a person does, chats and opens
Settings through the window's own JavaScript bridge, then closes the window. The exit status is the
number of failed checks. Nothing leaves this machine.

On Qt and Cocoa the bridge runs its script with eval, which the page's own
policy forbids. The page is first seen working under that policy (it loads and
calls the local API with its token); the policy is then widened for this run
only, so that the bridge can press what is on the page.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from package_smoke import _SCRUBBED_PREFIXES, REPLY, FakeModel, LoopbackServer

# A window that never opens must not hold a CI job until its own timeout.
LIMIT_S = 300
VISIBLE = "(id => { const s = document.getElementById(id); return !!s && !s.hidden && s.getClientRects().length > 0; })"
SHOWN = "(s => { const e = document.querySelector(s); return !!e && !e.closest('[hidden]') && e.getClientRects().length > 0; })"
SET = ("((selector, value) => { const e = document.querySelector(selector); e.value = value;"
       " e.dispatchEvent(new Event('input', {bubbles: true}));"
       " e.dispatchEvent(new Event('change', {bubbles: true})); return true; })")
# A press on what is shown; false while it is not there, for `until` to try again.
PRESS = "(s => { const e = document.querySelector(s); if (!e || !e.getClientRects().length) return false; e.click(); return true; })"
START = "#chat-view .chat-start .mp-services"
BOX = "#chat-view .chat-empty .chat-input"
# A PDF of one page, framed over the page as the panel beside the chat frames one (fileview.js pdf): true once the
# webview's own viewer took it. Chromium's viewer is an embed in the frame; WebKit opens a PDF as a sandboxed document of
# its own, out of the page's reach, where a refused file would leave the frame's blank document behind.
PDF_OBJECTS = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>"]


def pdf_text() -> str:
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(PDF_OBJECTS, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(PDF_OBJECTS) + 1}\n0000000000 65535 f \n" + "".join(f"{at:010d} 00000 n \n" for at in offsets)
    return out + f"trailer\n<< /Size {len(PDF_OBJECTS) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"


TOOK_PDF = ("f.contentDocument === null && (() => { try { return f.contentWindow.location.href && false; }"
            " catch (e) { return /sandbox/i.test(e.message); } })()" if sys.platform == "darwin"
            else "Boolean(f.contentDocument?.querySelector('embed[type=\"application/pdf\"]'))")
FRAMED_PDF = ("(() => { let f = document.getElementById('smoke-pdf'); if (!f) { f = window.paFileView.pdf("
              f"new TextEncoder().encode({json.dumps(pdf_text())}).buffer, 'smoke.pdf'); f.id = 'smoke-pdf';"
              " Object.assign(f.style, { position: 'fixed', left: '0', top: '0', width: '400px', height: '400px',"
              f" zIndex: '99999' }}); document.body.append(f); }} return navigator.pdfViewerEnabled === true && {TOOK_PDF}; }})()")


def connecting(model_url: str, model: str = "fake-model", key: str = "fake-local-key") -> list[str]:
    """The start screen's presses that connect a model at an address of one's own, in order: the custom provider's row, its
    fields, the button. Each is an expression that is true once done."""
    page = "#chat-view .mp-page"
    field = f"{page} .mp-open .setup-field:nth-child({{}}) input"
    return [
        f"{PRESS}('{START} [data-id=other]')",
        f"{SHOWN}('{field.format(1)}') && {SET}('{field.format(1)}', {json.dumps(model_url)})",
        f"{SET}('{field.format(2)}', {json.dumps(model)})",
        f"{SET}('{page} .setup-secret-input', {json.dumps(key)})",
        f"{PRESS}('{page} .mp-go')",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--home", help="a scratch folder to use as the mibo home (default: a new temporary one)")
    parser.add_argument("--at", metavar="X,Y", help="where the windows open, in screen px: on a second monitor,"
                        " or off screen (-4000,60), for a desk someone is using")
    args = parser.parse_args(argv)
    home = Path(args.home or tempfile.mkdtemp(prefix="mibo-window-")).resolve()
    home.mkdir(parents=True, exist_ok=True)
    for name in [k for k in os.environ if k.startswith(_SCRUBBED_PREFIXES)]:
        del os.environ[name]
    import scratchhome
    # The key the page saves stays in memory; the app's file tools see only a stand-in computer beside the home.
    os.environ.update(scratchhome.make(home))
    os.environ["AGENT_LANG"] = "en"

    model = LoopbackServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    model_url = f"http://127.0.0.1:{model.server_address[1]}/v1"
    sent_to_browser: list[str] = []
    webbrowser.open = lambda url, *a, **k: sent_to_browser.append(str(url)) or True

    from mibo.app import welcome
    from mibo.window import app as appwindow

    if args.at:
        import webview
        x, y = (int(v) for v in args.at.split(","))
        create = webview.create_window
        webview.create_window = lambda *a, **k: create(*a, **{**k, "x": x, "y": y})

    seen: dict = {}

    class Watched(appwindow.AppWindow):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            seen["app"] = self

    welcome.appwindow.AppWindow = Watched
    results: list[bool] = []
    served: list[str] = []
    policy = {"widened": False}

    class Watch:
        """Notes what the page asked the local API for, and widens the policy when told."""

        def __init__(self, app) -> None:
            self.app = app

        async def __call__(self, scope, receive, send) -> None:
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            async def relay(message) -> None:
                if message["type"] == "http.response.start":
                    if message["status"] == 200 and scope["path"].startswith("/api/"):
                        served.append(scope["path"])
                    if policy["widened"]:
                        message = {**message, "headers": [
                            (k, v.replace(b"script-src 'self'", b"script-src 'self' 'unsafe-eval'"))
                            if k == b"content-security-policy" else (k, v)
                            for k, v in message["headers"]]}
                await send(message)

            await self.app(scope, receive, relay)

    serve_in_window = welcome._serve_in_window

    def watched_serve(app, *a, **k):
        app.add_middleware(Watch)
        return serve_in_window(app, *a, **k)

    welcome._serve_in_window = watched_serve

    def check(name: str, ok, detail="") -> bool:
        results.append(bool(ok))
        print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail and not ok else ""), flush=True)
        return bool(ok)

    def js(expression: str, timeout: float = 20):
        box: dict = {}

        def ask() -> None:
            try:
                box["value"] = seen["app"]._window.evaluate_js(expression)
            except Exception as error:
                box["value"] = f"<<error: {error!r}>>"

        worker = threading.Thread(target=ask, daemon=True)
        worker.start()
        worker.join(timeout)
        return "<<no answer>>" if worker.is_alive() else box.get("value")

    def until(expression: str, seconds: float):
        deadline, value = time.time() + seconds, None
        while time.time() < deadline:
            value = js(expression)
            if value is True:
                return True
            time.sleep(0.5)
        return value

    def give_up(why: str) -> None:
        check(why, False, getattr(seen.get("app"), "error", "") or f"sent to the browser: {sent_to_browser}")
        print(f"== {results.count(True)} passed, {results.count(False)} failed", flush=True)
        os._exit(1)

    def walk() -> None:
        deadline = time.time() + 120
        while time.time() < deadline and not (seen.get("app") and seen["app"].opened):
            if sent_to_browser:
                give_up("a window opened")
            time.sleep(0.2)
        if not (seen.get("app") and seen["app"].opened):
            give_up("a window opened")
        check("a window opened", True)
        # The thread that opens it came to its end, the pet's page asked for its part (AppWindow._ready).
        check("the app finished opening", seen["app"]._settled.wait(60))
        try:
            deadline = time.time() + 60
            while time.time() < deadline and not served:
                time.sleep(0.3)
            check("the page in the window called the local API under its own policy", bool(served), served)
            title = seen["app"]._window.run_js("document.title")
            check("what the app tells the page runs under that policy", title == "Mibo", title)
            if sys.platform == "win32":
                # The app starts as the pet alone, its window out of sight and its page at rest, where it runs no
                # script: once the pet stands, the walk brings the window up as a press on the pet does.
                deadline = time.time() + 30
                while time.time() < deadline and seen["app"]._pet is not None and not getattr(
                        seen["app"], "_pet_hwnd", 0):
                    time.sleep(0.2)
                seen["app"].show()
                deadline = time.time() + 20
                while time.time() < deadline and seen["app"].hidden:
                    time.sleep(0.2)
                check("the pet opens the window",
                      not seen["app"].hidden and until("document.visibilityState === 'visible'", 20) is True)
            if "unsafe-eval" in str(js("1 + 1")):
                policy["widened"] = True
                # A new query makes this a real load; the same address would only move within the page.
                seen["app"]._window.load_url(seen["app"].page_url.replace("#", "?policy=widened#", 1))
                print("      (the bridge needs eval here: policy widened for this run)", flush=True)
                time.sleep(2)
            loaded = until("document.readyState === 'complete' && typeof window.paStart === 'object'"
                           " && typeof window.paSetup === 'object'", 60)
            check("the page loaded in the window and its own script ran", loaded is True, loaded)
            check("a new home opens on the start screen", until(f"{SHOWN}('{START}')", 30) is True)
            bar = "document.body.classList.contains('frameless') && !document.getElementById('window-controls').hidden"
            if sys.platform == "win32":
                # On Windows the window has no title bar: the page is the bar and holds its buttons.
                check("the window has no title bar and the page draws the bar",
                      seen["app"].frameless is True and until(bar, 20) is True, js(bar))
                js("document.getElementById('window-maximize').click()")
                check("Maximize in the page's bar maximizes the window",
                      until("document.body.classList.contains('maximized')", 20) is True and seen["app"].maximized)
                js("document.getElementById('window-maximize').click()")
                check("and Restore brings it back",
                      until("!document.body.classList.contains('maximized')", 20) is True and not seen["app"].maximized)
            else:
                check("elsewhere the window keeps the system's title bar",
                      seen["app"].frameless is False and js(bar) is False, js(bar))
            pressed = [until(step, 20) is True for step in connecting(model_url)]
            chat = until(f"{SHOWN}('{BOX}')", 90)
            check("the start screen connects the stand-in model and becomes the message box", all(pressed) and chat is True,
                  f"{pressed} " + str(js("document.querySelector('#chat-view .chat-empty')?.innerText")))
            js(f"{SET}('#chat-view .chat-input', 'hello')")
            js("document.querySelector('#chat-view .chat-composer').requestSubmit()")
            messages = "document.querySelector('#chat-view .chat-messages').innerText"
            answered = until(f"{messages}.includes({json.dumps(REPLY)})", 90)
            check("the character answers in the window", answered is True, js(f"{messages}.slice(-300)"))
            framed = until(FRAMED_PDF, 30)
            check("the window's own viewer draws a PDF's pages in a frame", framed is True, js(
                "(() => { const f = document.getElementById('smoke-pdf'); let at;"
                " try { at = f.contentWindow.location.href; } catch (e) { at = e.message; }"
                " return [navigator.pdfViewerEnabled, at, f.contentDocument?.documentElement?.outerHTML.slice(0, 300)]; })()"))
            js("document.getElementById('smoke-pdf')?.remove()")
            js("document.getElementById('side-settings').click()")
            check("Settings opens", until(f"{VISIBLE}('setup-view')", 20) is True)
            check("nothing was sent to the system browser", not sent_to_browser, sent_to_browser)
            if sys.platform == "linux":
                from qtpy.QtCore import Qt
                from qtpy.QtTest import QTest
                app, end = seen["app"], time.time() + 40
                view, sizes = app._window.native.webview, []
                for key in (Qt.Key.Key_Equal, Qt.Key.Key_Equal, Qt.Key.Key_Minus, Qt.Key.Key_0):
                    was, soon = app._zoom._size, time.time() + 10
                    # In front before each key: with no window manager here, nothing else gives it the keys back once
                    # the tray or the page's own frames took them.
                    app.show()
                    app._on_ui(lambda key=key: (view.window().activateWindow(), QTest.keyClick(
                        view.focusProxy() or view, key, Qt.KeyboardModifier.ControlModifier)))
                    while time.time() < soon and app._zoom._size == was:
                        time.sleep(0.1)
                    sizes.append(app._zoom._size)
                check("Ctrl and =, - or 0 change the page's size", sizes == [1.1, 1.25, 1.1, 1.0], sizes)
                while time.time() < end and not app.can_hide:
                    time.sleep(0.2)
                # What the title bar's own button does, on Qt's thread.
                app._window.destroy()
                while time.time() < end and not app.hidden:
                    time.sleep(0.2)
                # Else what comes meanwhile would count as read (chat.js).
                check("out of sight, its page knows that it is", until("document.hidden", 10) is True)
                check("closing leaves the app in the tray, and it opens again",
                      app.can_hide and app.hidden and app.show() and app.attended())
        except Exception as error:
            check("the walk ran to its end", False, repr(error))
        finally:
            seen["app"].close()

    def watchdog() -> None:
        time.sleep(LIMIT_S)
        give_up(f"finished within {LIMIT_S} seconds")

    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=walk, daemon=True).start()
    code = welcome.main([])
    check("mibo start returned 0 once the window closed", code == 0, code)
    failed = results.count(False)
    print(f"== {len(results) - failed} passed, {failed} failed", flush=True)
    return failed


if __name__ == "__main__":
    sys.exit(main())
