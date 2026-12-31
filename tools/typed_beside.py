"""A person types in a window of their own while pages are opened and worked in a browser beside it: every letter must be where
they typed it, in its order, and none in the page.

    python tools/typed_beside.py --browser edge [--out <folder>] [--port 59650]

The stand-in person is a process of its own that sends real keys (no mark of Mibo's on them) in bursts, as people type. It
opens windows and types: only where the screen may be used (CI). <out>/<browser>-typed.json keeps a row a step. In a step, an
address opens that page as another tab of the window, and a number goes back to that page."""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "opsite"), str(HERE.parent)]

from mibo.desk import page  # noqa: E402
from mibo.system import win32  # noqa: E402

# Letters a burst, seconds between two letters, seconds they rest between bursts.
BURST, GAP_S, REST_S = 24, 0.055, 2.2
PAGE = re.compile(r"(http://localhost:\d+)/")
ALPHABET = "abcdefghijklmnopqrstuvwxyz"


def person() -> None:
    """The stand-in person: a plain text box, typed into until stdin says to stop; then what was typed goes to stdout."""
    user32 = ctypes.windll.user32
    win32.MARK = 0
    win32.dpi_aware()
    box = user32.CreateWindowExW(0, "EDIT", "their letter", 0x10CF0044, 560, 20, 440, 300, None, None, None, None)
    user32.SetWindowTextW(box, "")
    user32.SetFocus(box)
    print(box, flush=True)
    typed: list[str] = []
    begun, over = threading.Event(), threading.Event()

    def types() -> None:
        begun.wait()
        n = 0
        while not over.is_set():
            for _letter in range(BURST):
                letter = ALPHABET[n % 26]
                win32.chord([ord(letter.upper())])
                typed.append(letter)
                n += 1
                time.sleep(GAP_S)
            over.wait(REST_S)
        time.sleep(1.0)
        print("".join(typed), flush=True)
        # The box stays until what is in it was read.
        sys.stdin.readline()
        user32.PostMessageW(box, 0x0012, 0, 0)
    threading.Thread(target=lambda: (sys.stdin.readline(), begun.set(), sys.stdin.readline(), over.set()), daemon=True).start()
    threading.Thread(target=types, daemon=True).start()
    message = ctypes.wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(message))
        user32.DispatchMessageW(ctypes.byref(message))


def main(argv: list[str]) -> int:
    import outside
    import webtasks
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--browser", default="edge")
    ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "typed")
    ap.add_argument("--port", type=int, default=59650)
    given = ap.parse_args(argv)
    given.out.mkdir(parents=True, exist_ok=True)
    webtasks.RESUME.write_text("resume of Xiaole: harbour engineer", encoding="utf-8")
    site = subprocess.Popen([sys.executable, str(HERE / "opsite" / "serve.py"), str(given.port), str(given.out / "site.log")])
    outside.ended(given.browser)
    theirs = outside.Outside(given.browser)
    theirs.open("about:blank")
    they = subprocess.Popen([sys.executable, __file__, "person"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    box = int(they.stdout.readline())
    end = time.monotonic() + 10
    while win32.foreground() != box and time.monotonic() < end:
        # Windows lets the program change the front whose input came last: a key that means nothing.
        win32.chord([0xE8])
        win32.give_back(box)
        time.sleep(0.2)
    if win32.foreground() != box:
        raise SystemExit("the person's window could not be put in front")
    they.stdin.write("type\n")
    they.stdin.flush()
    rows, wrong = [], 0
    try:
        for name, path, parts in steps(webtasks):
            way = outside.Outside(given.browser, theirs.profile, said="do it")
            began, length, lines, status = time.monotonic(), len(win32.control_text(box)), [], "ok"
            tabs = 0
            try:
                hands = way.open(f"http://localhost:{given.port}{path}")
                pages = [hands]
                for part in parts:
                    if isinstance(part, int):
                        hands = pages[part]
                        continue
                    if isinstance(part, str):
                        hands.look({"most": 20000})
                        tab = hands.acts.new_tab(f"http://localhost:{given.port}{part}")
                        hands = way.at(way.hwnd, own=hands.view.own, tab=tab)
                        pages.append(hands)
                        continue
                    done = hands.steps(part(hands.look({"most": 20000})["state"]))
                    lines, status = [*lines, *done["lines"]], done["status"]
                    if status != "ok":
                        break
                stray = [line for one in pages for line in one.look({"most": 20000})["state"].split("\n") if ALPHABET[3:9] in line]
                tabs = len(page.shell(way.hwnd).tabs)
                # A link may open a tab of its own; the pages opened as tabs are each one.
                if any(isinstance(part, str) for part in parts) and tabs != len(pages):
                    status = f"{tabs} tabs for {len(pages)} pages"
            except Exception as e:
                status, stray, lines = "script", [], [*lines, repr(e)[:300]]
            finally:
                way.close()
            rows.append({"step": name, "status": status, "seconds": round(time.monotonic() - began, 1), "stray": stray, "tabs": tabs,
                         "letters": len(win32.control_text(box)) - length, "lines": lines})
            wrong += bool(stray) or status != "ok"
            print(json.dumps(rows[-1], ensure_ascii=False)[:500], flush=True)
    finally:
        they.stdin.write("stop\n")
        they.stdin.flush()
        typed, held = they.stdout.readline().strip(), ""
        end = time.monotonic() + 3
        while held != typed and time.monotonic() < end:
            held = win32.control_text(box) or held
            time.sleep(0.1)
        they.stdin.write("done\n")
        they.stdin.close()
        site.kill()
    at = next((n for n, (a, b) in enumerate(zip(typed, held)) if a != b), min(len(typed), len(held)))
    print(f"{given.browser}: {len(typed)} letters typed, {len(held)} in their window, {'all in order' if typed == held else f'first wrong at {at}'}"
          f"; {wrong} steps failed or strayed", flush=True)
    (given.out / f"{given.browser}-typed.json").write_text(json.dumps(
        {"typed": typed, "held": held, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return int(typed != held or any(row["stray"] for row in rows)) + 2 * any(row["status"] != "ok" for row in rows)


def steps(t) -> list[tuple]:
    return [
        ("a window opens", "/t/t47-visit.html", []),
        ("fields, dates, a list", "/t/t47-visit.html", [t.both(t.put("Ada Lind", "Full name"), t.put("2026-12-31", "Date of visit"), t.put(
            "14:30", "Arrival"), t.choose("Student", "Ticket"))]),
        ("a message editor", "/t/t03-compose.html", [t.put("\u4eca\u5929\u5929\u6c14\u771f\u597d"), t.click("\u53d1\u5e03", "button")]),
        ("a link that opens a tab", "/t/t49-flats.html", [t.click("Mill Lane 4", "link")]),
        ("a file", "/t/t26-apply.html", [lambda s: [{"do": "upload_file", "what": "cv", "ref": t.ref(s, "\u7b80\u5386\uff08PDF", "button|file"), "file": str(t.RESUME)}]]),
        ("another address", "/t/t47-visit.html", [lambda s: [{"do": "go", "what": "go", "url": f"{PAGE.search(s)[1]}/t/t49-flats.html"}]]),
        ("a list of its own", "/t/t05-address.html", [t.words("\u676d\u5dde"), t.words("\u6210\u90fd")]),
        ("a search", "/t/t24-search.html", [t.put("\u4fdd\u6e29\u676f", submit=True)]),
        ("two tabs of one window", "/t/t47-visit.html", ["/t/t03-compose.html", t.put("\u4eca\u5929\u5929\u6c14\u771f\u597d"), 0,
                                                         t.put("Ada Lind", "Full name"), 1, t.click("\u53d1\u5e03", "button")])]


if __name__ == "__main__":
    if sys.argv[1:] == ["person"]:
        person()
        sys.exit(0)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
