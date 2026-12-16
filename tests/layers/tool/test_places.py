"""open and look (engine/surface.py, engine/resolve.py, engine/places.py): a name the person said comes to the place it means, a page
opened out of sight leaves the tab in front as it was, one opened for them to see waits until the app window's
press on the turn's box brings it up (/api/browser/turn), a look reads a page or a window in one snapshot grammar
(refs, one part by ref, the controls only, words found, what was left out and why, what the app noticed), the
places stay listed in the chat's turns while they are open, a first look waits for what the page asks for after it
loads, and a tab that closed under a look or an act is told closed, never a fault of the app. Pages are a stand-in
site in headless Chromium behind a stand-in pane (harness/pane.py); a program's window is a stand-in of the desk's
answers, so this runs on any system. The model is scripted."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from harness.model import call, say, text
from harness.pane import Pane

from mibo.engine import catalog, resolve, turnon
from mibo.web import installed_browser, operate
from mibo.web.pageops import Page
from mibo.web.pageprint import FIND_MAX, view_of
from mibo.web.tabs import PageClosed, PaneTab

FRONT = """<!doctype html><meta charset="utf-8"><title>Tide tables</title><h1>Tides</h1><p>High water 06:12.</p>"""
# A list the page's script draws after it loads, a sign-in form and a drawn chart: what a look must read and say.
STOCK = """<!doctype html><meta charset="utf-8"><title>Stock list</title>
<h1>Stock</h1>
<ul id="rows" aria-label="items"></ul>
<form><input aria-label="Card name"><input type="password" aria-label="Card PIN"><button>Save</button></form>
<canvas width="900" height="500"></canvas>
<script>
setTimeout(() => {
  for (let n = 1; n <= 30; n++) {
    const li = document.createElement("li");
    li.innerHTML = `<button>Item ${n}</button> ${n % 3 ? "in stock" : "sold out"}`;
    rows.appendChild(li);
  }
}, 150);
</script>"""
# A page whose list comes by a request its script makes after it loads, answered a second later: a feed's first
# screen.
FEED = """<!doctype html><meta charset="utf-8"><title>Clips</title><h1>Clips</h1><ul id="rows"></ul>
<script>
setTimeout(async () => {
  for (const name of await (await fetch("/items")).json()) {
    const li = document.createElement("li");
    li.textContent = name;
    rows.appendChild(li);
  }
}, 300);
</script>"""


# Found before an app of a test points the browser setting elsewhere.
BROWSER = installed_browser.find_browser()


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        kind = "text/html; charset=utf-8"
        if self.path.startswith("/items"):
            time.sleep(1.2)
            raw, kind = b'["Harbour at dawn", "Night market"]', "application/json"
        else:
            raw = (STOCK if self.path.startswith("/stock") else FEED if self.path.startswith("/feed") else FRONT).encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@pytest.fixture
def pages():
    """The stand-in site, and the stand-in pane with its front page open."""
    try:
        import playwright  # noqa: F401
    except ImportError as missing:
        pytest.skip(f"no Playwright: {missing}")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    pane = Pane.start(BROWSER)
    if pane is None:
        server.shutdown()
        pytest.skip("no headless browser")
    pane.open_tab(f"{url}/front")
    yield SimpleNamespace(pane=pane, url=url)
    pane.stop()
    server.shutdown()


@pytest.fixture
def in_app(app, pages):
    app.app.state.window = SimpleNamespace(pane=pages.pane, show=lambda: None, attended=lambda: True,
                                           frame_key="stand-in", is_own_page=lambda key: key == "stand-in")
    return pages


def _look(pane, tab: int, **part) -> dict:
    page = Page(PaneTab(pane, tab))
    return asyncio.run(operate.look_at(page, 6000, **part)), page


# ---------------------------------------------------------------- open

def test_a_page_opened_out_of_sight_leaves_the_front_tab_and_comes_back_with_its_drawn_list(app, in_app, turn):
    stock = f"{in_app.url}/stock"
    done = turn("Check the stock list", call("open", name=stock), say("Items 3, 6 and 9 are sold out."))
    result = done.result_of(done.calls()[0]["id"])
    assert in_app.pane.placed == [stock] and in_app.pane.front_of == 1
    assert re.search(r"out of sight as place p\d+", result)
    # The script-drawn list, its buttons with refs; nothing was asked of the person to open a page.
    assert re.search(r"\[\d+\] button \"Item 30\"", result) and done.cards == []


def test_open_with_show_waits_behind_the_turns_box_until_the_app_window_brings_it_up(app, in_app, turn):
    in_app.pane.open_tab(f"{in_app.url}/stock", front=False)
    done = turn("Show me the stock list", call("open", name="Stock list", show=True), say("A box in the chat has it."))
    assert in_app.pane.front_of == 1 and in_app.pane.placed == [] and done.cards == []
    assert "a box in the chat brings it to the front" in done.result_of(done.calls()[0]["id"])
    # One record of the browser for the turn: the site, the page's title and the turn's token, which the box presses
    # with.
    [record] = [step for step in done.trace if step["tool"] == "browser"]
    assert record["what"] == "127.0.0.1" and re.fullmatch(r"[0-9a-f]{16}", record["turn"])
    assert record["title"] == "Stock list"
    # The box looks at the page where it is: its title, address and picture, the tab in front left as it was.
    look = f"/api/browser/turn?turn={record['turn']}"
    assert app.get(look).json()["error"] == "browse_window"
    seen = app.get(look, own_page=True).json()
    assert (seen["ok"], seen["title"], seen["url"]) == (True, "Stock list", f"{in_app.url}/stock")
    assert seen["picture"].startswith("/9j/") and in_app.pane.front_of == 1
    assert app.get(f"/api/browser/turn?turn={'0' * 16}", own_page=True).json() == {"ok": False}
    # A press from anywhere but the app window's own page brings nothing up; a turn the app does not know is gone.
    refused = app.post("/api/browser/turn", {"turn": record["turn"]})
    assert refused.status_code == 400 and refused.json()["error"] == "browse_window" and in_app.pane.front_of == 1
    assert app.post("/api/browser/turn", {"turn": "0" * 16}, own_page=True).json() == {"ok": False}
    assert app.post("/api/browser/turn", {"turn": record["turn"]}, own_page=True).json() == {"ok": True}
    assert in_app.pane.front_of == 2


def test_a_name_that_ties_comes_back_as_candidates_to_pick_from(tmp_path):
    (tmp_path / "report 2025.docx").write_text("a")
    (tmp_path / "report 2026.docx").write_text("b")
    found = resolve.pick("report", str(tmp_path))
    assert found.kind == "several" and sorted(found.candidates) == ["report 2025.docx", "report 2026.docx"]


def test_a_name_comes_to_a_tab_a_file_a_shortcut_a_known_site_or_nothing(tmp_path):
    tabs = [{"id": 4, "title": "Inbox (3) - Mail", "url": "https://mail.example.com/"}]
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "grok bot.lnk").write_bytes(b"")
    started = resolve.Program(app="grok bot")
    assert resolve.pick("Inbox (3) - Mail", tabs=tabs).target == 4
    assert resolve.pick("notes", str(tmp_path)).target == str(tmp_path / "notes.txt")
    # A shortcut on the Desktop opens as Start and the Desktop list it, by its name.
    assert resolve.pick("grok bot", "desktop", folders={"desktop": str(tmp_path)},
                        program=lambda name: started if name == "grok bot" else resolve.Program()).kind == "program"
    assert resolve.pick("b站").target == "https://www.bilibili.com/"
    assert resolve.pick("https://example.org/a", tabs=tabs).target == "https://example.org/a"
    assert resolve.pick("zzqx unheard of").kind == "none"


@pytest.mark.parametrize("ui, title", [("zh", "哔哩哔哩"), ("en", "Bilibili"), ("ja", "Bilibili")])
def test_a_known_site_is_named_in_the_interface_language_else_in_english(monkeypatch, ui, title):
    monkeypatch.setenv("UI_LANG", ui)
    found = resolve.pick("bilibili")
    assert (found.kind, found.target, found.title) == ("page", "https://www.bilibili.com/", title)


def test_open_file_is_gone_and_open_and_look_are_offered_without_a_switch():
    names = [t["function"]["name"] for t in catalog.definitions()]
    assert "open_file" not in names and {"open", "look"} <= set(names)
    assert catalog.module_of("open").switch == "" and catalog.module_of("look").switch == ""


# ---------------------------------------------------------------- look

def test_look_with_no_place_reads_the_page_in_front_and_the_places_stay_listed_next_turn(app, in_app, turn):
    # A page this short is one its structure cannot tell: the look asks the page judge once, on the person's model.
    app.model.script(text(json.dumps({"asks": "check", "say": "A check."})), purpose="judge")
    first = turn("What does this page say?", call("look"), say("High water at 06:12."))
    result = first.result_of(first.calls()[0]["id"])
    ident = re.match(r"Place (p\d+) · page", result).group(1)
    assert "High water 06:12." in result
    [judged] = app.model.asked("judge")
    assert "High water 06:12." in judged["body"]["messages"][-1]["content"]
    assert "Noticed: a check for people is on the page (page judge)" in result
    second = turn("And now?", say("Still the tide table."))
    sent = " ".join(str(m.get("content")) for m in second.asked()[0]["messages"])
    assert "<open_places>" in sent and f"{ident} · page · Tide tables" in sent


def test_a_first_look_waits_for_the_list_a_page_asks_for_after_it_loads(pages):
    tab = pages.pane.open_tab(f"{pages.url}/feed")
    found, _ = _look(pages.pane, tab)
    assert "Harbour at dawn" in found["state"] and "Night market" in found["state"]


def test_look_reads_one_part_by_ref_only_the_controls_or_the_lines_with_words(pages):
    tab = pages.pane.open_tab(f"{pages.url}/stock")
    _, page = _look(pages.pane, tab)
    ref = next(i for i, (role, name) in page.last.items() if role == "button" and name == "Item 2")
    one = asyncio.run(operate.look_at(page, 6000, ref=ref))
    assert one["state"].strip().startswith(f"[{ref}] button \"Item 2\"") and "Item 3" not in one["state"]
    controls = asyncio.run(operate.look_at(page, 6000, interactive=True))
    assert all(re.match(r"\*?\[\d+\]", line) for line in controls["state"].splitlines())
    found = asyncio.run(operate.look_at(page, 6000, find="Item 3"))
    # Items 3, 13, 23 and 30, each with its ref.
    assert [re.sub(r"\[\d+\] button ", "", line) for line in found["state"].splitlines()] == [
        '"Item 3"', '"Item 13"', '"Item 23"', '"Item 30"']


def test_a_look_says_what_it_left_out_and_what_the_app_noticed(pages):
    tab = pages.pane.open_tab(f"{pages.url}/stock")
    found, _ = _look(pages.pane, tab)
    assert "masked (private)" in found["omitted"]
    assert "a password field" in found["noticed"] and "drawn part" in found["noticed"]


class Closing:
    """The app's browser where a page the character opens closes as it is looked at: its tab still listed, its page
    gone, as the pane's calls then say (PageClosed)."""

    def __init__(self) -> None:
        self.made: list[dict] = []

    def tabs(self) -> list[dict]:
        return self.made

    def place_page(self, address: str) -> dict:
        self.made.append({"id": 7, "title": "", "url": address, "private": False, "front": False, "aside": True})
        return {"id": 7, "url": address, "title": ""}

    def address(self, tab: int = 0) -> str:
        return ""

    def cdp(self, method: str, params: dict | None = None, timeout: float = 20, session: str = "", tab: int = 0):
        raise PageClosed("the page is closed")


def test_a_tab_that_closed_under_a_look_or_an_act_is_told_closed_and_its_place_goes(app, turn):
    app.app.state.window = SimpleNamespace(pane=Closing(), show=lambda: None, attended=lambda: True,
                                           frame_key="stand-in", is_own_page=lambda key: key == "stand-in")
    url = "http://127.0.0.1:9/notes"
    done = turn(f"Open {url} and read it", call("open", name=url), say("Its tab closed before I could read it."))
    result = done.result_of(done.calls()[0]["id"])
    ident = re.search(r"place (p\d+) is closed: its tab is no longer open", result).group(1)
    assert "Open the page again" in result
    following = turn("Is it still open?", say("No."))
    assert f"{ident} · page" not in " ".join(str(m.get("content")) for m in following.asked()[0]["messages"])
    # An act in the same tab is told gone too: the route answers, it does not fail.
    acted = app.post("/api/browser/op", {"op": "place_act", "tab": 7, "steps": [{"do": "back", "what": "back"}]})
    assert acted.status_code == 200 and acted.json()["status"] == "gone"


def test_a_long_print_goes_on_from_the_line_the_omitted_line_names():
    lines = [f"[{n}] link \"row {n}\"" for n in range(1, 101)]
    first, left = view_of(lines, {}, start=1, most=300)
    assert "report_limit" in left
    after = int(re.search(r"look from (\d+)", left).group(1))
    rest, _ = view_of(lines, {}, start=after, most=300)
    assert rest.splitlines()[0] == lines[after - 1] and first.splitlines()[-1] == lines[after - 2]
    many, more = view_of(lines, {}, find="row")
    assert len(many.splitlines()) == FIND_MAX and "80 more lines" in more


@pytest.mark.skipif(sys.platform != "win32", reason="the app operates other programs on Windows only")
def test_a_program_window_is_read_in_the_same_grammar_after_the_programs_switch(app, monkeypatch, turn):
    from mibo.desk import panel
    asked = []

    async def desk(self, op, payload):
        asked.append((op, payload.get("show")))
        if op == "place_open":
            return {"status": "ok", "hwnd": 77, "program": "Notepad", "title": "todo.txt - Notepad"}
        return {"status": "ok", "state": "[state] todo.txt - Notepad\n[3] document \"Text editor\" = \"milk\"\n[/state]",
                "snapshot": 1, "omitted": "", "noticed": ""}
    monkeypatch.setattr(panel.Desk, "place", desk)
    monkeypatch.setattr(resolve, "program", lambda name: resolve.Program(app="Notepad"))
    monkeypatch.setattr(turnon, "off", lambda home: [])
    done = turn("What is in my todo in Notepad?", call("open", name="Notepad"), say("Milk."))
    result = done.result_of(done.calls()[0]["id"])
    assert asked == [("place_open", False), ("place_look", None)]
    assert "not brought to the front" in result and '[3] document "Text editor" = "milk"' in result
    assert [step["tool"] for step in done.trace] == ["desk", "desk"]
