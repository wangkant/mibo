"""The pen over a real page and a real program, on a computer nobody is using: python tools/pen_check.py [--out DIR] [--scales 100,150]

Windows only. It opens windows, moves the pointer and changes the screen's scale, so it runs on a hosted runner, never on a
desk in use. What the show tool asks for is drawn over a page in the installed Edge (a local page, a profile of its own) and
over Notepad, by the app's own code (desk/guide.py); a hand of this tool's own does the steps. --app asks for it in the app
itself, on the pill, with a stand-in model.

- lesson: three steps in a form, each noticed without a model; drawing: a circle, a way, a label. Both filmed, frame by frame.
- follows: the window moved, the page scrolled, a window over it, the browser zoomed, another tab, the page left, Esc.
- figures: how far a circle's middle is from the thing's as it is drawn; frames a second and the time each took; processor time
  while something moves and while a mark stands; memory.

Films are made where there is an ffmpeg (--ffmpeg names another).

The exit status is the number of failed checks.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as w
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SCREEN = (1920, 1080)
EDGE = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
FORM = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>体验课报名 - 木合陶艺</title><style>
body { margin:0; font:14px/1.6 "Segoe UI","Microsoft YaHei UI",sans-serif; color:#22302b; background:#fbfbf9; height:2400px }
header { display:flex; align-items:center; justify-content:space-between; height:58px; padding:0 44px; background:#fff; border-bottom:1px solid #dfe4e0 }
main { position:relative; width:1000px; margin:0 auto } .pic { position:absolute; left:0; top:30px; width:250px; height:380px; background:linear-gradient(#d9ddd3 66%,#b7a088 66%) }
form { position:absolute; left:290px; top:20px; width:520px } h1 { font-size:24px; margin:0 0 14px }
label { position:absolute; color:#5f6d67; font-size:13px } input, .day { position:absolute; box-sizing:border-box; width:228px; height:40px; border:1px solid #dfe4e0; border-radius:4px; padding:0 12px; font:15px/38px "Segoe UI","Microsoft YaHei UI"; background:#fff }
#send { position:absolute; left:0; top:300px; width:180px; height:44px; border:0; border-radius:4px; background:#2f5d4c; color:#fff; font:15px "Microsoft YaHei UI" }
#cal { position:absolute; left:240px; top:190px; width:262px; padding:12px; background:#fff; border:1px solid #dfe4e0; border-radius:8px; box-shadow:0 8px 28px rgba(0,0,0,.16); display:none }
#cal div { display:grid; grid-template-columns:repeat(7,36px); } #cal button { width:36px; height:32px; border:0; background:none; font:14px "Segoe UI" }
#low { position:absolute; left:0; top:1500px; width:180px; height:40px }
</style><header><b>木合陶艺</b><span>课程　作品　门店</span></header><main><div class="pic"></div><form onsubmit="return false"><h1>体验课报名</h1>
<label style="left:0;top:50px">姓名</label><input aria-label="姓名" value="林夏" style="left:0;top:74px">
<label style="left:252px;top:50px">手机号码</label><input aria-label="手机号码" value="138 0000 0000" style="left:252px;top:74px">
<label style="left:0;top:130px">课程</label><input aria-label="课程" value="拉坯体验（2 小时）" style="left:0;top:154px">
<label style="left:252px;top:130px">上课日期</label><input id="date" aria-label="上课日期" readonly value="请选择" style="left:252px;top:154px">
<label style="left:0;top:210px">密码</label><input aria-label="密码" type="password" value="secret" style="left:0;top:234px">
<button id="send">提交</button><div id="cal"><b>2027 年 1 月</b><div></div></div><button id="low">下方的按钮</button></form></main>
<script>
const $ = (id) => document.getElementById(id), days = $("cal").lastChild;
days.innerHTML = "<i></i>".repeat(4); for (let n = 1; n < 32; n++) { const b = document.createElement("button"); b.textContent = n; b.type = "button";
  b.onclick = () => { $("date").value = `2027 年 1 月 ${n} 日`; $("cal").style.display = "none"; }; days.append(b); }
$("date").onclick = () => { $("cal").style.display = "block"; };
$("send").onclick = () => { document.querySelector("form").innerHTML = "<h1>报名成功</h1><p>确认短信已发送。1 月 8 日见。</p>"; };
</script></html>"""
MAP = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>梧桐路 - 地图</title><style>body{margin:0;font:14px "Microsoft YaHei UI"}
button{position:absolute;border:0;background:none;font:14px "Microsoft YaHei UI";color:#3b4046}</style>
<svg width="1480" height="900" viewBox="0 0 1480 900" style="position:absolute"><rect width="1480" height="900" fill="#eceee8"/>
<path d="M590 -20C640 120 600 190 660 260 740 350 620 400 650 520 680 640 640 700 660 900H760C740 700 790 640 752 520 730 420 830 350 760 250 700 170 740 100 690 -20z" fill="#b9d7e6"/>
<g fill="none" stroke-linecap="round"><g stroke="#d2d5cd" stroke-width="19"><path id="r" d="M-40 470L560 440 940 470 1500 430M250 -20L268 330 250 900M560 -20L560 440 590 900M905 -20L880 250 940 470 930 900M-40 215L268 212 560 236 880 250 1500 210"/></g>
<use href="#r" stroke="#fff" stroke-width="15"/></g><circle cx="268" cy="610" r="9" fill="#cf5a4a"/><circle cx="905" cy="268" r="9" fill="#2f5d4c"/></svg>
<button style="left:230px;top:628px">东湖站</button><button style="left:918px;top:284px">木合陶艺</button><button style="left:662px;top:430px">桥</button></html>"""
user32 = ctypes.WinDLL("user32")


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        page = {"/form": FORM, "/map": MAP}.get(self.path, "<title>Elsewhere</title><p>Elsewhere").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args) -> None:
        pass


def resize_screen(size: tuple[int, int]) -> None:
    # wingdi.h DEVMODEW: its size at byte 68, its fields at 72, the width and height of the screen at 172.
    mode = (ctypes.c_byte * 220)()
    ctypes.cast(ctypes.byref(mode, 68), ctypes.POINTER(w.WORD))[0] = 220
    user32.EnumDisplaySettingsW(None, -1, ctypes.byref(mode))
    ctypes.cast(ctypes.byref(mode, 72), ctypes.POINTER(w.DWORD))[0] = 0x80000 | 0x100000
    wide = ctypes.cast(ctypes.byref(mode, 172), ctypes.POINTER(w.DWORD))
    wide[0], wide[1] = size
    user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0)


def scaled(percent: int) -> None:
    """The main screen's scale, as Settings sets it (SPI_SETLOGICALDPIOVERRIDE counts steps from the recommended one)."""
    user32.SystemParametersInfoW(0x009F, {100: 0, 125: 1, 150: 2, 175: 3, 200: 4}[percent], None, 1)
    time.sleep(3)


class Film:
    """What the screen shows inside `box`, as often as it can be taken; the marks are let into it for this. Taken by a process of
    its own, so that it takes no time from the drawing."""

    def __init__(self, box: tuple[int, int, int, int], path: Path):
        self.taker = Taker.ffmpeg and subprocess.Popen(
            [sys.executable, __file__, "--film", ",".join(map(str, box)), "--out", str(path), "--ffmpeg", Taker.ffmpeg], stdin=subprocess.PIPE)
        time.sleep(1.2)

    def end(self) -> None:
        if self.taker:
            self.taker.stdin.close()
            self.taker.wait()


class Taker:
    # What makes the films, "" for none.
    ffmpeg = ""

    def __init__(self, box: tuple[int, int, int, int], path: Path):
        self.box, self.folder, self.shots, self.on = box, path, [], True
        ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        threading.Thread(target=lambda: (sys.stdin.read(), setattr(self, "on", False)), daemon=True).start()
        self._run()
        self.end()

    def _run(self) -> None:
        from PIL import ImageGrab
        while self.on:
            at = time.perf_counter()
            image = ImageGrab.grab(self.box)
            self._pointer(image)
            self.shots.append((at, image))
            time.sleep(max(0, 1 / 60 - (time.perf_counter() - at)))

    def _pointer(self, image) -> None:
        """The person's pointer, which a picture of the screen leaves out."""
        from PIL import ImageDraw
        at = w.POINT()
        user32.GetCursorPos(ctypes.byref(at))
        x, y = at.x - self.box[0], at.y - self.box[1]
        ImageDraw.Draw(image).polygon([(x + a, y + b) for a, b in ((0, 0), (0, 16), (4, 13), (7, 19), (10, 18), (7, 12), (12, 12))],
                                      fill="white", outline="black")

    def end(self) -> None:
        first, size = self.shots[0][0], [side // 2 * 2 for side in self.shots[0][1].size]
        # As the eye had it: sixty moments a second, each the newest picture there was.
        made = subprocess.Popen([self.ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                 "-s", f"{size[0]}x{size[1]}", "-r", "60", "-i", "-", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                                 str(self.folder.with_suffix(".mp4"))], stdin=subprocess.PIPE)
        n = 0
        for moment in range(int((self.shots[-1][0] - first) * 60)):
            while n + 1 < len(self.shots) and self.shots[n + 1][0] - first <= moment / 60:
                n += 1
            made.stdin.write(self.shots[n][1].crop((0, 0, *size)).tobytes())
        made.stdin.close()
        made.wait()
        print(f"      {self.folder.name}: {len(self.shots)} pictures in {self.shots[-1][0] - first:.1f} s", flush=True)
        self.shots = []


def glide(x: int, y: int, press: bool = True, seconds: float = 0.45) -> None:
    """The person's hand: the pointer to a point, and a press there."""
    at = w.POINT()
    user32.GetCursorPos(ctypes.byref(at))
    for n in range(1, 28):
        u = n / 27
        e = u * u * (3 - 2 * u)
        user32.SetCursorPos(round(at.x + (x - at.x) * e), round(at.y + (y - at.y) * e))
        time.sleep(seconds / 27)
    if press:
        # MOUSEEVENTF_LEFTDOWN, LEFTUP.
        user32.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.08)
        user32.mouse_event(4, 0, 0, 0, 0)


class Check:
    def __init__(self, out: Path):
        self.out, self.failed, self.figures = out, 0, {}
        from mibo.cues import layer
        from mibo.desk import guide
        # Filmed, so not kept out of pictures here.
        layer.WDA_EXCLUDEFROMCAPTURE = 0
        # The turn stands on in this tool.
        guide.cardwait = SimpleNamespace(turn_of=lambda workspace: ("chat", "turn"))
        self.desk = SimpleNamespace(peeks={}, pages={}, pill=None, turn_on=lambda chat: True, workspace=SimpleNamespace(in_line=lambda: False))
        self.guide = guide.Guide(self.desk)

    def told(self, what: str, ok: bool, more: object = "") -> None:
        self.failed += not ok
        print("ok  " if ok else "FAIL", what, more, flush=True)

    # --- what the tool does

    def look(self, hwnd: int) -> str:
        from mibo.desk.page import PageView
        from mibo.desk.view import View
        from mibo.system import browser, win32
        if hwnd not in self.desk.peeks:
            self.desk.peeks[hwnd] = SimpleNamespace(view=PageView(hwnd) if browser.is_browser(hwnd) else View(hwnd, win32.pid_of(hwnd)))
        return self.desk.peeks[hwnd].view.look()

    def ref(self, hwnd: int, name: str) -> int:
        view = self.desk.peeks[hwnd].view
        found = [i for i, n in view.nodes.items() if n.name == name]
        if not found and getattr(view, "bounded", False):
            # A look at a page lists what is in view; the whole page names the rest.
            view.read()
            found = [i for i, n in view.nodes.items() if n.name == name]
        if not found:
            raise LookupError(f"{name} in {self.look(hwnd)[:3000]}")
        return found[0]

    def show(self, hwnd: int, *marks: dict, together: bool = False) -> dict:
        return self.guide.show(hwnd, [{**mark} for mark in marks], together, "", "zh")

    def box(self, hwnd: int, ref: int) -> tuple:
        return self.desk.peeks[hwnd].view.nodes[ref].rect

    def middle(self, hwnd: int, ref: int) -> tuple[int, int]:
        x, y, wide, high = self.box(hwnd, ref)
        return x + wide // 2, y + high // 2

    def rests(self, seconds: float = 0.6) -> None:
        """Until the pen has drawn, and so long more."""
        showing = self.guide.showing
        end = time.time() + 6
        while time.time() < end and not (showing.marks and time.perf_counter() > max(m.drawn_at for m in showing.marks) + 0.3):
            time.sleep(0.02)
        time.sleep(seconds)

    def panes(self) -> list[tuple]:
        from mibo.cues import layer
        from mibo.system import win32
        return [win32.rect(h) for h in win32.top_windows() if win32.class_of(h) == layer.CLASS and user32.IsWindowVisible(h)]

    def clean(self) -> None:
        self.guide.off("over")
        end = time.time() + 3
        while time.time() < end and self.panes():
            time.sleep(0.05)
        self.told("nothing is left once it is over", not self.panes(), self.panes())


def cpu(since: tuple | None = None):
    """(processor seconds, wall seconds) of this process since `since`, or a mark to measure from."""
    now = (time.process_time(), time.perf_counter())
    return now if since is None else round(100 * (now[0] - since[0]) / (now[1] - since[1]), 2)


def memory() -> float:
    """What this process holds of its own, MB (PROCESS_MEMORY_COUNTERS_EX.PrivateUsage)."""
    counters = (ctypes.c_size_t * 10)()
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = w.HANDLE
    # Two DWORDs first, which take one place of the eight-byte ones after them.
    kernel32.K32GetProcessMemoryInfo(w.HANDLE(kernel32.GetCurrentProcess()), ctypes.byref(counters), ctypes.sizeof(counters))
    return round(counters[9] / 2 ** 20, 1)


def edge(url: str, profile: str) -> int:
    from mibo.system import win32
    before = set(win32.top_windows())
    program = next(path for path in EDGE if os.path.exists(path))
    subprocess.Popen([program, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--new-window",
                      "--disable-features=msEdgeFirstRunExperience,msImplicitSignin", "--lang=zh-CN", "--disable-session-crashed-bubble", url])
    return came(before, "Chrome_WidgetWin_1")


def came(before: set, cls: str) -> int:
    from mibo.system import win32
    end = time.time() + 40
    while time.time() < end:
        found = [h for h in win32.top_windows() if h not in before and win32.class_of(h) == cls and win32.shown(h) and win32.title_of(h)]
        if found:
            time.sleep(3)
            return found[0]
        time.sleep(0.2)
    raise TimeoutError(cls)


def lesson(c: Check, hwnd: int, name: str) -> None:
    from mibo.system import win32
    left, top, right, bottom = win32.rect(hwnd)
    c.look(hwnd)
    film = Film((left, top, right, bottom), c.out / name)
    time.sleep(0.4)
    c.guide.slate.frames = []
    date = c.ref(hwnd, "上课日期")
    out = c.show(hwnd, {"ref": date, "say": "点开日历"})
    c.told(f"{name}: a line under the field", out["status"] == "ok", out)
    c.rests()
    glide(*c.middle(hwnd, date))
    c.told(f"{name}: the calendar that opened is noticed", c.guide.wait(6)["status"] in ("opened", "done"), c.guide.showing.ended)
    c.look(hwnd)
    day = c.ref(hwnd, "8")
    c.show(hwnd, {"ref": day, "say": "选 8 日"})
    c.rests()
    glide(*c.middle(hwnd, day))
    c.told(f"{name}: the day is noticed", c.guide.wait(6)["status"] == "done", c.guide.showing.ended)
    time.sleep(0.3)
    c.look(hwnd)
    send = c.ref(hwnd, "提交")
    c.show(hwnd, {"ref": send, "draw": "arrow", "say": "核对，提交"})
    c.rests()
    glide(*c.middle(hwnd, send))
    c.told(f"{name}: the press is noticed", c.guide.wait(6)["status"] == "done", c.guide.showing.ended)
    time.sleep(1.2)
    c.guide.off("over")
    time.sleep(0.5)
    film.end()
    pace(c, name)


def alone(c: Check, hwnd: int, percent: int) -> None:
    """The figures of the drawing with nothing else going on: ten gestures of each of two sizes."""
    c.look(hwnd)
    send, name, date = c.ref(hwnd, "提交"), c.ref(hwnd, "姓名"), c.ref(hwnd, "上课日期")
    for what, mark in (("small", {"ref": send, "draw": "circle", "say": "核对，提交"}), ("large", {"draw": "route", "through": [name, date]})):
        c.guide.slate.frames = []
        spent = [0.0, 0.0]
        for _ in range(8):
            since = cpu()
            c.show(hwnd, mark, together=True)
            c.rests(0.3)
            spent[0] += time.process_time() - since[0]
            spent[1] += time.perf_counter() - since[1]
            c.guide.off("over")
            time.sleep(0.9)
        c.figures[f"{what} gestures at {percent} %, processor %"] = round(100 * spent[0] / spent[1], 1)
        pace(c, f"{what} gestures at {percent} %")


def pace(c: Check, name: str) -> None:
    """Of the frames while something moved: how many a second, and how long each took to make."""
    frames, c.guide.slate.frames = c.guide.slate.frames or [], None
    gaps = sorted(b[0] - a[0] for a, b in itertools.pairwise(frames) if b[0] - a[0] < 0.1)
    took = sorted(one[1] for one in frames)
    if gaps:
        c.figures[name] = {"frames a second": round(1 / gaps[len(gaps) // 2], 1), "slowest of a hundred, ms": round(1000 * gaps[int(len(gaps) * 0.99)], 1),
                           "making one, ms": round(1000 * took[len(took) // 2], 2), "of a hundred the longest, ms": round(1000 * took[int(len(took) * 0.99)], 2)}
        print(name, c.figures[name], flush=True)


def drawing(c: Check, hwnd: int, name: str) -> None:
    from mibo.system import win32
    c.look(hwnd)
    film = Film(win32.rect(hwnd), c.out / name)
    time.sleep(0.4)
    c.guide.slate.frames = []
    since = cpu()
    start, goal, bridge = c.ref(hwnd, "东湖站"), c.ref(hwnd, "木合陶艺"), c.ref(hwnd, "桥")
    view = c.desk.peeks[hwnd].view
    x, y, wide, high = view.nodes[start].rect
    k = win32.scale_of(hwnd)

    def at(px: float, py: float) -> list[float]:
        """A point of the map's own px, of 1000 across the start."""
        ox, oy = x - 230 * k, y - 628 * k
        return [(ox + px * k - x) / wide * 1000, (oy + py * k - y) / high * 1000]
    out = c.show(hwnd, {"ref": start, "draw": "circle"}, {"ref": bridge, "draw": "cross", "second": True},
                 {"ref": start, "draw": "route", "points": [at(*p) for p in ((257, 588), (262, 455), (560, 440), (560, 236), (886, 252))]},
                 {"ref": goal, "draw": "write", "say": "北门"}, {"ref": goal, "say": "步行 9 分钟"}, together=True)
    c.told(f"{name}: a drawing", out["status"] == "ok", out)
    end = time.time() + 8
    while time.time() < end and not (c.guide.showing.marks and time.perf_counter() > max(m.drawn_at for m in c.guide.showing.marks) + 0.4):
        time.sleep(0.05)
    c.figures[f"{name} processor %"] = cpu(since)
    time.sleep(1)
    user32.keybd_event(0x1B, 0, 0, 0)
    time.sleep(0.08)
    user32.keybd_event(0x1B, 0, 2, 0)
    c.told(f"{name}: Esc wipes it", c.guide.wait(3)["status"] == "wiped", c.guide.showing.ended)
    time.sleep(1.6)
    film.end()
    pace(c, name)
    since = time.time()
    while time.time() < since + 4 and c.panes():
        time.sleep(0.05)
    c.told(f"{name}: nothing of it is left", not c.panes(), (c.panes(), round(time.time() - since, 1)))


def follows(c: Check, hwnd: int, percent: int) -> None:
    """What the marks do while the window and the page move under them, by where their windows are."""
    from mibo.system import win32
    c.look(hwnd)
    send = c.ref(hwnd, "提交")
    c.show(hwnd, {"ref": send, "draw": "circle", "say": "核对，提交"})
    c.rests()
    x, y, wide, high = c.box(hwnd, send)

    def ring() -> tuple[float, float] | None:
        """The middle of the circle's window, less the button's."""
        found = [(a + b) / 2 - (x + wide / 2) for a, _, b, _ in ()] or [
            ((a + b) / 2, (t + d) / 2) for a, t, b, d in c.panes() if wide < b - a < wide * 1.6 and high < d - t < high * 2.4]
        return found[0] if found else None
    at = ring()
    c.told("a circle stands round the button", at is not None, c.panes())
    if at is None:
        c.clean()
        return
    off = drawn_off(hwnd, (x, y, wide, high))
    c.figures[f"circle off its thing at {percent} %, px"] = off
    c.told("round its very middle as drawn", max(map(abs, off)) <= 5 * percent / 100, off)
    left, top, right, bottom = win32.rect(hwnd)
    film = Film((left, top, right + 170, bottom + 90), c.out / f"follows-{percent}")
    # The processor while it stands and nothing happens.
    since = cpu()
    time.sleep(5)
    c.figures[f"standing processor % at {percent} %"] = cpu(since)
    lags = []
    for n in range(1, 41):
        win32.place(hwnd, left + n * 4, top + n * 2)
        time.sleep(1 / 60)
        stands, now = win32.rect(hwnd), ring()
        lags.append(abs(now[0] - at[0] - stands[0] + left) if now else 999)
    time.sleep(0.4)
    now, stands = ring(), win32.rect(hwnd)
    c.figures[f"behind a dragged window at {percent} %, px"] = {"most": max(lags), "middle": sorted(lags)[len(lags) // 2]}
    c.told("it goes along with the window", now is not None and abs(now[0] - at[0] - stands[0] + left) < 3 and abs(now[1] - at[1] - stands[1] + top) < 3, (at, now, lags))
    win32.place(hwnd, left, top)
    time.sleep(0.6)
    user32.SetCursorPos(left + 300, top + 400)
    time.sleep(0.4)
    user32.mouse_event(0x0800, 0, 0, ctypes.c_uint32(-120).value, 0)
    trail = []
    end = time.time() + 1.2
    while time.time() < end:
        trail.append((round(time.time() - end + 1.2, 2), (now := ring()) and now[1]))
        time.sleep(0.03)
    c.look(hwnd)
    moved = c.box(hwnd, send)
    now = ring()
    c.told("it goes along with the page", now is not None and abs(now[1] - at[1] - (moved[1] - y)) < 4 and moved[1] != y, (moved, now, trail[::4]))
    film.end()
    user32.mouse_event(0x0800, 0, 0, 1200, 0)
    time.sleep(1.2)
    # Another program over it.
    before = set(win32.top_windows())
    cover = subprocess.Popen(["notepad.exe"])
    over = came(before, "Notepad")
    win32.place(over, x - 100, y - 100, 700, 500)
    time.sleep(1)
    c.told("under another window it is not shown", not c.panes(), c.panes())
    Image_grab(c.out / f"covered-{percent}.png", hwnd)
    cover.kill()
    time.sleep(1.2)
    c.told("uncovered it is back", ring() is not None, c.panes())
    win32.give_back(hwnd)
    keys(0x11, 0x54)  # Ctrl+T
    time.sleep(1.5)
    c.told("on another tab it is not shown", not c.panes(), (c.panes(), c.guide.showing.ended))
    keys(0x11, 0x57)  # Ctrl+W
    time.sleep(1.5)
    c.told("back on its tab it is there again, or the model is told", ring() is not None or c.guide.showing.ended in ("moved", "gone"),
           (c.panes(), c.guide.showing.ended))
    if not c.guide.showing.ended:
        keys(0x11, 0xBB)  # Ctrl++
        time.sleep(2.5)
        c.look(hwnd)
        larger = c.box(hwnd, send)
        off = drawn_off(hwnd, larger)
        c.told("zoomed, it is drawn anew round it", max(map(abs, off)) <= 6 * percent / 100, (larger, off))
        Image_grab(c.out / f"zoomed-{percent}.png", hwnd)
        keys(0x11, 0x30)  # Ctrl+0
        time.sleep(2)
    c.clean()
    c.look(hwnd)
    secret = c.ref(hwnd, "密码")
    c.show(hwnd, {"ref": secret, "draw": "strike", "say": "输入密码"})
    c.rests()
    x, y, wide, high = c.box(hwnd, secret)
    c.told("a password field is only underlined", c.guide.showing.marks[0].strokes[0].points[0][1] * percent / 100 > y + high, "")
    out = c.show(hwnd, {"ref": secret, "draw": "line", "points": [[-100, 500], [1100, 500]]})
    c.told("no stroke lies over what it holds", out["status"] == "unfit", out)
    c.clean()


def below(c: Check, hwnd: int, name: str) -> None:
    """A control out of view: the pointer waits at the edge, and goes on once the person has scrolled to it."""
    from mibo.system import win32
    c.look(hwnd)
    view = c.desk.peeks[hwnd].view
    if not any(n.name == "下方的按钮" for n in view.nodes.values()):
        print("      the look leaves out what is scrolled away", flush=True)
        return
    film = Film(win32.rect(hwnd), c.out / name)
    threading.Thread(target=c.show, args=(hwnd, {"ref": c.ref(hwnd, "下方的按钮"), "say": "点这里"}), daemon=True).start()
    time.sleep(2.5)
    left, top, _, _ = win32.rect(hwnd)
    user32.SetCursorPos(left + 300, top + 400)
    for _ in range(10):
        user32.mouse_event(0x0800, 0, 0, ctypes.c_uint32(-120).value, 0)
        time.sleep(0.12)
    time.sleep(2.5)
    film.end()
    c.told(f"{name}: scrolled to, it is marked", bool(c.guide.showing.marks), "")
    c.clean()


def notepad(c: Check, name: str) -> None:
    """Steps in a program: a menu, and an entry of it."""
    from mibo.system import win32
    before = set(win32.top_windows())
    pad = subprocess.Popen(["notepad.exe"])
    hwnd = came(before, "Notepad")
    k = win32.scale_of(hwnd)
    win32.place(hwnd, 200, 120, round(1000 * k), round(560 * k))
    win32.give_back(hwnd)
    time.sleep(0.8)
    said = c.look(hwnd)
    film = Film(win32.rect(hwnd), c.out / name)
    menu = next(i for i, n in c.desk.peeks[hwnd].view.nodes.items() if n.role == "menuitem" and n.name in ("Format", "格式"))
    out = c.show(hwnd, {"ref": menu, "say": "打开格式菜单"})
    c.told(f"{name}: a menu is marked", out["status"] == "ok", (out, said[:600]))
    c.rests()
    glide(*c.middle(hwnd, menu))
    c.told(f"{name}: opened, it is noticed", c.guide.wait(6)["status"] == "done", c.guide.showing.ended)
    c.look(hwnd)
    found = [i for i, n in c.desk.peeks[hwnd].view.nodes.items() if n.role == "menuitem" and "..." in n.name]
    if found:
        c.show(hwnd, {"ref": found[0], "say": "选择字体"})
        c.rests(1.0)
    film.end()
    c.clean()
    pad.kill()


def app(out: Path) -> int:
    """Asked on the pill, with the app whole: the pointer comes out of the pill, which has the one key; a lesson goes on by itself,
    the key hands the rest over, a drawing stands after its turn and goes with the key beside it."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import pill_check
    from replymodel import call, ref
    from window_driver import CONNECT, run

    class Teacher(pill_check.Work):
        def plan(self, asked, results):
            last = results[-1] if results else ""
            self.heard.append(last)
            # A look a newer one of the page took the place of still counts.
            looks = [one for one in results if "[page]" in one or "[superseded by snapshot" in one]
            if not looks:
                # For a moment a browser says nothing of its page, after the first time it was asked.
                time.sleep(len(results))
                return call("look") if len(results) < 4 else "没有读到网页。"
            place = "p1"
            if "画个圈" not in asked:
                if len(looks) == 1:
                    return call("show", place=place, marks=[{"ref": ref(last, 'textbox "上课日期"'), "say": "点开日历"}])
                if len(looks) == 2 and last is looks[-1]:
                    return call("show", place=place, marks=[{"ref": ref(last, 'button "8"'), "say": "选 8 日"}, {
                        "ref": ref(last, 'button "提交"'), "draw": "arrow", "say": "核对，提交"}])
                return "已为你指出每一步。"
            if "Drawn." not in last:
                return call("show", place=place, together=True, marks=[{"ref": ref(last, 'button "提交"'), "draw": "circle"}])
            return "已圈出提交按钮。"

    def steps(d) -> None:
        from mibo.system import win32
        d.js(CONNECT % json.dumps({"provider": "other", "apiKey": "fake-local-key", "baseUrl": d.model_url, "model": "fake-model", "lang": "zh"}))
        d.until("!!window.smokeConnected && window.smokeConnected.configured === true", 90)
        time.sleep(4)
        h = pill_check.Hand(d, out)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 0)
        page = edge(f"http://127.0.0.1:{server.server_port}/form", tempfile.mkdtemp(prefix="pen-app-"))
        win32.place(page, 60, 20, 1280, 800)
        win32.give_back(page)
        time.sleep(2)

        def guide():
            return pill_check.app_of(d.app).desk.guide
        # Everything on a hosted runner runs as administrator, which is never read.
        win32.elevated = lambda pid: False
        film = Film(win32.rect(page), out / "app")

        def ask(words: str) -> None:
            h.press("Ctrl", "Alt", "Space")
            h.until(lambda: h.js("document.activeElement.id") == "input", 15)
            h.type(words)
            h.press("Enter")

        def drawn(words: str) -> bool:
            def there():
                showing = guide().showing
                return showing and any(m.words and m.words.text == words and time.perf_counter() > m.drawn_at + 0.4 for m in showing.marks)
            return bool(h.until(there, 40))
        ask("教我选日期")
        d.check("the first place is shown", drawn("点开日历"), Teacher.heard[-1][-1500:])
        time.sleep(0.8)
        h.shot("app-1")
        glide(win32.rect(page)[0] + 700, win32.rect(page)[1] + 335)
        d.check("the next look comes by itself and the day is shown", drawn("选 8 日"), Teacher.heard[-1][-1500:])
        d.check("the pill has the key that hands over", h.js("document.getElementById('go').textContent") == "代我完成", h.view())
        time.sleep(0.8)
        h.shot("app-2")
        h.hit("#go")
        d.check("the rest is the model's", bool(h.until(lambda: any("do the rest yourself" in one for one in Teacher.heard), 20)), Teacher.heard[-1][-600:])
        time.sleep(4)
        ask("在这里画个圈")
        circled = h.until(lambda: guide().showing.together and guide().showing.marks and time.perf_counter() > guide().showing.marks[0].drawn_at + 0.4, 40)
        d.check("a drawing on demand", bool(circled), Teacher.heard[-1][-800:])
        time.sleep(5)
        h.shot("app-3")
        d.check("it stands after its turn, with the key that wipes it", not guide().showing.ended and h.js(
            "document.getElementById('go').textContent") == "擦除", (guide().showing.ended, h.view()))
        h.hit("#go")
        d.check("the key wipes it", bool(h.until(lambda: guide().showing.ended == "wiped", 5)), guide().showing.ended)
        d.check("and the pill goes with it", bool(h.until(lambda: not d.app.pill.out, 5)), h.view())
        time.sleep(1)
        film.end()
        win32.close(page)
    from mibo.cues import layer
    layer.WDA_EXCLUDEFROMCAPTURE = 0
    return run(Path(tempfile.mkdtemp(prefix="mibo-pen-")), steps, out=out, on_screen=True, lang="zh", model=Teacher)


def keys(*codes: int) -> None:
    for code in codes:
        user32.keybd_event(code, 0, 0, 0)
    time.sleep(0.05)
    for code in reversed(codes):
        user32.keybd_event(code, 0, 2, 0)


def Image_grab(path: Path, hwnd: int) -> None:
    from PIL import ImageGrab

    from mibo.system import win32
    ImageGrab.grab(win32.rect(hwnd)).save(path)


def drawn_off(hwnd: int, box: tuple) -> tuple[float, float]:
    """How far the middle of the ink round a button is from the middle of the button's own colour, both as the screen shows
    them, px."""
    from PIL import ImageGrab
    x, y, wide, high = box
    room = 40
    image = ImageGrab.grab((x - room, y - room, x + wide + room, y + high + room)).convert("RGB")

    def middle(like) -> tuple[float, float]:
        found = [(n % image.width, n // image.width) for n, colour in enumerate(image.getdata()) if like(*colour)]
        xs, ys = zip(*found) if found else ((-999,), (-999,))
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    ink, button = middle(lambda r, g, b: b > 190 and b - r > 110), middle(lambda r, g, b: (r, g, b) == (0x2F, 0x5D, 0x4C))
    return round(ink[0] - button[0], 1), round(ink[1] - button[1], 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default="pen-out")
    parser.add_argument("--scales", default="100,150")
    parser.add_argument("--film", help=argparse.SUPPRESS)
    parser.add_argument("--ffmpeg", default=shutil.which("ffmpeg") or "")
    parser.add_argument("--app", action="store_true")
    args = parser.parse_args()
    Taker.ffmpeg = args.ffmpeg
    if args.film:
        Taker(tuple(map(int, args.film.split(","))), Path(args.out))
        return 0
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    from mibo.system import win32
    win32.dpi_aware()
    resize_screen(SCREEN)
    # What the runner itself has open lies over nothing here.
    for hwnd in win32.top_windows():
        if win32.shown(hwnd) and win32.title_of(hwnd) and win32.class_of(hwnd) == "ConsoleWindowClass":
            user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
    if args.app:
        return app(out)
    # SPI_SETCLIENTAREAANIMATION, off on a server's desktop: the value goes in the pointer's place.
    user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 0)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site, profile = f"http://127.0.0.1:{server.server_port}", tempfile.mkdtemp(prefix="pen-edge-")
    c = Check(out)
    c.figures["memory before, MB"] = memory()
    for percent in map(int, args.scales.split(",")):
        scaled(percent)
        k = percent / 100
        for path, does in (("/form", lesson), ("/map", drawing)):
            hwnd = edge(site + path, profile)
            win32.place(hwnd, 60, 20, min(round(1280 * k), 1840), min(round(800 * k), 1030))
            win32.give_back(hwnd)
            time.sleep(1.5)
            for step in ((does, f"{'lesson' if does is lesson else 'drawing'}-{percent}"),):
                try:
                    step[0](c, hwnd, step[1])
                except Exception as e:
                    c.told(step[1], False, repr(e)[:3000])
            win32.close(hwnd)
            time.sleep(1)
        c.figures[f"memory after drawing at {percent} %, MB"] = memory()
        hwnd = edge(site + "/form", profile)
        win32.place(hwnd, 60, 20, min(round(1280 * k), 1500), min(round(800 * k), 940))
        win32.give_back(hwnd)
        time.sleep(1.5)
        for does, more in ((alone, percent), (follows, percent), (below, f"below-{percent}")):
            try:
                does(c, hwnd, more)
            except Exception as e:
                c.told(does.__name__, False, repr(e)[:3000])
                c.guide.off("over")
        win32.close(hwnd)
        try:
            notepad(c, f"notepad-{percent}")
        except Exception as e:
            c.told("notepad", False, repr(e)[:3000])
            c.guide.off("over")
    scaled(100)
    (out / "figures.json").write_text(json.dumps(c.figures, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(c.figures, indent=1, ensure_ascii=False))
    return c.failed


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    code = main()
    sys.stdout.flush()
    # The threads that wait for the person do not all end with this.
    os._exit(code)
