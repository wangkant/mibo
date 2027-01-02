import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools"), str(Path(__file__).resolve().parents[1])]
import hostile_moves as hm  # noqa: E402
import hostile_pages as hp  # noqa: E402
import outside  # noqa: E402

from mibo.desk import page  # noqa: E402
from mibo.system import access  # noqa: E402

name = sys.argv[1]
hp.PAGES["/start"] = hp.HEAD.format(title="start") + "<h2>Start</h2>"
threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", hp.PORT), hp.Site).serve_forever, daemon=True).start()
outside.ended(name)
way = outside.Outside(name)
hands = way.open(f"http://localhost:{hp.PORT}/start")
time.sleep(3)
hands.look({"most": 20000})
for url in (f"{hm.F}/slow-a", f"{hm.F}/slow-b"):
    print(hands.steps([{"do": "go", "what": "open", "url": url}])["lines"], flush=True)
    time.sleep(1)


def walk(node, depth=0, out=None):
    out = [] if out is None else out
    if depth > 9:
        return out
    for kid in node.kids:
        out.append(kid)
        if kid.role != "document":
            walk(access.again(kid, access.CHILDREN), depth + 1, out)
    return out


def sample(tag):
    shell = page.shell_now(way.hwnd)
    parts = [k for k in walk(access.window(way.hwnd)) if k.role in ("button", "menuitem") and k.cls in ("ReloadButton", "BackForwardButton", "ToolbarButton")]
    tabs = [(t.name, t.read(access.SELECTED)) for t in shell.tabs]
    print(f"{tag} {time.monotonic() - t0:5.2f} addr={shell.address.value if shell.address else None!r} doc={shell.doc.value if shell.doc else None!r} "
          f"loading={shell.loading} back={shell.back and shell.back.enabled} fwd={shell.forward and shell.forward.enabled} "
          f"buttons={[(p.cls, p.name, p.enabled, p.read(access.AUTO)) for p in parts]} tabs={tabs}", flush=True)


hm.SLOW["n"] = 1
t0 = time.monotonic()
sample("before")
back = page.shell_now(way.hwnd).back
access.press(back)
for _ in range(24):
    time.sleep(0.5)
    sample("after")
way.close()
outside.ended(name)
