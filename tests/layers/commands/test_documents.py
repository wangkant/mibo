"""write_file and edit_file on Word documents, through the same gate as any file: a new .docx is made at once from
the model's Markdown and the answer says what was made, that it is finished and that present_files gives it to them; a
deck or a document made comes back with pictures of it as the app's panel draws it, for the model to check,
and an open with show true starts no program for it, while a file from before is opened; replacing one shows the difference
of the two documents' text on the card; an exact replacement changes it in place; the turn's checkpoint shows the
change and takes it back byte for byte; a declined document is not asked again in the turn; the formats from
before 2007 are refused with the name to use instead. A deck holds only the pictures read_file would read with no
question, and the answer names each one left out and why."""
from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import zipfile

import pytest
from docx import Document
from harness.folders import granted, recycle_in_place
from harness.model import call, say
from harness.page import measured
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from mibo.engine.loop import ChatLookups
from mibo.shell import checkpoint, filejob, office, posixplaces
from mibo.shell import files as file_tools
from mibo.shell.grants import DIRS_ENV, Grants
from mibo.shell.office import look
from mibo.web import installed_browser

# The drawing itself, taken before every test's stand-in draws nothing (conftest.py).
DRAW = look.pictures
REPORT = "# 季度总结\n\n## 一、概况\n\n本季度完成了全部目标。\n\n| 指标 | 实际 |\n|---|---|\n| 收入 | 286 |\n"


@pytest.fixture
def folder(app, tmp_path, monkeypatch):
    """A folder granted to change in; the Recycle Bin is a stand-in that deletes in place."""
    place = tmp_path / "work"
    place.mkdir()
    granted(app, place)
    recycle_in_place(monkeypatch)
    return place


@pytest.fixture
def told(monkeypatch):
    """Each turn has read how a new document is made (shell/office/guide.py; tests/layers/commands/
    test_how_a_new_document_is_made.py), so the first write_file makes it."""
    real = ChatLookups.__init__

    def init(self, *args, **kwargs):
        real(self, *args, **kwargs)
        self.guides.update(office.KINDS)
    monkeypatch.setattr(ChatLookups, "__init__", init)


def _paragraphs(path) -> list[str]:
    return [p.text for p in Document(str(path)).paragraphs if p.text]


def _turn_name(done) -> str:
    return next(step["what"] for step in done.trace if step.get("tool") == "changes")


def test_a_new_document_is_made_at_once_and_the_answer_says_it_is_finished(app, turn, folder, told):
    write = call("write_file", path="季度总结.docx", content=REPORT, folder=str(folder))
    done = turn("把季度总结做成 Word", write, say("已生成。"))  # copy: voice
    assert done.cards == []
    path = folder / "季度总结.docx"
    assert _paragraphs(path)[:3] == ["季度总结", "一、概况", "本季度完成了全部目标。"]
    answer = done.result_of(done.calls()[0]["id"])
    assert "a Word document titled “季度总结”" in answer and "The file is finished and saved" in answer
    assert "no program has to be opened" in answer and "give it to them with present_files" in answer


def test_a_document_made_in_the_reply_is_not_opened_in_its_program_and_one_from_before_is(app, turn, folder,
                                                                                         monkeypatch, told):
    from mibo.shell import tool as shell_tool
    opened, real = [], shell_tool.use_file

    async def use_file(agent, op, args, lookups):
        # Starting a program is the stand-in's; every other file step is the app's own.
        if op != "open":
            return await real(agent, op, args, lookups)
        opened.append(os.path.basename(args["path"]))
        return f"{args['path']} is open in its program."
    monkeypatch.setattr(shell_tool, "use_file", use_file)
    (folder / "plan.txt").write_text("plan", encoding="utf-8")
    write = call("write_file", path="summary.docx", content=REPORT, folder=str(folder))
    done = turn("Make the summary a Word document and show me it and my plan", write,
                [call("open", name=str(folder / "summary.docx"), show=True),
                 call("open", name=str(folder / "plan.txt"), show=True)], say("Here they are."))
    made, before = (done.result_of(one["id"]) for one in done.calls()[1:])
    assert opened == ["plan.txt"]
    assert made.startswith("Not opened:") and "give it to them with present_files" in made
    assert "is open in its program" in before


@pytest.mark.browser
def test_a_deck_made_comes_back_with_pictures_of_its_slides_as_the_panel_draws_them(app, turn, folder, monkeypatch,
                                                                                      told):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    monkeypatch.setattr(look, "pictures", DRAW)
    # Pictures are drawn only for a model that can look at them.
    measured(app, pictures="yes")
    deck = "---\nbackground: #1E1E2E\ntext: #F5F5F5\n---\n" + "".join(f"# Slide {n}\n- a point\n\n" for n in range(14))
    done = turn("Make the deck", call("write_file", path="plan.pptx", content=deck, folder=str(folder)), say("Done."))
    assert "Pictures of it as the app shows it follow" in done.result_of(done.calls()[0]["id"])
    # Six slides to a picture: fourteen are three pictures, each a JPEG; two asked for are a picture each, and larger.
    shots = asyncio.run(DRAW(app.home, str(folder / "plan.pptx")))
    assert len(asyncio.run(DRAW(app.home, str(folder / "plan.pptx"), [2, 9]))) == 2
    assert len(shots) == 3 and all(base64.b64decode(shot)[:2] == b"\xff\xd8" for shot in shots)
    # A file of no drawn kind has none.
    (folder / "plan.txt").write_text("plan", encoding="utf-8")
    assert asyncio.run(DRAW(app.home, str(folder / "plan.txt"))) == []


def test_a_file_from_the_chats_scratch_folder_is_not_opened_in_its_program_in_a_later_reply(app, turn, monkeypatch,
                                                                                            told):
    from mibo.shell import tool as shell_tool
    opened, real = [], shell_tool.use_file

    async def use_file(agent, op, args, lookups):
        if op != "open":
            return await real(agent, op, args, lookups)
        opened.append(os.path.basename(args["path"]))
        return f"{args['path']} is open in its program."
    monkeypatch.setattr(shell_tool, "use_file", use_file)
    done = turn("Make the summary a Word document", call("write_file", path="summary.docx", content=REPORT,
                                                         folder="scratch"), say("Done."))
    path = re.search(r"(\S+summary\.docx)", done.result_of(done.calls()[0]["id"])).group(1)
    later = turn("Open it in Word", call("open", name=path, show=True), say("It is under my last reply."))
    assert opened == [] and later.result_of(later.calls()[0]["id"]).startswith("Not opened:")


def test_what_a_document_made_here_cannot_hold_is_named_in_the_answer(app, turn, folder, told):
    content = REPORT + "\n![logo](logo.png)\n\n收入见注释[^1]。\n\n[^1]: 未经审计。\n"
    done = turn("把季度总结做成 Word", call("write_file", path="季度总结.docx", content=content, folder=str(folder)),
                say("已生成。"))  # copy: voice
    answer = done.result_of(done.calls()[0]["id"])
    assert "It has no pictures and no footnotes" in answer and "The file is finished and saved" in answer
    plain = turn("把季度总结做成 Word", call("write_file", path="总结2.docx", content=REPORT, folder=str(folder)),
                 say("已生成。"))  # copy: voice
    assert "It has no" not in plain.result_of(plain.calls()[0]["id"])


def test_an_edit_changes_the_document_in_place_and_the_turn_takes_it_back(app, turn, folder, told):
    path = folder / "季度总结.docx"
    turn("把季度总结做成 Word", call("write_file", path=path.name, content=REPORT, folder=str(folder)),  # copy: voice
         say("已生成。"))  # copy: voice
    original = path.read_bytes()
    edit = call("edit_file", path=path.name, old_string="全部目标", new_string="大部分目标", folder=str(folder))
    cell = call("edit_file", path=path.name, old_string="286", new_string="290", folder=str(folder))
    done = turn("改一下总结里的两处", edit, cell, say("已修改。"))  # copy: voice
    document = Document(str(path))
    assert "本季度完成了大部分目标。" in [p.text for p in document.paragraphs]
    assert document.tables[0].cell(1, 1).text == "290"
    assert [p.style.name for p in document.paragraphs][:2] == ["Title", "Heading 1"]
    # The fold under the reply shows the change as text, and the turn's undo puts the file back as it was.
    kept = checkpoint.Checkpoints(app.home).turn(_turn_name(done))
    diff = kept.view()["items"][0]["diff"]
    assert "-本季度完成了全部目标。" in diff and "+本季度完成了大部分目标。" in diff and "+| 收入 | 290 |" in diff
    assert kept.undo() == {"done": 1, "left": []}
    assert path.read_bytes() == original


def test_replacing_a_document_shows_the_difference_of_its_text_and_a_no_holds_for_the_same_document(
        app, turn, folder, monkeypatch, told):
    # No checkpoint could keep the file, so every change to it asks.
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 1)
    path = folder / "季度总结.docx"
    turn("做成 Word", call("write_file", path=path.name, content=REPORT, folder=str(folder)), say("好。"))  # copy: voice
    before = path.read_bytes()
    again = call("write_file", path=path.name, content=REPORT.replace("全部目标", "主要目标"), folder=str(folder))
    done = turn("重写总结", again, again, say("未修改。"), cards="no")  # copy: voice
    # One card: the same document asked for again in the turn is refused with no second card.
    assert [(c["kind"], c["answer"]) for c in done.cards] == [("shell", "no")]
    card = done.cards[0]["card"]
    assert "-本季度完成了全部目标。" in card["diff"] and "+本季度完成了主要目标。" in card["diff"]
    assert path.read_bytes() == before
    assert [step["status"] for step in done.trace if step.get("tool") == "shell"] == ["declined", "declined"]


@pytest.mark.parametrize("name, says", [("旧报告.doc", "旧报告.docx"), ("账目.xls", "账目.xlsx"), ("汇报.ppt", "汇报.pptx")])
def test_the_formats_from_before_2007_are_refused_with_the_name_to_use(app, turn, folder, name, says):
    done = turn("做成文档", call("write_file", path=name, content="# 标题", folder=str(folder)), say("好。"))  # copy: voice
    answer = done.result_of(done.calls()[0]["id"])
    assert "from before 2007" in answer and f"Write {says} instead" in answer
    assert not (folder / name).exists() and done.cards == []


def test_a_file_that_holds_macros_is_said_not_to_be_changed(app, turn, folder):
    """(2026-12-24: an .xlsm was refused as "not a plain text file", with no way on, and a new one was written as bare text.)"""
    (folder / "账目.xlsm").write_bytes(office.make(".xlsx", "| a |\n|---|\n| 1 |\n"))
    edit = call("edit_file", path="账目.xlsm", old_string="1", new_string="2", folder=str(folder))
    new = call("write_file", path="新.docm", content="# 标题", folder=str(folder))
    done = turn("改一下", edit, new, say("未修改。"))  # copy: voice
    first, second = (done.result_of(made["id"]) for made in done.calls())
    assert "holds macros" in first and "save it as .xlsx" in first and "write a new .docx" in second
    assert not (folder / "新.docm").exists() and done.cards == []


def test_a_large_document_that_undo_can_keep_is_changed(tmp_path):
    """(2026-12-24: a deck of 12 MB of pictures was refused, though a copy up to 20 MB is kept for undo.)"""
    assert file_tools.DOCUMENT_MAX == checkpoint.KEEP_MAX > file_tools.TEXT_MAX
    path = tmp_path / "deck.pptx"
    made = office.make(".pptx", "# Plan\n\n- a point\n")
    out = io.BytesIO(made)
    with zipfile.ZipFile(out, "a") as package:
        package.writestr("ppt/media/image9.png", os.urandom(file_tools.TEXT_MAX + 1))
    path.write_bytes(out.getvalue())
    job = filejob.prepare("edit", {"path": str(path), "old_string": "a point", "new_string": "one"}, str(tmp_path), Grants(tmp_path / "desk", tmp_path / "home"))
    assert "one" in file_tools.document_lines("deck.pptx", job["bytes"])


def test_a_document_written_anew_over_one_that_holds_more_names_what_would_go(app, turn, folder, told):
    """(2026-12-24: a deck asked for one more point was written again whole, and its chart and picture were gone without a word.)"""
    path = folder / "计划.pptx"
    deck = "# Plan\n\n- a point\n\n![](logo.png)\n\n# Cost\n\n```chart\n| a | b |\n|---|---|\n| x | 1 |\n| y | 2 |\n```\n"
    path.write_bytes(office.make(".pptx", deck, {"logo.png": _png()}))
    before = path.read_bytes()
    read = call("read_file", path=path.name, folder=str(folder))
    again = call("write_file", path=path.name, content="# Plan\n\n- a point\n- another\n", folder=str(folder))
    done = turn("加一条", read, again, say("好。"))  # copy: voice
    shown, held = (done.result_of(made["id"]) for made in done.calls())
    assert "[slide 1, which also holds 1 picture]" in shown and "[slide 2, which also holds 1 chart]" in shown
    assert "1 chart" in held and "1 picture" in held and "edit_file" in held and path.read_bytes() == before
    # Meant, it is written on the same call made again, with no question; one the turn itself wrote is written anew at once.
    chart = call("write_file", path=path.name, content=deck.replace("![](logo.png)", ""), folder=str(folder))
    done = turn("整份换掉", read, again, again, chart, again, say("好。"))  # copy: voice
    assert done.cards == [] and done.questions == [] and path.read_bytes() != before
    assert "another" in file_tools.document_lines(str(path)) and "1 chart" not in done.result_of(done.calls()[-1]["id"])


def test_an_edit_that_is_not_found_says_how_to_correct_it_and_a_pdf_is_not_written(app, turn, folder):
    path = folder / "季度总结.docx"
    path.write_bytes(office.make(".docx", REPORT))
    missing = call("edit_file", path=path.name, old_string="没有这句", new_string="新", folder=str(folder))
    pdf = call("write_file", path="总结.pdf", content="# 总结", folder=str(folder))
    done = turn("改一下", missing, pdf, say("未修改。"))  # copy: voice
    first, second = done.calls()
    assert "old_string was not found in the document" in done.result_of(first["id"])
    assert "write_file does not make PDFs" in done.result_of(second["id"])
    assert not (folder / "总结.pdf").exists()


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (640, 480), (43, 122, 120)).save(out, "PNG")
    return out.getvalue()


def test_a_deck_holds_the_pictures_read_file_may_read_and_names_each_one_left_out(app, turn, folder, told):
    (folder / "pics").mkdir()
    (folder / "pics" / "front.png").write_bytes(_png())
    # The app's own folder is never read, by read_file or by a deck.
    (app.home / "inside.png").write_bytes(_png())
    content = ("# 店面\n- **吧台区**：6 个高脚座\n- **阅读角**：两面书墙\n![门口](pics/front.png)\n\n"
               "# 平面图\n![平面图](pics/missing.png)\n\n# 标志\n![标志](https://example.com/logo.png)\n\n"
               f"# 内部\n![内部]({app.home / 'inside.png'})\n\n"
               "# 营收\n```chart\n| 月份 | 营收 |\n|---|---:|\n| 4 月 | 13 |\n| 5 月 | 18 |\n```\n")
    write = call("write_file", path="开业计划.pptx", content=content, folder=str(folder))
    done = turn("做个 PPT", write, say("已生成。"))  # copy: voice
    answer = done.result_of(done.calls()[0]["id"])
    assert "It has no" not in answer and "The file is finished and saved" in answer
    assert "Pictures left out: pics/missing.png (there is no " in answer
    assert "https://example.com/logo.png (pictures are not fetched from the web" in answer
    assert "inside.png is in a protected place, which is never read)" in answer and "Tell them." in answer
    deck = Presentation(str(folder / "开业计划.pptx"))
    placed = [s for slide in deck.slides for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(placed) == 1 and deck.slides[0].slide_layout.name == "Picture"
    assert any(s.has_chart for s in deck.slides[-1].shapes)


def test_a_picture_outside_the_places_read_file_reads_freely_waits_for_its_folder(tmp_path, monkeypatch):
    profile, elsewhere = tmp_path / "profile", tmp_path / "elsewhere"
    profile.mkdir()
    elsewhere.mkdir()
    (elsewhere / "plan.png").write_bytes(_png())
    # A stand-in profile on Windows' own drive: the folder beside it is no open place.
    for name, value in (("USERPROFILE", profile), ("HOME", profile), ("SystemDrive", tmp_path.drive)):
        monkeypatch.setenv(name, str(value))
    # Off Windows the folder beside it is closed the same way (posixplaces.py), once the tests' own folder is not
    # counted as what it also is there: inside a temporary folder, which is open, and on a Mac inside /private.
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(posixplaces, "TEMPS", ())
    monkeypatch.setattr(posixplaces, "_SYSTEM_PLACES", tuple(p for p in posixplaces._SYSTEM_PLACES if p != "/private"))
    monkeypatch.setenv(DIRS_ENV, os.pathsep)
    grants = Grants(profile / "mibo" / "runtime" / "desktop", profile / "mibo")
    data, why = filejob._picture(str(elsewhere / "plan.png"), str(profile), grants)
    assert data == b"" and "is outside the folders they granted: read_file on it asks them for its folder" in why
    assert grants.add(str(elsewhere)) == ""
    # A relative path is from the deck's own folder.
    data, why = filejob._picture("../elsewhere/plan.png", str(profile), grants)
    assert why == "" and data == (elsewhere / "plan.png").read_bytes()


def test_a_damaged_document_is_refused_and_left_as_it_is(app, turn, folder):
    path = folder / "坏文件.docx"
    path.write_bytes(b"not a document at all")
    edit = call("edit_file", path=path.name, old_string="a", new_string="b", folder=str(folder))
    done = turn("改一下", edit, say("无法修改。"))  # copy: voice
    assert "坏文件.docx is not a Word document that can be opened" in done.result_of(done.calls()[0]["id"])
    assert path.read_bytes() == b"not a document at all"


def test_a_decks_answer_says_back_its_design_and_layouts_and_one_edit_changes_its_palette(app, turn, folder,
                                                                                           told):
    content = ("---\nprimary: \"#1B3A5C\"\naccent: \"#F18F01\"\n---\n# 开业方案\n2026 年春季\n> 先问好\n\n"
               "# 三个数字\n<!-- layout: stats, emphasis: 2 -->\n- 180 人：日均客流\n- 45%：复购率\n\n"
               "# 一句话\n<!-- layout: statement -->\n把老客留住。\n\n# 谢谢\n")
    done = turn("做个 PPT", call("write_file", path="方案.pptx", content=content, folder=str(folder)),
                say("已生成。"))  # copy: voice
    answer = done.result_of(done.calls()[0]["id"])
    assert ("Design: background FFFFFF, text 1F2A30, primary 1B3A5C, secondary 2B7A78, accent F18F01; fonts "
            "Segoe UI / Segoe UI, East Asian text Microsoft YaHei (zh-CN); title slides dark. Slides: 1 cover; "
            "2 stats; 3 statement; 4 cover.") in answer
    assert "Tell them." not in answer and "The file is finished and saved" in answer
    # The design read back is the line one edit changes; the slides and their notes stay as they are.
    read = turn("看看", call("read_file", path="方案.pptx", folder=str(folder)), say("好。"))  # copy: voice
    assert "primary: #1B3A5C" in read.result_of(read.calls()[0]["id"])
    edit = call("edit_file", path="方案.pptx", old_string="primary: #1B3A5C", new_string="primary: #2F4F2F",
                folder=str(folder))
    changed = turn("换个配色", edit, say("已修改。"))  # copy: voice
    assert changed.cards == []
    lines = file_tools.document_lines(str(folder / "方案.pptx"))
    assert "primary: #2F4F2F" in lines and "> 先问好" in lines
    assert Presentation(str(folder / "方案.pptx")).slides[0].notes_slide.notes_text_frame.text == "先问好"


def test_a_design_a_document_cannot_take_is_said_and_its_front_matter_is_not_its_text(app, turn, folder, told):
    content = "---\nprimary: \"#88C0FF\"\nheading-font: Georgia\n---\n" + REPORT
    done = turn("做成 Word", call("write_file", path="设计.docx", content=content, folder=str(folder)),
                say("已生成。"))  # copy: voice
    answer = done.result_of(done.calls()[0]["id"])
    assert "Made otherwise than written: primary 88C0FF became " in answer
    assert _paragraphs(folder / "设计.docx")[:2] == ["季度总结", "一、概况"]
