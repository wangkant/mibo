"""On macOS, what only the real window can show: a start at sign-in waits in the Dock with no window, a press on the
Dock's icon brings it up and closing puts it away again, the menu bar and the page's right-click menu have their items, a
press on a notification knows its chat, and a chat's last words are on disk after the system ends the app (Command-Q, a
log-out).

    python tools/mac_window_smoke.py

A process of its own starts `mibo start --background` on a scratch home with a stand-in model and ends as Command-Q ends
it, inside AppKit; this one then reads what it left. The exit status is the number of failed checks."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from package_smoke import _SCRUBBED_PREFIXES, FakeModel, LoopbackServer

LAST = "the last words before the end"
LIMIT_S = 180


def _say(name: str, ok, detail="") -> bool:
    print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail and not ok else ""), flush=True)
    return bool(ok)


def _until(check, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


def _on_main(work):
    """`work()` on the main thread, where AppKit's objects live."""
    from PyObjCTools import AppHelper
    done, box = threading.Event(), []

    def run() -> None:
        try:
            box.append(work())
        finally:
            done.set()
    AppHelper.callAfter(run)
    done.wait(20)
    return box[0] if box else None


# The key codes of an American keyboard (HIToolbox/Events.h).
CODES = {"=": 24, "-": 27, "0": 29}


def _pressed(menu, sign: str) -> bool:
    """Whether the menu bar takes Command and `sign`."""
    from AppKit import NSEvent, NSEventModifierFlagCommand, NSEventTypeKeyDown
    make = NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_
    return bool(menu.performKeyEquivalent_(make(NSEventTypeKeyDown, (0, 0), NSEventModifierFlagCommand, 0, 0, None, sign, sign, False, CODES[sign])))


def _gone_to(to: str) -> list:
    """Where a press on a notification told with `to` goes, and that macOS is told the app has taken it."""
    import UserNotifications as un
    from Foundation import NSDictionary

    from mibo.window import cocoa
    content, went = un.UNMutableNotificationContent.alloc().init(), []
    content.setUserInfo_(NSDictionary.dictionaryWithObject_forKey_(to, "to"))
    answers = cocoa._answer_class().alloc().init()
    answers.opened = went.append
    pressed = SimpleNamespace(notification=lambda: SimpleNamespace(request=lambda: SimpleNamespace(content=lambda: content)))
    answers.userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(None, pressed, lambda: went.append("taken"))
    return went


def _menu_left(uid: str) -> list[str]:
    """The names left of a menu WebKit would open over selected text."""
    from AppKit import NSMenu, NSMenuItem
    from webview.platforms.cocoa import BrowserView
    menu = NSMenu.alloc().init()
    for name in ("Copy", "LookUp", "Reload", "InspectElement"):
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(name, None, "")
        item.setIdentifier_(f"WKMenuItemIdentifier{name}")
        menu.addItem_(item)
    BrowserView.instances[uid].webview.willOpenMenu_withEvent_(menu, None)
    return [str(item.title()) for item in menu.itemArray()]


def child(home: Path) -> int:
    for name in [k for k in os.environ if k.startswith(_SCRUBBED_PREFIXES)]:
        del os.environ[name]
    import scratchhome
    os.environ.update(scratchhome.make(home))
    os.environ["AGENT_LANG"] = "en"
    model = LoopbackServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()

    import httpx

    from mibo.app import welcome
    from mibo.store.appfiles import TOKEN_HEADER
    from mibo.window import app as appwindow

    seen: dict = {}

    class Watched(appwindow.AppWindow):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            seen["app"] = self

    welcome.appwindow.AppWindow = Watched

    def walk() -> None:
        from AppKit import NSApplication
        if not _say("a window opened", _until(lambda: seen.get("app") and seen["app"].opened, 90),
                    getattr(seen.get("app"), "error", "")):
            os._exit(1)
        app = seen["app"]
        system, native = NSApplication.sharedApplication(), app._window.native
        _say("a start at sign-in waits in the Dock with no window", app.hidden and not _on_main(native.isVisible))
        # What AppKit asks the delegate when the Dock's icon is pressed.
        _on_main(lambda: system.delegate().applicationShouldHandleReopen_hasVisibleWindows_(system, False))
        _say("a press on the Dock's icon opens the window", _until(lambda: _on_main(native.isVisible), 20) and app.attended())
        _on_main(lambda: native.performClose_(None))
        _say("closing it leaves the app in the Dock", _until(lambda: not _on_main(native.isVisible), 20) and app.hidden)
        # Else what comes meanwhile would count as read (chat.js).
        _say("and its page knows that it is out of sight", _until(lambda: app._window.run_js("document.hidden") is True, 20))
        bar = _on_main(lambda: [str(item.submenu().title()) for item in system.mainMenu().itemArray()])
        _say("the menu bar has its menus", bar == ["Mibo", "File", "Edit", "View", "Window"], bar)
        sizes = [_on_main(lambda sign=sign: _pressed(system.mainMenu(), sign)) and app._zoom._size for sign in "==-0"]
        _say("Command and =, - or 0 change the page's size", sizes == [1.1, 1.25, 1.1, 1.0], sizes)
        went = _on_main(lambda: [_gone_to(to) for to in ("chat/a1", "")])
        _say("a press on a notification goes to its chat", went == [["chat/a1", "taken"], ["", "taken"]], went)
        left = _on_main(lambda: _menu_left(app._window.uid))
        _say("the right-click menu keeps its items for text", left == ["Copy", "LookUp"], left)
        base, _, token = app.url.partition("/#token=")
        page = httpx.Client(base_url=base, headers={TOKEN_HEADER: token}, timeout=60, trust_env=False)
        page.post("/api/config", json={"provider": "other", "apiKey": "fake-local-key", "model": "fake-model", "lang": "en",
                                       "baseUrl": f"http://127.0.0.1:{model.server_address[1]}/v1"}).raise_for_status()
        # The second falls within the seconds recent.json is not written again (agent._RECENT_FLUSH_S).
        for text in ("hello", LAST):
            page.post("/api/chat", json={"text": text}).raise_for_status()
        print("      ending as Command-Q does", flush=True)
        _on_main(lambda: system.terminate_(None))

    threading.Thread(target=walk, daemon=True).start()
    return welcome.main(["--background"])


def main() -> int:
    if sys.argv[1:2] == ["--child"]:
        return child(Path(sys.argv[2]))
    home = Path(tempfile.mkdtemp(prefix="mibo-mac-window-")).resolve()
    try:
        done = subprocess.run([sys.executable, __file__, "--child", str(home)], capture_output=True, text=True,
                              encoding="utf-8", timeout=LIMIT_S)
        said, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as late:
        said, code = str(late.stdout or "") + str(late.stderr or ""), "no end"
    print(said, flush=True)
    recent = home / "runtime" / "recent.json"
    kept = recent.read_text(encoding="utf-8") if recent.is_file() else ""
    checks = [said.count("ok    ") == 9, _say("the app ended by itself", code == 0, code),
              _say("the last words are on disk", LAST in kept, json.dumps(sorted(p.name for p in home.glob("runtime/*"))))]
    return checks.count(False)


if __name__ == "__main__":
    sys.exit(main())
