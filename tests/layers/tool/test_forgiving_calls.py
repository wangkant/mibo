"""A call that is plainly meant is made as meant, instead of being sent back for the model to try again."""
from __future__ import annotations

import json
import os

import pytest
from harness.model import call, say
from harness.page import measured

from mibo.engine import loop
from mibo.shell import grants, library, scratch

PATHS = {"type": "object", "properties": {"paths": {"type": "array", "items": {"type": "string"}},
                                          "folder": {"type": "string"}}, "required": ["paths"]}
PATH = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}
STEPS = {"type": "object", "properties": {"steps": {"type": "array", "items": {"type": "object"}}},
         "required": ["steps"]}


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    place = tmp_path / "theirs"
    place.mkdir()
    monkeypatch.setenv(grants.DIRS_ENV, str(place))
    return place


def chat(app):
    return scratch.folder(app.home, app.workspace._main.conversation)


@pytest.mark.parametrize(("schema", "sent", "taken"), [
    (PATHS, {"path": "a.docx"}, {"paths": ["a.docx"]}),
    (PATHS, {"paths": "a.docx"}, {"paths": ["a.docx"]}),
    (PATHS, {"paths": '["a.docx", "b.docx"]'}, {"paths": ["a.docx", "b.docx"]}),
    (PATH, {"paths": ["a.docx"]}, {"path": "a.docx"}),
])
def test_one_name_for_many_or_many_for_one_is_the_field_it_meant(schema, sent, taken):
    assert loop.invalid(json.dumps(sent), schema) == (taken, "")


@pytest.mark.parametrize(("schema", "sent", "error"), [
    (PATHS, {"folder": "x"}, "paths is required"),
    (PATH, {"paths": ["a", "b"]}, "path must be a string"),
    (PATH, {"path": 7}, "path must be a string"),
    (STEPS, {"steps": "pick a beach"}, "steps must be an array"),
])
def test_a_call_that_is_not_plainly_meant_is_still_sent_back(schema, sent, error):
    assert loop.invalid(json.dumps(sent), schema) == ({}, "Error: invalid arguments: " + error)


def test_a_folder_named_in_their_language_is_that_folder(turn, desktop):
    (desktop / "figures.txt").write_text("12", encoding="utf-8")
    done = turn("看看桌面上有什么", call("list_files", folder="桌面"), call("read_file", folder="桌面", path="figures.txt"),
                say("有一个文件。"))
    listing, read = (done.result_of(c["id"]) for c in done.calls())
    assert "figures.txt" in listing and "12" in read


def test_a_file_made_in_the_chat_is_changed_and_given_by_its_bare_name_later(app, turn):
    turn("Write a note", call("write_file", path="note.md", content="# Note\n\nFirst.\n"), say("Written."), cards="no")
    done = turn("Change First to Second and give it to me",
                call("edit_file", path="note.md", old_string="First.", new_string="Second."),
                call("present_files", paths=["note.md"]), say("Here it is."), cards="no")
    assert "Second." in (chat(app) / "note.md").read_text(encoding="utf-8") and not done.cards
    card, = (s for s in done.trace if s.get("tool") == "presented")
    assert list(library.kept(app.home, card["what"])) == ["note.md"]


def test_a_bare_name_that_is_not_in_the_chat_still_names_its_place_in_full(turn):
    done = turn("Change the note", call("edit_file", path="elsewhere.md", old_string="a", new_string="b"),
                say("I need its folder."))
    assert "a change names its place in full" in done.result_of(done.calls()[0]["id"])


def test_a_read_made_again_after_a_change_is_not_called_a_repeat(turn):
    read = call("read_file", folder="scratch", path="note.md")
    done = turn("Fix the note", call("write_file", path="note.md", content="one\n"), read, read,
                call("edit_file", folder="scratch", path="note.md", old_string="one", new_string="two"), read,
                say("Fixed."), cards="no")
    assert all("exact call" not in done.result_of(c["id"]) for c in done.calls())


def test_a_read_made_three_times_with_nothing_changed_is_still_reminded(turn):
    read = call("read_file", folder="scratch", path="note.md")
    done = turn("Read the note", call("write_file", path="note.md", content="one\n"), read, read, read,
                say("Read."), cards="no")
    assert "exact call 3 times" in done.result_of(done.calls()[-1]["id"])


def test_a_tool_called_by_name_before_it_was_found_gets_its_parameters_with_the_error(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    done = turn("Plan it", call("update_plan", steps="x"), say("Planned."))
    assert "update_plan" not in {t["function"]["name"] for t in done.asked()[0]["tools"]}
    result = done.result_of(done.calls()[0]["id"])
    assert result.startswith("Error: invalid arguments: steps must be an array. Its parameters: {")
    assert '"steps"' in result


def test_a_folder_named_where_windows_used_to_keep_it_is_that_folder(desktop):
    from mibo.shell import tool as shell_tool
    moved = os.path.join(os.path.expanduser("~"), "desktop")
    if os.path.isdir(moved):
        pytest.skip("this profile keeps a Desktop folder at the old place")
    assert shell_tool._canon({"folder": moved, "path": "a.txt"}) == {"folder": "desktop", "path": "a.txt"}
    assert shell_tool._canon({"folder": str(desktop), "path": "a.txt"})["folder"] == str(desktop)


def test_a_tool_that_reads_the_calls_own_text_gets_the_arguments_as_they_were_taken():
    assert loop._same('{"path": "a"}', {"path": "a"}) and not loop._same('{"path": ["a"]}', {"path": "a"})
    assert not loop._same("{", {})
