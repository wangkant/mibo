"""A new deck, Word document or workbook is made only after its skill (skills/tool.py MADE_WITH), after Claude Code's
Write tool, which refuses a file the session has not read: a write_file of a new .pptx, .docx or .xlsx whose skill the
model has not loaded is not done the first time, nothing is asked, and its answer is the skill's instructions, now
counted as loaded with its step under the reply as a use_skill call's; the same call then makes the file, and so does
every later one in the turn. A later call of the same batch waits for the model to read it. Loaded means the
instructions are whole in the model's own conversation: a later turn (which keeps the words alone), a helper (whose
context is its own), a skill file read in place of the instructions, and instructions the turn's fit cut count for
nothing. A skill switched off holds nothing back; edit_file and a write over a file that is there are never held
back; a write the app refuses is refused first, with no skill. The model is scripted."""
from __future__ import annotations

import pytest
from harness.model import call, say
from harness.page import measured

from mibo.engine import subagent
from mibo.model import context
from mibo.safety import acting
from mibo.shell import office
from mibo.shell.grants import Grants
from mibo.skills import store

DECK = "# Spring launch\n- Three new shops\n\n# Next steps\n- Open in April\n"
REPORT = "# Quarterly report\n\n## Summary\n\nEvery target was met.\n"
SHEET = "# Budget\n| Item | Cost |\n|---|---|\n| Rent | 100 |\n| Total | =SUM(B2:B2) |\n"
HELD = "write_file: Not written: a new {kind} is made with the skill {name}"
MADE = "The file is finished and saved"


@pytest.fixture
def folder(app, tmp_path):
    """A folder granted to change in."""
    place = tmp_path / "work"
    place.mkdir()
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    return place


def _skill_steps(done) -> list[str]:
    return [step["what"] for step in done.trace if step.get("tool") == "skill"]


def _results(done) -> list[str]:
    return [done.result_of(c["id"]) for c in done.calls()]


def test_a_new_deck_is_first_answered_with_its_skill_and_the_same_call_then_makes_it(app, turn, folder):
    write = call("write_file", path="launch.pptx", content=DECK, folder=str(folder))
    autumn = call("write_file", path="autumn.pptx", content=DECK, folder=str(folder))
    done = turn("Make decks about the spring and autumn launches", write, write, autumn, say("Here they are."))
    first, second, third = _results(done)
    assert first.startswith(HELD.format(kind=".pptx", name="powerpoint-deck"))
    assert '<skill_content name="powerpoint-deck"' in first and "<skill_instructions>" in first
    assert "Never open PowerPoint" in first and MADE in second and MADE in third
    assert (folder / "launch.pptx").is_file() and (folder / "autumn.pptx").is_file() and done.cards == []
    # Its step under the reply is the one a use_skill call shows: the skill's title in the interface's language.
    assert _skill_steps(done) == ["PowerPoint decks"]
    # The next turn reads the chat's words alone, not the instructions: handed again.
    again = turn("Make one for the winter too", call("write_file", path="winter.pptx", content=DECK,
                                                     folder=str(folder)), say("Done."))
    assert _results(again)[0].startswith(HELD.format(kind=".pptx", name="powerpoint-deck"))
    assert not (folder / "winter.pptx").exists() and _skill_steps(again) == ["PowerPoint decks"]


def test_a_later_call_of_the_same_batch_waits_for_the_skill_to_be_read(turn, folder):
    write = call("write_file", path="report.docx", content=REPORT, folder=str(folder))
    give = call("present_files", paths=["report.docx"], folder=str(folder))
    done = turn("Write the quarterly report", [write, give], say("Done."))
    held, waited = _results(done)
    assert held.startswith(HELD.format(kind=".docx", name="word-document"))
    assert waited.startswith("Error: not run: an earlier call in this batch")
    assert not (folder / "report.docx").exists()


def test_a_skill_switched_off_holds_no_new_document_back(app, turn, folder):
    store.set_on(app.home, "excel-workbook", False)
    done = turn("Put the budget in a sheet", call("write_file", path="budget.xlsx", content=SHEET,
                                                  folder=str(folder)), say("Done."))
    assert MADE in _results(done)[0] and _skill_steps(done) == []


def test_an_edit_and_a_write_over_a_document_that_is_there_are_never_held_back(turn, folder):
    path = folder / "report.docx"
    path.write_bytes(office.make(".docx", REPORT))
    edit = call("edit_file", path=path.name, old_string="Every target", new_string="Most targets", folder=str(folder))
    write = call("write_file", path=path.name, content=REPORT.replace("met", "passed"), folder=str(folder))
    read = call("read_file", path=path.name, folder=str(folder))
    done = turn("Change the report", read, edit, write, say("Changed."))
    edited, written = _results(done)[1:]
    assert edited.startswith("edit_file (working folder") and written.startswith("write_file (working folder")
    assert "Not written" not in edited + written and _skill_steps(done) == []


def test_a_skill_loaded_with_use_skill_makes_the_turns_documents_at_once(app, turn, folder):
    done = turn("Put the budget in a sheet", call("use_skill", name="excel-workbook"),
                call("write_file", path="budget.xlsx", content=SHEET, folder=str(folder)), say("Done."))
    assert MADE in _results(done)[1] and _skill_steps(done) == ["Excel workbooks"]
    # One more turn that used it, which the list counts.
    assert next(s.used for s in store.all_skills(app.home) if s.name == "excel-workbook") == 1


def test_a_skill_file_read_in_place_of_its_instructions_loads_nothing(turn, folder):
    done = turn("Put the budget in a sheet", call("use_skill", name="excel-workbook", file="guide.md"),
                call("write_file", path="budget.xlsx", content=SHEET, folder=str(folder)), say("Done."))
    looked, written = _results(done)
    assert looked.startswith("(no file 'guide.md' in the skill")
    assert written.startswith(HELD.format(kind=".xlsx", name="excel-workbook"))


def test_a_helpers_skills_are_its_own_and_the_turns_are_not_the_helpers(turn, folder):
    # The helper loads the skill: the turn's own write is still handed it.
    done = turn("Put the budget in a sheet", call(subagent.NAME, task="Load the excel-workbook skill.", name="Skill"),
                call("use_skill", name="excel-workbook"), say("Loaded."),
                call("write_file", path="budget.xlsx", content=SHEET, folder=str(folder)), say("Done."))
    assert _results(done)[-1].startswith(HELD.format(kind=".xlsx", name="excel-workbook"))
    # The turn loads it: a helper, which reads only its task, is handed it.
    task = f"Put the rent in a sheet, rent.xlsx in {folder}."
    done = turn("Put the rent in a sheet", call("use_skill", name="excel-workbook"),
                call(subagent.NAME, task=task, name="Rent"),
                call("write_file", path="rent.xlsx", content=SHEET, folder=str(folder)), say("Handed the skill."),
                say("Done."))
    written = next(c for c in done.calls() if c["name"] == "write_file")
    assert done.result_of(written["id"]).startswith(HELD.format(kind=".xlsx", name="excel-workbook"))
    assert not (folder / "rent.xlsx").exists()


def test_instructions_the_turns_fit_cut_are_handed_again_whole(app, turn, folder, monkeypatch):
    # An older result's small size below the instructions' size, as on an endpoint that counts more tokens than
    # the estimate: past the ceiling, the instructions are cut with the other older results.
    monkeypatch.setattr(context, "SMALL_TOKENS", 300)
    app.model.window = 32768
    measured(app, context=32768)
    for n in range(4):
        (folder / f"log{n}.txt").write_text("\n".join(f"log {n} line {k} " + "x" * 60 for k in range(1500)),
                                            encoding="utf-8")
    write = call("write_file", path="launch.pptx", content=DECK, folder=str(folder))
    done = turn("Read the logs, then make a deck", call("use_skill", name="powerpoint-deck"),
                *[call("read_file", path=f"log{n}.txt", folder=str(folder)) for n in range(4)], write, write,
                say("Here it is."))
    loaded = next(m for m in done.asked()[-1]["messages"] if m.get("role") == "tool")
    assert loaded["content"].startswith('<skill_content name="powerpoint-deck"')
    assert "</skill_instructions>" not in loaded["content"]
    *_, held, made = _results(done)
    assert held.startswith(HELD.format(kind=".pptx", name="powerpoint-deck")) and "</skill_instructions>" in held
    assert MADE in made


def test_a_write_the_app_refuses_is_refused_first_and_hands_no_skill(app, turn, folder):
    secret = folder / ".ssh"
    secret.mkdir()
    (secret / "old.docx").write_bytes(office.make(".docx", REPORT))
    there = call("write_file", path=".ssh/old.docx", content=REPORT, folder=str(folder))
    new = call("write_file", path=".ssh/new.docx", content=REPORT, folder=str(folder))
    done = turn("Write the report", there, new, say("I cannot."))
    # Refused alike whether or not a file is there: nothing of a secret's place is told.
    first, second = _results(done)
    assert first.replace("old.docx", "new.docx") == second and "Not written: a new" not in second
    assert _skill_steps(done) == [] and not (secret / "new.docx").exists()
    acting.Modes(app.home / "runtime" / "desktop").set("read")
    done = turn("Write the report", call("write_file", path="report.docx", content=REPORT, folder=str(folder)),
                say("I cannot."))
    assert _results(done)[0].startswith("write_file: Not done: they set acting on this computer to read only")
    assert _skill_steps(done) == [] and not (folder / "report.docx").exists()
