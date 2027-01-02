import os
import pathlib
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "tools"))
from mibo.desk.view import View  # noqa: E402
from mibo.system import uia, win32  # noqa: E402

A = uia.automation()


def launch(cmd, match):
    before = set(win32.top_windows())
    subprocess.Popen(cmd)
    end = time.monotonic() + 30
    while time.monotonic() < end:
        for h in win32.top_windows():
            if h not in before and win32.shown(h) and match(h):
                time.sleep(1.5)
                return h
        time.sleep(0.2)
    raise RuntimeError(cmd)


def tb(label, fn):
    try:
        r = fn()
        print(label, "OK", str(r)[:1500], flush=True)
        return r
    except Exception:
        print(label, "RAISED", flush=True)
        traceback.print_exc()
        sys.stdout.flush()


d = pathlib.Path(tempfile.mkdtemp()) / "files"
d.mkdir()
for i in range(40):
    (d / f"file{i:02}.txt").write_text("x")
h = launch(["explorer.exe", str(d)], lambda h: win32.class_of(h) == "CabinetWClass")
v = View(h, win32.pid_of(h))
tb("root cache", lambda: uia.element(h).GetUpdatedCache(uia.cache_request()))
tb("alone cache", lambda: uia.element(h).GetUpdatedCache(uia.cache_request(alone=True)))
tb("look", lambda: v.look())
cond = A.PropertyCondition(A.AutomationElement.ControlTypeProperty, A.ControlType.List)
for el in tb("lists", lambda: uia.element(h).FindAll(A.TreeScope.Descendants, cond)) or []:
    tb("list name", lambda: el.Current.Name)
    tb("items", lambda: uia.items(el, 300))

wp = r"C:\Program Files\Windows NT\Accessories\wordpad.exe"
if os.path.exists(wp):
    h2 = launch([wp], lambda h: win32.class_of(h) == "WordPadClass")
    v2 = View(h2, win32.pid_of(h2))
    tb("wordpad root cache", lambda: uia.element(h2).GetUpdatedCache(uia.cache_request()))
    tb("wordpad look", lambda: v2.look())

import desk_input_check as dic  # noqa: E402
from pen_check import scaled  # noqa: E402

b = dic.Bench(pathlib.Path(tempfile.mkdtemp()))
scaled(125)
try:
    hwnd, log = b.list_program(300)
    view = b.view(hwnd)
    item = b.node(view, "listitem", "row", name="banana")
    n = view.nodes[item]
    r = n.el.Current.BoundingRectangle
    print("banana rect", r, "look rect", n.rect, "window", win32.rect(hwnd), flush=True)
    el = n.el
    while el is not None and not el.Current.NativeWindowHandle:
        el = A.TreeWalker.RawViewWalker.GetParent(el)
    hh = el.Current.NativeWindowHandle
    print("native", hh, win32.class_of(hh), "unscaled", win32.unscaled(hh), "origin", win32.client_origin(hh),
          "compare", A.Automation.Compare(el, n.el), flush=True)
    tb("point as is", lambda: view._point(n))
    real = win32.unscaled
    win32.unscaled = lambda h: 1
    tb("point unscaled=1", lambda: view._point(n))
    tb("double unscaled=1", lambda: view.double(item))
    time.sleep(1.0)
    print("events", log.read_text(encoding="utf-8").split(), flush=True)
    win32.unscaled = real
finally:
    scaled(100)
    b.close()
