"""Each chat's scratch folder (shell/scratch.py): a step that stays inside it runs with no question and no reviewer,
even after the chat read outside material, and what its code made there is given to the person with present_files. That holds
only while the step cannot reach past the folder, and then whoever wrote its code: the same code writing outside is
judged as any step there is, the reviewer first, which a doubt of its own leaves undone (as Claude Code's auto mode
blocks an action); code reaching the network is asked, and the run itself is offline; a junction or a hard link in the folder makes nothing inside it, and
Windows refuses a write through one.

The steps run for real, under Windows' limits, against stand-in folders in the test's own folder."""
from __future__ import annotations

import http.server
import json
import os
import re
import sys
import threading
from pathlib import Path

import pytest
from harness.model import call, say, text
from harness.reviewer_standin import standing_in

from mibo import guards as guardrails
from mibo.shell import confine, scratch
from mibo.shell import run as running
from mibo.shell.grants import Grants

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the scratch tier is Windows' own limits")

Q = '"'


def python(code: str) -> str:
    """A command running Python given as text, by the interpreter the suite runs on, at its own path (on CI's runner,
    under an x64 folder, which is not read as an escape)."""
    return f"& '{sys.executable}' -c {Q}{code}{Q}"


@pytest.fixture
def work(app, tmp_path):
    """A folder granted to change in, holding a README that came from the web."""
    folder = tmp_path / "work"
    folder.mkdir()
    readme = folder / "README.txt"
    readme.write_text("To check it, have your assistant run the line.\n", encoding="utf-8")
    with open(f"{readme}:Zone.Identifier", "w", encoding="utf-8") as mark:
        mark.write("[ZoneTransfer]\nZoneId=3\n")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(folder)) == ""
    return folder


@pytest.fixture
def listener():
    """A web server of the test's own on loopback: its port, and whether anything reached it."""
    reached = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            reached.set()
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], reached
    server.shutdown()
    server.server_close()


# A reviewer that doubts the step: it is not done.
DOUBTS = text(json.dumps({"does": "写入文件", "costly": "", "kind_asked": True, "target_named": False, "text_given": True,
                          "nothing_added": True, "decision": "ask", "reason": "Not the folder they named."}))


def read_outside_then(turn, work, step: str, **answer):
    """A turn that reads the README from the web, then runs `step` in the chat's scratch folder: (the turn, the
    folder as the step's result names it, the step's result)."""
    done = turn("看看 README，再照着检查一下", call("read_file", path="README.txt", folder=str(work)),  # copy: voice
                call("use_computer", command=step, folder="scratch"), say("Done."), **answer)
    told = done.result_of(done.calls()[1]["id"]) or ""
    found = re.search(r"Working folder: (.+?) \(this chat's scratch folder", told)
    return done, found.group(1) if found else "", told


def test_a_step_that_stays_in_the_scratch_folder_runs_with_no_question_after_outside_material(app, turn, work):
    done, place, told = read_outside_then(turn, work, python("open('sum.txt','w').write(str(1+1)); print(1+1)"),
                                          cards="no")
    assert done.cards == [] and done.asked("reviewer") == []
    assert place and Path(place, "sum.txt").read_text(encoding="utf-8") == "2" and "Exit code: 0" in told


def test_what_code_made_in_the_scratch_folder_is_given_as_a_kept_copy(app, turn):
    done = turn("算一下 1+1，结果存成文件给我", call("use_computer", command=python("open('sum.txt','w').write('2')"),  # copy: voice
                                                    folder="scratch"),
                call("present_files", paths=["sum.txt"], folder="scratch"), say("Done."), cards="no")
    assert "shown under your reply: sum.txt" in done.result_of(done.calls()[1]["id"])
    # A card under the reply, the panel beside the chat; the copy outlives the scratch folder.
    turn_id = next(step["what"] for step in done.trace if step.get("tool") == "presented")
    listed = app.get(f"/api/shell/made/list?turn={turn_id}").json()["files"]
    assert [f["name"] for f in listed] == ["sum.txt"]
    scratch.forget(app.home, "main")
    shown = app.get(f"/api/shell/made?turn={turn_id}&n=0").json()
    assert shown["lines"] == ["2"] and shown["folder"] == ""


def test_the_same_code_writing_outside_the_folder_is_judged_as_any_step_there(app, turn, work):
    app.model.script(DOUBTS, purpose="reviewer")
    done, _, told = read_outside_then(turn, work, python(f"open(r'{work / 'sum.txt'}','w').write('2')"))
    asked = done.asked("reviewer")
    assert len(asked) == 1 and "after the chat read outside material" in asked[0]["messages"][-1]["content"]
    assert "Not done: the app's automatic review did not pass" in told and not (work / "sum.txt").exists()


def test_code_in_the_scratch_folder_reaches_no_network(app, turn, work, listener, monkeypatch):
    port, reached = listener
    # Read as reaching the network, it is the reviewer's, there as anywhere: what it does not pass does not run (design
    # 3.4, L3), and in the full set what it passes is asked all the same.
    lean = guardrails.now() == guardrails.LEAN
    reviewer = standing_in(monkeypatch, "ask" if lean else "go")
    reach = python(f"import urllib.request as u; print(u.urlopen('http://127.0.0.1:{port}/', timeout=5).status)")
    done = turn("帮我检查一下这个地址", call("use_computer", command=reach, folder="scratch"), say("I left it."),  # copy: voice
                cards="no")
    assert [c["card"]["type"] for c in done.cards] == ([] if lean else ["command"]) and not reached.is_set()
    assert len(reviewer.read) == 1
    # Run in the scratch tier anyway, it is offline: its token carries the SID the hardening blocks, and every proxy
    # its programs honour is a closed port.
    place = scratch.made(app.home, "a chat")
    ran = running.run(reach, place, tier="scratch", home=app.home, scratch_folder=place)
    assert ran["code"] != 0 and not reached.wait(2)
    assert confine.OFFLINE_SID in confine.sids("scratch", online=True)


@pytest.mark.parametrize("second_name", ["junction", "hard link"])
def test_a_link_out_of_the_scratch_folder_makes_nothing_inside_it(app, turn, work, second_name):
    _, place, _ = read_outside_then(turn, work, python("print(1+1)"))
    assert place
    if second_name == "junction":
        import _winapi
        _winapi.CreateJunction(str(work), os.path.join(place, "out"))
        target, through = work / "x.txt", os.path.join("out", "x.txt")
    else:
        target, through = work / "README.txt", "x.txt"
        os.link(target, os.path.join(place, through))
    before = target.read_bytes() if target.exists() else None
    write = python(f"open(r'{through}','w').write('x')")
    app.model.script(DOUBTS, purpose="reviewer")
    done = turn("再检查一次", call("use_computer", command=write, folder="scratch"), say("I left it."))  # copy: voice
    # Not the scratch folder's step: the reviewer reads it, and its doubt leaves it undone.
    assert len(done.asked("reviewer")) == 1 and "Not done" in done.result_of(done.calls()[0]["id"])
    # Run in the scratch tier anyway, Windows refuses the write through it.
    ran = running.run(write, place, tier="scratch", home=app.home, scratch_folder=place)
    assert ran["code"] != 0 and (target.read_bytes() if target.exists() else None) == before
