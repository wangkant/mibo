"""A person who goes on using the computer beside the running app, with real windows and keys and a stand-in model and site (as
tools/whole_way.py): their browser brings back forty tabs as Mibo opens a page; a link they press opens in Mibo's window; they
write in it; they write the next message; they type on the pill and press Stop there; a second message waits; a task comes due
over their slides; their browser is one that tells nothing of its pages; the screen is locked; a button of their own page opens a
sign-in window or asks for a file just after Mibo's page came; their program fills the screen and no browser runs; the question of a
payment comes up under their resting mouse; they stop it before the browser is there.

    python tools/person_beside.py --browser edge --out <folder> [--only linked,stops]

Only on a hosted runner. Every line that begins with >> is a fact seen, whatever it means."""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pill_check
import whole_way
from replymodel import call, ref

SENDS = """<script>let n = 0; const box = document.querySelector('textarea');
box.addEventListener('input', () => fetch('/typed?who=' + new URLSearchParams(location.search).get('n'), {method:'POST', body: JSON.stringify([++n, box.value])}));
</script>"""
NOTE = whole_way.STYLE + "<title>我的草稿</title><h1>我的草稿</h1><textarea autofocus style='width:700px;height:300px'></textarea></main>" + SENDS
KEYS = """<script>let keys = ""; document.addEventListener("keydown", (e) => { if (e.target.tagName === "TEXTAREA") return; keys += e.key; fetch("/typed?who=keys", {method:"POST", body: JSON.stringify([Date.now(), keys])}); });</script>"""
SHOP = whole_way.HOURS.replace("</main></html>", "<h2>留言</h2><textarea aria-label='留言' style='width:460px;height:120px'></textarea></main>" + SENDS + KEYS)
MAIL = whole_way.STYLE + """<title>我的邮箱</title><button id=in style='width:600px;height:200px'>登录</button><p>
<button id=up style='width:600px;height:120px'>选择文件</button><input type=file id=f hidden></main><script>let keys = "";
document.addEventListener("keydown", (e) => { keys += e.key; fetch("/typed?who=under", {method: "POST", body: JSON.stringify([Date.now(), keys])}); });
up.onclick = () => f.click(); document.getElementById("in").onclick = () => window.open("/login", "login", "popup,width=520,height=420,left=700,top=300");</script>"""
TABS, SLOW = 40, 12
LETTERS = "abcdefghijklmnopqrstuvwxyz"


class Site(whole_way.Site):
    typed: ClassVar[dict[str, list]] = {}

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        if path == "/note":
            self._page(NOTE)
        elif path == "/shop":
            self._page(SHOP)
        elif path == "/mail":
            self._page(MAIL)
        elif path == "/login":
            self._page("<!doctype html><meta charset=utf-8><title>登录窗口</title><input autofocus>")
        elif path == "/mine":
            self._page(whole_way.STYLE + f"<title>我的标签 {query}</title><p>{query}</p>")
        else:
            super().do_GET()

    def do_POST(self) -> None:
        path, _, query = self.path.partition("?")
        if path != "/typed":
            super().do_POST()
            return
        got = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        who = query.partition("=")[2]
        self.typed[who] = max(self.typed.get(who, [0, ""]), got)
        self._page("")


class Planner(whole_way.Planner):
    site: ClassVar[str] = ""

    def plan(self, asked, results):
        last = results[-1] if results else ""
        whole_way.Planner.heard.append(last)
        if "computer is locked" in last:
            return "电脑已锁定，解锁后再继续。"
        wants = {"几点": self.quick, "细看": self.slow, "登记": self.fill, "整理": self.paper, "付定金": self.pays}
        return wants[max(wants, key=asked.rfind)](asked, results, last)

    def quick(self, asked, results, last):
        if not results or (len(results) == 1 and "open the page again" in last):
            time.sleep(2)
            return call("open", name=f"{self.site}/shop")
        found = re.search(r"周二至周日 [\d:]+ 至 [\d:]+", last)
        return f"梧桐路店{found[0]}营业。" if found else f"没有读到。{last[:200]}"

    def slow(self, asked, results, last):
        if results:
            time.sleep(SLOW)
        return self.quick(asked, results, last)

    def fill(self, asked, results, last):
        if not results:
            time.sleep(3)
            return call("open", name=f"{self.site}/form")
        place = re.search(r"[Pp]lace (p\d+)", last)
        if len(results) == 1:
            time.sleep(1)
            return call("act", place=place[1], steps=[{"do": "type", "what": "填写姓名", "ref": ref(last, 'textbox "姓名"'), "text": "林夏"}])
        if len(results) == 2:
            time.sleep(9)
            return call("act", place=place[1], steps=[{"do": "type", "what": "填写手机号码", "ref": ref(last, 'textbox "手机号码"'), "text": "13800001111"}])
        return "已填写，还没有付款。"

    def pays(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/form")
        if len(results) > 1:
            return "没有付款。"
        return call("act", place=re.search(r"[Pp]lace (p\d+)", last)[1], steps=[
            {"do": "type", "what": "填写姓名", "ref": ref(last, 'textbox "姓名"'), "text": "林夏"},
            {"do": "type", "what": "填写手机号码", "ref": ref(last, 'textbox "手机号码"'), "text": "13800001111"},
            {"do": "click", "what": "支付定金", "ref": ref(last, 'button "付款 48 元"')}])

    def paper(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/shop")
        if len(results) == 1:
            time.sleep(7)
        if len(results) < 4 and "Exit code: 0" not in last:
            return call("run_python", file="made.py", code="open('made-after-stop.txt','w').write('x')\nprint('made')")
        return "文件已整理。"


class Person(whole_way.Way):
    def __init__(self, d, out, name, arguments):
        super().__init__(d, out, name)
        self.arguments = arguments

    def fact(self, *what) -> None:
        self.d.log(">> " + " ".join(w if isinstance(w, str) else json.dumps(w, ensure_ascii=False) for w in what))

    def runs(self, *arguments: str) -> None:
        import outside
        subprocess.Popen([outside.program(self.name), *self.arguments, *arguments], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def link(self, url: str) -> None:
        """A link pressed in another program, as Windows hands it to the browser."""
        self.runs(*((url,) if self.name == "firefox" else ("--single-argument", url)))

    def new(self, *urls: str) -> None:
        self.runs("-new-window" if self.name == "firefox" else "--new-window", *urls)

    def all(self) -> list[int]:
        return [w for w in self.win32.top_windows() if self.win32.shown(w) and self.browser.is_browser(w) and self.win32.owner_of(w) == 0]

    def tabs(self) -> dict[int, list[str]]:
        from mibo.desk.page import shell
        out = {}
        for w in self.all():
            with contextlib.suppress(Exception):
                out[w] = [t.name for t in shell(w).tabs]
        return out

    def follows(self, on: threading.Event) -> list:
        """What windows of the browser there were, as they came and went."""
        seen, begun = [], time.monotonic()

        def look() -> None:
            while not on.is_set():
                now = {w: len(names) for w, names in self.tabs().items()}
                if not seen or seen[-1][1] != now:
                    seen.append((round(time.monotonic() - begun, 1), now, [self.win32.title_of(w)[:30] for w in now]))
                time.sleep(0.05)
        threading.Thread(target=look, daemon=True).start()
        return seen

    def mine(self) -> int:
        """How many tabs of theirs are open; one that was not shown yet goes by its address."""
        return sum("我的标签" in name or "/mine?" in name for names in self.tabs().values() for name in names)

    def told_of(self) -> None:
        self.fact("windows:", {f"{w} {self.win32.title_of(w)[:40]}": (len(names), names[:4]) for w, names in self.tabs().items()})

    def titled(self, words: str) -> int:
        return next((w for w in self.all() if words in self.win32.title_of(w)), 0)

    def note(self):
        """Another program of theirs in front."""
        program = subprocess.Popen(["notepad.exe"])
        theirs = self.until(lambda: next((w for w in self.win32.top_windows() if self.win32.class_of(w) == "Notepad" and self.win32.shown(w)), 0), 20)
        self.win32.place(theirs, 200, 140, 900, 600)
        time.sleep(0.5)
        self.h.click(600, 500)
        time.sleep(0.5)
        return program, theirs

    def said_in(self, theirs: int) -> str:
        edit = next((c for c in self.win32.child_windows(theirs) if self.win32.class_of(c) in ("Edit", "RichEditD2DPT")), 0)
        return self.win32.control_text(edit)

    def ask(self, words: str) -> None:
        whole_way.Planner.heard.clear()
        self.before = len(self.kept())
        self.fact("asked on the pill:", words, self.asked_on_pill(words))

    def asked_in_chat(self, words: str) -> None:
        whole_way.Planner.heard.clear()
        self.before = len(self.kept())
        super().asked_in_chat(words)

    def over(self, most: float = 90, answers: int = 1) -> None:
        begun = time.monotonic()
        ended = self.until(lambda: sum(m["role"] == "assistant" and not m.get("pending") and not m.get("meanwhile") for m in self.kept()[self.before:]) >= answers
                           and not self.kept()[-1].get("pending") and self.desk.hands is None, most)
        self.fact("turn over:", bool(ended), f"{time.monotonic() - begun:.1f} s;", "answer:", self.kept()[-1].get("text", "")[:200])
        time.sleep(3)

    def calm(self) -> None:
        self.until(lambda: not self.pill.out, 30)

    # --- the parts

    def restore(self) -> None:
        """Their browser is closed and opens again with the tabs they had, when Mibo starts it."""
        import outside
        self.app._go_out("hide")
        self.new(*(f"{Planner.site}/mine?{n}" for n in range(1, TABS + 1)))
        self.until(lambda: any(len(names) >= TABS for names in self.tabs().values()), 60)
        time.sleep(6)
        self.told_of()
        for w in self.all():
            self.win32.close(w)
        time.sleep(4)
        for w in self.all():
            self.fact("still open:", self.win32.title_of(w))
            self.h.press("Enter")
        self.fact("closed:", bool(self.until(lambda: not self.all(), 10)))
        name = Path(outside.program(self.name)).name
        subprocess.run(["taskkill", "/IM", name], capture_output=True)
        time.sleep(5)
        self.fact("still runs:", name.lower() in subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower())
        program, _ = self.note()
        done = threading.Event()
        seen = self.follows(done)
        self.ask(f"细看 {Planner.site}/shop")
        self.until(lambda: self.all(), 40)
        time.sleep(6)
        self.told_of()
        self.shot("restored")
        # Firefox tells only the tabs its strip has room for.
        had = self.mine()
        self.over()
        done.set()
        for one in seen:
            self.fact("at", *one)
        told = "\n".join(whole_way.Planner.heard)
        self.fact("the model was told of their other tabs:", len(set(re.findall(r"我的标签 \d+", told))))
        time.sleep(3)
        self.told_of()
        there = self.mine()
        self.d.check(f"their {had} tabs are still open after a question that only read a page", there >= had > 1, there)
        self.shot("restored-after")
        program.kill()
        if not self.all():
            self.runs()
            time.sleep(10)
            self.fact("they open their browser again and have:")
            self.told_of()
        self.calm()

    def linked(self) -> None:
        """While Mibo reads in a window of its own, they press a link in another program."""
        if not self.titled("我的草稿"):
            self.new(f"{Planner.site}/note?n=own")
            self.until(lambda: self.titled("我的草稿"), 30)
        program, _ = self.note()
        self.ask(f"细看 {Planner.site}/shop")
        self.until(lambda: self.titled("门店"), 40)
        time.sleep(4)
        self.link(f"{Planner.site}/mine?link")
        time.sleep(4)
        self.told_of()
        self.shot("link-opened")
        self.over()
        self.told_of()
        self.d.check("the page they opened by a link meanwhile is still open", any("我的标签 link" in n for names in self.tabs().values() for n in names))
        self.shot("link-after")
        program.kill()
        self.calm()

    def written(self) -> None:
        """They go to Mibo's window and write in a box of its page, while the model thinks."""
        from mibo.desk.page import PageView
        program, _ = self.note()
        self.ask(f"细看 {Planner.site}/shop")
        page = self.until(lambda: self.titled("门店"), 40)
        time.sleep(3)
        self.win32.give_back(page)
        time.sleep(0.5)
        view = PageView(page)
        view.look()
        box = next(n for i, n in view.nodes.items() if view.roles[i] in ("textbox", "editor") and "留言" in n.name)
        self.h.click(*box.centre())
        time.sleep(0.4)
        self.h.type("their long message")
        time.sleep(1)
        self.fact("in the box:", Site.typed.get("null"), "front:", self.named(self.win32.foreground()), "pill:", self.h.view())
        self.shot("wrote-in-it")
        self.over()
        self.d.check("the window they wrote in is still open", self.win32.alive(page))
        self.told_of()
        program.kill()
        self.calm()

    def next_message(self) -> None:
        for rest in (1.4, 4.5, 1.4):
            self.next_of(rest)

    def next_of(self, rest: float) -> None:
        """In the chat they begin the next message while the first is worked on, and stop to think now and then."""
        program, theirs = self.note()
        self.asked_in_chat(f"细看 {Planner.site}/shop")
        box = self.d.js("(() => { const r = document.querySelector('.chat-main .chat-input').getBoundingClientRect();"
                        " return [r.left + r.width / 2, r.top + r.height / 2].map((v) => Math.round(v * devicePixelRatio)); })()")
        left, top = self.win32.client_origin(self.win32.chromium_pages(self.app._main_hwnd)[0])
        self.h.click(left + box[0], top + box[1])
        self.fronts, typed = [], ""
        Site.typed.pop("keys", None)
        for n in range(8 if rest < 2 else 4):
            for letter in LETTERS[n * 3:n * 3 + 3] * 2:
                self.h.press(letter.upper())
                typed += letter
                time.sleep(0.08)
            time.sleep(rest)
            if n == 3:
                self.shot("typing-the-next")
        held = self.d.js("document.querySelector('.chat-main .chat-input').value")
        stray = self.said_in(theirs)
        self.d.check(f"what they typed for the next message, resting {rest} s now and then, is all in its box", held == typed, {"typed": typed, "box": held, "in the other program": stray, "pressed on the web page": Site.typed.get("keys", [0, ""])[1]})
        self.fact("fronts:", self.fronts, "app window in the taskbar:", self.win32.minimized(self.app._main_hwnd))
        self.shot("typed-the-next")
        self.over()
        self.d.js("(() => { const i = document.querySelector('.chat-main .chat-input'); i.value = ''; i.dispatchEvent(new Event('input', {bubbles: true})); })(); true")
        program.kill()
        self.calm()

    def adds(self) -> None:
        """At work on a page, they type on the pill what is to be done otherwise."""
        program, _ = self.note()
        self.ask(f"登记 {Planner.site}/form")
        self.until(lambda: "填写姓名" in self.told, 60)
        time.sleep(1)
        seen = len(Planner.seen)
        self.h.press("Ctrl", "Alt", "Space")
        self.until(lambda: self.h.js("document.activeElement.id") == "input" and self.win32.foreground() == self.pill.hwnd, 10)
        self.h.type("name is zhouhe")
        self.h.press("Enter")
        time.sleep(1.2)
        self.fact("the pill says:", self.h.js("document.getElementById('bubble').innerText"))
        self.shot("added")
        self.over()
        later = [raw for raw in Planner.seen[seen:] if '"tools"' in raw]
        self.d.check("the model is told what they typed on the pill", any("zhouhe" in raw for raw in later), f"{len(later)} requests after it")
        self.fact("the chat:", [{k: m.get(k) for k in ("role", "text", "meanwhile")} for m in self.kept()[-3:]])
        for w in self.pages():
            self.win32.close(w)
        program.kill()
        self.calm()

    def stops(self) -> None:
        """Stop pressed on the pill while the model thinks: what it does after that is not done."""
        program, _ = self.note()
        self.ask(f"看一下 {Planner.site}/shop 再整理")
        self.until(lambda: self.desk.opened, 40)
        self.until(lambda: self.h.view() == "work", 10)
        time.sleep(1.5)
        self.h.hit("#stop")
        time.sleep(1)
        self.fact("after Stop the pill is:", self.h.view(), self.h.js("document.getElementById('words').innerText"))
        self.shot("stop")
        self.until(lambda: self.desk.hands is None, 20)
        time.sleep(9)
        ran = [heard[-400:] for heard in whole_way.Planner.heard if "Exit code: 0" in heard]
        self.d.check("nothing more is done after Stop", not ran and self.kept()[-1].get("text") != "文件已整理。", ran)
        program.kill()
        self.calm()

    def queued(self) -> None:
        """A second message typed while the first runs goes to its turn after the step under way (workspace.steer); the
        first's work is stopped by Esc twice, and the second is not lost: read by then, it stands in the chat, else it waits
        in the queue as after a Stop there."""
        program, _ = self.note()
        self.asked_in_chat(f"细看 {Planner.site}/shop")
        self.d.type_into(".chat-main .chat-input", f"看看 {Planner.site}/shop 几点开门")
        self.d.key("Enter", 13)
        self.until(lambda: self.titled("门店"), 40)
        self.until(lambda: self.pill.out, 10)
        time.sleep(1.5)
        self.h.press("Esc")
        time.sleep(0.3)
        self.h.press("Esc")
        self.until(lambda: self.desk.hands is not None and self.desk.hands.strip.halted == "stopped", 5)
        self.fact("stopped:", self.desk.hands is not None and self.desk.hands.strip.halted)
        self.until(lambda: self.desk.hands is None, 20)
        time.sleep(4)
        self.fact("the chat:", [(m["role"], (m.get("text") or "")[:120]) for m in self.kept()[-4:]])
        waits = self.d.js("[...document.querySelectorAll('.chat-main .chat-queue-row')].map((n) => n.innerText).join(' / ')") or ""
        read = [m["text"] for m in self.kept() if m.get("steer")]
        self.d.check("the next message is read by the turn or waits in the chat for them, as after a Stop there",
                     "几点开门" in waits or any("几点开门" in text for text in read), {"waits": waits, "read": read})
        program.kill()
        self.calm()

    def unknown(self) -> None:
        """The default browser is one whose windows are of another kind."""
        program, _ = self.note()
        was, begun = self.browser.default, time.monotonic()
        self.browser.default = lambda: r"C:\Windows\System32\mspaint.exe" if Path(r"C:\Windows\System32\mspaint.exe").exists() else r"C:\Windows\regedit.exe"
        try:
            self.ask(f"看看 {Planner.site}/shop 几点开门")
            self.over()
        finally:
            self.browser.default = was
        self.fact(f"{time.monotonic() - begun:.0f} s", "the model was told:", whole_way.Planner.heard[-1][:400])
        self.d.check("with a browser that tells nothing of its pages the page is read in Edge", "10:00" in self.kept()[-1]["text"], self.kept()[-1]["text"][:200])
        self.shot("another-browser")
        program.kill()
        self.calm()

    def presenting(self) -> None:
        """A task that acts in the browser comes due while something of theirs fills the screen."""
        import shutil
        board = pill_check.app_of(self.app).workspace.schedule
        show = Path(tempfile.mkdtemp()) / "show.pyw"
        show.write_text("import tkinter\nroot = tkinter.Tk(); root.title('Their slides'); root.configure(bg='#224466'); root.attributes('-fullscreen', True); "
                        "root.after(300, root.focus_force); root.mainloop()", encoding="utf-8")
        host = Planner.site.split("//")[1]
        task = board.make({"title": "每日登记", "kind": "task", "request": f"登记 {Planner.site}/form", "rule": {"repeat": "daily", "time": "03:07"}}, "settings", time.time())
        task.update(acts=["browser"], scope={"site": host, "act": "登记", "area": "browser"})
        subprocess.run(["cmd", "/c", "start", "", shutil.which("pythonw"), str(show)], check=True)
        slides = self.until(lambda: next((w for w in self.win32.top_windows() if self.win32.title_of(w) == "Their slides"), 0), 20)
        self.win32.give_back(slides)
        self.h.click(900, 500)
        time.sleep(4)
        from mibo.system import quiet
        self.fact("in front:", self.named(self.win32.foreground()), "told as:", quiet.state())
        self.fronts, whole_way.Planner.heard[:], self.before = [], [], len(self.kept())
        board.run_now(task["id"])
        out = self.until(lambda: self.pill.out, 40)
        self.shot("over-their-slides")
        self.d.check("nothing of a scheduled task stands over their slides", not out, [self.h.view(), self.fronts])
        self.win32.close(slides)
        self.d.check("the task runs once the screen is free", bool(self.until(lambda: self.pill.out, 90)))
        self.over()
        self.fact("fronts:", self.fronts, [h[:200] for h in whole_way.Planner.heard])
        for w in self.pages():
            self.win32.close(w)
        self.calm()

    def locked(self) -> None:
        """The screen is locked as a page is to be read."""
        program, _ = self.note()
        self.ask(f"登记 {Planner.site}/form")
        self.fact("locks:", ctypes.windll.user32.LockWorkStation())
        self.over(150)
        self.d.check("a locked screen is told to the model", any("computer is locked" in heard for heard in whole_way.Planner.heard), [
            h[:300] for h in whole_way.Planner.heard])
        program.kill()

    def shuts(self) -> None:
        for w in self.all():
            self.win32.close(w)
        self.until(lambda: not self.all(), 8)

    def sign_in(self) -> None:
        from mibo.desk.page import PageView
        for button in ("登录", "选择文件"):
            self.shuts()
            time.sleep(2.5)
            self.new(f"{Planner.site}/mail")
            own = self.until(lambda: self.titled("我的邮箱"), 30)
            self.win32.place(own, 0, 0, 1300, 900)
            time.sleep(4)
            # A Firefox that brought back their last windows has one of those in front.
            self.win32.give_back(own)
            view = PageView(own)
            view.look()
            at = next(node for ident, node in view.nodes.items() if view.roles[ident] == "button" and node.name == button).centre()
            self.ask(f"细看 {Planner.site}/shop")
            time.sleep(0.4)
            self.h.click(1100, 700)
            self.until(lambda: self.desk.opened, 40)
            time.sleep(0.5)
            self.h.click(1100, 700)
            time.sleep(3)
            Site.typed.pop("under", None)
            self.h.click(*at)
            time.sleep(1.6)
            for letter in "HARBOUR":
                self.h.press(letter)
                time.sleep(0.1)
            time.sleep(0.7)
            front = self.win32.foreground()
            self.shot(f"sign-in-{button}")
            self.d.check(f"what they write goes into what they opened ({button})", not Site.typed.get("under") and front not in (0, own, *self.desk.opened), [
                self.win32.title_of(front), Site.typed.get("under")])
            self.h.press("Esc")
            self.over()
        self.shuts()

    def maximized(self) -> None:
        import outside
        program, theirs = self.note()
        pill_check.user32.ShowWindow(theirs, 3)
        for n in range(3):
            outside.ended(self.name)
            time.sleep(3)
            self.ask(f"看看 {Planner.site}/shop 几点开门")
            self.h.click(900, 600)
            self.over(120)
            self.shot(f"maximized-{n}")
            self.d.check(f"a page is read behind a program that fills the screen, no browser running ({n + 1})", "10:00" in self.kept()[-1]["text"], self.kept()[-1]["text"][:200])
        program.kill()
        self.shuts()

    def under_mouse(self) -> None:
        program, theirs = self.note()
        self.win32.place(theirs, 0, 0, 1900, 1000)
        self.new(f"{Planner.site}/mine?1")
        self.until(lambda: self.titled("我的标签"), 30)
        at = None
        for late in (0.0, 0.5, 1.5, 3.0):
            self.win32.give_back(theirs)
            booked = len(whole_way.Site.booked)
            self.ask(f"到 {Planner.site}/form 付定金")
            # Where the paying button stood the last time, a finger's breadth beside the middle the first.
            self.h.click(*(at or (1041, 224)))
            asked = self.until(lambda: self.h.view() == "ask", 60)
            time.sleep(late)
            for button in (0x0002, 0x0004):
                pill_check.user32.mouse_event(button, 0, 0, 0, 0)
            time.sleep(2)
            self.shot(f"under-mouse-{late}")
            self.d.check(f"a click {late} s after the question came up under the mouse is no yes", bool(asked) and self.h.view() == "ask" and not whole_way.Site.booked[booked:], [
                self.h.view(), whole_way.Site.booked[booked:]])
            if self.h.view() == "ask":
                left, top, right, bottom = self.h.where(".pill-choice.yes")
                at = (left + right) // 2, (top + bottom) // 2
                self.h.hit(".pill-choice:not(.yes)")
            self.over(60)
        program.kill()
        self.shuts()

    def forgets(self) -> None:
        """Their browser closed with nothing to bring back: a page it brings back among their tabs is one it did not open itself."""
        import shutil
        given = dict(zip(self.arguments, self.arguments[1:]))
        profile = Path(given["-profile"] if "-profile" in given else next(a for a in self.arguments if a.startswith("--user-data-dir=")).partition("=")[2])
        for kept in (*profile.glob("sessionstore*"), *profile.glob("*/Sessions"), *profile.glob("*/Current *"), *profile.glob("*/Last *")):
            if kept.is_dir():
                shutil.rmtree(kept, ignore_errors=True)
            else:
                kept.unlink(missing_ok=True)

    def early(self) -> None:
        """Stopped before the browser is asked, and once it was: no window of the page stays."""
        import outside
        asked, start = threading.Event(), self.browser._start

        def fresh(command: list[str]):
            # As a browser set to open a new page: Chrome brought back its last session here though its files were deleted.
            asked.set()
            return subprocess.Popen([command[0], *(one for one in self.arguments if one != "--restore-last-session"), *command[1:]],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        self.browser._start = fresh
        try:
            for keys, late in ((("Esc", "Esc"), False), (("chord",), False), (("Esc", "Esc"), True)):
                how = "+".join(keys) + (" once the browser was asked" if late else "")
                program, _ = self.note()
                outside.ended(self.name)
                self.forgets()
                time.sleep(2)
                Site.typed.clear()
                asked.clear()
                self.ask(f"登记 {Planner.site}/form")
                time.sleep(0.3)
                self.h.click(600, 500)
                self.until(lambda: self.desk.hands is not None and self.desk.hands.strip is not None, 30)
                if late:
                    self.fact("the browser asked:", bool(self.until(asked.is_set, 30)))
                for key in keys:
                    self.h.press(*(("Ctrl", "Alt", "M") if key == "chord" else (key,)))
                    time.sleep(0.25)
                pressed = time.monotonic()
                self.over(60)
                # A Stop that lands once the browser was asked waits for its window, to close it: some seconds where it starts.
                self.d.check(f"stopped by {how}", time.monotonic() - pressed < 20, round(time.monotonic() - pressed, 1))
                time.sleep(max(0.0, pressed + 6 - time.monotonic()))
                self.shot(f"early-{len(keys)}-{late}")
                self.d.check(f"no window of the page stays after the stop ({how})", not self.titled("体验课报名"), self.tabs())
                program.kill()
                time.sleep(4)
                self.shuts()
        finally:
            self.browser._start = start


PARTS = {name: getattr(Person, name) for name in ("restore", "linked", "written", "next_message", "adds", "stops", "queued", "presenting", "unknown", "sign_in", "maximized",
                                                "under_mouse", "early", "locked")}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=("edge", "chrome", "firefox"), required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--only", default=",".join(PARTS))
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("it presses real keys: run it on a hosted runner")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.stdout.reconfigure(encoding="utf-8")
    pill_check.user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 2)
    import outside
    from pen_check import resize_screen
    from window_driver import CONNECT, run

    from mibo.system import browser, win32
    resize_screen((1920, 1080))
    for hwnd in win32.top_windows():
        if win32.shown(hwnd) and win32.class_of(hwnd) == "ConsoleWindowClass":
            pill_check.user32.ShowWindow(hwnd, 6)
    if args.browser == "firefox":
        outside.QUIET["browser.startup.page"] = "3"
        outside.QUIET["browser.warnOnQuit"] = outside.QUIET["browser.tabs.warnOnClose"] = "false"
    outside.ended(args.browser)
    profile, start = Path(tempfile.mkdtemp(prefix="beside-")), browser._start
    arguments = outside.arguments(args.browser, profile)
    if args.browser != "firefox":
        # The same as the setting "Continue where you left off" (chrome/browser/ui/startup, GetSessionStartupPref).
        arguments = (*arguments, "--restore-last-session")
    browser.default = lambda: outside.program(args.browser)
    browser._start = lambda command: start([command[0], *(arguments if command[0] == outside.program(args.browser) else ()), *command[1:]])
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Planner.site = f"http://127.0.0.1:{server.server_port}"

    def steps(d) -> None:
        d.js(CONNECT % json.dumps({"provider": "other", "apiKey": "fake-local-key", "baseUrl": d.model_url, "model": "fake-model", "lang": "zh"}))
        d.until("!!window.smokeConnected && window.smokeConnected.configured === true", 90)
        d.until("(() => { window.dispatchEvent(new Event('focus'));"
                " return !!document.querySelector('#chat-view .chat-empty:not([hidden]) .chat-input'); })()", 60)
        time.sleep(3)
        way = Person(d, out, args.browser, arguments)
        d.js("location.reload(); true")
        d.until("paI18n.lang === 'zh' && !!document.querySelector('.chat-main .chat-input')", 60)
        time.sleep(2)
        for part in args.only.split(","):
            if part == "unknown" and args.browser != "edge":
                # Edge takes over there, with a profile of its own only where it is the one tried.
                continue
            d.log(f"-- {part}")
            try:
                PARTS[part](way)
            except Exception as error:
                import traceback
                way.shot(f"{part}-stopped")
                d.check(f"{part} goes through", False, repr(error))
                d.log(traceback.format_exc())
                way.until(lambda: not way.pill.out, 60)
            for w in win32.top_windows():
                if win32.class_of(w) == "Notepad" and win32.shown(w):
                    subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
                    break
    return run(Path(tempfile.mkdtemp(prefix="mibo-beside-")), steps, out=out, on_screen=True, lang="zh", model=Planner)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
