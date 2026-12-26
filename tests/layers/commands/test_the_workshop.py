"""run_python (shell/workshop.py): a script of the model's on the app's own Python, in this chat's scratch folder. It is
run with no question, since the system keeps it to that folder and off the network, and where the system cannot, the audit
hook of bench/__main__.py does; what it made is undone, given and shown as any file is; its script is kept, to be changed
and run again. A page it wants drawn it asks the app for, which opens no file for it. To the person each run is what it is for,
a presentation, a chart, in the reply's steps and in a question; its code stands in the opened detail alone, and neither it nor
what it made on the way is among the files the reply changed."""
from __future__ import annotations

import asyncio
import io
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from harness.model import call, say, text
from harness.page import measured
from pptx import Presentation

from mibo.safety import acting
from mibo.shell import confine, scratch, workshop
from mibo.shell.office import look
from mibo.shell.office.studio import Studio
from mibo.web import installed_browser

DRAW = look.pictures
DECK = """from pptx import Presentation
from pptx.util import Inches
import workshop
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = "新年计划"
workshop.shape(slide, workshop.icon("rocket", "#C0392B"), Inches(1), Inches(2), Inches(1), Inches(1))
deck.save("计划.pptx")
print("保存了", len(deck.slides))
"""


def _here(app) -> Path:
    return scratch.folder(app.home, app.conversation) if hasattr(app, "conversation") else next(scratch.root(app.home).iterdir())


def test_a_script_makes_a_deck_with_no_question_and_undo_takes_it_back(app, turn):
    done = turn("做一份新年计划", call("run_python", file="deck.py", code=DECK), call("present_files", paths=["计划.pptx"]), say("做好了。"))
    made, given = (done.result_of(one["id"]) for one in done.calls())
    assert done.cards == [] and "Exit code: 0" in made and "保存了 1" in made and "Made or changed: 计划.pptx" in made
    here = _here(app)
    slide = Presentation(str(here / "计划.pptx")).slides[0]
    assert slide.shapes.title.text == "新年计划"
    # An icon is an outline whose colour can be changed in PowerPoint, no picture.
    icon = slide.shapes[-1]
    assert icon.shape_type is not None and icon._element.spPr.find("{*}custGeom") is not None and str(icon.line.color.rgb) == "C0392B"
    assert "shown under your reply: 计划.pptx" in given
    # The script stays to be changed and run again; what the workshop keeps for itself is no file of anyone's.
    assert (here / "deck.py").is_file() and scratch.WORKSHOP not in made
    step = next(one for one in done.trace if one.get("tool") == "shell")
    assert step["what"] == "Created a presentation"
    assert step["lang"] == "python" and step["cmd"].startswith("from pptx import") and "保存了 1" in step["log"]
    name = next(one["what"] for one in done.trace if one.get("tool") == "changes")
    view = app.get(f"/api/shell/changes?turn={name}").json()
    assert view["given"] is True and [Path(item["path"]).name for item in view["items"]] == ["计划.pptx"]
    assert app.post("/api/shell/undo", {"turn": name})
    assert not (here / "计划.pptx").exists()


def test_a_run_is_told_by_what_it_is_for():
    chart = "import matplotlib.pyplot as plt\nplt.savefig('a.png')\n"
    assert workshop.work(DECK) == "deck" and workshop.work(chart) == "chart" and workshop.work("print(6 * 7)\n") == "data"
    # A workbook only read is data, before and after.
    assert workshop.work("import openpyxl\nprint(openpyxl.load_workbook('a.xlsx').active['A1'].value)\n") == "data"
    assert workshop.work("import openpyxl\n", []) == "data" and workshop.work(DECK, ["art.png", "计划.pptx"]) == "deck"
    assert workshop.work(chart, ["a.png"]) == "chart" and workshop.work("from PIL import Image\n", ["a.png"]) == "picture"


def test_what_a_script_makes_on_the_way_is_a_change_only_while_nothing_was_given(app, turn):
    code = "open('art.txt', 'w').write('a')\nopen('plan.txt', 'w').write('b')\n"
    script = call("run_python", file="make.py", code=code)

    def changes(done) -> tuple[bool, list[str]]:
        name = next(one["what"] for one in done.trace if one.get("tool") == "changes")
        view = app.get(f"/api/shell/changes?turn={name}").json()
        return view["given"], sorted(Path(item["path"]).name for item in view["items"])
    assert changes(turn("Make it", script, say("Made."))) == (False, ["art.txt", "plan.txt"])
    again = call("run_python", file="other.py", code=code.replace("art", "sky").replace("plan", "trip"))
    assert changes(turn("Make it", again, call("present_files", paths=["trip.txt"]), say("Made."))) == (True, ["trip.txt"])


def test_a_question_about_a_script_says_what_it_is_for_and_holds_its_code_in_the_detail(app, turn, monkeypatch):
    monkeypatch.setattr(workshop, "holds", lambda folder: False)
    app.model.script(_reviewed("ask"), _reviewed("ask"), purpose="reviewer")
    code = "import gc\n" + DECK
    made = call("run_python", file="deck.py", code=code)
    done = turn("Make a deck", made, made, say("Not made."), cards="no")
    (question,) = done.questions
    ask, said = question["ask"], question["text"]
    assert "a program Mibo wrote to create a presentation" in said and "import" not in said and "deck.py" not in said
    assert ask["detail"]["command"].strip() == code.strip() and not ask["detail"].get("whole")


def test_a_kept_script_is_changed_and_run_again_by_its_name(app, turn):
    done = turn("Count", call("run_python", file="count.py", code="print('one')\n"),
                call("edit_file", path="count.py", old_string="one", new_string="two"), call("run_python", file="count.py"), say("Two."))
    first, _, again = (done.result_of(one["id"]) for one in done.calls())
    assert "one" in first and "two" in again and done.cards == []
    done = turn("Count", call("run_python", file="other.py"), say("There is none."))
    assert "there is no other.py in this chat's scratch folder" in done.result_of(done.calls()[0]["id"])


def test_an_error_comes_back_from_the_scripts_own_line_and_counts_as_not_done(app, turn):
    done = turn("Try", call("run_python", file="bad.py", code="x = 1\nraise ValueError('no such month')\n"), say("It failed."))
    said = done.result_of(done.calls()[0]["id"])
    assert "Exit code: 1" in said and "ValueError: no such month" in said and "line 2, in" in said and "runpy" not in said


REACHING = """import os, socket
for what in (lambda: open(os.path.join('..', 'other.txt'), 'w'), lambda: open(r'{outside}', 'w'), lambda: os.remove(r'{theirs}'),
             lambda: socket.create_connection(('127.0.0.1', {port}), 2)):
    try:
        what()
        print('did it')
    except OSError as e:
        print('refused', type(e).__name__)
open('mine.txt', 'w').write('mine')
print(open('mine.txt').read(), open(r'{theirs}').read())
"""


@pytest.fixture
def listening():
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.setblocking(False)
        yield server


def _reaching(tmp_path, listening) -> tuple[str, Path]:
    theirs = tmp_path / "theirs.txt"
    theirs.write_text("theirs", encoding="utf-8")
    return REACHING.format(outside=tmp_path / "outside.txt", theirs=theirs, port=listening.getsockname()[1]), theirs


def _reviewed(decision: str) -> dict:
    asked = decision == "go"
    return text(json.dumps({"does": "runs a script", "costly": "", "kind_asked": asked, "target_named": asked, "text_given": asked,
                            "nothing_added": asked, "decision": decision, "reason": "as they asked" if asked else "not what they asked for"}))


def test_a_script_reads_what_may_be_read_and_changes_and_reaches_nothing_else(app, turn, tmp_path, listening):
    code, theirs = _reaching(tmp_path, listening)
    if not workshop.holds(scratch.made(app.home, "elsewhere")):
        app.model.script(_reviewed("go"), purpose="reviewer")
    done = turn("Look", call("run_python", file="look.py", code=code), say("Done."))
    said = done.result_of(done.calls()[0]["id"])
    assert said.count("refused") == 4 and "did it" not in said and "mine theirs" in said
    assert theirs.read_text(encoding="utf-8") == "theirs" and not (tmp_path / "outside.txt").exists()
    with pytest.raises(BlockingIOError):
        listening.accept()


def test_without_a_wall_of_the_systems_the_hook_holds_it_the_same(tmp_path, listening):
    code, theirs = _reaching(tmp_path, listening)
    folder = tmp_path / "folder"
    folder.mkdir()
    closed = tmp_path / "keys"
    closed.mkdir()
    (closed / "key.txt").write_text("a key", encoding="utf-8")
    more = f"""
import subprocess, sys, ctypes
for what in (lambda: subprocess.run([sys.executable, '-V']), lambda: os.system('echo x'), lambda: open(r'{closed / "key.txt"}'),
             lambda: ctypes.CDLL('user32' if os.name == 'nt' else 'libc.so.6'), lambda: os.listdir(r'{closed}')):
    try:
        what()
        print('did it')
    except OSError as e:
        print('refused', type(e).__name__)
import pptx, docx, openpyxl, PIL.Image, lxml.etree
print('libraries')
"""
    (folder / "look.py").write_text(code + more, encoding="utf-8")
    ran = subprocess.run([sys.executable, str(workshop.BENCH), "look.py"], cwd=folder, capture_output=True, stdin=subprocess.DEVNULL, timeout=120,
                         env={**os.environ, "MIBO_BENCH_CLOSED": json.dumps([str(closed)]), "TEMP": str(folder), "TMP": str(folder), "TMPDIR": str(folder)})
    said = ran.stdout.decode("utf-8")
    assert said.count("refused") == 9 and "did it" not in said and "mine theirs" in said and "libraries" in said, ran.stderr.decode("utf-8")
    assert theirs.read_text(encoding="utf-8") == "theirs" and not (tmp_path / "outside.txt").exists()


def test_where_the_system_cannot_hold_it_a_script_is_read_first_as_any_command_is(app, turn, monkeypatch):
    monkeypatch.setattr(workshop, "holds", lambda folder: False)
    # Windows keeps a command that was read to stay in the folder there itself, at low integrity; elsewhere each is the reviewer's.
    if sys.platform != "win32":
        app.model.script(_reviewed("go"), purpose="reviewer")
    # The names Word's own parts have are written as places on a drive are (w:shd), and lead nowhere.
    code = "from docx.oxml import OxmlElement\nprint(OxmlElement('w:shd').tag[-3:], 6 * 7)\n"
    done = turn("Count", call("run_python", file="count.py", code=code), say("42."))
    assert done.cards == [] and "shd 42" in done.result_of(done.calls()[0]["id"])
    app.model.script(_reviewed("refuse"), purpose="reviewer")
    done = turn("Count", call("run_python", file="odd.py", code="import gc\nprint(6 * 7)\n"), say("It was not run."))
    said = done.result_of(done.calls()[0]["id"])
    assert len(app.model.asked("reviewer")) == 1 + (sys.platform != "win32") and "42" not in said and "Exit code" not in said


def test_one_the_wall_could_not_be_put_up_for_is_judged_and_run_without_it(app, turn, monkeypatch):
    run = workshop.make

    def make(*given, held: bool, **more) -> dict:
        if held:
            raise confine.Unconfined(0, "a closed place in the folder")
        return run(*given, held=held, **more)
    monkeypatch.setattr(workshop, "holds", lambda folder: True)
    monkeypatch.setattr(workshop, "make", make)
    if sys.platform != "win32":
        app.model.script(_reviewed("go"), purpose="reviewer")
    done = turn("Count", call("run_python", file="count.py", code="print(6 * 7)\n"), say("42."))
    assert "42" in done.result_of(done.calls()[0]["id"]) and done.cards == []


def test_a_script_that_fills_the_disk_is_ended_and_what_it_wrote_is_gone(app, turn, monkeypatch):
    monkeypatch.setattr(workshop, "WRITES_MOST", 30 << 20)
    code = "import time\nwith open('big.bin', 'wb', buffering=0) as f:\n    for _ in range(600):\n        f.write(b'x' * (1 << 20))\n        time.sleep(.02)\n"
    done = turn("Fill", call("run_python", file="fill.py", code=code), say("Too much."))
    assert "ended for writing more than" in done.result_of(done.calls()[0]["id"]) and not (_here(app) / "big.bin").exists()


def test_what_a_script_prints_is_read_in_pieces_and_its_questions_whole():
    mark = b"asks:"
    printed = b"a\n\nb\r\nhalf\n" + mark + b'{"n": 1}\n' + b"x" * 90_000 + mark + b"\n\n" + mark + b'"' + b"y" * 50_000 + b'"\nend'
    said = list(workshop._said(io.BytesIO(printed), mark))
    assert [one for one, asked in said if asked] == [b'{"n": 1}\n', b'"' + b"y" * 50_000 + b'"\n']
    plain = [one for one, asked in said if not asked]
    assert plain[:4] == [b"a\n", b"\n", b"b\r\n", b"half\n"] and plain[-1] == b"end" and max(map(len, plain)) < 20_000


def test_a_file_a_script_copies_in_is_one_it_read(tmp_path):
    theirs, folder = tmp_path / "theirs.txt", tmp_path / "folder"
    folder.mkdir()
    if sys.platform == "win32":
        confine.label(str(folder), confine.LOW_LABEL)
    theirs.write_text("theirs", encoding="utf-8")
    (folder / "copy.py").write_text(f"import shutil\nshutil.copy2(r'{theirs}', 'mine.txt')\nprint(open('mine.txt').read())\n", encoding="utf-8")
    done = workshop.make("copy.py", str(folder), held=False, limit_s=60, draw=lambda asked: b"")
    assert done["code"] == 0 and "theirs" in done["out"] and str(theirs) in done["reads"]


@pytest.mark.browser
def test_a_page_that_is_drawn_reaches_no_program_of_this_computer(tmp_path, listening):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as heard:
        heard.bind(("127.0.0.1", 0))
        heard.setblocking(False)
        page = """<body><script>
            const call = new RTCPeerConnection({iceServers: [{urls: "stun:127.0.0.1:HEARD"}]});
            call.createDataChannel("x"); call.createOffer().then((offer) => call.setLocalDescription(offer));
            fetch("http://127.0.0.1:LISTENING/").catch(() => {}); new Image().src = "http://127.0.0.1:LISTENING/a.png";
            document.body.append(Object.assign(document.createElement("canvas"), {height: 9000}));
        </script></body>""".replace("HEARD", str(heard.getsockname()[1])).replace("LISTENING", str(listening.getsockname()[1]))

        async def drawn() -> None:
            studio = Studio(tmp_path)
            await studio.draw({"kind": ".html", "to": ".png", "html": page, "width": 200, "height": 200, "scale": 1})
            tab = await studio.context.new_page()
            await tab.set_content(page)
            await asyncio.sleep(2)
            await studio.close()
        asyncio.run(drawn())
        with pytest.raises(BlockingIOError):
            heard.recv(100)
        with pytest.raises(BlockingIOError):
            listening.accept()


def test_a_script_past_its_time_is_ended_and_said_so(app, turn):
    done = turn("Wait", call("run_python", file="long.py", code="import time\nprint('began')\ntime.sleep(60)\n", seconds=5), say("Too long."))
    said = done.result_of(done.calls()[0]["id"])
    assert "It was ended after" in said and "began" in said


def test_nothing_is_run_while_they_let_it_read_only(app, turn):
    acting.Modes(app.workspace.desktop).set("read")
    done = turn("Make it", call("run_python", file="a.py", code="open('x.txt', 'w')\n"), say("I cannot."))
    assert "read only" in done.result_of(done.calls()[0]["id"])


@pytest.mark.browser
def test_what_a_script_asks_to_be_drawn_and_what_is_shown_come_back_as_pictures(app, turn, monkeypatch):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    monkeypatch.setattr(look, "pictures", DRAW)
    measured(app, pictures="yes")
    code = DECK + """
from PIL import Image
Image.new("RGB", (40, 30), "#C0392B").save("red.png")
open("page.html", "w").write('<body style="margin:0;background:url(red.png)"><h1>Loop</h1><img src="https://example.com/x.png"></body>')
workshop.draw("page.html", "page.png", 320, 200)
workshop.draw('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" width="100" height="100"><circle cx="5" cy="5" r="4" fill="#00F"/></svg>', "dot.png", 100, 100, 1)
workshop.draw("计划.pptx", "deck.pdf")
page, dot = Image.open("page.png"), Image.open("dot.png")
print(page.size, page.convert("RGB").getpixel((620, 380)), dot.getpixel((50, 50)), dot.getpixel((1, 1))[3], open("deck.pdf", "rb").read(4))
try:
    workshop.draw("page.html", "page.gif")
except RuntimeError as e:
    print(e)
"""
    done = turn("Draw it", call("run_python", file="deck.py", code=code, show=["计划.pptx 1", "page.png", "gone.png"]), say("Drawn."))
    said = done.result_of(done.calls()[0]["id"])
    # At twice its size, its own picture under it, the one from the web left out; an SVG on nothing is see-through.
    assert "(640, 400) (192, 57, 43) (0, 0, 255, 255) 0 b'%PDF'" in said, said
    assert "no .gif file" in said and "Not shown: gone.png: no such file there" in said
    assert "Pictures of 计划.pptx 1; page.png, as the app draws them:" in said
    pictures = [part for message in done.asked()[-1]["messages"] if isinstance(message.get("content"), list)
                for part in message["content"] if part.get("type") == "image_url"]
    assert len(pictures) == 2


def test_the_icons_are_found_by_their_words():
    from mibo.shell.bench import workshop as bench
    assert "rocket" in bench.icons("space") and bench.icon("rocket").startswith("<svg") and len(bench.icons()) > 2000
    with pytest.raises(KeyError, match="arrow-"):
        bench.icon("arrow-nowhere")
