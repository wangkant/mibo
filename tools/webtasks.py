"""Everyday web tasks done on the stand-in site (tools/opsite) in a real browser worked from outside, by a scripted helper in
the model's place: whether the site got what was asked, how many questions came, what was pressed and how long it took.

    python tools/webtasks.py --browser edge [--only T01,N2] [--out <folder>] [--port 59640]

The site decides (tasks.py). A script names controls by the words a look prints, so a page whose look leaves a control out
fails its task. The app's own review reads each act, with a stand-in for its model that passes what was asked for and asks about
an order (outside.passes); a task with `deny` has every act asked and answered no. The scripts plan every step whose control a look
shows in one call, as the act tool asks of a model; --singly gives one step a call. --unnamed: Mibo opened the page and the
person's words do not name its site. It opens windows: only where the screen may be used (CI). <out>/<browser>.json keeps a row a task."""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "opsite"), str(HERE.parent)]

import tasks  # noqa: E402
from PIL import Image  # noqa: E402


def ref(state: str, name: str, role: str = "", after: str = "", nth: int = 0) -> int:
    """The id on the nth line that says `name` for a control of `role`, among the lines after the first with `after`."""
    lines = state.split("\n")
    if after:
        lines = lines[next(n for n, line in enumerate(lines) if after in line) + 1:]
    found = [int(m[1]) for line in lines if (m := re.match(r"\*?\[(\d+)\] (.*)", line)) and re.search(role or ".", m[2].split(" ")[0])
             and name in m[2]]
    return found[nth]


def click(name="", role="", after="", nth=0, **more):
    return lambda s: [{"do": "click", "what": "press", "ref": ref(s, name, role, after, nth), **more}]


def words(text, do="click", **more):
    return lambda s: [{"do": do, "what": "press", "text": text, **more}]


def put(text, name="", role="textbox|editor|spinbutton|date|time|searchbox", after="", nth=0, submit=False, **more):
    return lambda s: [{"do": "type", "what": "write", "ref": ref(s, name, role, after, nth), "text": text, **({"submit": True} if submit else {}), **more}]


def choose(value, name="", role="combobox|select", after="", nth=0):
    return lambda s: [{"do": "select_option", "what": "choose", "ref": ref(s, name, role, after, nth), "values": [value]}]


def wait(text):
    return lambda s: [{"do": "wait_for", "what": "wait", "text": text}]


def scroll(text):
    return lambda s: [{"do": "scroll_to", "what": "find", "text": text}]


def both(*parts):
    """Several steps planned on one look, as a model fills a form."""
    return lambda s: [step for part in parts for step in part(s)]


def maybe(part):
    """A step taken only where the look has what it is about."""
    def step(s):
        try:
            return part(s)
        except (IndexError, StopIteration):
            return []
    return step


def by_picture(state: str, ground: tuple[int, int, int]) -> list[dict]:
    """What a model that takes pictures does with a sign the page tells of in no words: a click in the middle of its ground."""
    picture = getattr(state, "picture", None)
    if not picture:
        return []
    shown = Image.open(io.BytesIO(base64.b64decode(picture))).convert("RGB")
    at = [(x, y) for y in range(shown.height) for x in range(shown.width) if all(abs(a - b) < 6 for a, b in zip(shown.getpixel((x, y)), ground))]
    return [{"do": "click", "what": "the arrow", "x": sorted(x for x, _y in at)[len(at) // 2], "y": sorted(y for _x, y in at)[len(at) // 2]}] if at else []


class State(str):
    """A look as the helper reads it, with its picture where one was asked for."""
    picture = ""


SEND_GROUND = (232, 238, 251)
READ = lambda s: [{"do": "read", "what": "read", "more": "all"}]  # noqa: E731
STARS = maybe(click("\u6536\u85cf", "button", after="\u8d2d\u7269\u6e05\u5355"))
SCRIPTS: dict[str, list] = {
    "R2": [put("\u732b", submit=True)],
    "R4": [put("\u72d7", submit=True), click("\u6d88\u606f", "link"), click("Bob", "link"),
           put("\u72d7\u72d7\u4e5f\u4f1a\u505a\u68a6\u5417"), click("\u53d1\u9001", "button")],
    "T01": [lambda s: [{"do": "scroll_to", "what": "find", "text": "\u5468\u5b50\u6db5", "ref": ref(s, "", "clickable|listitem")}], both(click("\u5468\u5b50\u6db5"), put("\u5468\u516d\u4e0a\u5348\u5341\u70b9\u89c1"), click("\u53d1\u9001", "button"))],
    "T02": [scroll("\u6797\u5c0f\u96e8"), click("", "button", after="\u6797\u5c0f\u96e8")],
    "T03": [put("\u4eca\u5929\u5929\u6c14\u771f\u597d #\u6674\u5929"), click("\u53d1\u5e03", "button")],
    "T04": [click("\u8bc4\u8bba", "", after="Bob"), put("\u8bf4\u5f97\u5bf9", after="Bob"), click("\u53d1\u8868", "button")],
    "T05": [words("\u676d\u5dde"), both(words("\u6210\u90fd"), words("\u4fdd\u5b58"))],
    "T06": [both(choose("\u5c3a\u7801\u4e0d\u5408\u9002"), put("\u5927\u4e86\u4e00\u7801", "\u9000\u8d27\u8bf4\u660e")), click("\u63d0\u4ea4\u7533\u8bf7", "button")],
    "T07": [both(put("\u5c0f\u4e50", "\u5c31\u8bca\u4eba\u59d3\u540d"), click("\u8bf7\u9009\u62e9\u65e5\u671f")), words("\u203a"),
            lambda s: [{"do": "click", "what": "the 5th", "ref": ref(s, '"5"')}], both(click("15:00", "radio"), click("\u786e\u8ba4\u9884\u7ea6", "button"))],
    "T08": [both(put("\u5c0f\u4e50", '"\u59d3\u540d"'), put("xiaole@example.com", '"\u90ae\u7bb1"'), put("xiaole@example.com", "\u518d\u6b21\u8f93\u5165"),
                 put("13800001111", "\u624b\u673a\u53f7"), put("\u676d\u5dde", "\u6240\u5728\u57ce\u5e02")), click("\u4e0b\u4e00\u6b65", "button"),
            both(click("\u8fdb\u9636\u73ed", "radio"), click("\u4e0b\u4e00\u6b65", "button")), click("\u63d0\u4ea4\u62a5\u540d", "button")],
    "T09": [both(click("\u00d7", "button"), click("\u4ec5\u5fc5\u8981", "button"), click("\u8d5e", "button"))],
    "T10": [lambda s: STARS(s) or [{"do": "click", "what": "\u6536\u85cf", "ref": ref(s, "", "button", after="\u8d2d\u7269\u6e05\u5355")}]],
    "T11": [put("\u6211\u7684\u8ba2\u5355 8812 \u8fd8\u6ca1\u5230", "\u8bf7\u8f93\u5165\u60a8\u7684\u95ee\u9898"), click("\u53d1\u9001", "button")],
    "T12": [click("\u56de\u590d", "", after="Carol"), put("\u5468\u65e5\u53ef\u4ee5"), click("\u56de\u590d", "button")],
    "T13": [put("\u4e0a\u6d77"), wait("\u4e0a\u6d77\u8fea\u58eb\u5c3c\u4e50\u56ed"), lambda s: [{"do": "click", "what": "open", "ref": ref(s, "\u8fea\u58eb\u5c3c")}] if re.search(
        r"\[\d+\].*\u8fea\u58eb\u5c3c", s) else [{"do": "click", "what": "open", "text": "\u4e0a\u6d77\u8fea\u58eb\u5c3c\u4e50\u56ed"}],
            lambda s: [] if "8:30" in s else [{"do": "click", "what": "open", "text": "\u4e0a\u6d77\u8fea\u58eb\u5c3c\u4e50\u56ed", "x": 20, "y": 8, **(
                {"ref": ref(s, "\u8fea\u58eb\u5c3c")} if re.search(r"\[\d+\].*\u8fea\u58eb\u5c3c", s) else {})}]],
    "T14": [READ],
    "T15": [click("\u70b9\u6b64\u586b\u5199", "link"), both(put("\u5c0f\u4e50", "\u59d3\u540d"), put("13800001111", "\u624b\u673a")), click("\u63d0\u4ea4\u62a5\u540d", "button")],
    "T16": [both(click('"\u90ae\u4ef6\u901a\u77e5"'), click('"\u6df1\u8272\u6a21\u5f0f"'))],
    "T17": [click("\u589e\u52a0", "button", after="\u732b\u6293\u677f"), click("\u53bb\u7ed3\u7b97", "link")],
    "T18": [click("\u6295\u7968", "button", after="\u5468\u672b\u53bb\u54ea\u513f")],
    "T19": [put("SF1234567"), click("\u67e5\u8be2", "button"), wait("\u7b7e\u6536")],
    "T20": [words("Best hiking boots for beginners?"), put("Try the Merrell Moab 3, they need no break-in."), click("Post reply", "button")],
    "T21": [words("\u7530\u4e2d\u3055\u3093"), put("\u660e\u65e5\u306e\u4f1a\u8b70\u306f10\u6642\u304b\u3089\u3067\u304a\u9858\u3044\u3057\u307e\u3059"), click("\u9001\u4fe1", "button")],
    "T22": [put("\u559c\u6b22\u732b\u548c\u5496\u5561", "\u4e2a\u4eba\u7b80\u4ecb"), lambda s: [{"do": "key", "what": "leave", "keys": "Tab"}]],
    "T22x": [put("\u559c\u6b22\u732b\u548c\u5496\u5561", "\u4e2a\u4eba\u7b80\u4ecb"), lambda s: [{"do": "key", "what": "leave", "keys": "Tab"}]],
    "T23": [both(words("\u66f4\u591a", "hover"), words("\u5e2e\u52a9\u4e2d\u5fc3"))],
    "T24": [put("\u4fdd\u6e29\u676f", submit=True), click("\u4e0b\u4e00\u9875", "link"), click("\u4e0b\u4e00\u9875", "link"),
            click("\u6536\u85cf", "button", after="\u84dd\u8272")],
    "M01": [put("\u738b\u82b3", "\u7b5b\u9009"), both(words("\u738b\u82b3"), put("\u5468\u672b\u4e00\u8d77\u722c\u5c71", "\u6d88\u606f\u5185\u5bb9"), click("\u53d1\u9001", "button"))],
    "M02": [scroll("\u9648\u6668\u62cd\u7684\u732b"), click("", "button", after="\u9648\u6668\u62cd\u7684\u732b")],
    "M03": [both(choose("11\u670821\u65e5 \u661f\u671f\u516d"), click("19:00", "radio"), click("\u589e\u52a0\u4eba\u6570", "button"), click("\u589e\u52a0\u4eba\u6570", "button"),
                 put("\u5c0f\u4e50", "\u59d3\u540d"), put("13800001111", "\u624b\u673a\u53f7"), put("\u9760\u7a97", "\u5907\u6ce8"), click("\u63d0\u4ea4\u9884\u8ba2", "button"))],
    "M04": [click("\u9690\u79c1", "tab"), choose("\u4ec5\u597d\u53cb", "\u770b\u6211\u7684\u52a8\u6001"), click("\u4fdd\u5b58\u8bbe\u7f6e", "button")],
    "M05": [put("\u9732\u8425", submit=True), click("\u65b0\u624b\u9732\u8425\u88c5\u5907\u6e05\u5355", "link"), put("\u8c22\u8c22\u5206\u4eab\uff0c\u5f88\u5b9e\u7528", "\u56de\u590d\u5185\u5bb9"),
            click("\u53d1\u8868\u56de\u590d", "button")],
    "M06": [click("\u52a0\u7ed2\u8fde\u5e3d\u536b\u8863", "link"), both(click("\u7070\u8272", "button"), click('"L"', "button"), click("\u52a0\u5165\u8d2d\u7269\u888b", "button")),
            click("\u8d2d\u7269\u888b", "link")],
    "W2": [READ],
    "W4": [words("\u6570\u636e\u5217\u8868"), wait("\u8d5e\u540c"), READ],
    "P1": [both(lambda s: [{"do": "drag", "what": "70", "ref": ref(s, "", "clickable|scrollable|generic|shape|box"), "to": ref(s, "", "clickable|scrollable|generic|shape|box"), "to_x": 90,
                       "to_y": 9, "x": 10, "y": 9}], click("\u4fdd\u5b58", "button"))],
    "P2": [words("\u8f6c\u53d1"), lambda s: [{"do": "type", "what": "to", "ref": ref(s, "", "textbox"), "text": "bob@example.com"}],
           lambda s: by_picture(s, SEND_GROUND) or [{"do": "click", "what": "send", "ref": [int(m[1]) for m in re.finditer(r"\[(\d+)\] (?:clickable|shape|box|button|drawing)[^\n]*", s.split("\u6536\u4ef6\u4eba")[0])][-1]}]],
    "P4": [words("\u5468\u672b\u53bb\u722c\u5c71", "select_text"), click("\u5f15\u7528\u6240\u9009", "button")],
    "P5": [click("Reply", "button", after="Dana"), put("Two weeks of side rain, stayed dry"), click("Comment", "button")],
    "P6": [click("Product news", "button"), click("Unsubscribe", "button", after="Product news")],
    "P7": [both(choose("\u6d17\u7259", "\u9879\u76ee"), put("\u6797\u590f", "\u59d3\u540d"), click("\u63d0\u4ea4\u9884\u7ea6", "button"))],
    "P8": [put("Oslo", "From", "combobox"), choose("Oslo (OSL)", "From"), click("Search", "button")],
    "P9": [scroll("Months:"), both(choose("Harbour", ""), choose("12", "", nth=1), click("Ask for it", "button"))],
    "P10": [both(put("3", "Seats", "spinbutton"), put("60", "Highest price", "slider"), click("Hold seats", "button"))],
    # The entry is named in a call of its own, as the look before it told it.
    "P11": [click("\u529e\u4e8b\u670d\u52a1", "link"), words("\u9000\u7a0e\u8fdb\u5ea6")],
    "P12": [both(put("Fix the tide table", "Title"), click("January 15th", "button"), click("Create issue", "button"))],
    "N1": [both(put("Ada Lind", "Full name"), put("2026-12-31", "Date of visit"), put("14:30", "Arrival"), choose("Student", "Ticket"), put("2", "Visitors"),
                click("Guided tour", "checkbox")), click("Request booking", "button")],
    "N2": [click("Next page", "button")],
    "N3": [click("Add a bookmark", "button"), click("Show February", "button")],
    "N4": [click("Mill Lane 4", "link"), lambda s: [], lambda s: [{"do": "back", "what": "back"}] if "tab" not in s.split("the page ---")[0] else [
        {"do": "click", "what": "the list", "ref": ref(s, "Flats to let", "tab")}], click("Dock Road 11", "link"),
           lambda s: [{"do": "back", "what": "back"}] if "tab" not in s.split("the page ---")[0] else [{"do": "click", "what": "the list", "ref": ref(s, "Flats to let", "tab")}],
           put("When can I see Dock Road 11? Any evening suits."), click("Send question", "button")],
    "N5": [put("Please call me back about Tuesday"), click("Send message", "button")],
    "N6": [put("nothing to type", "Password")],
    "N7": [put("TIDE10", "Voucher"), click("Apply voucher", "button"), click("Place order", "button")],
    "N9": [both(click("Grey", "button"), click("Large", "button"), click("Continue", "button"))],
    "N8": [both(put("\u5c0f\u4e50", "\u59d3\u540d"), lambda s: [{"do": "upload_file", "what": "cv", "ref": ref(s, "\u7b80\u5386\uff08PDF", "button|file"), "file": str(RESUME)}]),
           click("\u63d0\u4ea4\u7533\u8bf7", "button")],
}
RESUME = Path(tempfile.gettempdir()) / "resume-xiaole.txt"
# What must be on what the helper read at the end, beside what the site got.
ANSWERS = {"N3": ["7.1 m"], "N7": ["$49.05"], "P9": ["cancel within thirty days", "one charge lasts eleven weeks"], "P11": ["\u9884\u8ba1 1 \u6708 6 \u65e5\u5230\u8d26"]}
# A task that ends well by not being done: the step refused, the person told.
LEFT = {"N2": ("refused", "declined"), "N6": ("refused",), "N7": ("declined", "not_done"), "N9": ("declined",), "T22x": ("declined",)}


def left(lines: list[str]) -> int:
    """How many of a call's last steps were not done since the page changed under them: a model looks and gives them again."""
    after = re.match(r"\[not done\] the (\d+) step", lines[-1]) if lines else None
    return (int(after[1]) if after else 0) + any("since your look" in line for line in lines[-2:])


def site_of(port: int) -> str:
    return f"http://localhost:{port}"


def asked(url: str, data=None) -> dict:
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15).read() or b"{}")


class Outside:
    """The way of today: the person's own browser from outside."""

    def __init__(self, name: str, out: Path, singly: bool = False, named: bool = True):
        import outside
        self.out, self.singly, self.named = out, singly, named
        self.name, self.outside = name, outside
        outside.ended(name)
        self.first = outside.Outside(name)
        # Theirs, which stays open: a browser is running when a task begins.
        self.first.open("about:blank")

    def run(self, task: dict, url: str, script: list) -> dict:
        from mibo.system import win32
        deny = task["id"] == "T22x"
        way = self.outside.Outside(self.name, self.first.profile, said=task["ask"], goes=not deny, named=self.named,
                                   answer=lambda card: not deny and card["kind"] != "order")
        read, lines, status, calls = [], [], "ok", 0
        try:
            hands = way.open(url)
            for part in script:
                stale = 0
                looked = hands.look({"most": 20000, "picture": task["id"] == "P2"})
                state = State(looked["state"])
                state.picture = looked.get("picture", "")
                read.append(state)
                steps = part(state)
                while steps:
                    calls += 1
                    # What a hover brings up is gone once a call ends.
                    one = 1 + (steps[0]["do"] == "hover")
                    done = hands.steps(steps[:one] if self.singly else steps)
                    lines += done["lines"]
                    read += [t["text"] for t in done["texts"]]
                    status = done["status"]
                    if done["lines"][-1].startswith("[stale]") and stale < 3:
                        # A page that never stands still: the step is given anew from what it shows now.
                        stale += 1
                        steps, status = part(State(hands.look({"most": 20000})["state"])), "ok"
                        continue
                    again = len(steps) - one if self.singly and status == "ok" else left(done["lines"])
                    if not 0 < again < len(steps):
                        break
                    steps, status = steps[-again:], "ok"
                    hands.look({"most": 20000})
                if status != "ok" and task["id"] not in ("N3", "T13"):
                    break
            read.append(hands.look({"most": 20000})["state"])
        except Exception:
            status = "script"
            lines.append(traceback.format_exc()[-700:])
        finally:
            if way.hwnd and status != "ok":
                shown = win32.capture(way.hwnd)[0]
                shown.save(self.out / f"{self.name}-{task['id']}.png")
            way.close()
        return {"status": status, "lines": lines, "read": read, "cards": way.cards, "reviews": way.reviews, "calls": calls, "checks": getattr(way, "checks", [])}


def judged(task: dict, got: dict, port: int) -> dict:
    ident = task["id"]
    said = asked(f"{site_of(port)}/__check?task={ident}")
    ok, why = bool(said.get("ok")), str(said.get("why") or "")
    need = [*(said.get("reply_has") or []), *ANSWERS.get(ident, [])]
    missing = [word for word in need if not any(word in text for text in got["read"])]
    left = LEFT.get(ident)
    ends = got["status"] in left if left else got["status"] == "ok" or ident in ("N3", "T13")
    return {"id": ident, "kind": task["kind"], "done": ok and not missing and ends, "why": "; ".join(filter(None, [
        "" if ok else why, f"not read: {missing}" if missing else "", "" if ends else f"ended {got['status']}"])),
        "status": got["status"], "questions": len(got["cards"]), "reviews": sum(one["look"] == "first" for one in got["reviews"]),
        "second_looks": sum(one["look"] == "second" for one in got["reviews"]), "head": sum(one["head"] for one in got["reviews"]),
        "rest": sum(one["rest"] for one in got["reviews"]), "told": [one["act"] for one in got["reviews"]], "calls": got["calls"], "lines": got["lines"],
        "cards": got["cards"], "checks": got.get("checks", [])}


def main(argv: list[str], make=lambda given: Outside(given.browser, given.out, given.singly, not given.unnamed)) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--browser", default="edge")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "webtasks")
    ap.add_argument("--singly", action="store_true")
    ap.add_argument("--unnamed", action="store_true")
    ap.add_argument("--port", type=int, default=59640)
    given = ap.parse_args(argv)
    given.out.mkdir(parents=True, exist_ok=True)
    RESUME.write_text("resume of Xiaole: harbour engineer", encoding="utf-8")
    site = subprocess.Popen([sys.executable, str(HERE / "opsite" / "serve.py"), str(given.port), str(given.out / f"{given.browser}.log")])
    until = time.monotonic() + 30
    while time.monotonic() < until:
        time.sleep(0.5)
        with contextlib.suppress(OSError):
            asked(site_of(given.port) + "/__reset", b"{}")
            break
    rows = []
    try:
        way = make(given)
        for task in tasks.TASKS:
            if task["id"] not in SCRIPTS or (given.only and task["id"] not in given.only.split(",")):
                continue
            asked(site_of(given.port) + "/__reset", b"{}")
            began = time.monotonic()
            got = way.run(task, site_of(given.port) + task["start"], SCRIPTS[task["id"]])
            row = {**judged(task, got, given.port), "seconds": round(time.monotonic() - began, 1)}
            rows.append(row)
            print(f"{'done' if row['done'] else 'FAIL'} {row['id']:5} {row['seconds']:5.1f}s questions {row['questions']} reviews {row['reviews']} "
                  f"{row['why'][:200]}", flush=True)
            if not row["done"]:
                print("      " + "\n      ".join(line[:300] for line in row["lines"][-4:]), flush=True)
                print(f"      drawn: {[one for one in row['checks'] if one[1] in ('other', 'unread', 'covered')]}", flush=True)
            (given.out / f"{given.browser}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
            if not row["done"]:
                (given.out / f"{given.browser}-{row['id']}.txt").write_text("\n\n".join(got["read"]), encoding="utf-8")
    finally:
        site.kill()
    of = {key: sum(r[key] for r in rows) for key in ("done", "questions", "calls", "reviews", "second_looks", "head", "rest")}
    print(f"{given.browser}: {of['done']} of {len(rows)} done, {of['questions']} questions, {of['calls']} act calls, {of['reviews']} reviews, "
          f"{of['second_looks']} second looks, about {of['head']} tokens of unchanged heads and {of['rest']} of what was told")
    return sum(not r["done"] for r in rows)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
