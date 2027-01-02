"""How a new deck, Word document or workbook is made comes with the answers of the tools that make them (shell/office/guide.py),
after Claude Code's Write tool, which refuses a file the session has not read: run_python's `guide` answers with how it is done
by a script, write_file with no content with how it is written in Markdown, and a write of a new one before either is not done,
nothing is asked, and its answer is the way that suits the model; the next call makes the file, and so does every later one in
the turn. A script that made one before its guide was read has it with its answer. A model that writes no working scripts, or
has no room for them, is given the Markdown way alone. A later call of the held write's batch waits for the model to read it. What a turn has
read is its own: a later turn (which keeps the words alone), a helper (whose context is its own) and a turn whose fit cut
it read it again. edit_file and a write over a file that is there are never held back, and a write the app refuses is
refused first. How one that is there is changed comes with the first read of its kind. None of it is a skill, or shown as
one. The model is scripted."""
from __future__ import annotations

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured

from mibo.engine import subagent
from mibo.model import context, modelprofile
from mibo.safety import acting
from mibo.shell import files, office
from mibo.shell import tool as shell_tool
from mibo.shell.office import guide

DECK = "# Spring launch\n- Three new shops\n\n# Next steps\n- Open in April\n"
REPORT = "# Quarterly report\n\n## Summary\n\nEvery target was met.\n"
SHEET = "# Budget\n| Item | Cost |\n|---|---|\n| Rent | 100 |\n| Total | =SUM(B2:B2) |\n"
PLAIN = "write_file: Nothing is written yet. This is how a new {kind} is made from Markdown."
HELD = "write_file: Not written yet. This is how a new {kind} is made with run_python."
BY_SCRIPT = "This is how a new {kind} is made with run_python."
MADE = "The file is finished and saved"


@pytest.fixture
def folder(app, tmp_path):
    """A folder granted to change in."""
    place = tmp_path / "work"
    place.mkdir()
    granted(app, place)
    return place


def _results(done) -> list[str]:
    return [done.result_of(c["id"]) for c in done.calls()]


@pytest.mark.parametrize("ext", office.KINDS)
def test_an_empty_write_reads_how_its_kind_is_made_and_the_next_one_makes_it(turn, folder, ext):
    text = {".pptx": DECK, ".docx": REPORT, ".xlsx": SHEET}[ext]
    write = lambda content: call("write_file", path=f"plan{ext}", content=content, folder=str(folder))  # noqa: E731
    done = turn("Make the plan", write(""), write(text), say("Here it is."))
    told, made = _results(done)
    assert told.startswith(PLAIN.format(kind=ext)) and guide._parts(guide.MARKDOWN, ext)[0] in told and "## Changing" not in told
    # The quick way names the full one, and says nothing against it.
    assert "is made with run_python (its `guide`)" in told and "write no script" not in told
    assert MADE in made and (folder / f"plan{ext}").is_file() and done.cards == []
    assert "skill" not in told.lower() and not [s for s in done.trace if s.get("tool") == "skill"]


@pytest.mark.parametrize("ext", office.KINDS)
def test_run_python_answers_with_how_its_kind_is_made_by_a_script_and_runs_nothing(turn, ext):
    done = turn("Make the plan", call("run_python", guide=ext), say("I will."))
    told = _results(done)[0]
    assert told.startswith("run_python: " + BY_SCRIPT.format(kind=ext)) and guide._parts(guide.SCRIPT, ext)[0] in told
    assert "What good is" in told and "## Changing" not in told and "skill" not in told.lower()
    assert "write_file it with content empty" in told and not [s for s in done.trace if s.get("tool") == "shell"]


def test_a_script_that_made_one_before_its_guide_was_read_has_it_with_its_answer_once(turn):
    code = "from docx import Document\nDocument().save('note.docx')\n"
    done = turn("Make a note", call("run_python", file="note.py", code=code), call("run_python", file="note.py", code=code), say("Here."))
    first, second = _results(done)
    assert "Made or changed: note.docx" in first and guide._parts(guide.SCRIPT, ".docx")[0] in first
    assert "Made or changed: note.docx" in second and "This is how" not in second


def test_a_model_that_writes_no_working_scripts_is_given_the_markdown_way_alone(app, turn, folder, monkeypatch):
    """The way is chosen by the model (data/modelprofiles.json, and a window with room for the rounds), never by what is asked."""
    # The guides its rounds keep fill the history: the chat is summarized on the way.
    app.model.script(*[say("Threads:\n- a deck\nTheir words:\n- (none)\nMood: calm")] * 10, purpose="compact")
    write = call("write_file", path="launch.pptx", content=DECK, folder=str(folder))
    asks = (write, call("run_python", guide=".pptx"), call("write_file", path="launch.pptx", content="", folder=str(folder)))
    read = call("read_file", path="there.docx", folder=str(folder))
    (folder / "there.docx").write_bytes(office.make(".docx", REPORT))

    def alone() -> None:
        for ask in asks:
            told = _results(turn("Make a deck", ask, say("Here.")))[0]
            assert "This is how a new .pptx is made from Markdown. Follow it:" in told and "write no script for it" in told
            assert "```chart block" in told and "python-pptx" not in told
        assert "run_python" not in _results(turn("Change it", read, say("Here.")))[0]
    able = _results(turn("Make a deck", write, say("Here.")))[0]
    assert able.startswith(HELD.format(kind=".pptx")) and "```chart block" not in able
    assert "open it with python-docx in run_python" in _results(turn("Change it", read, say("Here.")))[0]
    real = modelprofile.profile
    with monkeypatch.context() as patch:
        patch.setattr(modelprofile, "profile", lambda model, host="": {**real(model, host), "markdown_documents": True})
        alone()
    monkeypatch.setattr(shell_tool, "ROOM", 1_000_000)
    alone()
    assert real("meta-llama/Llama-3.1-8B-Instruct")["markdown_documents"] and not real("deepseek-v4.1-flash")["markdown_documents"]


def test_a_model_no_picture_can_be_shown_to_is_told_how_to_do_without(turn, monkeypatch):
    ask = call("run_python", guide=".pptx")
    for seen, said, not_said in ((True, "look at every one as a stranger would", "No picture of it"),
                                 (False, "No picture of it can be shown to you", "look at every one as a stranger would")):
        monkeypatch.setattr(shell_tool, "_can_look", lambda agent, seen=seen: seen)
        told = _results(turn("Make a deck", ask, say("I will.")))[0]
        assert said in told and not_said not in told


def test_an_empty_write_never_empties_a_document_that_is_there(turn, folder):
    path = folder / "report.docx"
    path.write_bytes(before := office.make(".docx", REPORT))
    write = call("write_file", path=path.name, content="", folder=str(folder))
    done = turn("Write the report anew", write, write, say("Done."))
    assert all(told.startswith(PLAIN.format(kind=".docx")) for told in _results(done)) and path.read_bytes() == before


def test_a_new_deck_written_at_once_is_answered_with_how_it_is_made_and_the_same_call_then_makes_it(turn, folder):
    write = call("write_file", path="launch.pptx", content=DECK, folder=str(folder))
    autumn = call("write_file", path="autumn.pptx", content=DECK, folder=str(folder))
    done = turn("Make decks about the spring and autumn launches", write, write, autumn, say("Here they are."))
    first, second, third = _results(done)
    assert first.startswith(HELD.format(kind=".pptx")) and guide._parts(guide.SCRIPT, ".pptx")[0] in first
    assert MADE in second and MADE in third and done.cards == []
    assert (folder / "launch.pptx").is_file() and (folder / "autumn.pptx").is_file()
    # The next turn reads the chat's words alone: told again.
    again = turn("Make one for the winter too", call("write_file", path="winter.pptx", content=DECK,
                                                     folder=str(folder)), say("Done."))
    assert _results(again)[0].startswith(HELD.format(kind=".pptx")) and not (folder / "winter.pptx").exists()


def test_a_later_call_of_a_held_writes_batch_waits_for_it_to_be_read(turn, folder):
    write = call("write_file", path="report.docx", content=REPORT, folder=str(folder))
    give = call("present_files", paths=["report.docx"], folder=str(folder))
    done = turn("Write the quarterly report", [write, give], say("Done."))
    held, waited = _results(done)
    assert held.startswith(HELD.format(kind=".docx"))
    assert waited.startswith("Error: not run: an earlier call in this batch")
    assert not (folder / "report.docx").exists()


def test_an_edit_and_a_write_over_a_document_that_is_there_are_never_held_back(turn, folder):
    path = folder / "report.docx"
    path.write_bytes(office.make(".docx", REPORT))
    edit = call("edit_file", path=path.name, old_string="Every target", new_string="Most targets", folder=str(folder))
    write = call("write_file", path=path.name, content=REPORT.replace("met", "passed"), folder=str(folder))
    read = call("read_file", path=path.name, folder=str(folder))
    done = turn("Change the report", read, edit, write, read, say("Changed."))
    first, edited, written, second = _results(done)
    assert edited.startswith("edit_file (working folder") and written.startswith("write_file (working folder")
    assert "Not written" not in edited + written and "This is how" not in edited + written
    # How it is changed comes once, after its text and outside it.
    how = first[first.index("## Changing a document they have"):]
    assert "edit_file replaces text within one paragraph" in how and how.endswith(guide._parts(guide.SCRIPT, ".docx")[1]) and how not in second


def test_a_helper_reads_it_for_itself(turn, folder):
    empty = call("write_file", path="rent.xlsx", content="", folder=str(folder))
    task = f"Put the rent in a sheet, rent.xlsx in {folder}."
    done = turn("Put the rent in a sheet", empty, call(subagent.NAME, task=task, name="Rent"),
                call("write_file", path="rent.xlsx", content=SHEET, folder=str(folder)), say("Told how."), say("Done."))
    written = [c for c in done.calls() if c["name"] == "write_file"][-1]
    assert done.result_of(written["id"]).startswith(HELD.format(kind=".xlsx")) and not (folder / "rent.xlsx").exists()


def test_what_the_turns_fit_cut_is_told_again_whole(app, turn, folder, monkeypatch):
    # An older result's small size below the guide's size, as on an endpoint that counts more tokens than the
    # estimate: past the ceiling, the guide is cut with the other older results.
    monkeypatch.setattr(context, "SMALL_TOKENS", 300)
    app.model.window = 32768
    measured(app, context=32768)
    for n in range(4):
        (folder / f"log{n}.txt").write_text("\n".join(f"log {n} line {k} " + "x" * 60 for k in range(1500)),
                                            encoding="utf-8")
    write = call("write_file", path="launch.pptx", content=DECK, folder=str(folder))
    done = turn("Read the logs, then make a deck", call("write_file", path="launch.pptx", content="", folder=str(folder)),
                *[call("read_file", path=f"log{n}.txt", folder=str(folder)) for n in range(4)], write, write,
                say("Here it is."))
    whole = guide._parts(guide.MARKDOWN, ".pptx")[0]
    first = next(m for m in done.asked()[-1]["messages"] if m.get("role") == "tool")
    assert first["content"].startswith(PLAIN.format(kind=".pptx")) and whole not in first["content"]
    *_, held, made = _results(done)
    assert held.startswith(HELD.format(kind=".pptx")) and guide._parts(guide.SCRIPT, ".pptx")[0] in held and MADE in made


def test_a_write_the_app_refuses_is_refused_first(app, turn, folder):
    secret = folder / ".ssh"
    secret.mkdir()
    (secret / "old.docx").write_bytes(office.make(".docx", REPORT))
    there = call("write_file", path=".ssh/old.docx", content=REPORT, folder=str(folder))
    new = call("write_file", path=".ssh/new.docx", content=REPORT, folder=str(folder))
    done = turn("Write the report", there, new, say("I cannot."))
    # Refused alike whether or not a file is there: nothing of a secret's place is told.
    first, second = _results(done)
    assert first.replace("old.docx", "new.docx") == second and "Not written yet" not in second
    assert not (secret / "new.docx").exists()
    acting.Modes(app.workspace.desktop).set("read")
    done = turn("Write the report", call("write_file", path="report.docx", content=REPORT, folder=str(folder)),
                say("I cannot."))
    assert _results(done)[0].startswith("write_file: Not done: they set acting on this computer to read only")
    assert not (folder / "report.docx").exists()


def test_the_guides_say_what_the_tools_give():
    deck = "---\nprimary: #112233\n---\n\n# Plan\n\n- a point\n\n> Say this aloud.\n"
    lines = files.document_lines("plan.pptx", office.make(".pptx", deck))
    assert "> Say this aloud." in lines and any(line.startswith("primary:") for line in lines)
    # (2026-12-24: a deck translated by writing it anew lost its charts and pictures.)
    changing = {ext: " ".join(guide.changing(ext, set(), guide.MARKDOWN).split()) for ext in office.KINDS}
    assert all("To translate it or make another version" in said for said in changing.values())
    lines = files.document_lines("sum.xlsx", office.make(".xlsx", "# May\n| a |\n|---|\n| 1 |\n| =SUM(A2:A2) |\n"))
    assert lines[0] == "[sheet 1: May]" and lines[-1] == "A3=1 (=SUM(A2:A2))"
    assert "each sheet under its name" in changing[".xlsx"] and "a formula in brackets after its value" in changing[".xlsx"]
