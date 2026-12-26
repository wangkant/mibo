"""The shortcut for the small chat on a Mac, with real keys: python tools/mac_summon_check.py [--out DIR]

On a hosted runner alone (.github/workflows/window.yml), as pill_check.py on Windows. The app opens on a scratch home,
another program stands in front, and the keys bring the chat up over it without bringing the app to the front: how long
from the press until the cursor is in the message box, that a press adds the copied text, that the same keys and Esc
give the keyboard back, and that keys another program or macOS itself has stay their own.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from package_smoke import _SCRUBBED_PREFIXES, FakeModel, LoopbackServer

# From the keys to the cursor in the box, with the app at rest, in ms.
LIMIT_MS = 300
PRESSES = 12
# A hosted Mac stands still for a moment now and then, at any of the presses: one of them may be late.
LATE = 1
# What the page notes: when its box has the cursor, looked for at each frame from the moment it is shown or has the focus.
WATCH = """window.came = []; document.querySelector('.chat-input').value = '';
(() => {
  const look = () => {
    const since = Date.now();
    (function step() {
      if (document.hasFocus() && document.activeElement.matches('.chat-input')) came.push(Date.now());
      else if (Date.now() - since < 2000) requestAnimationFrame(step);
    })();
  };
  addEventListener('focus', look);
  document.addEventListener('visibilitychange', () => document.hidden || look());
})(); true"""
LIMIT_S = 240
CHECKS = 19
# The key codes of an American keyboard (HIToolbox/Events.h), and the flags of the keys held (CGEventTypes.h).
CODES = {"Ctrl": 59, "Shift": 56, "Cmd": 55, "Space": 49, "Esc": 53, "M": 46, "H": 4, "X": 7, "V": 9, "A": 0}
FLAGS = {"Ctrl": 1 << 18, "Alt": 1 << 19, "Shift": 1 << 17, "Cmd": 1 << 20}
# The other program: one window with a box to type in, whose text it keeps in a file.
OTHER = """
import sys
from AppKit import NSApplication, NSBackingStoreBuffered, NSTextView, NSWindow
from Foundation import NSTimer
app = NSApplication.sharedApplication(); app.setActivationPolicy_(0)
window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((120, 240), (640, 420)), 7, NSBackingStoreBuffered, False)
window.setTitle_("Harbour log")
box = NSTextView.alloc().initWithFrame_(((0, 0), (640, 420))); window.setContentView_(box)
window.makeKeyAndOrderFront_(None); window.makeFirstResponder_(box); app.activateIgnoringOtherApps_(True)
def keep(timer):
    open(sys.argv[1], "w", encoding="utf-8").write(str(box.string()))
NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.06, True, keep)
app.run()
"""
# Presses the keys whose codes and flags a line on its stdin names, each held until the last is let go as a hand does,
# and says when the last went down.
KEYBOARD = """
import json, sys, time, Quartz
source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
def post(code, down, flags):
    event = Quartz.CGEventCreateKeyboardEvent(source, code, down)
    Quartz.CGEventSetFlags(event, flags)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
    time.sleep(0.01)
for line in sys.stdin:
    *held, (code, own) = json.loads(line)
    flags = 0
    for one, flag in held:
        flags |= flag
        post(one, True, flags)
    print(time.time(), flush=True)
    post(code, True, flags)
    post(code, False, flags)
    for one, flag in reversed(held):
        flags &= ~flag
        post(one, False, flags)
"""
HOLDER = """
import sys, time
from AppKit import NSApplication
from mibo.window import macchat
NSApplication.sharedApplication()
print(repr(macchat.HotKey(None, print).take(("Ctrl", "Shift"), "M")), flush=True); time.sleep(600)
"""


def _say(name: str, ok, detail="") -> bool:
    print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail != "" else ""), flush=True)
    return bool(ok)


def _until(ready, seconds: float = 10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := ready():
            return value
        time.sleep(0.02)
    return None


def _keyboard(name: str):
    """The keyboard's layout chosen, as from the menu bar (HIToolbox/TextInputSources.h), and what chooses the one before
    again; on the main thread."""
    import ctypes

    import objc
    from Foundation import NSDictionary

    from mibo.window import macchat
    carbon, at = macchat._carbon(), ctypes.c_void_p
    carbon.TISCreateInputSourceList.argtypes, carbon.TISCreateInputSourceList.restype = [at, ctypes.c_bool], at
    carbon.TISEnableInputSource.argtypes = carbon.TISSelectInputSource.argtypes = [at]
    before = carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource()
    wanted = NSDictionary.dictionaryWithObject_forKey_(f"com.apple.keylayout.{name}", "TISPropertyInputSourceID")
    found = carbon.TISCreateInputSourceList(objc.pyobjc_id(wanted), True)
    source = objc.pyobjc_id(objc.objc_object(c_void_p=found)[0])
    said = carbon.TISEnableInputSource(source), carbon.TISSelectInputSource(source)
    return said, lambda: carbon.TISSelectInputSource(before)


def child(home: Path, out: Path) -> int:
    for name in [k for k in os.environ if k.startswith(_SCRUBBED_PREFIXES)]:
        del os.environ[name]
    import scratchhome
    os.environ.update(scratchhome.make(home))
    os.environ["AGENT_LANG"] = "en"
    model = LoopbackServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()

    from mibo.app import welcome
    from mibo.window import app as appwindow

    seen: dict = {}

    class Watched(appwindow.AppWindow):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            seen["app"] = self

    welcome.appwindow.AppWindow = Watched

    def walk() -> None:
        try:
            _walk(seen, out, f"http://127.0.0.1:{model.server_address[1]}/v1")
        except Exception as error:
            import traceback
            _say("the walk ran to its end", False, f"{error!r}\n{traceback.format_exc()}")
        seen["app"].close()

    threading.Thread(target=walk, daemon=True).start()
    return welcome.main([])


def _walk(seen: dict, out: Path, model_url: str) -> None:
    import httpx
    from AppKit import NSApplication, NSPasteboard, NSRunningApplication, NSWorkspace

    from mibo.store.appfiles import TOKEN_HEADER
    from mibo.window.macchat import wait

    # A process of its own, as a keyboard is no part of the app.
    keyboard = subprocess.Popen([sys.executable, "-c", KEYBOARD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def press(*names: str) -> float:
        keyboard.stdin.write(json.dumps([(CODES[name], FLAGS.get(name, 0)) for name in names]) + "\n")
        keyboard.stdin.flush()
        return float(keyboard.stdout.readline())

    def front() -> int:
        return NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier()

    if not _say("a window opened", _until(lambda: seen.get("app") and seen["app"].opened, 90)):
        os._exit(1)
    app = seen["app"]
    app._settled.wait(60)
    base, _, token = app.url.partition("/#token=")
    page = httpx.Client(base_url=base, headers={TOKEN_HEADER: token}, timeout=60, trust_env=False)
    page.post("/api/config", json={"provider": "other", "apiKey": "fake-local-key", "model": "fake-model", "lang": "en",
                                   "baseUrl": model_url}).raise_for_status()
    _say("the keys are the app's", app.summon.held == "Ctrl+Shift+Space", app.summon.state())
    written = out / "typed.txt"
    other = subprocess.Popen([sys.executable, "-c", OTHER, str(written)])
    _until(written.exists, 30)
    NSRunningApplication.runningApplicationWithProcessIdentifier_(other.pid).activateWithOptions_(2)
    _until(lambda: front() == other.pid)
    time.sleep(1)
    press("H")
    _say("another program is in front and takes what is typed", _until(lambda: written.read_text(encoding="utf-8") == "h"),
         (front(), other.pid))
    board = NSPasteboard.generalPasteboard()
    board.clearContents()
    board.setString_forType_("Low tide at 06:12.", "public.utf8-plain-text")
    # The small chat is made a while after the start.
    _until(lambda: app._compact is not None and app._compact.window is not None, 60)
    time.sleep(3)
    chat = app._compact

    def js(script: str):
        answer, done = [], threading.Event()

        def heard(value, error) -> None:
            answer.append(value)
            done.set()

        wait(lambda: chat.panel.contentView().evaluateJavaScript_completionHandler_(script, heard))
        done.wait(10)
        return answer[0] if answer else None

    def up() -> bool:
        return chat.out and bool(wait(chat.panel.isKeyWindow))

    first = press("Ctrl", "Shift", "Space")
    _say("the keys bring the small chat up", _until(up), {"ms": round((time.time() - first) * 1000)})
    _say("the other program stays in front", front() == other.pid, front())
    time.sleep(1)
    subprocess.run(["screencapture", "-x", str(out / "mac-summoned.png")], check=False)
    box = "document.querySelector('.chat-input').value"
    offered = "JSON.stringify([...document.querySelectorAll('.plus-offer')].map((node) => node.textContent))"
    _say("the copied text is offered", _until(lambda: js(offered) == '["Copied text"]'), js(offered))
    js("document.querySelector('.plus-offer').click()")
    _say("a press adds it", _until(lambda: js(box) == "> Low tide at 06:12.\n\n"), js(box))
    press("Cmd", "V")
    _say("Command-V pastes", _until(lambda: (js(box) or "").endswith("\n\nLow tide at 06:12.")), js(box))
    chosen, back = wait(lambda: _keyboard("Russian"))
    time.sleep(0.5)
    press("Cmd", "A")
    press("Cmd", "V")
    _say("and on a Russian keyboard, over all that is chosen", _until(lambda: chosen == (0, 0) and js(box) == "Low tide at 06:12."), (chosen, js(box)))
    wait(back)
    time.sleep(0.5)
    js("document.querySelector('.chat-compose input[type=file]').click()")
    picker = _until(lambda: wait(NSApplication.sharedApplication().modalWindow), 10)
    time.sleep(1)
    subprocess.run(["screencapture", "-x", str(out / "mac-picker.png")], check=False)
    press("Esc")
    _say("the file picker opens over it, and closed leaves it where it was",
         picker and _until(lambda: not wait(NSApplication.sharedApplication().modalWindow) and up()))
    press("Ctrl", "Shift", "Space")
    _say("the same keys put it away", _until(lambda: not chat.out and not wait(chat.panel.isVisible)))
    time.sleep(0.3)
    press("X")
    _say("and the other program takes what is typed", _until(lambda: written.read_text(encoding="utf-8") == "hx"),
         written.read_text(encoding="utf-8"))
    press("Ctrl", "Shift", "Space")
    _until(up)
    time.sleep(0.5)
    press("Esc")
    gone = _until(lambda: not chat.out and not wait(chat.panel.isVisible))
    time.sleep(0.3)
    press("X")
    _say("Esc puts it away and gives the keyboard back", gone and _until(lambda: written.read_text(encoding="utf-8") == "hxx"),
         written.read_text(encoding="utf-8"))

    press("Ctrl", "Shift", "Space")
    _until(up)
    js(WATCH)
    took, typed = [], []
    for _ in range(PRESSES):
        press("Ctrl", "Shift", "Space")
        _until(lambda: not chat.out)
        time.sleep(1.5)
        at = press("Ctrl", "Shift", "Space")
        _until(up)
        press("H")
        time.sleep(0.8)
        came = [when for when in json.loads(js("JSON.stringify(came)") or "[]") if when >= at * 1000 - 1]
        took.append(round(came[0] - at * 1000) if came else None)
        typed.append(js(box))
    known = [ms for ms in took if ms is not None]
    said = {"ms": took, "median": statistics.median(known) if known else None}
    (out / "mac-times.json").write_text(json.dumps(said), encoding="utf-8")
    _say(f"the cursor is in the box within {LIMIT_MS} ms of the keys", len(known) == PRESSES and sum(ms > LIMIT_MS for ms in known) <= LATE, said)
    _say("a letter typed as it comes up is in the box", typed == ["h" * n for n in range(1, PRESSES + 1)], typed)
    press("Esc")

    def refused(keys: str) -> str:
        try:
            app.summon.change(keys)
        except ValueError as error:
            return str(error)
        return ""

    holder = subprocess.Popen([sys.executable, "-c", HOLDER], stdout=subprocess.PIPE, text=True,
                              cwd=Path(__file__).resolve().parents[1])
    holding = holder.stdout.readline().strip()
    why = refused("Ctrl+Shift+M")
    _say("keys another program has stay its own", holding == "''" and why == "summon_taken"
         and app.summon.held == "Ctrl+Shift+Space", (holding, why))
    holder.kill()
    holder.wait()
    _say("and macOS's own stay macOS's", refused("Cmd+Space") == "summon_taken")
    _say("once free they can be chosen, and bring it up",
         refused("Ctrl+Shift+M") == "" and press("Ctrl", "Shift", "M") and _until(up))
    js("document.querySelector('.compact-full').click()")
    _say("the app window comes up from it, in front", _until(lambda: not chat.out and front() == os.getpid()), front())
    other.kill()


def main() -> int:
    if sys.argv[1:2] == ["--child"]:
        return child(Path(sys.argv[2]), Path(sys.argv[3]))
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("it presses real keys: run it on a hosted runner")
    out = Path(sys.argv[2] if sys.argv[1:2] == ["--out"] else tempfile.mkdtemp(prefix="mibo-summon-out-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="mibo-summon-")).resolve()
    try:
        done = subprocess.run([sys.executable, __file__, "--child", str(home), str(out)], capture_output=True, text=True,
                              encoding="utf-8", timeout=LIMIT_S)
        said, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as late:
        said, code = f"{late.stdout or ''}{late.stderr or ''}", "no end"
    print(said, flush=True)
    passed = said.count("ok    ")
    return (CHECKS - passed) + (not _say("the app ended by itself", code == 0, code))


if __name__ == "__main__":
    sys.exit(main())
