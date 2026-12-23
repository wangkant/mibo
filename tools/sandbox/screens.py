"""The screens suite: what only a real window shows of the app's page and a site beside it, with the runner's own keys and
pointer. The keyboard after an address and F6, a page that did not open, menus and dialogs over the site, the strip over
it, a reply as it is written, a question a step waits on, a list of Settings opened by a key, the control left with
Alt+Tab, a dialog pressed over the title bar of the smallest window; then a second start on the same home, for the page's
size kept from the first, the figure looking over the window's edge and the question in the small chat beside it.

    python tools/sandbox/screens.py --out <folder>

Windows only: the site beside the chat is a WebView2 of its own over the page, which no headless browser has.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from _suite import REPO, Suite, Window, scratch_home, scrub_env, stand_in_model
from package_smoke import FakeModel
from pet import Desk, wait_for

SITE_PORT = 59471
CTRL, SHIFT, ALT, TAB, ENTER, ESCAPE, F6, PLUS = 0x11, 0x10, 0x12, 0x09, 0x0D, 0x1B, 0x75, 0xBB
# A run of the character's in the page, as window/paneop.py tells one; `card`: its question waits.
RUN = {"task": "t", "step": 1, "note": "", "held": "", "end": "", "why": "", "wait": None, "card": None,
       "steps": [{"note": "打开网页", "text": "打开网页", "state": "done"},
                 {"note": "填写表单", "text": "点击“发送”", "state": "doing"}]}


PIECES = ("When the tide falls, ", "water stays between the rocks ", "and holds anemones and crabs.", "\n\n- **Warmth**: highest at noon.",
          "\n- **Salt**: lower after rain.", "\n\nThe pools fill again within six hours.")


class Model(FakeModel):
    """“OK” to all; asked about the tide, its words one after another; asked to rewrite the notes, the steps that ask."""
    notes = Path()

    def do_POST(self) -> None:
        sent = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        messages = sent.get("messages") or []
        said = str(next((m.get("content") for m in reversed(messages) if m.get("role") == "user"), ""))
        steps = sum(m.get("role") == "tool" for m in messages[max((n for n, m in enumerate(messages) if m.get("role") == "user"), default=0):])
        call = {}
        if "rewrite the notes" in said and sent.get("tools") and steps < 2:
            name = ("read_file", "write_file")[steps]
            args = {"path": "notes.txt", "folder": str(self.notes), **({"content": "new\n"} if steps else {})}
            call = {"id": f"c{steps}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        told = PIECES if "the tide do" in said and "rewrite" not in said and sent.get("stream") else ("OK.",)
        if not sent.get("stream"):
            self._send({"choices": [{"index": 0, "finish_reason": "tool_calls" if call else "stop", "message": {
                "role": "assistant", "content": None if call else "".join(told), **({"tool_calls": [call]} if call else {})}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(delta: dict, end: str | None = None) -> None:
            self.wfile.write(b"data: " + json.dumps({"object": "chat.completion.chunk", "choices": [
                {"index": 0, "delta": delta, "finish_reason": end}]}).encode() + b"\n\n")
            self.wfile.flush()
        if call:
            event({"role": "assistant", "tool_calls": [{"index": 0, **call}]})
        else:
            for piece in told:
                event({"content": piece})
                time.sleep(0.7 if len(told) > 1 else 0)
        event({}, "tool_calls" if call else "stop")
        self.wfile.write(b"data: [DONE]\n\n")


def notes_in(home: Path) -> None:
    """A model that calls tools, and a file whose old words nothing keeps: rewriting it is asked about with two buttons."""
    import os

    import scratchhome

    from mibo.model import abilities
    from mibo.model.endpoints import chat_completions_url
    from mibo.shell import checkpoint, grants, run
    checkpoint.KEEP_MAX = 1
    # The runner is an administrator, for whom nothing is written; here only the question is seen, and declined.
    run.elevated = lambda: False
    Model.notes = scratchhome.pc_of(home) / "Documents"
    (Model.notes / "notes.txt").write_text("old\n", encoding="utf-8")
    grants.Grants(home / "runtime" / "desktop", home).add(str(Model.notes))
    url = chat_completions_url(os.environ["LLM_BASE_URL"])
    (home / "runtime" / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(url, "fake-model"): {
        "url": url, "model": "fake-model", "at": time.time(), "tools": "yes", "pictures": "no", "json": "yes", "thinking": "no", "context": 0,
        "quirks": []}}}), encoding="utf-8")


class Hand:
    """The runner's keys and pointer on the app's window."""

    def __init__(self, w: Window, desk: Desk) -> None:
        self.w, self.desk = w, desk
        self.form = w.app._window.native

    def ui(self, act) -> None:
        from System import Func, Type
        self.form.Invoke(Func[Type](lambda: act() and None))

    def chord(self, *codes: int) -> None:
        for code in codes:
            self.desk.u.keybd_event(code, 0, 0, 0)
            time.sleep(0.03)
        for code in reversed(codes):
            self.desk.u.keybd_event(code, 0, 2, 0)
            time.sleep(0.03)
        time.sleep(0.1)

    def write(self, text: str) -> None:
        for char in text:
            found = self.desk.u.VkKeyScanW(ord(char))
            self.chord(*([SHIFT] if found >> 8 & 1 else []), found & 0xFF)

    def at(self, selector: str) -> tuple[int, int]:
        """The middle of an element of the app's page, on the screen."""
        x, y = self.w.js(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                         " return [(r.left + r.width / 2) * devicePixelRatio, (r.top + r.height / 2) * devicePixelRatio]; })()")
        box: dict = {}

        def read() -> None:
            from System.Drawing import Point
            point = self.form.browser.webview.PointToScreen(Point(round(x), round(y)))
            box["at"] = (point.X, point.Y)
        self.ui(read)
        return box["at"]

    def click(self, selector: str) -> None:
        self.desk.click(self.at(selector))
        time.sleep(0.3)

    def size(self, wide: int, high: int) -> None:
        def give() -> None:
            from System.Drawing import Point, Size
            self.form.Size = Size(round(wide * self.form._scale), round(high * self.form._scale))
            self.form.Location = Point(200, 120)
        self.ui(give)
        time.sleep(1.2)

    def site(self, expression: str):
        """An expression's value in the site's own page."""
        try:
            answer = self.w.app._browser.cdp("Runtime.evaluate", {"expression": expression, "returnByValue": True}, timeout=8)
            return (answer.get("result") or {}).get("value")
        except RuntimeError as error:
            return f"<<{error}>>"

    def focus(self) -> str:
        """What has the keyboard in the app's page."""
        return self.w.js("(() => { const n = document.activeElement; return document.hasFocus() ? n.className || n.id || n.tagName : ''; })()")


def traced(suite: Suite) -> None:
    """The log says what the engine tells of each page's load, in order."""
    from mibo.window import browser

    def heard(name: str):
        real = getattr(browser.Pane, name)

        def told(self, sender, args) -> None:
            real(self, sender, args)
            facts = [f"{fact}={getattr(args, fact)}" for fact in ("NavigationId", "Uri", "IsUserInitiated", "IsSuccess", "HttpStatusCode",
                                                                  "WebErrorStatus") if hasattr(args, fact)]
            suite.log("  engine:", name, *facts, "failed:", self._tab_of(sender).failed)
        return told
    for name in ("_starting", "_completed"):
        setattr(browser.Pane, name, heard(name))


def seen(hand: Hand, seconds: float, step: float = 0.05) -> list:
    """The window's pictures over `seconds`, each that differs from the one before."""
    from PIL import ImageChops, ImageGrab
    box = hand.desk.rect(hand.form.Handle.ToInt64())
    kept: list = []
    began = time.time()
    while time.time() - began < seconds:
        now = ImageGrab.grab(box).convert("RGB")
        if not kept or ImageChops.difference(kept[-1], now).point(lambda v: 255 if v > 24 else 0).getbbox():
            kept.append(now)
        time.sleep(step)
    return kept


def first(w: Window, suite: Suite, desk: Desk) -> None:
    hand = Hand(w, desk)
    site = f"http://127.0.0.1:{SITE_PORT}"
    w.app.show()
    wait_for(w.app._shown, 10)
    hand.size(1440, 900)
    suite.check("window", "the message box is there", w.until("!!document.querySelector('.chat-input')?.getClientRects().length", 30) is True)
    hand.click(".chat-input:not([hidden])")
    suite.shot("home")

    # ---- the keyboard of a page opened by its address, and F6
    w.app.open_link(f"{site}/search.html")
    w.until("!document.querySelector('.browse')?.hidden", 20)
    time.sleep(4)
    suite.shot("site-beside")
    site_keys = "window.__k = []; addEventListener('keydown', (e) => __k.push(e.key), true); true"
    hand.click(".browse-field")
    suite.check("keyboard", "a press on the address gives it the keyboard", "browse-address" in str(hand.focus()), hand.focus())
    hand.write(f"127.0.0.1:{SITE_PORT}/messages.html")
    time.sleep(0.6)
    suite.shot("address-typed")
    hand.chord(ENTER)
    wait_for(lambda: "messages" in str(hand.site("location.pathname")), 10)
    time.sleep(1.5)
    suite.shot("address-entered")
    hand.site(site_keys)
    hand.write("a")
    suite.check("keyboard", "after Enter the page opened has the keyboard", hand.site("document.hasFocus() && __k.includes('a')") is True,
                {"site": hand.site("[document.hasFocus(), __k]"), "app": hand.focus()})
    hand.chord(F6)
    time.sleep(0.5)
    suite.check("keyboard", "F6 goes from the page to the app", bool(hand.focus()), {"app": hand.focus(), "site": hand.site("document.hasFocus()")})
    suite.shot("f6-app")
    hand.chord(F6)
    time.sleep(0.5)
    hand.site("__k.length = 0")
    hand.write("b")
    suite.check("keyboard", "F6 goes back to the page", hand.site("__k.includes('b')") is True, {"app": hand.focus(), "site": hand.site("__k")})

    # ---- a new tab, and a page that did not open
    hand.chord(CTRL, 0x54)
    time.sleep(1.5)
    suite.check("new tab", "Ctrl+T in the page opens a tab of the app's own, its address ready to type",
                w.js("!!document.querySelector('.browse-own')?.getClientRects().length") is True and "browse-address" in str(hand.focus()), hand.focus())
    suite.shot("new-tab")
    # Refused at once, closed without a word, and a port the engine never opens.
    for n, address in enumerate(("127.0.0.1:59999/nothing", f"https://127.0.0.1:{SITE_PORT}/", "127.0.0.1:9/nothing")):
        if n:
            hand.click(".browse-field")
        hand.write(address)
        time.sleep(0.4)
        hand.chord(ENTER)
        for at, picture in enumerate(seen(hand, 5)[:8]):
            picture.save(suite.out / f"failed-{n}-frame-{at:02d}.png")
        suite.check("failed page", f"{address}: the app says it over the page",
                    w.js("!!document.querySelector('.browse-failed')?.getClientRects().length") is True)
        suite.check("failed page", f"{address}: Reload has the keyboard", w.js("!!document.activeElement?.closest('.browse-own')") is True,
                    hand.focus())
        suite.shot(f"failed-page-{n}")
    w.app._browser.do("reopen")
    hand.chord(CTRL, 0x57)
    time.sleep(1.5)

    # ---- menus and dialogs over the site
    w.app.open_link(f"{site}/messages.html")
    time.sleep(3)
    hand.click("#side-agent-new")
    time.sleep(0.8)
    suite.shot("dialog-over-site")
    middle = hand.at("#agent-form")
    host = hand.form.Handle.ToInt64()
    suite.check("over the site", "the dialog lies over the site", desk.under(*middle) == host and w.js("document.querySelector('#agent-form').open") is True)
    hand.click("#agent-name")
    hand.write("Reviewer")
    suite.check("over the site", "the dialog takes the keys", w.js("document.querySelector('#agent-name').value") == "Reviewer",
                w.js("document.querySelector('#agent-name').value"))
    hand.chord(ESCAPE)
    time.sleep(0.5)
    hand.click(".mb-pill")
    time.sleep(0.8)
    suite.shot("model-menu-over-site")
    hand.chord(ESCAPE)
    hand.click(".browse-more")
    time.sleep(0.8)
    suite.shot("page-menu")
    hand.chord(ESCAPE)
    time.sleep(0.4)
    suite.check("over the site", "what is closed gives the site its place back",
                w.js("!document.querySelector('dialog[open], .browse-over:not([hidden]):not(.browse-own)')") is True)

    # ---- the strip over the page, with the character on it (none is on the desktop in this start)
    w.js(f"paBrowse({json.dumps({'operating': RUN}, ensure_ascii=False)})")
    time.sleep(1.2)
    suite.shot("strip-working")
    asked = {**RUN, "steps": [RUN["steps"][0], {**RUN["steps"][1], "state": "waiting"}], "card": {"id": "x", "kind": "order"}}
    w.js(f"paBrowse({json.dumps({'operating': asked}, ensure_ascii=False)})")
    time.sleep(1.2)
    suite.shot("strip-asks")
    hand.size(1200, 820)
    suite.shot("strip-asks-1200")
    hand.size(900, 760)
    suite.shot("strip-asks-900")
    hand.size(400, 560)
    suite.shot("strip-asks-400")
    w.js("paBrowse({ operating: null })")
    hand.size(1440, 900)
    w.app._browser.do("close")
    time.sleep(1.5)

    # ---- a reply as it is written, and a question a step waits on
    says = "(document.querySelector('.line.typing > .say')?.textContent || '')"
    hand.click(".chat:not([hidden]) .chat-input")
    hand.write("What does the tide do?")
    hand.chord(ENTER)
    partly = w.until(f"{says}.includes('anemones') && !{says}.includes('six hours')", 20)
    suite.shot("reply-as-written")
    suite.check("reply", "its words stand in the thread before it is whole", partly is True, w.js(says))
    w.until("!document.querySelector('.line.typing')", 20)
    hand.write("rewrite the notes")
    hand.chord(ENTER)
    asked = w.until("!!document.querySelector('.asking .ask-buttons .pa-btn-primary')?.getClientRects().length", 30)
    time.sleep(1)
    suite.shot("question")
    suite.check("question", "it stands at the box with its two buttons", asked is True, w.js("document.querySelector('.chat-messages').innerText.slice(-400)"))
    if asked is True:
        w.app.open_link(f"{site}/messages.html")
        time.sleep(4)
        suite.shot("question-beside")
        hand.size(400, 560)
        suite.shot("question-400")
        hand.click("#side-toggle")
        time.sleep(0.8)
        suite.shot("sidebar-over-the-site")
        suite.check("over the site", "the sidebar of the smallest window lies over it",
                    desk.under(*hand.at("#side-main")) == host and w.js("document.body.classList.contains('side-open')") is True)
        hand.chord(ESCAPE)
        hand.size(1440, 900)
        w.app._browser.do("close")
        time.sleep(1.5)
        hand.click(".asking .ask-buttons .pa-btn-ghost")
        w.until("!document.querySelector('.asking')", 20)
        time.sleep(1)
        suite.check("question", "declined by its button, the file is as it was", (Model.notes / "notes.txt").read_text(encoding="utf-8") == "old\n")
        suite.shot("question-declined")

    # ---- a list that saves at once is opened by a key, not changed
    hand.click("#side-settings")
    w.until("!!document.querySelector('.setup-nav-item[data-part=privacy]')", 10)
    suite.shot("settings")
    hand.click(".setup-nav-item[data-part=privacy]")
    time.sleep(1)
    suite.shot("settings-privacy")
    pick = "[...document.querySelectorAll('.setup-section-privacy select')].find((n) => n.getClientRects().length)"
    chosen = w.js(f"(() => {{ const s = {pick}; s.scrollIntoView({{ block: 'center' }}); s.focus(); return s.value; }})()")
    hand.chord(0x28)
    time.sleep(0.8)
    suite.shot("settings-list")
    suite.check("settings", "an arrow key opens the list and changes nothing", w.js(f"{pick}.value") == chosen and w.js(f"{pick}.matches(':open')") is not False,
                [chosen, w.js(f"{pick}.value"), w.js(f"{pick}.matches(':open')")])
    hand.chord(ESCAPE)
    time.sleep(0.4)
    suite.check("settings", "Escape closes it with the keyboard still on it", w.js(f"document.activeElement === {pick} && {pick}.value === {json.dumps(chosen)}") is True)
    hand.click("#side-settings")
    time.sleep(1)

    # ---- the control left with the window has the keyboard when the window is back
    other = subprocess.Popen([sys.executable, "-c", "import tkinter as t; r = t.Tk(); r.title('other'); r.geometry('240x200+1660+300');"
                              " r.after(200, r.focus_force); r.mainloop()"])
    try:
        hand.click(".chat-input")
        hand.write("ab")
        time.sleep(0.3)
        wait_for(lambda: desk.u.FindWindowW(None, "other"), 10)
        time.sleep(1)
        there = desk.u.FindWindowW(None, "other")
        x0, y0, x1, y1 = desk.rect(there)
        desk.click(((x0 + x1) // 2, (y0 + y1) // 2))
        time.sleep(0.8)
        suite.shot("window-behind")
        suite.check("alt tab", "the other program has the keyboard", desk.front() == there, desk.front())
        hand.chord(ALT, TAB)
        time.sleep(1.2)
        hand.write("c")
        time.sleep(0.3)
        value = w.js("[...document.querySelectorAll('.chat-input')].find((n) => n.getClientRects().length).value")
        suite.check("alt tab", "back from it, what is typed goes on in the message box", value == "abc", {"box": value, "app": hand.focus()})
    finally:
        other.kill()
        time.sleep(0.5)
        w.app.show()
        hand.click(".chat-input")
    w.js("(() => { const i = document.querySelector('.chat-input'); i.value = ''; i.dispatchEvent(new Event('input')); })()")

    # ---- a dialog over the title bar of the smallest window
    hand.size(400, 560)
    suite.shot("smallest")
    hand.click("#side-toggle")
    time.sleep(0.6)
    suite.shot("smallest-sidebar")
    hand.click("#side-agent-new")
    time.sleep(0.8)
    suite.shot("smallest-dialog")
    was = desk.rect(host)
    top = w.js("(() => { const r = document.querySelector('.agent-form-title').getBoundingClientRect(); return r.top; })()")
    x, y = hand.at(".agent-form-title")
    desk.drag((x, y), (x + 60, y + 40), 300)
    suite.check("small window", "a drag on the dialog's title does not move the window", desk.rect(host) == was, {"title at": top, "was": was, "now": desk.rect(host)})
    hand.chord(ESCAPE)
    hand.size(1200, 820)

    # ---- the page's size, for the second start
    hand.click(".chat-input")
    before = w.js("innerWidth")
    for _ in range(2):
        hand.chord(CTRL, PLUS)
        time.sleep(0.4)
    larger = w.js("innerWidth")
    suite.check("page size", "Ctrl and + make the page larger", larger < before, {"before": before, "after": larger})
    w.js("location.reload()")
    time.sleep(4)
    suite.check("page size", "it stays through a reload of the page", w.js("innerWidth") == larger, w.js("innerWidth"))
    suite.shot("page-larger")
    w.app._browser.do("close")
    time.sleep(1)


def second(w: Window, suite: Suite, desk: Desk) -> None:
    from mibo.window import petoff
    hand = Hand(w, desk)
    file = w.home / "runtime" / "desktop" / "window.json"
    kept = json.loads(file.read_text(encoding="utf-8"))["zoom"] if file.exists() else 0
    w.app.show()
    wait_for(w.app._shown, 10)
    time.sleep(3)
    hand.size(1200, 820)
    ratio = w.js("innerWidth")
    suite.check("page size", "the next start has the page at that size", kept > 1 and ratio < 1100, {"kept": kept, "wide": ratio})
    suite.shot("again-larger")
    hand.click(".chat-input")
    hand.chord(CTRL, 0x30)
    time.sleep(0.6)
    suite.check("page size", "Ctrl 0 brings 100 % back", w.js("innerWidth") > ratio, w.js("innerWidth"))

    # ---- the figure over the window's edge, wide and at the smallest, and over the title of an agent's chat
    petoff.turn(w.app, True)
    wait_for(lambda: w.app._attached, 10)
    time.sleep(3)
    suite.shot("figure-peeks")
    x0, y0, x1, _ = desk.rect(w.app._pet_hwnd)
    suite.check("figure", "turned on with the window open, its head takes the pointer over the window's edge",
                any(desk.under(x, y0 + 40) == w.app._pet_hwnd for x in range(x0, x1, 8)), [x0, y0, x1])
    hand.click("#side-agent-new")
    time.sleep(0.6)
    hand.write("Reviewer of the weekly report")
    hand.chord(TAB)
    hand.write("Read it.")
    hand.click("#agent-form button[type=submit]")
    time.sleep(1.5)
    w.js("document.querySelector('.side-agent .side-chat-open').click()")
    time.sleep(1)
    hand.click(".chat:not([hidden]) .chat-input")
    hand.write("hello")
    hand.chord(ENTER)
    time.sleep(5)
    suite.shot("figure-over-an-agents-title")
    hand.size(560, 760)
    time.sleep(1.5)
    suite.shot("figure-560")
    hand.size(400, 560)
    time.sleep(1.5)
    suite.shot("figure-400")
    hand.size(1440, 900)
    w.app.open_link(f"http://127.0.0.1:{SITE_PORT}/messages.html")
    time.sleep(4)
    w.js(f"paBrowse({json.dumps({'operating': RUN}, ensure_ascii=False)})")
    time.sleep(1.5)
    suite.shot("figure-out-strip-alone")
    suite.check("figure", "out on the desktop, it does not stand on the strip too",
                w.js("document.querySelector('.browse-stand').hidden") is True)
    w.js("paBrowse({ operating: null })")
    w.app._browser.do("close")
    time.sleep(1)

    # ---- a question of the main chat, with the app window away: the figure says it waits, the small chat asks it
    hand.click("#side-main")
    time.sleep(1)
    hand.click(".chat:not([hidden]) .chat-input")
    hand.write("rewrite the notes")
    hand.chord(ENTER)
    w.until("!!document.querySelector('.asking .ask-buttons .pa-btn-primary')?.getClientRects().length", 30)
    suite.shot("question-with-figure")
    w.app._go_out("hide")
    time.sleep(4)
    suite.shot("figure-says-it-waits")
    w.app._pet.evaluate_js("document.querySelector('.line-open').click()")
    wait_for(lambda: w.app._compact is not None and w.app._compact.out, 6)
    time.sleep(3)
    suite.shot("question-in-the-small-chat")
    suite.check("figure", "a question waiting is asked in the small chat with its two buttons",
                w.js("document.querySelectorAll('.asking .ask-buttons button').length", window=w.app._compact.window) == 2)
    w.js("document.querySelector('.asking .ask-buttons .pa-btn-ghost')?.click(); true", window=w.app._compact.window)
    time.sleep(3)
    suite.shot("question-over")


def main() -> int:
    def extra(parser) -> None:
        parser.add_argument("--again", type=Path, help="the home of the first start: the second start alone")
    suite = Suite("screens", __doc__.split("\n\n")[0], extra=extra)
    if sys.platform != "win32":
        suite.not_built("screens", "the site beside the chat is a WebView2 of its own (Windows)")
        return suite.finish()
    again = suite.args.again
    scrub_env()
    from mibo.store.appfiles import save_app_settings
    if again:
        import os

        import scratchhome
        os.environ.update(scratchhome.make(again, key="fake-local-key", LLM_BASE_URL=stand_in_model(Model), LLM_MODEL="fake-model", AGENT_LANG="zh"))
        notes_in(again)
        suite.name = "screens, started again"
        Window(suite, again).run(lambda w: second(w, suite, Desk()))
        return suite.finish()
    home = scratch_home(stand_in_model(Model), lang="zh")
    save_app_settings(home / "runtime" / "desktop", toured=True, pet_shown=False)
    notes_in(home)
    traced(suite)
    server = subprocess.Popen([sys.executable, str(REPO / "tools" / "opsite" / "serve.py"), str(SITE_PORT), str(suite.out / "site.log")])
    try:
        Window(suite, home).run(lambda w: first(w, suite, Desk()))
        code = subprocess.call([sys.executable, __file__, "--out", str(suite.out / "again"), "--again", str(home)])
        suite.check("page size", "the second start ran", code == 0, code)
    finally:
        server.terminate()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
