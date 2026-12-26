"""A new file belongs to the chat unless the person chose a destination."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from types import SimpleNamespace

import pytest
from harness.model import call, say, text
from harness.page import measured

from mibo.shell import grants, library, scratch
from mibo.shell import tool as shell_tool
from mibo.shell.panel import Shell

REPORT = "# Quarterly report\n\n## Summary\n\nEvery target was met.\n"


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    place = tmp_path / "redirected"
    place.mkdir()
    monkeypatch.setenv(grants.DIRS_ENV, str(place))
    return place


def _moves_pass(app) -> None:
    """The reviewer passes a step that leaves the chat's folder."""
    app.model.script(text(json.dumps({
        "does": "moves the summary", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
        "nothing_added": True, "decision": "go", "reason": "They asked for it there."})), purpose="reviewer")


def shown(done):
    return [s for s in done.trace if s.get("tool") == "presented"]


def carded(app, done) -> list[str]:
    """The names on the turn's file card; none when it has no card."""
    return [name for step in shown(done) for name in library.kept(app.home, step["what"])]


def chat(app):
    return scratch.folder(app.home, app.workspace._main.conversation)


def test_a_bare_name_after_a_read_stays_in_chat_and_gets_a_card(app, turn, desktop):
    (desktop / "input.txt").write_text("Quarterly targets", encoding="utf-8")
    done = turn("Make a report from input.txt on my Desktop",
                call("write_file", path="r.docx", content=""), call("read_file", folder="desktop", path="input.txt"),
                call("write_file", path="report.docx", content=REPORT), say("Here is the report."), cards="no")
    assert (chat(app) / "report.docx").is_file()
    assert not (desktop / "report.docx").exists() and not done.cards
    assert carded(app, done) == ["report.docx"]


def test_a_desktop_named_once_as_the_source_is_not_where_the_result_goes(app, turn, desktop):
    (desktop / "input.txt").write_text("Quarterly targets", encoding="utf-8")
    done = turn("Make a report from input.txt on my Desktop",
                call("write_file", path="r.docx", content=""), call("read_file", folder="desktop", path="input.txt"),
                call("write_file", folder="desktop", path="report.docx", content=REPORT),
                say("Here is the report."), cards="no")
    assert (chat(app) / "report.docx").is_file() and not (desktop / "report.docx").exists()
    # Said as it is: the Desktop was named, as the source's place, and the way there is told.
    told = done.result_of(done.calls()[2]["id"])
    assert "names the Desktop once, as where the source is" in told and "did not ask" not in told
    assert "move the file there with move_files" in told
    assert carded(app, done) == ["report.docx"] and not done.cards


@pytest.mark.parametrize("absolute", [False, True])
def test_an_invented_desktop_destination_does_not_touch_the_desktop(app, turn, desktop, absolute):
    target = desktop / "summary.txt"
    args = {"path": str(target)} if absolute else {"folder": "desktop", "path": target.name}
    done = turn("Write a summary", call("write_file", **args, content="summary"),
                call("present_files", paths=[args["path"]], folder=args.get("folder", "")),
                say("Here is summary.txt."), cards="no")
    assert not target.exists()
    assert (chat(app) / target.name).read_text(encoding="utf-8") == "summary"
    assert carded(app, done) == ["summary.txt"] and not done.cards


@pytest.mark.parametrize("words", [
    "写一份摘要，保存到桌面",
    "Write a summary and put it on my  desktop.",
    "요약을 바탕화면에 저장해줘",
    "Сохрани сводку на рабочем столе",
    "Desktop",
    "桌面",
])
def test_a_desktop_they_asked_for_is_where_the_file_goes(app, turn, desktop, words):
    done = turn(words, call("write_file", folder="desktop", path="summary.txt", content="summary"), say("Done."))
    assert (desktop / "summary.txt").is_file() and not (chat(app) / "summary.txt").exists() and not shown(done)


def test_a_desktop_typed_without_its_accent_is_where_the_file_goes(app, turn, desktop):
    done = turn("Salve o resumo na area de trabalho",
                call("write_file", folder="desktop", path="summary.txt", content="summary"), say("Pronto."))
    assert (desktop / "summary.txt").is_file() and not (chat(app) / "summary.txt").exists() and not shown(done)


def test_a_desktop_named_as_source_and_as_destination_is_both(app, turn, desktop):
    (desktop / "input.txt").write_text("Quarterly targets", encoding="utf-8")
    done = turn("用桌面上的 input.txt 写一份摘要，放到桌面", call("read_file", folder="desktop", path="input.txt"),
                call("write_file", folder="desktop", path="summary.txt", content="summary"), say("已保存。"))
    assert (desktop / "summary.txt").is_file() and not (chat(app) / "summary.txt").exists() and not shown(done)


def test_a_desktop_asked_for_a_message_ago_still_holds(app, turn, desktop):
    turn("写一份季度摘要，保存到桌面", say("哪个季度？"))
    turn("第三季度的", call("write_file", folder="desktop", path="summary.txt", content="summary"), say("已保存。"))
    assert (desktop / "summary.txt").is_file() and not (chat(app) / "summary.txt").exists()


def test_a_file_already_on_the_desktop_is_theirs_to_change(app, turn, desktop):
    (desktop / "todo.md").write_text("- buy bread\n", encoding="utf-8")
    turn("Add milk to my todo file", call("read_file", folder="desktop", path="todo.md"),
         call("write_file", folder="desktop", path="todo.md", content="- buy bread\n- buy milk\n"), say("Added."))
    assert "milk" in (desktop / "todo.md").read_text(encoding="utf-8")
    assert not (chat(app) / "todo.md").exists()


def test_a_folder_of_theirs_on_the_desktop_is_a_working_folder_like_any_other(app, turn, desktop):
    (desktop / "thesis").mkdir()
    done = turn("Add an outline to the thesis folder",
                call("list_files", folder=str(desktop / "thesis")),
                call("write_file", folder=str(desktop / "thesis"), path="notes/outline.md", content="# Outline\n"),
                say("Added."))
    assert (desktop / "thesis" / "notes" / "outline.md").is_file()
    assert not (chat(app) / "outline.md").exists() and not shown(done)


def test_a_chat_file_is_not_moved_to_a_desktop_nobody_asked_for(app, turn, desktop):
    done = turn("Write a summary", call("write_file", path="summary.txt", content="summary"),
                call("move_files", moves=[{"from": str(chat(app) / "summary.txt"), "to": str(desktop / "summary.txt")}]),
                say("Here is summary.txt."), cards="no")
    assert "did not ask for the Desktop" in done.result_of(done.calls()[1]["id"])
    assert (chat(app) / "summary.txt").is_file() and not (desktop / "summary.txt").exists()
    assert carded(app, done) == ["summary.txt"] and not done.cards


def test_a_chat_file_may_move_to_the_desktop_they_asked_for(app, desktop):
    here = chat(app)
    here.mkdir(parents=True, exist_ok=True)
    (here / "summary.txt").write_text("summary", encoding="utf-8")
    moves = {"moves": [{"from": str(here / "summary.txt"), "to": str(desktop / "summary.txt")}]}

    def lookups(said):
        return SimpleNamespace(parent=None, said=said, history=None, guides=set(), desktop_read=False,
                               conversation=app.workspace._main.conversation)
    assert shell_tool._unasked("move", "move_files", moves, lookups("Save it on my desktop"), app.home) == ""
    assert "did not ask" in shell_tool._unasked("move", "move_files", moves, lookups("Write a summary"), app.home)


def test_a_chat_file_named_from_the_chat_folder_is_not_moved_there_either(app, turn, desktop):
    done = turn("Write a summary", call("write_file", path="summary.txt", content="summary"),
                call("move_files", folder="scratch", moves=[{"from": "summary.txt", "to": str(desktop / "summary.txt")}]),
                say("Here is summary.txt."), cards="no")
    assert "did not ask for the Desktop" in done.result_of(done.calls()[1]["id"])
    assert (chat(app) / "summary.txt").is_file() and not (desktop / "summary.txt").exists()


def test_a_result_they_want_beside_its_source_reaches_the_desktop_in_one_more_step(app, turn, desktop):
    (desktop / "Report.txt").write_text("Quarterly targets", encoding="utf-8")
    _moves_pass(app)
    done = turn("Summarize Report.txt on my desktop and save the summary there",
                call("read_file", folder="desktop", path="Report.txt"),
                call("write_file", folder="desktop", path="Report (Summary).txt", content="summary"),
                call("move_files", moves=[{"from": str(chat(app) / "Report (Summary).txt"),
                                           "to": str(desktop / "Report (Summary).txt")}]),
                say("Saved beside it."))
    # Kept meanwhile under the name as it was written, capitals and all.
    assert "Report (Summary).txt" in done.result_of(done.calls()[1]["id"])
    assert [p.name for p in desktop.iterdir() if "(" in p.name] == ["Report (Summary).txt"]
    assert "Report (Summary).txt" not in [p.name for p in chat(app).iterdir()]


def test_a_result_written_again_to_the_desktop_is_the_one_shown(app, turn, desktop, monkeypatch):
    (desktop / "input.txt").write_text("Quarterly targets", encoding="utf-8")
    _moves_pass(app)
    presented = []
    real = Shell.present
    monkeypatch.setattr(Shell, "present", lambda self, paths, *rest: (presented.append(paths), real(self, paths, *rest))[1])
    turn("Summarize input.txt on my Desktop and put the summary next to it",
         call("read_file", folder="desktop", path="input.txt"),
         call("write_file", folder="desktop", path="Summary.txt", content="first"),
         call("write_file", folder="desktop", path="Summary.txt", content="second"),
         call("present_files", folder="desktop", paths=["Summary.txt"]), say("Saved beside it."))
    assert (desktop / "Summary.txt").read_text(encoding="utf-8") == "second"
    assert presented == [["Summary.txt"]]


def test_a_chat_file_moved_beside_its_source_is_told_once_and_goes_on_the_second_call(app, turn, desktop):
    (desktop / "input.txt").write_text("Quarterly targets", encoding="utf-8")
    move = call("move_files", moves=[{"from": str(chat(app) / "Summary.txt"), "to": str(desktop / "Summary.txt")}])
    _moves_pass(app)
    done = turn("Summarize input.txt on my Desktop and put the summary next to it",
                call("read_file", folder="desktop", path="input.txt"), call("write_file", path="Summary.txt", content="s"),
                move, move, say("Saved beside it."))
    told = done.result_of(done.calls()[2]["id"])
    assert "Not done" in told and "make this same call again" in told and "did not ask" not in told
    assert (desktop / "Summary.txt").is_file() and not (chat(app) / "Summary.txt").exists()


def test_a_look_at_the_desktop_first_does_not_take_their_destination_away(app, turn, desktop):
    done = turn("Create notes.txt on my desktop", call("list_files", folder="desktop"),
                call("write_file", folder="desktop", path="notes.txt", content="notes"),
                call("read_file", folder="desktop", path="notes.txt"),
                call("write_file", folder="desktop", path="more.txt", content="more"), say("Done."))
    assert (desktop / "notes.txt").is_file() and (desktop / "more.txt").is_file() and not shown(done)


def test_a_new_folder_on_the_desktop_is_as_unasked_as_a_new_file(app, turn, desktop):
    done = turn("Write a summary", call("write_file", folder="desktop", path="output/summary.txt", content="summary"),
                say("Here is summary.txt."), cards="no")
    assert not (desktop / "output").exists() and (chat(app) / "summary.txt").is_file()
    assert carded(app, done) == ["summary.txt"]


def test_a_chat_file_may_move_into_a_folder_of_theirs_on_the_desktop(app, desktop):
    here = chat(app)
    here.mkdir(parents=True, exist_ok=True)
    (here / "report.docx").write_text("report", encoding="utf-8")
    (desktop / "thesis").mkdir()
    told = SimpleNamespace(parent=None, said="Put the report in my thesis folder", history=None, guides=set(),
                           desktop_read=False, conversation=app.workspace._main.conversation)

    def refused(to):
        return shell_tool._unasked("move", "move_files", {"moves": [{"from": str(here / "report.docx"), "to": to}]},
                                   told, app.home)
    assert refused(str(desktop / "thesis")) == "" and refused(str(desktop / "thesis" / "report.docx")) == ""
    assert "did not ask" in refused(str(desktop)) and "did not ask" in refused(str(desktop / "new" / "report.docx"))


def test_working_files_are_not_attached(turn):
    done = turn("Calculate a total", call("write_file", path="figures.csv", content="a,b\n1,2\n"),
                call("write_file", folder="scratch", path="notes.txt", content="work"),
                say("The total is 3; my working is in notes.txt."), cards="no")
    assert not shown(done)


def test_notes_beside_the_one_document_are_not_attached_with_it(app, turn):
    done = turn("Write a report", call("write_file", path="r.docx", content=""),
                call("write_file", path="data.csv", content="a,b\n1,2\n"),
                call("write_file", path="report.docx", content=REPORT),
                say("I cleaned data.csv and built your report."), cards="no")
    assert carded(app, done) == ["report.docx"]


def test_of_several_documents_only_the_one_the_reply_names_is_attached(app, turn):
    done = turn("Write a report", call("write_file", path="r.docx", content=""),
                call("write_file", path="report.docx", content=REPORT),
                call("write_file", path="final report.docx", content=REPORT),
                say("Here is final report.docx."), cards="no")
    assert carded(app, done) == ["final report.docx"]


def test_several_documents_the_reply_does_not_name_are_left_to_the_model(turn):
    done = turn("Write two reports", call("write_file", path="r.docx", content=""),
                call("write_file", path="north.docx", content=REPORT),
                call("write_file", path="south.docx", content=REPORT), say("Both are ready."), cards="no")
    assert not shown(done)


def test_a_card_that_was_not_drawn_does_not_stand_in_for_the_automatic_one(app, turn):
    done = turn("Write a report", call("write_file", path="r.docx", content=""),
                call("write_file", path="report.docx", content=REPORT),
                call("present_files", paths=["Report Final.docx"]), say("Here is the report."), cards="no")
    assert "nothing was shown" in done.result_of(done.calls()[2]["id"])
    assert carded(app, done) == ["report.docx"]


def test_a_document_rewritten_in_a_later_turn_gets_its_card_again(app, turn):
    turn("Write a report", call("write_file", path="r.docx", content=""),
         call("write_file", path="report.docx", content=REPORT), say("Here is the report."), cards="no")
    done = turn("Make the summary shorter", call("write_file", path="r.docx", content=""),
                call("read_file", folder="scratch", path="report.docx"),
                call("write_file", path="report.docx", content=REPORT.replace("Every target was met", "All met")),
                say("Shortened."), cards="no")
    assert carded(app, done) == ["report.docx"]


def test_a_document_does_not_require_a_desktop_scan(turn, desktop):
    (desktop / "unrelated.txt").write_text("private", encoding="utf-8")
    done = turn("Write a report", call("write_file", path="r.docx", content=""),
                call("list_files", folder="desktop"), call("search_files", path=str(desktop), text="private"),
                say("Ready."))
    for c in done.calls()[1:]:
        assert "Desktop was not requested" in done.result_of(c["id"])


def test_a_document_from_the_desktop_they_named_may_list_it(turn, desktop):
    (desktop / "figures.txt").write_text("12", encoding="utf-8")
    done = turn("Make a report from the files on my desktop", call("write_file", path="r.docx", content=""),
                call("list_files", folder="desktop"), say("Ready."))
    assert "figures.txt" in done.result_of(done.calls()[1]["id"])


def test_explicit_presentation_wins_over_automatic_cards(app, turn):
    done = turn("Write a report", call("write_file", path="r.docx", content=""),
                call("write_file", path="notes.md", content="# Notes\n"),
                call("write_file", path="report.docx", content=REPORT),
                call("present_files", paths=["notes.md"]), say("Here it is."), cards="no")
    assert carded(app, done) == ["notes.md"]


@pytest.mark.parametrize(("outputs", "reply", "given"), [
    (["a/report.docx"], "Done.", ["a/report.docx"]),
    (["a/report.docx", "a/final report.docx"], "See final report.docx", ["a/final report.docx"]),
    (["a/report.docx", "a/final report.docx"], "See report.docx and final report.docx", ["a/final report.docx"]),
    (["a/north.docx", "a/south.docx"], "Both are ready.", []),
    (["a/notes.md"], "Saved as notes.md", ["a/notes.md"]),
    (["a/notes.md"], "Done.", []),
    (["a/add.py"], "Ran add.py", []),
    (["a/notes.txt", "a/data.csv"], "See notes.txt", []),
    (["a/sales.png"], "Here is the chart.", ["a/sales.png"]),
    (["a/plan.pptx", "a/art.png"], "Done.", ["a/plan.pptx"]),
])
def test_which_outputs_a_reply_plainly_gives(outputs, reply, given):
    assert shell_tool._to_show(outputs, reply) == given


def test_how_a_document_is_made_brings_its_tools_on_a_small_window(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    done = turn("Write a report", call("find_tools", query="write_file"), call("write_file", path="r.docx", content=""), say("Ready."))
    first, _, second = [{t["function"]["name"] for t in body["tools"]} for body in done.asked()]
    assert "write_file" not in first
    assert {"write_file", "read_file", "present_files"} <= second and "use_computer" not in second


@pytest.mark.skipif(sys.platform != "win32", reason="commands are offered on Windows alone")
def test_how_a_document_is_made_leaves_commands_available_on_demand(app, turn):
    app.model.window = 131072
    measured(app, context=131072)
    done = turn("Write a report and check disk space", call("write_file", path="r.docx", content=""),
                call("find_tools", query="use_computer"), say("Ready."))
    first, second, third = [{t["function"]["name"] for t in body["tools"]} for body in done.asked()]
    assert "use_computer" in first and "use_computer" not in second and "use_computer" in third
    assert {"write_file", "present_files", "read_file"} <= second


def test_no_pictures_are_drawn_of_a_deck_nobody_can_look_at(app, turn, monkeypatch):
    from mibo.shell.office import look
    drawn = []

    async def draw(home, path) -> list:
        drawn.append(path)
        return []
    monkeypatch.setattr(look, "pictures", draw)
    deck = call("write_file", path="plan.pptx", content="# Plan\n- a point\n")
    turn("Make a deck", call("write_file", path="p.pptx", content=""), deck, say("Here it is."), cards="no")
    assert drawn == []
    measured(app, pictures="yes")
    turn("Make it again", call("write_file", path="p.pptx", content=""), deck, say("Here it is."), cards="no")
    assert [os.path.basename(path) for path in drawn] == ["plan.pptx"]


def test_a_picture_the_vision_model_never_reads_does_not_hold_the_step(monkeypatch):
    monkeypatch.setattr(shell_tool, "LOOK_READ_S", 0.2)
    monkeypatch.setattr(shell_tool, "_sees", lambda agent: False)
    left = []

    async def read(picture):
        if picture.endswith("slow"):
            try:
                await asyncio.sleep(60)
            finally:
                left.append(picture)
        return "a chart"
    agent = SimpleNamespace(models=SimpleNamespace(endpoint_for=lambda model: ("", "")), llm_dm_model="m",
                            reading=SimpleNamespace(describe_image=read))
    said = asyncio.run(shell_tool._shown(agent, ["quick", "slow"], SimpleNamespace()))
    assert "read out 1 of them" in said and "[picture 1: a chart]" in said and left == ["base64://slow"]
