"""The pill at the top of the screen on a computer nobody is using: python tools/pill_check.py [--out DIR] [--only keys,work,states] [--lang zh]

Windows only. It presses real keys and moves the pointer, so it runs on a hosted runner (.github/workflows/window.yml),
never on a desk in use. `mibo start` opens on a scratch home with a stand-in model.

- keys: another program stands in front and the shortcut brings the line up over it: how long from the press until the
  cursor is in it, where it stands, that the picture of that program goes along when it is asked for, that the same keys and
  Esc give the focus back to the program that had it, and that keys another program has registered stay its own.
- work: the character works in a page of the installed Edge (a local page, a profile of its own): the pill comes up under
  the browser's toolbar and the app's window goes to the taskbar; the mouse over the page pauses the run and rest lets it
  go on and says so, a key waits for Continue, Stop beside both; what is typed on the pill reaches the run; a question is
  answered under it; dragged, it stays; Esc twice stops the run from any program; and the window comes back behind the one in
  front while the reply's first sentence stands under the pill. At 100, 150 and 200 % and in a contrast theme, with a
  picture of the screen for each.
- starts: apps started afresh, whose first act is the shortcut, at once and after a pause: how long from the press until the
  pill's pixels are on the screen, and whether it stays; then the first press after the scale changed, and one as it goes.
- states: every state over a white page, a dark one and a busy desktop, at 100 and 150 %, as one picture each.

The exit status is the number of failed checks.
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import functools
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replymodel import ReplyModel, call, words_of

# From the keys to the cursor in the box, with the app at rest, in ms.
LIMIT_MS = 300
PRESSES = 12
# The other program: one window with a box to type in, whose text it keeps in a file.
OTHER = """
import sys, tkinter
root = tkinter.Tk(); root.title("Harbour log"); root.geometry("640x420+120+200"); root.configure(bg="#c81e5a")
root.attributes("-topmost", True); root.after(1500, lambda: root.attributes("-topmost", False))
box = tkinter.Text(root, height=6); box.pack(padx=40, pady=60); box.focus_set()
def keep():
    open(sys.argv[1], "w", encoding="utf-8").write(box.get("1.0", "end-1c")); root.after(60, keep)
keep(); root.mainloop()
"""
# Another program with keys of its own: it says once they are its, and holds them until it is ended.
HOLDER = """
import ctypes, sys, time
print(ctypes.windll.user32.RegisterHotKey(None, 1, 0x4003, ord("M")), flush=True); time.sleep(600)
"""
# What the page notes: when its box has the cursor, looked for at each frame from the moment it is shown or has the focus.
WATCH = """window.came = []; document.getElementById('input').value = '';
(() => {
  const look = () => {
    const since = Date.now();
    (function step() {
      if (document.hasFocus() && document.activeElement.id === 'input') came.push(Date.now());
      else if (Date.now() - since < 2000) requestAnimationFrame(step);
    })();
  };
  addEventListener('focus', look);
  document.addEventListener('visibilitychange', () => document.hidden || look());
})(); true"""
# A page that never stands still, as one is that is worked in: the time left counts down.
PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>体验课报名 - 木合陶艺</title><style>
body { margin:0; font:14px/1.7 "Segoe UI","Microsoft YaHei UI",sans-serif; color:#22302b; background:#fbfbf9 }
header { display:flex; align-items:center; gap:34px; height:78px; padding:0 56px; background:#fff; border-bottom:1px solid #dfe4e0 }
header b { font-size:20px; letter-spacing:2px; margin-right:auto } main { display:flex; gap:80px; padding:44px 120px }
.pic { width:300px; height:420px; border-radius:4px; background:linear-gradient(#d9ddd3 66%,#b7a088 66%) }
h1 { margin:0 0 20px; font-size:26px } label { display:block; margin-bottom:14px; color:#5f6d67; font-size:13px }
input { display:block; width:420px; height:40px; margin-top:4px; padding:0 12px; border:1px solid #dfe4e0; border-radius:4px; font:15px inherit }
.dark body { color:#e6ebe8; background:#171a19 } .dark header { background:#1c201e; border-color:#39423e } .dark input { color:#e6ebe8; background:#1f2422; border-color:#39423e }
</style><script>document.documentElement.classList.toggle("dark", location.search === "?dark"); let left = 900;
setInterval(() => {
  document.querySelector("#left").textContent = `请在 ${left -= 5} 秒内提交。`;
  document.title = `体验课报名（${left}）- 木合陶艺`;
}, 5000)</script><header><b>木合陶艺</b><span>课程</span><span>作品</span><span>门店</span><span>我的预约</span></header>
<main><div class="pic"></div><form onsubmit="return false"><h1>体验课报名</h1><p id="left"></p><label>姓名<input value="林夏"></label>
<label>手机号码<input id="phone"></label><label>课程<input value="拉坯体验（2 小时）"></label><label>上课日期<input value="2027 年 1 月 7 日（周四）"></label></form></main></html>"""
VK = {"Ctrl": 0x11, "Alt": 0x12, "Shift": 0x10, "Space": 0x20, "Esc": 0x1B, "Tab": 0x09, "Enter": 0x0D, "Down": 0x28}
user32 = ctypes.WinDLL("user32")


class Work(ReplyModel):
    """The stand-in model: a request that names the form is worked in Edge by looks that change nothing, until `release`."""
    release: ClassVar[threading.Event] = threading.Event()
    heard: ClassVar[list[str]] = []

    def answer(self, sent):
        messages = sent.get("messages") or []
        system = next((words_of(m) for m in messages if m.get("role") == "system"), "")
        if system.startswith("You operate one program's window"):
            asked = words_of(messages[-1])
            if '"reply"' in asked:
                self.heard.append(asked)
                return "program", json.dumps({"note": "修改上课日期", "reply": "已将日期改为 1 月 8 日（周五）。",
                                              "actions": [{"do": "wait", "seconds": 2}]}, ensure_ascii=False)
            if self.release.is_set():
                return "program", json.dumps({"note": "核对", "actions": [{"do": "done", "success": True, "result": "已填写报名表。"}]},
                                             ensure_ascii=False)
            # A run has so many calls of the model: each takes its time, for the hand to do all it does meanwhile.
            self.release.wait(5)
            return "program", json.dumps({"note": "填写报名表", "actions": [{"do": "wait", "seconds": 6}]}, ensure_ascii=False)
        if system.startswith("You sort ONE program file"):
            return "kind", json.dumps({"kind": "other"})
        return super().answer(sent)

    def plan(self, asked, results):
        if asked.rfind("tide") > asked.rfind("报名"):
            return "六点零五分。\n\n下一次低潮在十八点二十分，届时水位约 0.4 米。"
        if not results:
            return call("use_program", task="填写报名表", program="Edge")
        return "报名表已填写完成，上课日期为 1 月 8 日（周五）。\n\n- 课程：拉坯体验（2 小时）\n- 人数：2 人\n\n请核对后提交。"


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        data = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:
        pass


class Hand:
    """The person's keys and mouse, and what is seen of the app."""

    def __init__(self, d, out: Path) -> None:
        from mibo.system import win32
        self.d, self.out, self.win32, self.app, self.pill = d, out, win32, d.app, d.app.pill

    @staticmethod
    def until(true, seconds: float = 10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if value := true():
                return value
            time.sleep(0.02)
        return None

    @staticmethod
    def press(*names: str) -> float:
        """Real keys that carry no mark of Mibo's: the person's."""
        at = time.time()
        keys = [VK.get(name) or ord(name) for name in names]
        for key in keys:
            user32.keybd_event(key, 0, 0, 0)
        for key in reversed(keys):
            user32.keybd_event(key, 0, 2, 0)
        return at

    @staticmethod
    def point(x: int, y: int) -> None:
        """The mouse on its way there, as a hand moves it."""
        at = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(at))
        for n in range(1, 13):
            goes = (round(at.x + (x - at.x) * n / 12), round(at.y + (y - at.y) * n / 12))
            wide, high = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
            user32.mouse_event(0x8001, round(goes[0] * 65535 / (wide - 1)), round(goes[1] * 65535 / (high - 1)), 0, 0)
            time.sleep(0.015)

    def click(self, x: int, y: int) -> None:
        self.point(x, y)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)

    def js(self, script: str):
        return self.pill.window.evaluate_js(script)

    def where(self, selector: str) -> tuple[int, int, int, int]:
        """A part of the pill on the screen, device px."""
        box = self.js(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                      " return [r.left, r.top, r.right, r.bottom].map((v) => Math.round(v * devicePixelRatio)); })()")
        left, top, *_ = self.win32.rect(self.pill.hwnd)
        return left + box[0], top + box[1], left + box[2], top + box[3]

    def hit(self, selector: str) -> None:
        # Once it stands: the pill takes 0.2 s from one width to the next.
        self.until(lambda: self.where(selector) == (time.sleep(0.1), self.where(selector))[1])
        left, top, right, bottom = self.where(selector)
        self.click((left + right) // 2, (top + bottom) // 2)

    def type(self, text: str) -> None:
        for char in text:
            self.press(char.upper()) if char.isascii() and char.isalnum() else self.unicode(char)
            time.sleep(0.01)

    def unicode(self, char: str) -> None:
        inputs = (self.win32.INPUT * 2)()
        for n, one in enumerate(inputs):
            one.type = 1
            one.u.ki = self.win32.KEYBDINPUT(wScan=ord(char), dwFlags=0x4 | 2 * n)
        user32.SendInput(2, inputs, ctypes.sizeof(self.win32.INPUT))

    def shot(self, name: str) -> None:
        from PIL import ImageGrab
        ImageGrab.grab().save(self.out / f"{name}.png")

    def view(self) -> str:
        return self.js("document.body.dataset.view") or ""


def taskbar_button(win32, hwnd: int) -> bool:
    """Whether the taskbar's rules give a window a button: visible, and an app window, or one neither owned, a tool window nor
    one that takes no focus. https://learn.microsoft.com/windows/win32/shell/taskbar#managing-taskbar-buttons"""
    ex = win32.user32.GetWindowLongPtrW(hwnd, -20)
    # WS_EX_APPWINDOW; WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE.
    return bool(win32.user32.IsWindowVisible(hwnd)) and (bool(ex & 0x40000) or not (win32.owner_of(hwnd) or ex & 0x08000080))


def own_windows(win32) -> list[dict]:
    """Every top-level window of this process, as the taskbar would take it."""
    return [{"hwnd": hwnd, "class": win32.class_of(hwnd)[:40], "title": win32.title_of(hwnd)[:30],
             "visible": bool(win32.user32.IsWindowVisible(hwnd)), "iconic": win32.minimized(hwnd), "owner": win32.owner_of(hwnd),
             "ex": hex(win32.user32.GetWindowLongPtrW(hwnd, -20) & 0xFFFFFFFF), "button": taskbar_button(win32, hwnd)}
            for hwnd in win32.top_windows() if win32.pid_of(hwnd) == os.getpid()]


def our_buttons() -> list:
    """The taskbar's buttons for this Python's windows, as UI Automation gives them (Windows 11's TaskListButtonAutomationPeer,
    Windows 10's MSTaskListWClass)."""
    from mibo.system import uia
    a, tray = uia.automation(), user32.FindWindowW("Shell_TrayWnd", None)
    found = list(uia.element(tray).FindAll(a.TreeScope.Descendants, a.PropertyCondition(
        a.AutomationElement.ClassNameProperty, "Taskbar.TaskListButtonAutomationPeer")))
    if not found:
        task_list = tray
        for cls in ("ReBarWindow32", "MSTaskSwWClass", "MSTaskListWClass"):
            task_list = user32.FindWindowExW(task_list, None, cls, None)
        found = list(uia.element(task_list).FindAll(a.TreeScope.Children, a.Condition.TrueCondition))
    return [one for one in found if str(one.Current.Name).startswith(("Python", "Mibo"))]


def listed() -> tuple[int, list[str]]:
    """How many windows the taskbar itself lists under this Python, by its buttons' names: "Python - 2 running windows" where it
    combines them, a window's title where it does not."""
    names = [str(one.Current.Name) for one in our_buttons()]
    return sum(int(m.group(1)) if (m := re.search(r"(\d+) running window", name)) else 1 for name in names), names


def previews(h: Hand, name: str) -> None:
    """A picture of the previews the taskbar shows of the app's windows, the pointer resting on its button."""
    box = our_buttons()[0].Current.BoundingRectangle
    h.point(round(box.X + box.Width / 2), round(box.Y + box.Height / 2))
    time.sleep(2)
    h.shot(name)
    h.point(1300, 1000)
    time.sleep(1)


class TaskbarWatch:
    """The app's taskbar buttons while it works: which of its windows the system's rules give one, looked at every frame, and
    how many the taskbar lists, a few times a second, against how many it should: the app window's, and those of other Python
    programs this check started. A button the taskbar keeps for a window the rules give none is caught by the second."""

    def __init__(self, win32, app) -> None:
        self.win32, self.app = win32, app
        self.seen: list = []
        self.wrong: list = []
        self.counts: list = []
        self.miscounted: list = []
        self._over = threading.Event()
        self._since = time.monotonic()
        self._threads = [threading.Thread(target=self._look, daemon=True), threading.Thread(target=self._count, daemon=True)]
        for thread in self._threads:
            thread.start()

    def _at(self) -> float:
        return round(time.monotonic() - self._since, 2)

    def _look(self) -> None:
        last = None
        while not self._over.wait(0.01):
            rows = own_windows(self.win32)
            now = [(r["hwnd"], r["title"]) for r in rows if r["button"]]
            if now != last:
                last = now
                self.seen.append([self._at(), now])
                if any(hwnd != self.app._main_hwnd for hwnd, _ in now):
                    self.wrong.append([self._at(), rows])

    def _expected(self) -> int:
        exe, win32 = sys.executable.lower(), self.win32
        others = [h for h in win32.top_windows() if win32.pid_of(h) != os.getpid() and taskbar_button(win32, h)
                  and win32.exe_of(win32.pid_of(h)).lower() == exe]
        return sum(r["button"] for r in own_windows(win32)) + len(others)

    def _count(self) -> None:
        last, off = None, 0
        while not self._over.wait(0.25):
            (count, names), expected = listed(), self._expected()
            if (count, expected) != last:
                last = (count, expected)
                self.counts.append([self._at(), count, expected, names])
            # The taskbar takes a moment to follow a window that comes or goes.
            off = off + 1 if count != expected else 0
            if off == 3:
                self.miscounted.append([self._at(), count, expected, names, own_windows(self.win32)])

    def end(self) -> None:
        self._over.set()
        for thread in self._threads:
            thread.join(5)


def keys(h: Hand) -> None:
    from PIL import Image

    from mibo.panels import compose
    d, app, pill, win32, until, press, js = h.d, h.app, h.pill, h.win32, h.until, h.press, h.js
    app._go_out("hide")
    written, script = h.out / "typed.txt", h.out / "other.pyw"
    script.write_text(OTHER, encoding="utf-8")
    # Not the app's own child: the screenshot's process is one, and is told by it.
    subprocess.run(["cmd", "/c", "start", "", str(Path(sys.executable).with_name("pythonw.exe")), str(script), str(written)], check=True)
    theirs = until(lambda: next((w for w in win32.top_windows() if win32.shown(w) and win32.title_of(w) == "Harbour log"), 0), 30)
    left, top, right, _ = win32.rect(theirs)
    h.click((left + right) // 2, top + 100)
    d.check("another program is in front", until(lambda: win32.foreground() == theirs))
    win32.clipboard_put(win32.clipboard_text("Low tide at 06:12."))
    d.check("the keys are the app's", app.summon.state()["why"] == "" and app.summon.held == "Ctrl+Alt+Space", app.summon.state())
    # The pill is made a while after the start.
    until(lambda: pill.window is not None and pill.hwnd, 60)
    time.sleep(3)

    def up() -> bool:
        return pill.out and win32.foreground() == pill.hwnd

    def gone() -> bool:
        return not pill.out and win32.foreground() == theirs
    value = "document.getElementById('input').value"
    first = press("Ctrl", "Alt", "Space")
    d.check("the keys bring the pill up in front", until(up), {"ms": round((time.time() - first) * 1000)})
    time.sleep(1)
    h.shot("keys")
    area, box = win32.monitors()[0], h.where("#pill")
    d.check("it is a line of 240 at the top middle, over the window on the desktop", box[2] - box[0] == 240 and abs((box[0] + box[2]) - (area["left"] + area["right"])) <= 2
            and area["top"] <= box[1] < box[3] <= top, {"pill": box, "window": win32.rect(theirs), "area": area})
    d.check("the person counts as at the app", app.attended())
    (h.out / "window.png").write_bytes(compose.window_picture(app.front_window))
    with Image.open(h.out / "window.png") as picture:
        d.check("its picture is of the other program's window alone", picture.convert("RGB").getpixel((20, picture.height - 20))
                == (0xC8, 0x1E, 0x5A), picture.size)
    press("Down")
    press("Enter")
    d.check("the arrow down and Enter take its picture along", until(lambda: js("!document.getElementById('picture').hidden")))
    h.shot("keys-added")
    h.type("low tide?")
    press("Enter")
    d.check("the answer is read under it", until(lambda: "十八点二十分" in (js("document.getElementById('bubble').innerText") or ""), 30))
    time.sleep(0.5)
    h.shot("keys-answer")
    press("Esc")
    d.check("Esc puts it away and gives the focus back", until(gone))
    press("X")
    d.check("the other program takes what is typed", until(lambda: written.read_text(encoding="utf-8") == "x"), written.read_text(encoding="utf-8"))
    press("Ctrl", "Alt", "Space")
    until(up)
    time.sleep(0.6)
    press("Ctrl", "Alt", "Space")
    d.check("so do the same keys", until(gone))
    press("Ctrl", "Alt", "Space")
    until(up)
    time.sleep(0.6)
    h.click(left + 60, top + 100)
    d.check("a press on the other program puts it away", until(gone))

    press("Ctrl", "Alt", "Space")
    until(up)
    js(WATCH)
    took, typed = [], []
    for _ in range(PRESSES):
        press("Ctrl", "Alt", "Space")
        until(gone)
        # At rest: its page is suspended.
        time.sleep(1.5)
        at = press("Ctrl", "Alt", "Space")
        until(up)
        press("H")
        time.sleep(0.8)
        came = [when for when in js("came") if when >= at * 1000 - 1]
        took.append(round(came[0] - at * 1000) if came else None)
        typed.append(js(value))
    known = [ms for ms in took if ms is not None]
    said = {"ms": took, "median": statistics.median(known) if known else None}
    (h.out / "times.json").write_text(json.dumps(said), encoding="utf-8")
    d.check(f"the cursor is in the box within {LIMIT_MS} ms of the keys", len(known) == PRESSES and max(known) <= LIMIT_MS, said)
    d.check("a letter typed as it comes up is in the box", typed == ["h" * n for n in range(1, PRESSES + 1)], typed)
    press("Esc")
    d.check("Esc puts it away with words in its box too", until(gone))

    # As it is put away, its window's leaving is still being heard.
    kept = []
    for wait in (0.25, 0.3, 0.4, 0.5):
        press("Ctrl", "Alt", "Space")
        until(up)
        time.sleep(0.6)
        press("Esc")
        time.sleep(wait)
        press("Ctrl", "Alt", "Space")
        until(up, 2)
        time.sleep(0.5)
        kept.append(up())
        press("Esc")
        until(gone)
        time.sleep(0.5)
    d.check("pressed again as it goes, it comes back and stays", all(kept), kept)

    holder = subprocess.Popen([sys.executable, "-c", HOLDER], stdout=subprocess.PIPE, text=True)
    d.check("another program has keys of its own", holder.stdout.readline().strip() == "1")
    refused = ""
    try:
        app.summon.change("Ctrl+Alt+M")
    except ValueError as error:
        refused = str(error)
    d.check("they stay its own, and the ones before work", refused == "summon_taken" and app.summon.held == "Ctrl+Alt+Space", refused)
    holder.kill()
    holder.wait()
    app.summon.change("Ctrl+Alt+M")
    press("Ctrl", "Alt", "M")
    d.check("once free they can be chosen, and bring it up", until(up))
    time.sleep(0.6)
    press("Esc")
    until(gone)
    app.summon.turn(False)
    app.summon.state()
    press("Ctrl", "Alt", "M")
    time.sleep(1)
    d.check("turned off, the keys do nothing", not pill.out)
    app.summon.change("Ctrl+Alt+Space")
    win32.close(theirs)


def scaled(percent: int) -> int:
    """The main screen's scale, as Settings sets it (SPI_SETLOGICALDPIOVERRIDE counts steps from the recommended one); the one
    it has then, as a small screen goes no higher than its own most."""
    step = {100: 0, 125: 1, 150: 2, 175: 3, 200: 4}[percent]
    user32.SystemParametersInfoW(0x009F, step, None, 1)
    time.sleep(2.5)
    from mibo.system import win32
    win32.dpi_aware()
    return round(100 * win32.scale_of(user32.GetDesktopWindow()))


class HIGHCONTRASTW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("lpszDefaultScheme", wintypes.LPWSTR)]


def contrast(on: bool) -> None:
    theme = HIGHCONTRASTW(ctypes.sizeof(HIGHCONTRASTW), 1 if on else 0, "High Contrast Black")
    user32.SystemParametersInfoW(0x43, theme.cbSize, ctypes.byref(theme), 2)
    time.sleep(5)


def opened(win32, how: str) -> int:
    """The page in an Edge of its own, filling the screen; `how`: "" or "?dark"."""
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    edge = next(p for p in (Path(os.environ[v]) / "Microsoft/Edge/Application/msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles")) if p.exists())
    before = set(win32.top_windows())
    subprocess.Popen([str(edge), f"--user-data-dir={tempfile.mkdtemp(prefix='mibo-pill-edge-')}", "--no-first-run", "--no-default-browser-check",
                      "--disable-sync", "--start-maximized", "--new-window", f"http://127.0.0.1:{site.server_address[1]}/booking{how}"])
    return Hand.until(lambda: next((w for w in win32.top_windows() if w not in before and win32.shown(w) and "木合陶艺" in win32.title_of(w)), 0), 60)


def busy_desktop(out: Path) -> None:
    """A desktop of many colours, as a photograph is one."""
    import random

    from PIL import Image, ImageDraw
    picture, dice = Image.new("RGB", (1920, 1080), "#33573a"), random.Random(11)
    draw = ImageDraw.Draw(picture)
    for _ in range(2600):
        x, y, wide = dice.randrange(1920), dice.randrange(1080), dice.randrange(8, 46)
        colour = dice.choice(["#f6f1e6", "#e4563f", "#f3c64b", "#e79ab4", "#8f7fd0", "#24452f", "#4c7038", "#6d9a4c"])
        draw.ellipse((x, y, x + wide, y + round(wide * 0.7)), fill=colour)
    picture.save(out / "desktop.png")
    user32.SystemParametersInfoW(0x14, 0, str(out / "desktop.png"), 3)


def stands(pill) -> dict:
    """How the pill's window and its page are, for a check that failed."""
    from mibo.system import win32
    box = wintypes.RECT()
    kind = user32.GetWindowRgnBox(pill.hwnd, ctypes.byref(box))
    page = pill.window.evaluate_js("""({ body: document.body.className, view: document.body.dataset.view, ratio: devicePixelRatio, hidden: document.hidden,
      focus: document.hasFocus(), at: document.activeElement.id, wide: innerWidth })""")
    return {"out": pill.out, "page": page, "window": win32.rect(pill.hwnd), "shown": win32.shown(pill.hwnd), "parts": pill.parts[:2],
            "region": [kind, box.left, box.top, box.right, box.bottom], "front": win32.title_of(win32.foreground()), "keys": win32.foreground() == pill.hwnd}


PLAIN = """
import tkinter
root = tkinter.Tk(); root.title("Plain"); root.configure(bg="#c81e5a"); root.state("zoomed"); root.mainloop()
"""


# The pill's ground and its face (pill.css).
GROUND, SHELL = (30, 32, 38), (238, 241, 245)


def of_colour(picture, colour: tuple) -> int:
    """How many pixels of a picture have a colour, give or take a shade."""
    from PIL import ImageChops
    one, two, three = (band.point([255 * (abs(value - want) < 3) for value in range(256)]) for band, want in zip(picture.convert("RGB").split(), colour))
    return ImageChops.darker(ImageChops.darker(one, two), three).histogram()[255]


def drawn(picture, percent: int) -> bool:
    """Whether a pill stands in a picture of the screen."""
    return of_colour(picture, GROUND) > 0.15 * percent ** 2 and of_colour(picture, SHELL) > 0.01 * percent ** 2


def on_screen(percent: int) -> bool:
    """Whether the pill's own pixels are at the top middle of the screen."""
    from PIL import ImageGrab
    middle, wide = user32.GetSystemMetrics(0) // 2, round(1.4 * percent)
    return drawn(ImageGrab.grab((middle - wide, 0, middle + wide, wide)), percent)


def seen_after(percent: int, act) -> dict:
    """`act` done: ms until the pill is on the screen, None within 10 s, and whether it is there 2 s later."""
    at = time.perf_counter()
    act()
    ms = None
    while ms is None and time.perf_counter() - at < 10:
        if on_screen(percent):
            ms = round((time.perf_counter() - at) * 1000)
    time.sleep(2)
    return {"ms": ms, "stays": on_screen(percent)}


def first(out: Path, percent: int, pause: float) -> None:
    """One app started afresh in this process, on a screen of `percent`."""
    import scratchhome

    from mibo.app import welcome
    from mibo.system import win32
    from mibo.window import app as appwindow
    out.mkdir(parents=True, exist_ok=True)
    os.environ.update(scratchhome.make(out / "home"))
    os.environ["AGENT_LANG"] = "zh"
    made: list = []

    class Watched(appwindow.AppWindow):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            made.append(self)
    welcome.appwindow.AppWindow = Watched

    def keys() -> None:
        Hand.press("Ctrl", "Alt", "Space")

    def work(app) -> None:
        """As a run shows it (desk/strip.py): with no keys pressed."""
        app.pill._come(False)
        app.pill._say({"on": "work", "doing": "填写报名表", "halted": "", "rests": False, "busy": False, "reply": [0, ""], "chat": ""})

    def hand() -> None:
        began, told = time.monotonic(), {}
        app = Hand.until(lambda: made and made[0].summon.held and made[0], 60)
        told["keys held after s"] = round(time.monotonic() - began, 1)
        plain = next(w for w in win32.top_windows() if win32.title_of(w) == "Plain")
        if pause:
            time.sleep(pause)
            win32.give_back(plain)
            time.sleep(0.5)
        told["first"] = seen_after(percent, keys)
        if not told["first"]["stays"]:
            from PIL import ImageGrab
            ImageGrab.grab().save(out / "missed.png")
        time.sleep(6)
        win32.give_back(plain)
        time.sleep(1)
        other = 150 if percent == 100 else 100
        scaled(other)
        win32.give_back(plain)
        time.sleep(0.5)
        told["after a change of scale"] = seen_after(other, keys)
        Hand.press("Esc")
        # On its way out, which takes it 0.2 s.
        time.sleep(0.1)
        told["as it goes"] = seen_after(other, keys)
        told["then"] = stands(app.pill)
        Hand.press("Esc")
        Hand.until(lambda: not app.pill.out)
        scaled(percent)
        win32.give_back(plain)
        time.sleep(0.5)
        told["for work, after a change of scale"] = seen_after(percent, lambda: work(app))
        (out / "told.json").write_text(json.dumps(told, ensure_ascii=False), encoding="utf-8")
        app.close()
    threading.Thread(target=hand, daemon=True).start()
    welcome.main([])


def starts(out: Path, count: int, percent: int) -> int:
    """`count` apps started afresh for a press at once and as many for one after a pause; how many presses failed."""
    plain = subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), "-c", PLAIN])
    time.sleep(3)
    if (has := scaled(percent)) != percent:
        raise SystemExit(f"this screen goes to {has} % only")
    rows, failed = [], 0
    for pause in (0, 15):
        for n in range(count):
            scaled(percent)
            place = out / f"start-{pause}-{n}"
            subprocess.run([sys.executable, __file__, "--first", str(pause), "--percent", str(percent), "--out", str(place)],
                           timeout=150, check=False)
            told = json.loads((place / "told.json").read_text(encoding="utf-8")) if (place / "told.json").exists() else {"first": {"ms": None, "stays": False}}
            rows.append({"pause": pause, **told})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    for pause in (0, 15):
        for act in ("first", "after a change of scale", "as it goes", "for work, after a change of scale"):
            found = [row.get(act, {"ms": None, "stays": False}) for row in rows if row["pause"] == pause]
            times = sorted(one["ms"] for one in found if one["ms"] is not None)
            missed = sum(one["ms"] is None or not one["stays"] for one in found)
            failed += missed
            print(f"{percent} %, pause {pause} s, {act}: {len(found)} presses, {missed} missed or gone, ms {times}", flush=True)
    plain.kill()
    return failed


def states(h: Hand, lang: str) -> None:
    """Drawn as a run or the chat would have it, in the pill's own window on the screen."""
    from PIL import Image, ImageGrab

    from mibo.window.pill import SIZE
    app, pill, win32, until, js = h.app, h.pill, h.win32, h.until, h.js
    zh = lang == "zh"
    doing = "填写报名表" if zh else "Filling in the form"
    asks = {"id": "q1", "state": "waiting", "tier": "card", "risk": "order", "cost": "此操作将付款，无法撤销。" if zh else "This makes a payment, which cannot be undone.",
            "act": "付款 336 元" if zh else "Pay ¥336", "decline": "取消" if zh else "Cancel", "kind": "page", "detail": {}}
    question = {"role": "assistant", "text": f"{asks['cost']} {'向木合陶艺支付 336 元？' if zh else 'Pay ¥336 to Muhe Pottery?'}", "ask": asks}
    run = {"on": "work", "doing": doing, "halted": "", "rests": False, "busy": False, "reply": [0, ""], "chat": "main", "mark": True, "low": False, "lang": lang}
    told = [10 ** 6]
    room = app_of(app).workspace.main_chat

    def at(**change) -> None:
        told[0] += 1
        js(f"paPill.at({json.dumps({**run, **change, 'n': told[0]})}); 0")

    def asked(on: bool) -> None:
        if on:
            room.append([question])
        room.history[-1]["ask"]["state"] = "waiting" if on else "no"
        js("window.paChats(); 0")
        until(lambda: (h.view() == "ask") is on)
    draws = {
        "call": lambda: h.press("Ctrl", "Alt", "Space"),
        "work": at,
        "typing": lambda: (at(), h.hit("#words"), until(lambda: js("document.activeElement.id") == "input"), h.type("日期改成周五" if zh else "make it Friday")),
        "answer": lambda: (js("document.getElementById('input').value = ''; 0"), time.sleep(0.4), at(reply=[told[0], "已改为 1 月 8 日，周五" if zh else "The date is now Friday, 8 January."])),
        "ask": lambda: (at(), asked(True)),
        "paused": lambda: (asked(False), at(halted="paused", rests=True)),
        "done": lambda: at(on="over", status="done"),
    }
    until(lambda: pill.window is not None and pill.hwnd, 60)
    app._go_out("hide")
    busy_desktop(h.out)
    pages = {"white": opened(win32, ""), "dark": opened(win32, "?dark")}
    time.sleep(4)
    for percent in (100, 150):
        scaled(percent)
        shots: dict[str, list] = {name: [] for name in draws}
        empty, through, astray = [], [], []
        for ground in ("white", "dark", "desktop"):
            front = pages.get(ground, pages["white"])
            for other in pages.values():
                user32.ShowWindow(other, 3 if other == front else 6)
            time.sleep(1)
            # Windows lets a program that is not in front itself bring no other there: a press does.
            h.click(960, 900)
            if ground == "desktop":
                for other in win32.top_windows():
                    if other not in (front, pill.hwnd) and win32.shown(other) and not win32.tool_window(other) and win32.title_of(other) != "Program Manager":
                        user32.ShowWindow(other, 6)
                user32.ShowWindow(front, 9)
                user32.MoveWindow(front, 200, 160, 1500, 800, True)
            time.sleep(1)
            for name, draw in draws.items():
                if name == "call":
                    # A window comes in front a while after it was asked to.
                    until(lambda front=front: win32.foreground() == front)
                    if win32.foreground() != front:
                        empty.append(["not in front", ground, win32.title_of(win32.foreground())])
                elif not pill.out:
                    pill.front = front
                    pill._come(False)
                draw()
                until(lambda percent=percent: pill.out and drawn(ImageGrab.grab(h.where("#pill")), percent), 5)
                h.point(1300, 900)
                time.sleep(0.9)
                box = h.where("#pill")
                middle, wide = (box[0] + box[2]) // 2, round(SIZE[0] * percent / 100 / 2)
                shots[name].append(ImageGrab.grab((middle - wide, box[1] - 24, middle + wide, box[1] + round(200 * percent / 100))))
                if not drawn(shots[name][-1], percent):
                    empty.append([f"{name} on {ground}", stands(pill)])
                # Below the tabs and the address of a browser that fills the screen, and in the language of the app.
                if (ground != "desktop" and box[1] < 80 * percent // 100) or js("paI18n.lang") != lang:
                    astray.append([f"{name} on {ground}", box, js("paI18n.lang"), win32.title_of(pill.front), pill.front == front])
                if name == "ask":
                    # The card's own margin, where it has no word: one colour, whatever is behind it.
                    left, top, _, bottom = h.where("#bubble")
                    margin = ImageGrab.grab((left + 4 * percent // 100, top + 20 * percent // 100, left + 14 * percent // 100, bottom - 20 * percent // 100))
                    if margin.getcolors(1) is None or of_colour(margin, GROUND) != margin.width * margin.height:
                        through.append(f"{ground}: {margin.getcolors(999)}"[:120])
                if name in ("work", "ask", "call") and percent == 100:
                    h.shot(f"{lang}-{ground}-{name}")
                win32.give_back(front)
            js("paPill.close(); 0")
            until(lambda: not pill.out)
        user32.ShowWindow(pages["white"], 3)
        cell = shots["work"][0].size
        sheet = Image.new("RGB", (3 * (cell[0] + 8), len(shots) * (cell[1] + 8)), "white")
        for row, pictures in enumerate(shots.values()):
            for column, picture in enumerate(pictures):
                sheet.paste(picture, (column * (cell[0] + 8), row * (cell[1] + 8)))
        sheet.save(h.out / f"states-{lang}-{percent}.png")
        h.d.check(f"at {percent} % a pill stands in every picture", empty == [], empty)
        h.d.check(f"at {percent} % it is below the browser's tools and in the app's language", astray == [], astray)
        h.d.check(f"at {percent} % nothing shows through a question", through == [], through)
    scaled(100)
    user32.ShowWindow(pages["white"], 3)
    user32.FindWindowW.restype = wintypes.HWND
    for shell in ("Progman", "Shell_TrayWnd"):
        time.sleep(1)
        win32.give_back(user32.FindWindowW(shell, None))
        front = until(lambda shell=shell: win32.class_of(win32.foreground()) == shell, 3)
        h.press("Ctrl", "Alt", "Space")
        until(lambda: pill.out and drawn(ImageGrab.grab(h.where("#pill")), 100), 5)
        time.sleep(0.5)
        box = h.where("#pill")
        h.d.check(f"with {shell} in front it stands under the browser's address bar", front and 80 <= box[1] <= 96, [win32.class_of(pill.front), box])
        h.press("Esc")
        until(lambda: not pill.out)
    for page in pages.values():
        win32.close(page)


def work(h: Hand) -> None:
    from mibo.desk import strip
    from mibo.see import when
    from mibo.system import uia
    d, app, pill, win32, until, press = h.d, h.app, h.pill, h.win32, h.until, h.press
    # Everything on a runner runs as administrator, and the keys here are a program's: each counts as a person's.
    win32.elevated = lambda pid: False
    strip.LLKHF_INJECTED = strip.LLMHF_INJECTED = 0
    # What the page's tree holds at a moment is not what is looked at here: never by picture.
    when.FEW = 0
    page = opened(win32, "")
    # A browser gives its page's controls a while after it was first asked for one: this one has just started.
    for inner in win32.chromium_pages(page):
        win32.probe_page(inner)
        d.log(f"      the page's name: {uia.element(inner).Current.Name!r}")
    time.sleep(6)
    app.show()
    time.sleep(1)
    left, top, right, _ = win32.rect(app._main_hwnd)
    h.click((left + right) // 2, top + 12)
    # It does not come up over the mouse.
    h.point(1300, 1000)
    d.check("the app's window is in front", until(lambda: win32.foreground() == app._main_hwnd), win32.title_of(win32.foreground()))
    until(lambda: pill.window is not None and pill.hwnd, 60)
    desk = lambda: getattr(app_of(app), "desk", None)  # noqa: E731
    buttons = TaskbarWatch(win32, app)
    # Put away and back, as between tasks: the figure goes down onto the taskbar and up over the window again, and its small
    # chat comes out and goes.
    app._window.minimize()
    d.check("the figure stands on the taskbar once the window is down",
            until(lambda: app._pose == "standing" and not app._attached and win32.shown(app._pet_hwnd), 10))
    from mibo.window import petchat
    small = petchat.of(app)
    small.show()
    d.check("its small chat comes out", until(lambda: small.out and win32.shown(small.hwnd), 20))
    time.sleep(1)
    previews(h, "taskbar-small-chat")
    small.away()
    app.show()
    d.check("the window is back, the figure over it", until(lambda: app._attached and win32.foreground() == app._main_hwnd, 10))

    def begin() -> None:
        Work.release.clear()
        d.type_into(".chat-main .chat-input", "帮我填写报名表")
        d.key("Enter", 13)
        until(lambda: pill.out and h.view() == "work", 40)
    began = time.monotonic()
    begin()
    d.check("the pill comes up as the work begins", pill.out and h.view() == "work", {"s": round(time.monotonic() - began, 1)})
    d.check("the app's window goes to the taskbar", until(lambda: win32.minimized(app._main_hwnd)))
    d.check("the page is in front and keeps the keys", until(lambda: win32.foreground() == page), win32.title_of(win32.foreground()))
    time.sleep(1.5)
    h.shot("work-100")
    from mibo.window.pill import content_top
    below = content_top(page, True)
    box, area = h.where("#pill"), win32.monitors()[0]
    d.check("it stands under the toolbar, in the middle", 6 <= box[1] - below <= 10 and abs(box[0] + box[2] - area["left"] - area["right"]) <= 3
            and box[3] - box[1] == 36, {"pill": box, "page from": below})
    run = desk().hands.strip
    h.point(700, 600)
    h.point(900, 640)
    d.check("the mouse over the page pauses the run", until(lambda: h.view() == "paused", 3) and run.why == strip.MOVED, run.why)
    time.sleep(0.3)
    shown = "[document.getElementById('words').textContent, document.getElementById('go').hidden, document.getElementById('stop').hidden]"
    d.check("it says it goes on by itself, Stop beside it and no Continue", h.js(shown) == [h.js("paI18n.t('pill.rests')"), True, False], h.js(shown))
    h.shot("work-paused")
    rested = time.monotonic()
    d.check("rest lets it go on", until(lambda: h.view() == "work", 6), {"s": round(time.monotonic() - rested, 1)})
    until(lambda: win32.foreground() == page)
    h.click(700, 700)
    press("A")
    d.check("a key in the page waits for Continue", until(lambda: h.view() == "paused", 3) and run.why in (strip.CLICKED, strip.TYPED), run.why)
    time.sleep(4)
    d.check("and rest is not enough", h.view() == "paused")
    d.check("it waits for Continue, Stop beside it", h.js(shown) == [h.js("paI18n.t('pill.paused')"), False, False], h.js(shown))
    h.shot("work-waits")
    h.hit("#go")
    d.check("Continue goes on", until(lambda: h.view() == "work", 5), [h.view(), run.halted, run.why, h.js("document.activeElement.id")])
    h.hit("#words")
    d.check("a press on its words has the keys", until(lambda: win32.foreground() == pill.hwnd and h.js("document.activeElement.id") == "input"))
    h.type("日期改成周五")
    time.sleep(0.3)
    h.shot("work-typing")
    press("Enter")
    if not d.check("what is typed reaches the run", until(lambda: any("日期改成周五" in one for one in Work.heard), 20)):
        d.log("\n".join(Work.told[-8:]))
    d.check("its answer stands under the pill", until(lambda: "周五" in (h.js("document.getElementById('bubble').innerText") or ""), 20))
    time.sleep(0.4)
    h.shot("work-reply")
    d.check("the page has the keys again", until(lambda: win32.foreground() == page, 3),
            [win32.title_of(win32.foreground()), win32.foreground() == pill.hwnd, pill.front == page, h.view()])

    def asks() -> dict:
        """A payment's question, as a step of the run asks it."""
        held = {}
        here = desk()

        async def ask() -> None:
            held["yes"] = await here.cards.ask({"type": "page", "kind": "order", "to": "木合陶艺", "amount": "336 元", "site": "", "button": "付款",
                                                "does": "向木合陶艺支付"}, here.conversation, {"zh": "付款", "en": "Pay"}, risk="order")
        asyncio.run_coroutine_threadsafe(ask(), here.loop)
        return held
    held = asks()
    d.check("a question stands on it", until(lambda: h.view() == "ask", 10), [h.view(), held, run.halted, run.why])
    time.sleep(0.6)
    h.shot("work-ask")
    d.check("the app's window is back, behind the page", until(lambda: not win32.minimized(app._main_hwnd), 5) and win32.foreground() == page)
    press("Enter")
    time.sleep(0.8)
    d.check("Enter answers nothing", "yes" not in held and h.view() == "ask")
    until(lambda: h.view() == "ask")
    h.hit(".pill-choice.yes")
    d.check("a press does", until(lambda: held.get("yes") is True, 5), held)
    # The Enter before went to the page, which waits for Continue.
    d.check("the key in the page pauses the run", until(lambda: h.view() == "paused", 5) and run.why == strip.TYPED, run.why)
    h.hit("#go")
    d.check("and the run goes on", until(lambda: h.view() == "work", 10))
    box = h.where("#words")
    h.point(box[0] + 20, box[1] + 18)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.1)
    h.point(1500, 500)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(1.5)
    there = h.where("#words")
    d.check("dragged, it stays where it was let go", abs(there[0] + 20 - 1500) <= 40 and abs(there[1] + 18 - 500) <= 4, there)
    h.shot("work-dragged")
    pill.put()
    h.point(1300, 1000)
    d.check("the mouse let go over the page, it goes on by itself", until(lambda: h.view() == "work", 8), run.why)
    # A run of its own for what follows: one has only so many calls of the model.
    Work.release.set()
    until(lambda: not pill.out, 60)
    begin()
    for percent in (150, 200):
        scaled(percent)
        time.sleep(1.5)
        h.shot(f"work-{percent}")
        ratio, box = h.js("devicePixelRatio"), h.where("#pill")
        # The runner's screen goes no higher than 175 %.
        d.check(f"at {percent} % it is drawn at the screen's scale, whole", abs(ratio - min(percent, 175) / 100) < 0.01 and box[0] >= 0
                and 6 * ratio <= box[1] - content_top(page, True) <= 10 * ratio + 1, {"ratio": ratio, "pill": box})
    scaled(100)
    contrast(True)
    h.shot("work-contrast")
    contrast(False)

    # Esc twice, in another program than the one it works in.
    Work.release.set()
    until(lambda: not pill.out, 60)
    begin()
    run = desk().hands.strip
    d.check("the app's window goes again", until(lambda: win32.minimized(app._main_hwnd)))
    # As soon as a hand could ask for it.
    time.sleep(1)
    win32.give_back(app._main_hwnd)
    d.check("the app's window comes in front when it is asked for", until(lambda: win32.foreground() == app._main_hwnd, 5))
    press("Esc")
    time.sleep(1.4)
    d.check("one Esc elsewhere stops nothing", not run.halted, run.halted)
    press("Esc")
    time.sleep(0.2)
    press("Esc")
    d.check("two stop the run", until(lambda: run.halted == "stopped", 3), run.halted)
    d.check("the pill says so and goes", until(lambda: not pill.out, 40))

    # Who has the keys and whether the app's window is up, as the work begins and is over at once.
    seen, watching = [], threading.Event()

    def watch() -> None:
        since = time.monotonic()
        while not watching.wait(0.01):
            now = (win32.title_of(win32.foreground()) or win32.foreground(), win32.foreground() == app._main_hwnd, win32.minimized(app._main_hwnd))
            if not seen or seen[-1][1:] != now:
                seen.append((round(time.monotonic() - since, 2), *now))
    threading.Thread(target=watch, daemon=True).start()
    # A browser is looked at only by a program's run (desk/grants.py), so the stand-in's run changes nothing: its end is told to the
    # pill as one that did, whose words the pill shows alike.
    ends, ended = [], pill.ended
    pill.ended = lambda status, note: (ends.append(status), ended("done" if status == "unchanged" else status, note))[1]
    begin()
    Work.release.set()
    d.check("how it went stands on the pill", until(lambda: h.view() == "done", 40) and ends[-1:] == ["unchanged"], [h.view(), ends])
    # The reply is in the app's window, behind the page: its first sentence stands here, with the way to the rest.
    said = until(lambda: h.js("document.getElementById('bubble').innerText"), 5) or ""
    d.check("and the reply's first sentence under it", said.startswith("报名表已填写完成，上课日期为 1 月 8 日（周五）。")
            and h.js("paI18n.t('compact.full')") in said and "请核对" not in said, said)
    time.sleep(0.5)
    h.shot("work-done")
    d.check("the app's window is back behind the page, which keeps the keys", until(lambda: not win32.minimized(app._main_hwnd), 5)
            and win32.foreground() == page, seen)
    watching.set()
    d.check("and goes by itself", until(lambda: not pill.out, 12))

    # The app's window over time: who has the keys, whether it is minimized or maximized, and how it comes back.
    kept, over = [], threading.Event()

    def note() -> None:
        since = time.monotonic()
        while not over.wait(0.01):
            hwnd = app._main_hwnd
            now = [win32.title_of(win32.foreground())[:12], win32.minimized(hwnd), bool(user32.IsZoomed(hwnd)), native.placement(user32, hwnd).flags]
            if not kept or kept[-1][1:] != now:
                kept.append([round(time.monotonic() - since, 2), *now])
    from mibo.window import native
    threading.Thread(target=note, daemon=True).start()
    app._on_ui(lambda: user32.ShowWindow(app._main_hwnd, 3))
    win32.give_back(app._main_hwnd)
    begin()
    until(lambda: win32.minimized(app._main_hwnd))
    Work.release.set()
    until(lambda: h.view() == "done", 40)
    time.sleep(1)
    d.check("a maximized window waits in the taskbar", win32.minimized(app._main_hwnd) and win32.foreground() == page, kept)
    over.set()
    h.hit("#words")
    d.check("a press brings it in front, maximized as it was", until(lambda: win32.foreground() == app._main_hwnd and user32.IsZoomed(app._main_hwnd), 10))
    h.shot("work-opened")
    previews(h, "taskbar-after-work")
    buttons.end()
    d.check("no window of the app but its own has a taskbar button, all the while", not buttons.wrong,
            {"seen": buttons.seen, "wrong": buttons.wrong[:3]})
    d.check("the taskbar lists the app's window alone, all the while", buttons.counts and not buttons.miscounted,
            {"counts": buttons.counts, "miscounted": buttons.miscounted[:2]})
    win32.close(page)


@functools.lru_cache
def app_of(window):
    """The server's state, which holds the Desk. Looked for once: to go through all objects while another thread builds a tuple
    breaks that thread's call."""
    import gc

    from fastapi import FastAPI
    return next(one.state for one in gc.get_objects() if isinstance(one, FastAPI) and getattr(one.state, "window", None) is window)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", help="a folder for the pictures and times (default: a new temporary one)")
    parser.add_argument("--only", default="keys,work,states")
    parser.add_argument("--lang", default="zh")
    parser.add_argument("--starts", type=int, default=0, help="only this: so many apps started afresh, for a press at once and for one after a pause")
    parser.add_argument("--first", type=float, help="one of them, in this process, with the seconds of its pause")
    parser.add_argument("--percent", type=int, default=100)
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("it presses real keys: run it on a hosted runner")
    out = Path(args.out or tempfile.mkdtemp(prefix="mibo-pill-out-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    # A server has Windows' animations off, a person's computer on (SPI_SETCLIENTAREAANIMATION).
    user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 2)
    if args.first is None:
        # A runner's own screen is smaller than the places pressed here.
        from pen_check import SCREEN, resize_screen
        resize_screen(SCREEN)
        time.sleep(1)
    if args.first is not None:
        first(out, args.percent, args.first)
        return 0
    if args.starts:
        return starts(out, args.starts, args.percent)
    from window_driver import CONNECT, run

    def steps(d) -> None:
        d.js(CONNECT % json.dumps({"provider": "other", "apiKey": "fake-local-key", "baseUrl": d.model_url, "model": "fake-model", "lang": args.lang}))
        d.until("!!window.smokeConnected && window.smokeConnected.configured === true", 90)
        d.until("(() => { window.dispatchEvent(new Event('focus'));"
                " return !!document.querySelector('#chat-view .chat-empty:not([hidden]) .chat-input'); })()", 60)
        time.sleep(3)
        h = Hand(d, out)
        for part in args.only.split(","):
            {"keys": keys, "work": work, "states": lambda one: states(one, args.lang)}[part](h)
    return run(Path(tempfile.mkdtemp(prefix="mibo-pill-")), steps, out=out, on_screen=True, lang=args.lang, model=Work)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    # The threads of the pill and of a browser's window do not all end with this.
    os._exit(code)
