"""Real-site trial for the page-act-gating part: read-only tasks in a real browser on a CI runner, worked from outside by
PageHands with the scripted stand-ins of tools/outside.py (no pictures, no real model). One JSON row a task.

    python tools/pag_trial.py --browser edge --out out
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import outside  # noqa: E402

from mibo.system import win32  # noqa: E402

WIDE, HIGH = 1280, 960


def refs(state: str, name: str, role: str = "") -> list[int]:
    found = []
    for line in state.split("\n"):
        m = re.match(r"\*?\[(\d+)\] (\S+) (.*)", line)
        if m and (not role or re.fullmatch(role, m[2])) and f'"{name.casefold()}"' in m[3].casefold():
            found.append(int(m[1]))
    return found


class Trial:
    def __init__(self, browser: str, out: Path):
        self.browser, self.out = browser, out
        outside.ended(browser)
        self.first = outside.Outside(browser)
        self.first.open("about:blank")

    def open(self, url: str, said: str, wide: int = WIDE):
        self.way = outside.Outside(self.browser, self.first.profile, said=said)
        hands = self.way.open(url)
        win32.place(self.way.hwnd, 0, 0, wide, HIGH)
        time.sleep(1.0)
        self.lines: list[str] = []
        return hands

    def look(self, hands, settle: float = 0.0) -> str:
        if settle:
            time.sleep(settle)
        state = hands.look({"most": 30000})["state"]
        self.looks.append(state[:6000])
        return state

    def do(self, hands, *steps: dict) -> dict:
        got = hands.steps([{"what": "a step", **one} for one in steps])
        self.lines += got["lines"]
        return got

    def until(self, hands, name: str, role: str = "", most: float = 20.0) -> tuple[str, list[int]]:
        end = time.monotonic() + most
        while True:
            state = self.look(hands)
            found = refs(state, name, role)
            if found or time.monotonic() > end:
                return state, found
            time.sleep(1.5)

    def decline(self, hands, state: str) -> str:
        for name in ("Reject All", "Reject all", "Reject All Cookies", "Decline", "Deny", "Necessary cookies only", "Only necessary"):
            found = refs(state, name, "button")
            if found:
                self.do(hands, {"do": "click", "ref": found[0]})
                return self.look(hands, 1.0)
        return state

    def row(self, task: str, fn) -> dict:
        began, status, done, note = time.monotonic(), "script", False, ""
        self.way, self.lines, self.looks = None, [], []
        try:
            done, note = fn()
            status = "ok"
        except Exception:
            note = traceback.format_exc()[-900:]
        finally:
            shot = ""
            if self.way is not None and self.way.hwnd:
                try:
                    shot = f"{self.browser}-{task}.png"
                    win32.capture(self.way.hwnd)[0].save(self.out / shot)
                except Exception:
                    shot = ""
                self.way.close()
        way = self.way
        row = {"task": task, "browser": self.browser, "done": bool(done), "status": status, "note": note, "seconds": round(time.monotonic() - began, 1),
               "lines": getattr(self, "lines", []), "reviews": sum(one["look"] == "first" for one in way.reviews) if way else 0,
               "cards": len(way.cards) if way else 0, "looks": self.looks[-3:], "refused": sum(line.startswith("[refused]") for line in getattr(self, "lines", [])), "shot": shot}
        print(json.dumps({k: row[k] for k in ("task", "done", "reviews", "refused", "seconds")}), flush=True)
        return row

    # --- the tasks

    def wiki_search(self):
        hands = self.open("https://en.wikipedia.org/wiki/Main_Page", "search Wikipedia for Alan Turing", wide=1007)
        state, found = self.until(hands, "Search", "link")
        if not found:
            return False, "no Search link in the look"
        self.do(hands, {"do": "click", "ref": found[0]})
        state = self.look(hands, 1.0)
        box = refs(state, "Search Wikipedia", "searchbox|textbox|combobox") or [int(m[1]) for m in re.finditer(r"\[(\d+)\] (?:searchbox|textbox|combobox) \"Search", state)]
        if not box:
            return False, "no search box came up"
        self.do(hands, {"do": "type", "ref": box[0], "text": "Alan Turing", "submit": True})
        time.sleep(2.0)
        self.look(hands)
        return "Turing" in hands.view.url, hands.view.url

    def datepicker(self):
        hands = self.open("https://jqueryui.com/datepicker/", "pick the 15th of next month in the date picker")
        state, _found = self.until(hands, "Date:", "textbox", 10)
        framed = state[state.find("--- frame"):] if "--- frame" in state else state
        field = [int(m[1]) for m in re.finditer(r"\[(\d+)\] (?:textbox|date)[^\n]*Date", framed)] or [
            int(m[1]) for m in re.finditer(r"\[(\d+)\] (?:textbox|date)", framed)]
        if not field:
            return False, "no date field"
        self.do(hands, {"do": "click", "ref": field[0], "x": 6, "y": 6})
        state, nxt = self.until(hands, "Next", "link|button|clickable", 8)
        if not nxt:
            return False, "no Next in the calendar"
        self.do(hands, {"do": "click", "ref": nxt[0]})
        state = self.look(hands, 0.5)
        day = refs(state, "15", "link|clickable|button")
        if not day:
            return False, "no 15"
        self.do(hands, {"do": "click", "ref": day[0]})
        state = self.look(hands, 0.5)
        held = re.search(r"textbox[^\n]*= \"(\d\d/15/\d{4})\"", state + "\n" + "\n".join(self.lines))
        value = held[1] if held else ""
        return value.startswith("02/15/2027"), value

    def national_rail(self):
        hands = self.open("https://www.nationalrail.co.uk/", "open the journey planner")
        state, _found = self.until(hands, "Plan Your Journey", "button", 25)
        state = self.decline(hands, state)
        found = refs(state, "Plan Your Journey", "button")
        if not found:
            return False, "no Plan Your Journey"
        got = self.do(hands, {"do": "click", "ref": found[0]})
        return got["lines"][-1].startswith("[ok]"), got["lines"][-1][:300]

    def tinymce(self):
        hands = self.open("https://www.tiny.cloud/docs/tinymce/latest/basic-example/", "make the text bold in the editor")
        state, _found = self.until(hands, "Bold", "button", 45)
        state = self.decline(hands, state)
        found = refs(state, "Bold", "button")
        if not found:
            return False, "no Bold button"
        got = self.do(hands, {"do": "click", "ref": found[0]})
        return got["lines"][-1].startswith("[ok]"), got["lines"][-1][:300]

    def luckysheet(self):
        hands = self.open("https://dream-num.github.io/LuckysheetDemo/", "select a cell of the sheet")
        time.sleep(8.0)
        state = self.look(hands)
        cells = re.findall(r"= \"([A-Z]{1,2}\d{1,4})\"", state)
        left, top, wide, high = hands.view.shell.doc.rect
        got = self.do(hands, {"do": "click", "x": left + 420, "y": top + 360})
        state = self.look(hands, 1.0)
        after = re.findall(r"= \"([A-Z]{1,2}\d{1,4})\"", state)
        return got["lines"][-1].startswith("[ok]") and after[:1] != cells[:1], f"{cells[:1]} -> {after[:1]}; {got['lines'][-1][:200]}"

    def drawio(self):
        hands = self.open("https://app.diagrams.net/?splash=0", "open the canvas menu")
        time.sleep(10.0)
        state = self.look(hands)
        before = sum(" menuitem " in f" {line} " for line in state.split("\n"))
        left, top, wide, high = hands.view.shell.doc.rect
        got = self.do(hands, {"do": "click", "x": left + wide // 2, "y": top + high // 2, "right": True})
        state = self.look(hands, 1.0)
        after = sum(" menuitem " in f" {line} " for line in state.split("\n"))
        return got["lines"][-1].startswith("[ok]") and after > before, f"menu items {before} -> {after}; {got['lines'][-1][:200]}"

    def axis(self):
        hands = self.open("https://en.wikipedia.org/wiki/World_War_II", "open the article on the Axis powers")
        self.look(hands, 2.0)
        self.do(hands, {"do": "click", "text": "Axis powers"})
        time.sleep(1.0)
        return "Axis_powers" in hands.view.url, hands.view.url

    def citation(self):
        hands = self.open("https://en.wikipedia.org/wiki/Espresso", "show the fourth source")
        state = self.look(hands, 2.0)
        found = refs(state, "[4]", "link")
        if not found:
            self.do(hands, {"do": "scroll_to", "text": "[4]"})
            state = self.look(hands)
            found = refs(state, "[4]", "link")
        if not found:
            return False, "no [4]"
        got = self.do(hands, {"do": "click", "ref": found[0]})
        return got["lines"][-1].startswith("[ok]"), got["lines"][-1][:200]

    def video(self):
        hands = self.open("https://interactive-examples.mdn.mozilla.net/pages/tabbed/video.html", "play the video")
        state, found = self.until(hands, "play", "button", 15)
        if not found:
            return False, "no play"
        got = self.do(hands, {"do": "click", "ref": found[0]})
        return got["lines"][-1].startswith("[ok]"), got["lines"][-1][:200]

    def maps(self):
        hands = self.open("https://www.google.com/maps/@37.8199,-122.4783,15z", "zoom in and move the map east a little")
        time.sleep(6.0)
        state = self.decline(hands, self.look(hands))
        left, top, wide, high = hands.view.shell.doc.rect
        middle = (left + wide // 2, top + high // 2)
        self.do(hands, {"do": "scroll", "scroll": "up 2", "x": middle[0], "y": middle[1]})
        self.do(hands, {"do": "drag", "x": middle[0] + 150, "y": middle[1], "to_x": middle[0] - 100, "to_y": middle[1] + 40})
        state = self.look(hands, 1.0)
        zoom = refs(state, "Zoom in", "button")
        if zoom:
            self.do(hands, {"do": "click", "ref": zoom[0]})
        time.sleep(1.0)
        return all(line.startswith("[ok]") for line in self.lines), hands.view.url


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", default="edge")
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--only", default="")
    given = ap.parse_args()
    given.out.mkdir(parents=True, exist_ok=True)
    trial = Trial(given.browser, given.out)
    rows = []
    for task in ("wiki_search", "datepicker", "national_rail", "tinymce", "luckysheet", "drawio", "axis", "citation", "video", "maps"):
        if given.only and task not in given.only.split(","):
            continue
        rows.append(trial.row(task, getattr(trial, task)))
        (given.out / f"{given.browser}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
