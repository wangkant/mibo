"""The whole way of a web task in the running app, on a computer nobody is using: python tools/whole_way.py --browser edge [--out DIR]
An installed copy runs it too, with what it carries: mibo.exe whole_way.py ..., from a folder with no checkout over it.

Windows only. It opens windows, presses real keys and moves the pointer, so it runs on a hosted runner
(.github/workflows/their-browser.yml), never on a desk in use. `mibo start` opens on a scratch home with a stand-in model that
plans each step from what the last one showed; the browser is the installed one, on a profile of its own; the site is a local
page, which keeps what it is sent.

- chat: a booking asked for in the chat. The app's window goes, the browser's comes, the pill tells each step, the payment is
  asked on the pill and pressed there, the site has the booking once, and the result stands in the chat.
- answered: the same, with the payment answered in the chat, whose window has come back.
- pill: a question asked on the pill over another program: the page is read behind it, the answer read under the pill and kept
  in the chat, and the window opened only to read is closed.
- several: two pages asked for at once over another program: they open as tabs of one window, each read and worked in its own,
  the first read again after the second; at the end the tab only read is closed by its own button and the one written in stays.
- glance: two pages only read over another program: tabs of one window, closed whole at the end with nothing of it left.
- shown: a page shown to them and then another read: the one shown stays in front of them, the other is read in a window of its
  own, which is closed at the end.
- again: two pages asked for in the chat, one written in, then two more in a second turn: all are tabs of the first turn's window.
- behind: a page read, then another shown to them as a tab of its window, then the first looked at and acted on again: the one
  shown never leaves the front, the look answers with what was read, and the act opens the first anew in a window of its own.
- lesson: shown on the page in front where to write; "Do it for me" hands the rest to the character's own hands on that same
  page, and what it wrote stands in the fields.
- drawing: a circle asked for on that page and words written beside it, wiped by the key on the pill.
- document: a page read and what it says made into a Word document, given in the chat.
- yours (named with --only; github.com, read only): a sign-in page handed to them, the pill on their turn; they close it and go
  back to their own page, and the same task goes on by itself from a fresh look at it. Nothing is typed or signed in.
- yours_stopped (named with --only; the same): they close the sign-in page and press Esc twice before they rest: nothing goes on.

A picture of the screen is kept for each step. The exit status is the number of failed checks.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pill_check
from replymodel import call, ref

from mibo.safety import review

STYLE = """<!doctype html><html lang="zh"><meta charset="utf-8"><style>
body { margin:0; font:15px/1.7 "Segoe UI","Microsoft YaHei UI",sans-serif; color:#22302b; background:#fbfbf9 }
header { display:flex; align-items:center; gap:34px; height:72px; padding:0 56px; background:#fff; border-bottom:1px solid #dfe4e0 }
header b { font-size:20px; margin-right:auto } main { width:460px; padding:36px 120px } h1 { margin:0 0 18px; font-size:26px }
label { display:block; margin-bottom:14px; color:#5f6d67; font-size:13px }
input { display:block; box-sizing:border-box; width:420px; height:40px; margin-top:4px; padding:0 12px; border:1px solid #dfe4e0; border-radius:4px; font:15px "Segoe UI","Microsoft YaHei UI" }
button { width:180px; height:44px; border:0; border-radius:4px; background:#2f5d4c; color:#fff; font:16px "Microsoft YaHei UI","Segoe UI" }
</style><header><b>木合陶艺</b><span>课程</span><span>门店</span></header><main>"""
FORM = STYLE + """<title>体验课报名 - 木合陶艺</title><h1>体验课报名</h1><form method="post" action="/book"><p>拉坯体验，定金 48 元。</p>
<label>姓名<input name="name" aria-label="姓名"></label><label>手机号码<input name="phone" aria-label="手机号码"></label>
<button>付款 48 元</button></form></main></html>"""
HOURS = STYLE + """<title>门店 - 木合陶艺</title><h1>梧桐路店</h1><p>营业时间：周二至周日 10:00 至 19:00</p><p>地址：梧桐路 18 号</p></main></html>"""
PAPER = "门店营业时间.docx"
# What a model writes to make the document of the page it read.
WRITES = """from docx import Document
paper = Document()
paper.add_heading("梧桐路店营业时间", 1)
paper.add_paragraph("周一店休，来店前请先预约。")
table = paper.add_table(rows=1, cols=2, style="Light Grid Accent 1")
table.rows[0].cells[0].text, table.rows[0].cells[1].text = "日期", "时间"
row = table.add_row().cells
row[0].text, row[1].text = {days!r}, {hours!r}
paper.save({paper!r})
"""
# A name typed nowhere before, which no browser offers back from what it kept of forms.
NEW_NAME = "沈知微"
BOOKED = STYLE + """<title>报名成功 - 木合陶艺</title><h1>报名成功</h1><p>报名编号：8812</p></main></html>"""
# Public pages of a real site for their turn (part "yours"): only read, nothing typed or signed in.
SIGN_IN, THEIRS = "https://github.com/login", "https://github.com/python/cpython"


class Site(BaseHTTPRequestHandler):
    # What each booking brought.
    booked: ClassVar[list[dict]] = []

    def _page(self, page: str) -> None:
        data = page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._page({"/form": FORM, "/hours": HOURS}.get(self.path, "<title>Nothing here</title>"))

    def do_POST(self) -> None:
        sent = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.booked.append({name: values[0] for name, values in sent.items()})
        self._page(BOOKED)

    def log_message(self, *args) -> None:
        pass


class Planner(pill_check.Work):
    """The stand-in model: each request's steps, from what the page showed last."""
    heard: ClassVar[list[str]] = []
    site: ClassVar[str] = ""
    # What a look answered, noted as it came: a newer look of the same page takes its place in the turn (context.Fit).
    read_before: ClassVar[str] = ""
    # When the task went on after their turn, and what it was told then.
    resumed: ClassVar[tuple[float, str]] = ()

    def answer(self, sent):
        what, said = super().answer(sent)
        if what == "reviewer":
            # The reviewer reads a press that pays as an order, which is asked each time; whatever else was asked for goes on.
            pays = "付款" in json.dumps(sent["messages"][1:], ensure_ascii=False)
            said = json.dumps({"does": "支付定金" if pays else "填写表格", "costly": "order" if pays else "", **dict.fromkeys(review.CHECKS, True),
                               "decision": "ask" if pays else "go", "reason": "付款前需要确认" if pays else "是你要求的"}, ensure_ascii=False)
        return what, said

    def plan(self, asked, results):
        last = results[-1] if results else ""
        self.heard.append(last)
        wants = {"报名": self.book, "几点": self.read_hours, "教我": self.teach, "画个圈": self.circle, "做成": self.write, "两页": self.both,
                 "瞄一眼": self.glance, "摆给我看": self.shown_then, "背着看": self.behind, "交给我登录": self.your_turn}
        return wants[max(wants, key=asked.rfind)](asked, results, last)

    def your_turn(self, asked, results, last):
        if not results:
            Planner.resumed = ()
            return call("open", name=SIGN_IN, show=True)
        if "[stopped]" in last:
            return "已停止。"
        if Planner.resumed:
            # The turn's earlier results may be superseded by newer looks of the page by now (context.Fit).
            return "登录页已关闭，已接着打开 python/cpython 的 Issues。" if "/issues" in last else "未能打开 Issues。"
        over = next((n for n, one in enumerate(results) if "their turn is over" in one), None)
        if over is None:
            place = re.search(r"[Pp]lace (p\d+)", results[0])[1]
            if "hand_over" in last:
                return call("act", place=place, steps=[{"do": "hand_over", "what": "登录 GitHub"}])
            return call("look", place=place) if len(results) < 3 else "登录页没有交给你。"
        if over == len(results) - 1:
            Planner.resumed = (time.monotonic(), last)
            now = last.partition("In front of them now:")[2]
            if not re.search(r'link "Issues', now):
                return "你的回合结束后没有接着做。"
            return call("act", place=re.search(r"Place (p\d+)", now)[1], steps=[
                {"do": "click", "what": "打开 Issues", "ref": ref(now, r'link "Issues[^"]*"')}])
        return "登录页没有交给你。"

    def book(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/form")
        if "8812" in last:
            return "已报名拉坯体验课并支付定金 48 元，报名编号 8812。"
        if "Opened" in last:
            # As long as a model takes at least.
            time.sleep(2)
            name, phone = re.findall(r"姓名(\S+?)，手机(\d+)", asked)[-1]
            return call("act", place=re.search(r"place (p\d+)", last)[1], steps=[
                {"do": "type", "what": "填写姓名", "ref": ref(last, 'textbox "姓名"'), "text": name},
                {"do": "type", "what": "填写手机号码", "ref": ref(last, 'textbox "手机号码"'), "text": phone},
                {"do": "click", "what": "支付定金", "ref": ref(last, 'button "付款 48 元"')}])
        return "未能完成报名。"

    def read_hours(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/hours")
        found = re.search(r"周二至周日 [\d:]+ 至 [\d:]+", last)
        return f"梧桐路店{found[0]}营业。" if found else "没有读到营业时间。"

    def both(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/hours")
        if len(results) == 1:
            return call("open", name=f"{self.site}/form")
        if len(results) == 2 and "Opened" not in last:
            return "未能打开网页。"
        if len(results) == 2:
            return call("act", place=re.search(r"place (p\d+)", last)[1], steps=[
                {"do": "type", "what": "填写姓名", "ref": ref(last, 'textbox "姓名"'), "text": NEW_NAME}])
        if len(results) == 3:
            return call("look", place=re.search(r"place (p\d+)", results[0])[1])
        found = re.search(r"周二至周日 [\d:]+ 至 [\d:]+", last)
        tabs = "同一窗口" if "new tab of your window" in results[1] else "另一个窗口"
        return f"梧桐路店{found[0] if found else '营业时间未读到'}；姓名已填写；两页在{tabs}。"

    def glance(self, asked, results, last):
        if len(results) < 2:
            return call("open", name=f"{self.site}/{('hours', 'form')[len(results)]}")
        return f"两页都看过了，在{'同一窗口' if 'new tab of your window' in last else '另一个窗口'}。"

    def shown_then(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/form", show=True)
        if len(results) == 1:
            return call("open", name=f"{self.site}/hours")
        found = re.search(r"周二至周日 [\d:]+ 至 [\d:]+", last)
        return f"报名页在你面前；梧桐路店{found[0] if found else '营业时间未读到'}，{'在它旁边的标签页读的' if 'new tab of your window' in last else '在另一个窗口读的'}。"

    def behind(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/hours")
        if len(results) == 1:
            return call("open", name=f"{self.site}/form", show=True)
        first = re.search(r"place (p\d+)", results[0])[1]
        if len(results) == 2:
            return call("look", place=first)
        if len(results) == 3:
            Planner.read_before = "先前读到的" if "as read before" in last and "10:00 至 19:00" in last else "重新翻到前面读的"
            return call("act", place=first, steps=[{"do": "wait_for", "what": "等地址", "text": "梧桐路 18 号"}])
        tabs = "同一窗口" if "new tab of your window" in results[1] else "另一个窗口"
        before = Planner.read_before
        moved = "另开了窗口" if "[moved]" in last else "在原标签页上做的"
        return f"报名页在你面前，两页在{tabs}；门店页用的是{before}，动手时{moved}。"

    def teach(self, asked, results, last):
        # A look a newer one of the page took the place of still counts.
        looks = [one for one in results if "[page]" in one or "textbox" in one or "[superseded by snapshot" in one]
        if not looks:
            # For a moment a browser says nothing of its page, after the first time it was asked.
            time.sleep(len(results))
            return call("look") if len(results) < 5 else "没有读到网页。"
        place = re.search(r"Place (p\d+)", looks[-1])[1]
        if "do the rest yourself" in last:
            return call("act", place=place, steps=[
                {"do": "type", "what": "填写姓名", "ref": ref(last, 'textbox "姓名"'), "text": "林夏"},
                {"do": "type", "what": "填写手机号码", "ref": ref(last, 'textbox "手机号码"'), "text": "13800001111"}])
        if len(looks) == 1:
            return call("show", place=place, marks=[{"ref": ref(last, 'textbox "姓名"'), "say": "填写姓名"},
                                                    {"ref": ref(last, 'textbox "手机号码"'), "say": "填写手机号码"}])
        return "已填写姓名和手机号码，还没有付款。"

    def circle(self, asked, results, last):
        if "Drawn." in last:
            return "已圈出付款按钮。"
        if not results:
            return call("look")
        return call("show", place=re.search(r"Place (p\d+)", last)[1], together=True, marks=[
            {"ref": ref(last, 'button "付款 48 元"'), "draw": "circle"}, {"ref": ref(last, 'textbox "姓名"'), "draw": "write", "say": "填写姓名"}])

    def write(self, asked, results, last):
        if not results:
            return call("open", name=f"{self.site}/hours")
        if "shown under your reply" in last:
            return "营业时间已整理成一页 Word 文档。"
        if "Exit code: 0" in last:
            return call("present_files", paths=[PAPER])
        found = re.search(r"(周二至周日) ([\d:]+ 至 [\d:]+)", last)
        return call("run_python", file="hours.py", code=WRITES.format(days=found[1], hours=found[2], paper=PAPER)) if found else "未能完成文档。"


class Way:
    def __init__(self, d, out: Path, name: str):
        from mibo.desk import strip
        from mibo.shell import run as shell_run
        from mibo.system import browser, win32
        self.d, self.h, self.out, self.name, self.win32 = d, pill_check.Hand(d, out), out, name, win32
        self.app, self.pill, self.until = d.app, d.app.pill, pill_check.Hand.until
        self.shots = 0
        self.browser = browser
        # What the pill was told of the steps, and which window was in front, as they came.
        self.told: list[str] = []
        self.fronts: list[str] = []
        threading.Thread(target=self._watch, daemon=True).start()
        # Everything on a runner runs as administrator, and the keys here are a program's: each counts as a person's.
        win32.elevated = lambda pid: False
        shell_run.elevated = lambda: False
        strip.LLKHF_INJECTED = strip.LLMHF_INJECTED = 0

    def _watch(self) -> None:
        while True:
            time.sleep(0.02)
            strip = getattr(self.desk.hands, "strip", None)
            if strip is not None and strip.doing and strip.doing not in self.told[-1:]:
                self.told.append(strip.doing)
            now = self.named(self.win32.foreground())
            if now not in self.fronts[-1:]:
                self.fronts.append(now)

    def named(self, hwnd: int) -> str:
        return {self.app._main_hwnd: "the app", self.pill.hwnd: "the pill"}.get(hwnd) or self.win32.title_of(hwnd) or self.win32.class_of(hwnd)

    @property
    def desk(self):
        return pill_check.app_of(self.app).desk

    def shot(self, what: str) -> None:
        self.shots += 1
        self.h.shot(f"{self.name}-{self.shots:02d}-{what}")

    def pages(self) -> list[int]:
        """The browser's windows, the front one first."""
        return [w for w in self.win32.top_windows() if self.browser.is_browser(w) and self.win32.shown(w) and "木合陶艺" in self.win32.title_of(w)]

    def kept(self) -> list[dict]:
        """The chat as the app keeps it."""
        return pill_check.app_of(self.app).workspace.main_chat.history

    def asked_in_chat(self, words: str) -> None:
        self.come_to_app()
        self.d.check("the app's window is in front", self.until(lambda: self.win32.foreground() == self.app._main_hwnd), self.named(self.win32.foreground()))
        self.told, self.fronts = [], []
        self.d.type_into(".chat-main .chat-input", words)
        self.shot("asked")
        had = len(self.kept())
        self.d.key("Enter", 13)
        # Until the chat keeps their message, its last row is the turn before, which `ended` would take for this one's.
        self.until(lambda: len(self.kept()) > had, 15)

    def come_to_app(self) -> None:
        """The person's hand on the app's window: a press on its title bar, by which Windows lets the app hand the front on."""
        self.app.show()
        time.sleep(0.5)
        # HWND_TOP, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE.
        pill_check.user32.SetWindowPos(self.app._main_hwnd, 0, 0, 0, 0, 0, 0x0013)
        left, top, right, _ = self.win32.rect(self.app._main_hwnd)
        self.h.click(left + (right - left) // 3, top + 12)

    def asked_on_pill(self, words: str) -> bool:
        self.h.press("Ctrl", "Alt", "Space")
        there = self.until(lambda: self.h.js("document.activeElement.id") == "input" and self.win32.foreground() == self.pill.hwnd, 15)
        self.h.type(words)
        time.sleep(0.3)
        self.shot("asked-on-the-pill")
        self.h.press("Enter")
        return bool(there)

    def ended(self) -> bool:
        """The turn is over, and its run with it."""
        return bool(self.until(lambda: not self.kept()[-1].get("pending") and self.kept()[-1]["role"] == "assistant" and self.desk.hands is None, 90))

    def works(self) -> None:
        """The app's window gone, the browser's in front, and the pill there."""
        d, win32 = self.d, self.win32
        d.check("the pill comes up", self.until(lambda: self.pill.out and self.h.view() in ("work", "ask"), 60), self.h.view())
        d.check("the app's window goes to the taskbar", self.until(lambda: win32.minimized(self.app._main_hwnd), 10))
        d.check("the browser's window comes in front", self.until(lambda: self.pages() and win32.foreground() == self.pages()[0], 10),
                self.fronts)
        self.shot("works")

    def question(self) -> bool:
        there = self.d.check("the payment is asked on the pill", self.until(lambda: self.h.view() == "ask", 60), [self.h.view(), Planner.heard[-1][-900:]])
        time.sleep(0.8)
        self.shot("asks")
        said = self.h.js("document.getElementById('bubble').innerText") or ""
        self.d.check("it names what is paid", "48" in said and self.h.js("document.querySelectorAll('.pill-choice').length") == 2, said)
        self.d.check("nothing was sent before the answer", self.booked == len(Site.booked), Site.booked)
        self.d.check("the page it is about is in sight", not self.win32.covered_whole(self.pages()[0]), self.fronts)
        return there

    # --- the parts

    def chat(self) -> None:
        d, h, win32 = self.d, self.h, self.win32
        self.booked = len(Site.booked)
        self.asked_in_chat(f"帮我在 {Planner.site}/form 报名，姓名林夏，手机13800001111，付定金")
        self.works()
        self.question()
        h.hit(".pill-choice.yes")
        d.check("the turn ends", self.ended(), self.kept()[-1])
        d.check("the pill told each step", [one for one in self.told if one != "正在阅读"] == ["填写姓名", "填写手机号码", "支付定金"], self.told)
        d.check("the site has the booking, once and as it was asked", Site.booked[self.booked:] == [{"name": "林夏", "phone": "13800001111"}], Site.booked)
        d.check("the result stands in the chat", "8812" in self.kept()[-1]["text"], self.kept()[-1]["text"])
        d.check("the pill says that it is done", self.until(lambda: h.view() == "done", 10), h.view())
        self.shot("done")
        d.check("the app's window is back, behind the page", self.until(lambda: not win32.minimized(self.app._main_hwnd), 5)
                and win32.foreground() in self.pages(), self.fronts)
        d.check("the page stays with the result on it", any("报名成功" in win32.title_of(w) for w in self.pages()), [win32.title_of(w) for w in self.pages()])
        self.app.show()
        time.sleep(1.5)
        self.shot("in-the-chat")
        d.check("the chat shows it", d.until("document.querySelector('.chat-main .chat-messages').innerText.includes('8812')", 10))
        d.check("the pill goes by itself", self.until(lambda: not self.pill.out, 15))

    def answered(self) -> None:
        d, win32 = self.d, self.win32
        self.booked = len(Site.booked)
        self.asked_in_chat(f"再在 {Planner.site}/form 报名一位，姓名周禾，手机13900002222，付定金")
        self.question()
        d.check("the app's window is back for the question", self.until(lambda: not win32.minimized(self.app._main_hwnd), 10))
        self.come_to_app()
        d.check("it is asked in the chat too", d.until("!!document.querySelector('.chat-main .asking .ask-buttons button')", 10))
        d.check("beside it the pill is its words alone", self.until(lambda: self.h.view() == "work", 5), self.h.view())
        time.sleep(0.6)
        self.shot("asks-in-the-chat")
        d.click(".chat-main .asking .ask-buttons .pa-btn-primary")
        d.check("answered there it leaves the pill", self.until(lambda: self.h.view() != "ask", 10), self.h.view())
        d.check("the turn ends", self.ended(), self.kept()[-1])
        d.check("the site has it once", Site.booked[self.booked:] == [{"name": "周禾", "phone": "13900002222"}], Site.booked)
        d.check("the result stands in the chat", "8812" in self.kept()[-1]["text"], self.kept()[-1]["text"])
        self.shot("done")
        for page in self.pages():
            win32.close(page)
        self.until(lambda: not self.pill.out, 15)

    def read(self) -> None:
        d, h, win32 = self.d, self.h, self.win32
        self.app._go_out("hide")
        note = subprocess.Popen(["notepad.exe"])
        theirs = self.until(lambda: next((w for w in win32.top_windows() if win32.class_of(w) == "Notepad" and win32.shown(w)), 0), 20)
        win32.place(theirs, 200, 140, 900, 600)
        win32.give_back(theirs)
        time.sleep(1)
        d.check("the pill comes over another program", self.asked_on_pill(f"看看 {Planner.site}/hours 几点开门"), h.view())
        d.check("the page opens", self.until(self.pages, 60))
        self.shot("reads")
        left, top, right, bottom = win32.rect(theirs)
        d.check("their program stays over it", win32.window_at((left + right) // 2, (top + bottom) // 2) == theirs, self.fronts)
        d.check("the answer is read under the pill", self.until(lambda: "10:00" in (h.js("document.getElementById('bubble').innerText") or ""), 60),
                [h.view(), Planner.heard[-1][-900:]])
        time.sleep(1.5)
        d.check("and stays to be read", not h.js("document.getElementById('bubble').hidden"), h.view())
        self.shot("answer")
        d.check("and kept in the chat", self.ended() and "10:00" in self.kept()[-1]["text"], self.kept()[-1]["text"])
        d.check("the window opened only to read is closed", self.until(lambda: not self.pages(), 10), [win32.title_of(w) for w in self.pages()])
        h.press("Esc")
        self.until(lambda: not self.pill.out, 15)
        note.kill()

    def several(self) -> None:
        from mibo.desk.page import PageView, tabs_of
        d, h, win32 = self.d, self.h, self.win32

        def names(w: int) -> list[str]:
            # A window going or a page being drawn answers nothing for a moment: the next sample has it.
            try:
                return [tab.name for tab in tabs_of(w)]
            except Exception:
                return []
        # The chat's window from the parts before, which would take these pages too, is closed by hand.
        for page in self.pages():
            win32.close(page)
        self.until(lambda: not self.pages(), 15)
        self.app._go_out("hide")
        note = subprocess.Popen(["notepad.exe"])
        theirs = self.until(lambda: next((w for w in win32.top_windows() if win32.class_of(w) == "Notepad" and win32.shown(w)), 0), 20)
        win32.place(theirs, 200, 140, 900, 600)
        win32.give_back(theirs)
        time.sleep(1)
        seen: dict[int, set[str]] = {}
        said, began, fronts = len(self.kept()), time.monotonic(), []

        def watch() -> bool:
            now = self.named(win32.foreground())
            if not fronts or fronts[-1][1] != now:
                fronts.append((round(time.monotonic() - began, 1), now))
            for w in self.pages():
                seen.setdefault(w, set()).update(names(w))
            return len(self.kept()) > said + 1 and not self.kept()[-1].get("pending") and self.kept()[-1]["role"] == "assistant" and self.desk.hands is None
        self.told, self.fronts = [], []
        d.check("the pill comes over another program", self.asked_on_pill(f"打开 {Planner.site}/hours 和 {Planner.site}/form，在表格里写上姓名，两页一起看"),
                h.view())
        d.check("the turn ends", self.until(watch, 120), [self.kept()[-1], Planner.heard[-1][-900:]])
        said = self.kept()[-1]["text"]
        d.check("both pages opened as tabs of one window", len(seen) == 1 and max(map(len, seen.values())) >= 2, {self.win32.title_of(w): sorted(t) for w, t in seen.items()})
        d.check("the model was told the second is a tab beside the first", "同一窗口" in said, said)
        d.check("the first page was read in its own tab after the second opened", "10:00 至 19:00" in said, [said, Planner.heard[-1][-900:]])
        d.log(f"the front while it worked, by seconds from the question: {fronts}")
        d.check("the browser is not in front at the end", win32.top_of(win32.foreground()) not in self.pages(), fronts)
        self.until(lambda: len(self.pages()) == 1 and len(names(self.pages()[0])) == 1, 10)
        stays = [name for w in self.pages() for name in names(w)]
        d.check("the tab only read is closed and the one written in stays", len(self.pages()) == 1 and len(stays) == 1 and "体验课报名" in stays[0], stays)
        if self.pages():
            self.page = self.pages()[0]
            view = PageView(self.page)
            view.look()
            fields = {n.name: n.value for i, n in view.nodes.items() if view.roles[i] == "textbox"}
            d.check("what it wrote stands in the tab it was written in", fields.get("姓名") == NEW_NAME, fields)
            self.shot("several")
            win32.close(self.page)
        h.press("Esc")
        self.until(lambda: not self.pill.out, 15)
        note.kill()

    def tabs(self, w: int) -> list[str]:
        """A window's tabs by their names; none for a window going or a page being drawn, which answers nothing for a moment."""
        from mibo.desk.page import tabs_of
        try:
            return [tab.name for tab in tabs_of(w)]
        except Exception:
            return []

    def over_notepad(self) -> subprocess.Popen:
        """The chat's window of the parts before closed by hand, and the person in a program of theirs."""
        win32 = self.win32
        for page in self.pages():
            win32.close(page)
        self.until(lambda: not self.pages(), 15)
        self.app._go_out("hide")
        note = subprocess.Popen(["notepad.exe"])
        theirs = self.until(lambda: next((w for w in win32.top_windows() if win32.class_of(w) == "Notepad" and win32.shown(w)), 0), 20)
        win32.place(theirs, 200, 140, 900, 600)
        win32.give_back(theirs)
        time.sleep(1)
        return note

    def pill_turn(self, words: str) -> tuple[str, dict[int, set[str]]]:
        """A question on the pill to the end of its turn: the answer, and every tab each window of the site showed meanwhile."""
        seen: dict[int, set[str]] = {}
        said = len(self.kept())

        def watch() -> bool:
            for w in self.pages():
                seen.setdefault(w, set()).update(self.tabs(w))
            return len(self.kept()) > said + 1 and not self.kept()[-1].get("pending") and self.kept()[-1]["role"] == "assistant" and self.desk.hands is None
        self.d.check("the pill comes over another program", self.asked_on_pill(words), self.h.view())
        self.d.check("the turn ends", self.until(watch, 120), [self.kept()[-1], Planner.heard[-1][-900:]])
        return self.kept()[-1]["text"], seen

    def glance(self) -> None:
        d, win32 = self.d, self.win32
        note = self.over_notepad()
        shown = {w for w in win32.top_windows() if win32.shown(w)}
        said, seen = self.pill_turn(f"瞄一眼 {Planner.site}/hours 和 {Planner.site}/form")
        d.check("both pages opened as tabs of one window", "同一窗口" in said and len(seen) == 1, [said, {win32.title_of(w): sorted(t) for w, t in seen.items()}])
        # A browser may ask before it closes a window of several tabs: nothing of it may stay.
        d.check("the window only read is closed whole, and nothing of it is left", self.until(
            lambda: not self.pages() and not {w for w in win32.top_windows() if win32.shown(w) and self.browser.is_browser(w)} - shown, 15),
                [(win32.title_of(w), win32.class_of(w)) for w in win32.top_windows() if win32.shown(w) and w not in shown])
        d.check("the browser is not in front at the end", not self.browser.is_browser(win32.top_of(win32.foreground())), self.named(win32.foreground()))
        self.h.press("Esc")
        self.until(lambda: not self.pill.out, 15)
        note.kill()

    def shown(self) -> None:
        d, win32 = self.d, self.win32
        note = self.over_notepad()
        said, seen = self.pill_turn(f"摆给我看 {Planner.site}/form，再查 {Planner.site}/hours")
        front = win32.top_of(win32.foreground())
        d.check("the page shown stays in front of them, in front of its window", "体验课报名" in win32.title_of(front), [self.named(front), said])
        d.check("the page read after it did not open over it", "另一个窗口" in said and "10:00 至 19:00" in said,
                [said, {win32.title_of(w): sorted(t) for w, t in seen.items()}])
        self.until(lambda: len(self.pages()) == 1, 10)
        stays = [self.tabs(w) for w in self.pages()]
        d.check("the page read is closed and the one shown stays alone", len(stays) == 1 and len(stays[0]) == 1 and "体验课报名" in stays[0][0],
                [(win32.title_of(w), self.tabs(w)) for w in self.pages()])
        self.shot("shown")
        for page in self.pages():
            win32.close(page)
        self.h.press("Esc")
        self.until(lambda: not self.pill.out, 15)
        note.kill()

    def again(self) -> None:
        d, win32 = self.d, self.win32
        for page in self.pages():
            win32.close(page)
        self.until(lambda: not self.pages(), 15)
        # The page written in stays after the turn, with the window.
        self.asked_in_chat(f"打开 {Planner.site}/hours 和 {Planner.site}/form，在表格里写上姓名，两页一起看")
        d.check("the turn ends", self.ended(), self.kept()[-1])
        self.until(lambda: len(self.pages()) == 1 and self.tabs(self.pages()[0]), 10)
        first = self.pages()
        d.check("the first turn's pages are tabs of one window", len(first) == 1 and "同一窗口" in self.kept()[-1]["text"],
                [self.kept()[-1]["text"], [(win32.title_of(w), self.tabs(w)) for w in first]])
        had = len(self.tabs(first[0])) if first else 0
        self.asked_in_chat(f"再瞄一眼 {Planner.site}/hours 和 {Planner.site}/form")
        d.check("the turn ends", self.ended(), self.kept()[-1])
        # Asked in the chat, the app goes to the taskbar and the window behind it comes in front: the chat's, which is no less its own.
        d.check("the next turn's pages are tabs of that window too", self.pages() == first and "同一窗口" in self.kept()[-1]["text"]
                and len(self.tabs(first[0])) in (had, had + 2),
                [self.kept()[-1]["text"], [(win32.title_of(w), self.tabs(w)) for w in self.pages()]])
        self.shot("again")
        for page in self.pages():
            win32.close(page)
        self.until(lambda: not self.pill.out, 15)

    def behind(self) -> None:
        d, win32 = self.d, self.win32
        note = self.over_notepad()
        fronts, watching = [], threading.Event()

        def watch() -> None:
            while not watching.is_set():
                front = win32.top_of(win32.foreground())
                now = (front, win32.title_of(front))
                if not fronts or fronts[-1] != now:
                    fronts.append(now)
                time.sleep(0.03)
        threading.Thread(target=watch, daemon=True).start()
        said, seen = self.pill_turn(f"背着看 {Planner.site}/hours，把 {Planner.site}/form 摆出来，再回头看门店页")
        watching.set()
        shown = next((n for n, (_w, title) in enumerate(fronts) if "体验课报名" in title), len(fronts))
        d.check("the page shown is a tab of the window of the page read before it", "同一窗口" in said,
                [said, {win32.title_of(w): sorted(t) for w, t in seen.items()}])
        d.check("once shown, the page in front of them never gave way to the other in its window", shown < len(fronts) and not any(
            w == fronts[shown][0] and "门店" in title for w, title in fronts[shown:]), [title for _w, title in fronts])
        d.check("the look answered with what was read, and the act opened the page anew in a window of its own",
                "先前读到的" in said and "另开了窗口" in said, [said, Planner.heard[-1][-900:]])
        front = win32.top_of(win32.foreground())
        d.check("the page shown is still in front of them", "体验课报名" in win32.title_of(front), self.named(front))
        d.check("the window opened anew only to read is closed at the end", self.until(lambda: len(self.pages()) == 1, 15),
                [(win32.title_of(w), self.tabs(w)) for w in self.pages()])
        self.shot("behind")
        for page in self.pages():
            win32.close(page)
        self.h.press("Esc")
        self.until(lambda: not self.pill.out, 15)
        note.kill()

    def lesson(self) -> None:
        d, h, win32 = self.d, self.h, self.win32
        page = self.browser.open_window(f"{Planner.site}/form")
        # Theirs, which they bring in front.
        from mibo.system import heldkeys
        heldkeys.over()
        win32.place(page, 60, 20, 1280, 800)
        win32.give_back(page)
        time.sleep(3)
        self.page = page
        self.asked_on_pill("教我填写")

        def drawn(words: str):
            showing = self.desk.guide.showing
            return showing and any(m.words and m.words.text == words and time.perf_counter() > m.drawn_at + 0.4 for m in showing.marks)
        d.check("the first place is shown on the page", self.until(lambda: drawn("填写姓名"), 60), [win32.title_of(self.desk.front), Planner.heard[-1][-900:]])
        time.sleep(0.8)
        self.shot("lesson")
        d.check("the pill has the key that hands over", h.js("document.getElementById('go').textContent") == "代我完成", h.view())
        h.hit("#go")
        d.check("the character goes on in the same page", self.until(lambda: self.pill.out and h.view() == "work", 30), h.view())
        self.shot("handed-over")
        d.check("the turn ends", self.ended(), self.kept()[-1])
        d.check("it says what it did", "已填写姓名和手机号码" in self.kept()[-1]["text"], [self.kept()[-1]["text"], Planner.heard[-1][-900:]])
        fields = self.fields()
        d.check("what it wrote stands in the fields", fields == {"姓名": "林夏", "手机号码": "13800001111"}, fields)
        self.shot("written")

    def fields(self) -> dict:
        from mibo.desk.page import PageView
        view = PageView(self.page)
        view.look()
        return {n.name: n.value for i, n in view.nodes.items() if view.roles[i] == "textbox"}

    def drawing(self) -> None:
        from mibo.cues import letters
        d, h, win32 = self.d, self.h, self.win32
        self.until(lambda: not self.pill.out, 15)
        win32.give_back(self.page)
        time.sleep(1)
        self.asked_on_pill("在付款按钮上画个圈")

        def stands():
            showing = self.desk.guide.showing
            return showing and showing.together and not showing.ended and len(showing.marks) == 2 and all(
                time.perf_counter() > mark.drawn_at + 0.4 for mark in showing.marks)
        d.check("the circle and the words are drawn", self.until(stands, 60), Planner.heard[-1][-900:])
        d.check("the words are written by hand, by the strokes the app carries", letters.writes("填写姓名"))
        self.ended()
        d.check("it stands after its turn, with the key that wipes it", self.until(lambda: h.js("document.getElementById('go').textContent") == "擦除", 15)
                and stands(), h.view())
        time.sleep(3)
        self.shot("drawing")
        h.hit("#go")
        d.check("the key wipes it", self.until(lambda: self.desk.guide.showing.ended == "wiped", 5), self.desk.guide.showing.ended)
        d.check("and the pill goes with it", self.until(lambda: not self.pill.out, 5), h.view())
        win32.close(self.page)

    def document(self) -> None:
        from docx import Document
        d = self.d
        said = len(self.kept())
        self.asked_in_chat(f"看看 {Planner.site}/hours，把营业时间做成一份 Word 文档")
        self.until(lambda: len(self.kept()) > said + 1, 90)
        d.check("the turn ends", self.ended(), self.kept()[-1])
        made = next(iter(Path(d.home).rglob(PAPER)), None)
        words = [cell.text for table in Document(str(made)).tables for row in table.rows for cell in row.cells] if made else []
        d.check("the document holds what the page says", "10:00 至 19:00" in words, [words, Planner.heard[-3:]])
        self.come_to_app()
        d.check("it is given in the chat, with its first page", d.until("!!document.querySelector('.chat-main .made-card .fv-page')", 20))
        d.click(".chat-main .made-card")
        d.check("and opens beside it", d.until("!!document.querySelector('.reply-panel .fv-page')", 10))
        time.sleep(1.5)
        self.shot("document")

    def yours(self, stop: bool = False) -> None:
        from mibo.system import heldkeys
        d, h, win32 = self.d, self.h, self.win32
        theirs = self.browser.open_window(THEIRS)
        heldkeys.over()
        win32.place(theirs, 60, 20, 1280, 800)
        win32.give_back(theirs)
        time.sleep(3)
        d.check("the pill comes up over their page", self.asked_on_pill(f"交给我登录 {SIGN_IN}，登录好后接着打开 python/cpython 的 Issues"), h.view())

        def words() -> str:
            return h.js("document.getElementById('words').textContent") or ""
        turn = d.check("the pill says it is their turn", self.until(lambda: h.view() == "paused" and "轮到你" in words(), 90),
                       [h.view(), words(), Planner.heard[-1][-900:]])
        d.check("it names what is theirs and Continue stands", "登录 GitHub" in words() and h.js("!document.getElementById('go').hidden"), words())
        sign_in = win32.top_of(win32.foreground())
        d.check("the sign-in page is in front of them", "Sign in" in win32.title_of(sign_in), self.named(sign_in))
        time.sleep(1)
        self.shot("your-turn")
        if not turn:
            return
        # The person leaves signing in for later: the tab closed by its keys, and back to their own page.
        closed = time.monotonic()
        h.press("Ctrl", "W")
        d.check("the sign-in page is closed", self.until(lambda: not win32.alive(sign_in), 10), self.named(win32.foreground()))
        win32.give_back(theirs)
        if stop:
            # Esc twice from their own window, before they rest: the close is never waited on past it.
            h.press("Esc")
            time.sleep(0.3)
            h.press("Esc")
            d.check("their Esc twice ends the run", self.until(lambda: self.desk.hands is None, 30), self.named(win32.foreground()))
            time.sleep(8)
            d.check("nothing goes on after it", not Planner.resumed, Planner.heard[-1][-900:])
            d.check("their page is left as it was", "Issues" not in win32.title_of(theirs), win32.title_of(theirs))
            self.shot("stopped")
            win32.close(theirs)
            self.until(lambda: not self.pill.out, 15)
            return
        d.check("the same task goes on by itself", self.until(lambda: Planner.resumed, 60), Planner.heard[-1][-900:])
        at, told = Planner.resumed or (closed, "")
        d.log(f"went on {at - closed:.1f} s after the sign-in page was closed, with no message of theirs")
        now = told.partition("In front of them now:")[2]
        if not now:
            d.log(f"in front: {self.named(win32.foreground())}; before: {self.named(self.desk.before())}; page_front: {self.desk._front_page()}")
        d.check("with a fresh look at the page in front of them", "github.com/python/cpython" in now, told[-900:])
        d.check("nothing is signed in", re.search(r'link "Sign in', now), now[:900])
        d.check("the turn ends", self.ended(), self.kept()[-1])
        d.check("the task is done in the same turn", "已接着打开" in self.kept()[-1]["text"], [self.kept()[-1]["text"], Planner.heard[-1][-900:]])
        d.check("their page is at its issues", self.until(lambda: "Issues" in win32.title_of(theirs), 15), win32.title_of(theirs))
        self.shot("went-on")
        win32.close(theirs)
        h.press("Esc")
        self.until(lambda: not self.pill.out, 15)


PARTS = {"chat": Way.chat, "answered": Way.answered, "pill": Way.read, "lesson": Way.lesson, "drawing": Way.drawing, "document": Way.document,
         "several": Way.several, "glance": Way.glance, "shown": Way.shown, "again": Way.again, "behind": Way.behind, "yours": Way.yours,
         "yours_stopped": lambda way: way.yours(stop=True)}
# Parts on real public sites, run when named: their pages change without notice.
REAL_SITES = {"yours", "yours_stopped"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--browser", choices=("edge", "chrome", "firefox"), required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--only", default=",".join(part for part in PARTS if part not in REAL_SITES))
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("it presses real keys: run it on a hosted runner")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.stdout.reconfigure(encoding="utf-8")
    # SPI_SETCLIENTAREAANIMATION, off on a server, on on a person's computer.
    pill_check.user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 2)
    import outside
    from pen_check import resize_screen
    from window_driver import CONNECT, run

    from mibo.cues import layer
    from mibo.system import browser, win32
    resize_screen((1920, 1080))
    for hwnd in win32.top_windows():
        if win32.shown(hwnd) and win32.class_of(hwnd) == "ConsoleWindowClass":
            pill_check.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
    # The marks are kept out of pictures of the screen, but not of these.
    layer.WDA_EXCLUDEFROMCAPTURE = 0
    outside.ended(args.browser)
    # The person's browser and their profile in it.
    profile, start = Path(tempfile.mkdtemp(prefix="whole-way-")), browser._start
    browser.default = lambda: outside.program(args.browser)
    browser._start = lambda command: start([command[0], *outside.arguments(args.browser, profile), *command[1:]])
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Planner.site = f"http://127.0.0.1:{server.server_port}"

    def steps(d) -> None:
        d.log(f"Mibo from {Path(browser.__file__).parents[1]}")
        d.js(CONNECT % json.dumps({"provider": "other", "apiKey": "fake-local-key", "baseUrl": d.model_url, "model": "fake-model", "lang": "zh"}))
        d.until("!!window.smokeConnected && window.smokeConnected.configured === true", 90)
        d.until("(() => { window.dispatchEvent(new Event('focus'));"
                " return !!document.querySelector('#chat-view .chat-empty:not([hidden]) .chat-input'); })()", 60)
        time.sleep(3)
        way = Way(d, out, args.browser)
        # The page was drawn before its language was chosen.
        d.js("location.reload(); true")
        d.until("paI18n.lang === 'zh' && !!document.querySelector('.chat-main .chat-input')", 60)
        time.sleep(2)
        # Another program fills the screen behind the app's window, as at most desks; not the app's own child, which is told by it.
        plain = Path(tempfile.mkdtemp()) / "plain.pyw"
        plain.write_text(pill_check.PLAIN.replace("#c81e5a", "#dfe4e8"), encoding="utf-8")
        subprocess.run(["cmd", "/c", "start", "", shutil.which("pythonw"), str(plain)], check=True)
        way.until(lambda: any(way.win32.title_of(w) == "Plain" for w in way.win32.top_windows()), 20)
        # Theirs, which stays open: a browser is running when a task begins, and has given its page's controls once.
        first = browser.open_window("about:blank")
        pill_check.user32.ShowWindow(first, 6)
        for part in args.only.split(","):
            d.log(f"-- {part}")
            try:
                PARTS[part](way)
            except Exception as error:
                import traceback
                way.shot(f"{part}-stopped")
                d.check(f"{part} goes through", False, repr(error))
                d.log(traceback.format_exc())
                d.log("\n".join(Planner.told[-6:]))
                way.desk.guide.off("over")
                way.until(lambda: not way.pill.out, 60)
        for left in (first, *(w for w in way.win32.top_windows() if way.win32.title_of(w) == "Plain")):
            way.win32.close(left)
        d.log("\n".join(Planner.told[-3:]) if d.failed else "")
    code = run(Path(tempfile.mkdtemp(prefix="mibo-way-")), steps, out=out, on_screen=True, lang="zh", model=Planner)
    outside.ended(args.browser)
    return code


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    # The threads of a browser's window and of the pill do not all end with this.
    os._exit(code)
