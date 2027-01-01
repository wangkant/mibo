"""The files a turn gave the person (present_files, shell/library.py), shown beside the chat (shell/made.py,
/api/shell/made): only the rows the turn's list holds are reached, by the turn's name and the row's number. A file
gone, a link, a folder, a folder that leads into the app's own, a place never touched and a turn taken back are all
"gone"; the list names one moved or deleted, and nothing else of it. Given from the chat's scratch folder a file is copied
into the library, outlives the folder and is in no folder of the person's until a press takes it into their Downloads, where
it is shown and opened from then on; given from a place that is never touched, a link or a place not named in full it is not
given. Text comes as JSON
lines with secrets masked, a page's markup as text; a picture by its bytes. Saving, opening and copying come only from
the app's own page, a copy only where the person chose, and a file that runs code is never opened."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import struct
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.model import call, say
from pypdf import PdfWriter

from mibo.app import welcome
from mibo.shell import checkpoint, files, grants, guards, library, made, office, paths, scratch
from mibo.shell import read as reading
from mibo.shell.grants import Grants, norm
from mibo.shell.office import preview_doc
from mibo.window.app import AppWindow

TOKEN = "test-local-capability"
HEADERS = {welcome.TOKEN_HEADER: TOKEN}
OWN = {**HEADERS, "X-Mibo-Window": "own"}
SECRET = "sk-made-files-secret-0123456789"
# A password as a person writes one, which the chat masks by what stands before it.
PASSWORD = "my password: hunter22"
# The smallest PNG: one transparent pixel.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


@pytest.fixture
def workspace(tmp_path):
    value = welcome.Workspace(tmp_path / "home")
    yield value
    value.close()


@pytest.fixture
def saves(monkeypatch):
    """What the stand-in Save As dialog is asked, and where it answers the next save goes ("" for cancelled)."""
    monkeypatch.setenv("SHELL_OPEN_DRY", "1")
    return {"asked": [], "target": ""}


@pytest.fixture
def client(workspace, saves):
    # No lifespan: the routes read files, and no character needs to start. The window's key is "own".
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)

    def pick_save(name: str) -> str:
        saves["asked"].append(name)
        return saves["target"]

    app.state.window = SimpleNamespace(is_own_page=lambda key: key == "own", pick_save=pick_save)
    return TestClient(app, base_url="http://127.0.0.1")


def _turn(workspace, name: str, *written) -> None:
    """The turn `name` as present_files left it: each (path, bytes) written and given where it is, in order."""
    for path, data in written:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        library.keep(workspace.home, "c1", name, os.path.realpath(path), False)


def _shown(client, turn: str, n: int) -> dict:
    answer = client.get(f"/api/shell/made?turn={turn}&n={n}", headers=HEADERS)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _gone(answer) -> bool:
    return answer.status_code in (404, 422) and SECRET.encode() not in answer.content


def _link(target, link) -> None:
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("this system does not let the test make a symbolic link (Windows without developer mode)")


def test_each_file_still_there_is_listed_and_shows_its_text_masked(client, workspace, tmp_path):
    work = tmp_path / "work"
    notes = "Plan\nmy password: hunter22\napi_key = sk-abc123def456ghi789\n"
    _turn(workspace, "t1", (work / "plan.md", notes.encode()), (work / "page.html", b"<script>alert(1)</script>\n"))
    listed = client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json()["files"]
    assert [(f["n"], f["name"], f["path"]) for f in listed] == [
        (0, "plan.md", str(work / "plan.md")), (1, "page.html", str(work / "page.html"))]
    view = _shown(client, "t1", 0)
    assert view["kind"] == "text" and view["size"] == len(notes) and "cut" not in view
    assert view["lines"][0] == "Plan" and "hunter22" not in str(view) and "sk-abc123def456ghi789" not in str(view)
    # A page's markup is its text.
    assert _shown(client, "t1", 1)["lines"] == ["<script>alert(1)</script>"]


def test_a_long_file_shows_its_first_lines_and_says_it_was_cut(client, workspace, tmp_path):
    _turn(workspace, "t1", (tmp_path / "long.txt", "".join(f"line {i}\n" for i in range(900)).encode()),
          (tmp_path / "wide.txt", b"x" * (made.SHOWN_CHARS + 50)))
    long = _shown(client, "t1", 0)
    assert long["cut"] is True and len(long["lines"]) == made.SHOWN_LINES and long["lines"][-1] == "line 399"
    wide = _shown(client, "t1", 1)
    assert wide["cut"] is True and len(wide["lines"][0]) == made.SHOWN_CHARS


def test_a_file_past_the_reading_bound_is_cut_at_a_line_and_a_document_past_it_is_not_read(client, workspace,
                                                                                            tmp_path, monkeypatch):
    monkeypatch.setattr(files, "TEXT_MAX", 100)
    big = office.make(".docx", "# Plan\n\n" + "Three steps.\n" * 40)
    # Seven bytes a line: the bound falls inside a character, which is never cut in two.
    _turn(workspace, "t1", (tmp_path / "notes.txt", "中文\n".encode() * 50), (tmp_path / "plan.docx", big))  # copy: voice
    text = _shown(client, "t1", 0)
    assert text["cut"] is True and set(text["lines"]) == {"中文"}  # copy: voice
    assert {k: v for k, v in _shown(client, "t1", 1).items() if k in ("kind", "lines")} == {"kind": "document"}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drops the trailing dots of a name it writes")
def test_a_name_written_with_a_trailing_dot_is_judged_by_the_name_on_disk(client, workspace, tmp_path):
    _turn(workspace, "t1", (tmp_path / "report.bat.", b"echo hi"))
    shown = _shown(client, "t1", 0)
    assert shown["name"] == "report.bat" and shown["opens"] is False
    assert client.post("/api/shell/made/open", headers=OWN, json={"turn": "t1", "n": 0}).status_code == 403
    # The gate reads a path as Windows writes it, so the file is judged as the batch file it becomes.
    assert paths.Paths(str(tmp_path)).place("report.bat.")[1] == str(tmp_path / "report.bat")
    assert paths.Paths(str(tmp_path)).place("run.cmd::$DATA")[1] == str(tmp_path / "run.cmd")


def test_a_picture_is_served_by_its_bytes_and_a_documents_words_are_its_lines(client, workspace, tmp_path):
    blank = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(blank)
    _turn(workspace, "t1", (tmp_path / "dot.png", PNG), (tmp_path / "dot.txt.png", b"not a picture"),
          (tmp_path / "plan.docx", office.make(".docx", "# Plan\n\nThree steps.\n")),
          (tmp_path / "scan.pdf", blank.getvalue()), (tmp_path / "data.bin", b"\x00\x01\x02binary"))
    assert _shown(client, "t1", 0)["kind"] == "picture" and _shown(client, "t1", 0)["picture"] == {"w": 1, "h": 1}
    shown = client.get("/api/shell/made/picture?turn=t1&n=0", headers=HEADERS)
    assert shown.content == PNG and shown.headers["content-type"] == "image/png"
    # A name is not what a picture is told by.
    assert _shown(client, "t1", 1)["kind"] == "text"
    assert _gone(client.get("/api/shell/made/picture?turn=t1&n=1", headers=HEADERS))
    document = _shown(client, "t1", 2)
    assert document["kind"] == "document" and document["lines"][:2] == ["Plan", "Three steps."]
    # A PDF with no text in it, and a file of no kind shown here: their kind, nothing to show.
    assert {k: v for k, v in _shown(client, "t1", 3).items() if k in ("kind", "lines")} == {"kind": "pdf"}
    assert {k: v for k, v in _shown(client, "t1", 4).items() if k in ("kind", "lines")} == {"kind": "other"}


def _pdf(words: str, pages: int = 1) -> bytes:
    """A PDF whose every page carries `words`."""
    stream = f"BT /F1 12 Tf 72 720 Td ({words}) Tj ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{'4 0 R ' * pages}] /Count {pages} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
               "/Contents 5 0 R >>", f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()


def test_a_pdf_is_drawn_as_its_pages_from_its_own_bytes_unless_its_words_hold_what_the_chat_masks(client, workspace,
                                                                                                tmp_path, monkeypatch):
    blank = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(blank)
    report = _pdf("Quarterly report")
    _turn(workspace, "t1", (tmp_path / "report.pdf", report), (tmp_path / "keys.pdf", _pdf(PASSWORD)),
          (tmp_path / "scan.pdf", blank.getvalue()), (tmp_path / "long.pdf", _pdf("Chapter", pages=3)))
    shown = _shown(client, "t1", 0)
    assert shown["shows"] == "pdf" and shown["lines"] == ["[page 1]", "Quarterly report"]
    drawn = client.get("/api/shell/made/pages?turn=t1&n=0", headers=HEADERS)
    assert drawn.content == report and drawn.headers["content-type"] == "application/pdf"
    assert client.get("/api/shell/made/pages?turn=t1&n=0").status_code == 403
    # Only its words can be masked: its bytes are never given, and its words show masked.
    keys = _shown(client, "t1", 1)
    assert "shows" not in keys and "hunter22" not in str(keys) and keys["lines"][0] == "[page 1]"
    assert client.get("/api/shell/made/pages?turn=t1&n=1", headers=HEADERS).status_code == 404
    # A scan has no words to mask.
    assert _shown(client, "t1", 2)["shows"] == "pdf"
    # Pages past those read are not known to hold nothing masked, nor where those read were all pictures; a file that
    # could not be read, whatever its name says, is not known at all.
    later = io.BytesIO()
    writer.add_blank_page(width=72, height=72)
    writer.append(io.BytesIO(_pdf(PASSWORD)))
    writer.write(later)
    # Windows allows no colon in a name.
    named = "damaged.pdf" if sys.platform == "win32" else "x is a PDF of 1 page with no text in it: .pdf"
    _turn(workspace, "t3", (tmp_path / "later.pdf", later.getvalue()), (tmp_path / named, b"%PDF-1.4\nnot a PDF\n"))
    monkeypatch.setattr(files, "PDF_PAGES", 2)
    assert "shows" not in _shown(client, "t1", 3)
    assert client.get("/api/shell/made/pages?turn=t1&n=3", headers=HEADERS).status_code == 404
    for n in (0, 1):
        assert "shows" not in _shown(client, "t3", n)
        assert client.get(f"/api/shell/made/pages?turn=t3&n={n}", headers=HEADERS).status_code == 404
    # Nor is any file but a PDF given this way.
    _turn(workspace, "t2", (tmp_path / "notes.txt", b"Quarterly report\n"))
    assert client.get("/api/shell/made/pages?turn=t2&n=0", headers=HEADERS).status_code == 404


def test_nothing_but_the_turns_own_rows_is_reached(client, workspace, tmp_path, saves):
    settings = workspace.home / "settings-copy.txt"
    settings.write_text(SECRET, encoding="utf-8")
    _turn(workspace, "t1", (tmp_path / "plan.md", b"plan"))
    for turn, n in (("t1", 1), ("t1", -1), ("t2", 0), ("..%2Ft1", 0), ("t1%2F..%2F..", 0), ("", 0)):
        assert _gone(client.get(f"/api/shell/made?turn={turn}&n={n}", headers=HEADERS)), (turn, n)
        assert _gone(client.get(f"/api/shell/made/picture?turn={turn}&n={n}", headers=HEADERS)), (turn, n)
    for bad in ("x", "true", "0.5"):
        assert _gone(client.get(f"/api/shell/made?turn=t1&n={bad}", headers=HEADERS)), bad
    for turn in ("t2", "..%2F..", "a%5Cb"):
        assert client.get(f"/api/shell/made/list?turn={turn}", headers=HEADERS).json() == {"files": []}, turn
    for body in ({"turn": "t1", "n": True}, {"turn": "t1", "n": "0"}, {"turn": ["t1"], "n": 0}, {"n": 0}):
        assert client.post("/api/shell/made/save", headers=OWN, json=body).status_code == 404, body
    # A path or a name the page sends is never taken: the row's own file is what is copied, under its own name.
    saves["target"] = str(tmp_path / "copy.md")
    named = {"turn": "t1", "n": 0, "path": str(settings), "name": "settings-copy.txt"}
    assert client.post("/api/shell/made/save", headers=OWN, json=named).json() == {"saved": True}
    assert saves["asked"] == ["plan.md"] and (tmp_path / "copy.md").read_bytes() == b"plan"
    # Nothing is answered without the page's token.
    assert client.get("/api/shell/made?turn=t1&n=0").status_code == 403


def test_a_file_gone_a_folder_and_a_turn_taken_back_are_gone(client, workspace, tmp_path):
    work = tmp_path / "work"
    _turn(workspace, "t1", (work / "kept.md", b"kept"), (work / "later.md", b"later"))
    (work / "later.md").unlink()
    (work / "folder").mkdir()
    library.keep(workspace.home, "c1", "t1", str(work / "folder"), False)
    listed = client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json()["files"]
    assert [f["name"] for f in listed if not f.get("gone")] == ["kept.md"]
    # The card of one no longer there stays, to say so; of a folder there is none.
    assert [f for f in listed if f.get("gone")] == [{"n": 1, "name": "later.md", "gone": True}]
    for n in (1, 2):
        assert _gone(client.get(f"/api/shell/made?turn=t1&n={n}", headers=HEADERS)), n
    # The turn's changes taken back (撤销) take its cards with them.
    kept = checkpoint.Checkpoints(workspace.home).turn("t1")
    kept.before([str(work / "kept.md")])
    kept.after()
    kept.state["undone"] = True
    kept.save()
    assert client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json() == {"files": []}
    assert _gone(client.get("/api/shell/made?turn=t1&n=0", headers=HEADERS))


def test_a_place_never_touched_is_gone_however_it_is_reached(client, workspace, tmp_path):
    inside = workspace.home / "inside"
    inside.mkdir()
    (inside / "note.md").write_text(SECRET, encoding="utf-8")
    work = tmp_path / "work"
    _turn(workspace, "t1", (work / "note.md", b"plain"), (tmp_path / ".env", f"KEY={SECRET}".encode()),
          (workspace.home / "own.md", SECRET.encode()))
    assert [f["name"] for f in client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json()["files"]] == ["note.md"]
    for n in (1, 2):
        assert _gone(client.get(f"/api/shell/made?turn=t1&n={n}", headers=HEADERS)), n
    # The folder the file was made in now leads into the app's own folder.
    shutil.rmtree(work)
    if os.name == "nt":
        # A junction needs no privilege on Windows, so this case runs there too.
        import _winapi
        _winapi.CreateJunction(str(inside), str(work))
    else:
        _link(inside, work)
    assert _gone(client.get("/api/shell/made?turn=t1&n=0", headers=HEADERS))
    assert client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json() == {"files": []}
    for press in ("save", "open", "copy", "download", "reveal"):
        assert client.post(f"/api/shell/made/{press}", headers=OWN, json={"turn": "t1", "n": 0}).status_code == 404


def test_a_file_made_a_link_since_is_gone(client, workspace, tmp_path):
    secret = tmp_path / "elsewhere.md"
    secret.write_text(SECRET, encoding="utf-8")
    _turn(workspace, "t1", (tmp_path / "note.md", b"plain"))
    (tmp_path / "note.md").unlink()
    _link(secret, tmp_path / "note.md")
    assert _gone(client.get("/api/shell/made?turn=t1&n=0", headers=HEADERS))
    assert client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json() == {"files": []}


def test_presses_come_only_from_the_apps_own_page(client, workspace, tmp_path, saves):
    _turn(workspace, "t1", (tmp_path / "plan.md", b"plan"))
    for press in ("save", "open", "copy", "download", "reveal"):
        refused = client.post(f"/api/shell/made/{press}", headers=HEADERS, json={"turn": "t1", "n": 0})
        if press == "copy" and sys.platform != "win32":
            assert refused.status_code == 404
        else:
            assert refused.status_code == 403 and refused.json() == {"error": "local_only"}
    assert saves["asked"] == []


def test_a_copy_is_saved_only_where_the_person_chose(client, workspace, tmp_path, saves):
    _turn(workspace, "t1", (tmp_path / "work" / "plan.md", b"plan"))
    assert client.post("/api/shell/made/save", headers=OWN, json={"turn": "t1", "n": 0}).json() == {"saved": False}
    assert saves["asked"] == ["plan.md"]
    chosen = tmp_path / "chosen" / "my plan.md"
    chosen.parent.mkdir()
    saves["target"] = str(chosen)
    assert client.post("/api/shell/made/save", headers=OWN, json={"turn": "t1", "n": 0}).json() == {"saved": True}
    assert chosen.read_bytes() == b"plan"
    # The file itself chosen copies nothing and loses nothing.
    saves["target"] = str(tmp_path / "work" / "plan.md")
    assert client.post("/api/shell/made/save", headers=OWN, json={"turn": "t1", "n": 0}).json() == {"saved": True}
    assert (tmp_path / "work" / "plan.md").read_bytes() == b"plan"


def test_a_file_that_left_while_the_dialog_was_open_is_not_copied(client, workspace, tmp_path, saves):
    _turn(workspace, "t1", (tmp_path / "plan.md", b"plan"))
    chosen = tmp_path / "copy.md"

    def pick_save(name: str) -> str:
        (tmp_path / "plan.md").unlink()
        return str(chosen)

    client.app.state.window.pick_save = pick_save
    assert client.post("/api/shell/made/save", headers=OWN, json={"turn": "t1", "n": 0}).status_code == 404
    assert not chosen.exists()


def test_a_file_that_runs_code_is_never_opened(client, workspace, tmp_path):
    _turn(workspace, "t1", (tmp_path / "plan.md", b"plan"), (tmp_path / "setup.exe", b"MZ\x00\x00"),
          (tmp_path / "run.bat", b"echo hi"), (tmp_path / "README", b"no extension"))
    assert _shown(client, "t1", 0)["opens"] is True
    assert client.post("/api/shell/made/open", headers=OWN, json={"turn": "t1", "n": 0}).json() == {"ok": True}
    for n in (1, 2, 3):
        assert _shown(client, "t1", n)["opens"] is False, n
        refused = client.post("/api/shell/made/open", headers=OWN, json={"turn": "t1", "n": n})
        assert refused.status_code == 403, n


def test_a_file_goes_on_the_clipboard_as_explorer_puts_one(client, workspace, tmp_path):
    _turn(workspace, "t1", (tmp_path / "plan.md", b"plan"))
    copied = client.post("/api/shell/made/copy", headers=OWN, json={"turn": "t1", "n": 0})
    if sys.platform == "win32":
        assert copied.json() == {"copied": True} and _shown(client, "t1", 0)["copies"] is True
    else:
        assert copied.status_code == 404 and _shown(client, "t1", 0)["copies"] is False
    drop = made.file_drop(r"C:\Users\someone\plan.md")
    assert struct.unpack("<IiiII", drop[:20]) == (20, 0, 0, 0, 1)
    assert drop[20:].decode("utf-16-le") == "C:\\Users\\someone\\plan.md\0\0"


def test_the_save_dialog_is_the_systems_own_with_the_files_name():
    # pywebview is installed on Windows only (pyproject).
    webview = pytest.importorskip("webview")
    asked = []

    def create_file_dialog(kind, **named):
        asked.append((kind, named))
        return answers.pop(0)

    answers = [("D:\\Saved\\plan.md",), None]
    window = SimpleNamespace(_window=SimpleNamespace(create_file_dialog=create_file_dialog))
    assert AppWindow.pick_save(window, "plan.md") == "D:\\Saved\\plan.md"
    assert AppWindow.pick_save(window, "plan.md") == ""
    assert asked == [(webview.FileDialog.SAVE, {"save_filename": "plan.md"})] * 2


def test_a_document_comes_with_how_it_looks_where_it_is_and_when_it_changed_with_secrets_masked(client, workspace,
                                                                                               tmp_path):
    from openpyxl import Workbook
    work = tmp_path / "work"
    book = Workbook()
    book.active.append(["key", PASSWORD])
    sheet = io.BytesIO()
    book.save(sheet)
    deck = office.make(".pptx", f"# 方案\n- 一\n- {PASSWORD}\n\n# 数据\n```chart\n| {PASSWORD} | 值 |\n|---|---|\n| 甲 | 1 |\n```\n")
    _turn(workspace, "t1", (work / "方案.pptx", deck), (work / "说明.docx", office.make(".docx", f"# 说明\n\n{PASSWORD}\n")),
          (work / "表.xlsx", sheet.getvalue()), (work / "表.csv", f"a,b\n1,{PASSWORD}\n".encode()),
          (work / "说明.md", b"# Plan\n\n<img src=x onerror=alert(1)>\n"), (work / "plan.txt", b"plain\n"))
    shown = [_shown(client, "t1", n) for n in range(6)]
    assert [view.get("shows") for view in shown] == ["deck", "pages", "sheets", "sheets", "markdown", None]
    for view in shown:
        assert view["folder"] == str(work) and abs(view["modified"] - os.path.getmtime(work / view["name"])) < 1
        assert "hunter22" not in str(view)
    # A deck is drawn from its own bytes, masked the same way on its slides and in its charts.
    assert shown[0]["preview"] == {} and shown[0]["kind"] == "document"
    drawn = client.get("/api/shell/made/deck?turn=t1&n=0", headers=HEADERS)
    with zipfile.ZipFile(io.BytesIO(drawn.content)) as package:
        parts = [package.read(name).decode("utf-8") for name in package.namelist() if name.endswith(".xml")]
    assert "hunter22" not in "".join(parts) and any("方案" in part for part in parts)
    assert client.get("/api/shell/made/deck?turn=t1&n=1", headers=HEADERS).status_code == 404
    assert client.get("/api/shell/made/deck?turn=t1&n=0").status_code == 403
    assert shown[1]["preview"]["blocks"][0]["runs"][0]["t"] == "说明"
    assert shown[3]["preview"]["sheets"][0]["rows"][0]["cells"][0]["v"] == "a"
    # Markdown is drawn by the page from its own lines; nothing is drawn for it here.
    assert "preview" not in shown[4] and shown[4]["lines"][-1] == "<img src=x onerror=alert(1)>"


def test_a_document_that_cannot_be_drawn_is_still_shown_as_its_words(client, workspace, tmp_path, monkeypatch):
    def broken(data):
        raise RuntimeError("cannot draw")

    monkeypatch.setattr(preview_doc, "document", broken)
    _turn(workspace, "t1", (tmp_path / "a.docx", office.make(".docx", "# 甲\n\n一\n")))
    view = _shown(client, "t1", 0)
    assert view["kind"] == "document" and "shows" not in view and "preview" not in view and "甲" in view["lines"]


def _present(client, *paths, folder: str = "", conversation: str = "c1", turn: str = "t1") -> dict:
    answer = client.post("/api/shell/present", headers=HEADERS,
                         json={"paths": list(paths), "folder": folder, "conversation": conversation, "turn": turn})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_a_file_from_the_chats_scratch_folder_is_kept_and_one_of_theirs_is_shown_where_it_is(client, workspace,
                                                                                            tmp_path):
    here = scratch.made(workspace.home, "c1")
    with open(os.path.join(here, "notes.txt"), "wb") as f:
        f.write(b"first")
    mine = tmp_path / "mine.md"
    mine.write_bytes(b"mine")
    told = _present(client, "notes.txt", str(mine), folder="scratch")
    assert told == {"status": "done", "shown": ["notes.txt", "mine.md"], "refused": []}
    listed = client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json()["files"]
    assert [(f["name"], f["path"]) for f in listed] == [
        ("notes.txt", ""), ("mine.md", os.path.realpath(mine))]
    # Given again after a change, the newer copy stands in the same card.
    with open(os.path.join(here, "notes.txt"), "wb") as f:
        f.write(b"second")
    assert _present(client, os.path.join(here, "notes.txt"))["shown"] == ["notes.txt"]
    assert len(client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json()["files"]) == 2
    # The copy outlives the scratch folder and is in no folder of the person's; their own file has one.
    scratch.forget(workspace.home, "c1")
    kept = _shown(client, "t1", 0)
    assert kept["lines"] == ["second"] and kept["folder"] == ""
    assert _shown(client, "t1", 1)["folder"] == str(tmp_path)
    assert client.post("/api/shell/made/reveal", headers=OWN, json={"turn": "t1", "n": 1}).json() == {"ok": True}
    # A deleted chat takes its copies with it.
    library.forget(workspace.home, "c1".__eq__)
    assert client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json() == {"files": []}
    assert not (library.root(workspace.home) / "files" / "t1").exists()


@pytest.fixture
def downloads() -> Path:
    """The Downloads folder standing in for the person's (conftest)."""
    return Path(grants.known_folder(dict(grants.KNOWN)["downloads"]))


def test_a_download_takes_the_next_free_name_and_is_not_made_twice(client, workspace, tmp_path, downloads):
    downloads.mkdir(parents=True, exist_ok=True)
    (downloads / "plan.md").write_bytes(b"another plan")
    _turn(workspace, "t1", (tmp_path / "work" / "plan.md", b"plan"))
    # Told by the name it has there: the one they know belongs to another file.
    for _ in range(2):
        assert client.post("/api/shell/made/download", headers=OWN, json={"turn": "t1", "n": 0}).json() == {
            "saved": True, "name": "plan (2).md"}
    assert {p.name: p.read_bytes() for p in downloads.iterdir()} == {"plan.md": b"another plan", "plan (2).md": b"plan"}
    # A file in a folder of theirs stays the one the card is of.
    assert _shown(client, "t1", 0)["folder"] == str(tmp_path / "work")


def test_a_downloads_folder_that_is_no_longer_there_is_made_again(tmp_path, monkeypatch, downloads):
    (tmp_path / "plan.md").write_bytes(b"plan")
    downloads.rmdir()
    assert made.to_downloads(str(tmp_path / "plan.md")) == str(downloads / "plan.md")
    monkeypatch.setattr(made, "known_folder", lambda guid: "")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "me"))
    assert made.to_downloads(str(tmp_path / "plan.md")) == str(tmp_path / "me" / "Downloads" / "plan.md")


@pytest.mark.parametrize("press", ["download", "reveal", "open"])
def test_a_file_kept_here_is_theirs_in_downloads_from_the_first_press_that_takes_it_further(client, workspace, downloads,
                                                                                            press):
    with open(os.path.join(scratch.made(workspace.home, "c1"), "notes.txt"), "wb") as f:
        f.write(b"first")
    _present(client, "notes.txt", folder="scratch")
    took = client.post(f"/api/shell/made/{press}", headers=OWN, json={"turn": "t1", "n": 0}).json()
    assert took["saved"] is True and took["folder"] == str(downloads)
    # What they change there is what the card shows, and a second press makes no second copy.
    (downloads / "notes.txt").write_bytes(b"changed by them")
    shown = _shown(client, "t1", 0)
    assert shown["lines"] == ["changed by them"] and shown["folder"] == os.path.realpath(downloads)
    for again in ("download", "reveal", "open"):
        assert "folder" not in client.post(f"/api/shell/made/{again}", headers=OWN, json={"turn": "t1", "n": 0}).json()
    assert [p.name for p in downloads.iterdir()] == ["notes.txt"]
    # It is called what it is called there, where its own name was another file's.
    (downloads / "notes.txt").rename(downloads / "notes (2).txt")
    [record] = (library.root(workspace.home) / "turns").glob("*.json")
    library.saved(workspace.home, record.stem, 0, str(downloads / "notes (2).txt"))
    assert _shown(client, "t1", 0)["name"] == "notes (2).txt"
    # Theirs deleted, the kept copy is there still.
    (downloads / "notes (2).txt").unlink()
    assert _shown(client, "t1", 0)["lines"] == ["first"] and _shown(client, "t1", 0)["name"] == "notes.txt"


def test_a_link_a_folder_a_place_never_touched_and_a_bare_name_are_not_given(client, workspace, tmp_path):
    (tmp_path / "folder").mkdir()
    (tmp_path / ".env").write_text(f"KEY={SECRET}", encoding="utf-8")
    (workspace.home / "own.md").write_text(SECRET, encoding="utf-8")
    secret = tmp_path / "elsewhere.md"
    secret.write_text(SECRET, encoding="utf-8")
    told = _present(client, str(tmp_path / "folder"), str(tmp_path / ".env"), str(workspace.home / "own.md"),
                    str(tmp_path / "missing.md"), "plan.md")
    assert told["status"] == "refused" and told["shown"] == [] and len(told["refused"]) == 5
    assert "name it in full" in told["refused"][-1]
    _link(secret, tmp_path / "note.md")
    assert _present(client, str(tmp_path / "note.md"))["shown"] == []
    assert client.get("/api/shell/made/list?turn=t1", headers=HEADERS).json() == {"files": []}
    # Only the character's turn gives files, with its token, a list of names and a turn's own name.
    for body in ({"paths": [], "conversation": "c1", "turn": "t1"}, {"paths": "a.md", "conversation": "c1", "turn": "t1"},
                 {"paths": ["a.md"], "conversation": "c1", "turn": "../t1"}, {"paths": ["a.md"], "turn": "t1"}):
        assert client.post("/api/shell/present", headers=HEADERS, json=body).status_code != 200, body
    assert client.post("/api/shell/present", json={"paths": [str(secret)], "conversation": "c1",
                                                   "turn": "t1"}).status_code == 403


def test_a_later_chat_reads_the_kept_copy_once_the_scratch_folder_is_gone(app, turn):
    done = turn("Make me a file", call("write_file", path="deck.txt", content="the kept deck", folder="scratch"),
                call("present_files", paths=["deck.txt"], folder="scratch"), say("Done."), cards="no")
    told = done.result_of(done.calls()[1]["id"])
    kept = told.split("(kept at ", 1)[1].split(")", 1)[0]
    assert "shown under your reply: deck.txt (kept at " in told
    assert Path(os.path.realpath(kept)).parent.parent == Path(os.path.realpath(library.root(app.home) / "files"))
    scratch.forget(app.home, "main")
    later = turn("Read the file you made last week", call("read_file", path=kept, folder=os.path.dirname(kept)),
                 call("present_files", paths=[kept]), say("It says: the kept deck."),
                 conversation=app.post("/api/chats", {}).json()["id"], cards="no")
    assert "the kept deck" in later.result_of(later.calls()[0]["id"]) and later.cards == []
    # Given again, the kept copy is shown under the reply as it is.
    assert "shown under your reply: deck.txt" in later.result_of(later.calls()[1]["id"])


def test_the_model_is_told_when_they_changed_the_copy_it_gave_them(app, turn, downloads):
    done = turn("Make me a list", call("write_file", path="list.txt", content="milk", folder="scratch"),
                call("present_files", paths=["list.txt"], folder="scratch"), say("Done."), cards="no")
    kept = done.result_of(done.calls()[1]["id"]).split("(kept at ", 1)[1].split(")", 1)[0]
    [record] = (library.root(app.home) / "turns").glob("*.json")
    saved = Path(made.to_downloads(kept))
    library.saved(app.home, record.stem, 0, str(saved))

    def read_again(*ways: tuple) -> list[str]:
        later = turn("Add bread to it", *[call("read_file", path=path, folder=folder) for path, folder in ways], say("Read."),
                     cards="no")
        return [later.result_of(one["id"]) for one in later.calls()]
    ways = (("list.txt", "scratch"), (kept, os.path.dirname(kept)))
    assert not any(str(saved) in out for out in read_again(*ways))
    saved.write_text("milk and eggs", encoding="utf-8")
    assert all("milk" in out and f"their own copy of this file after you gave it to them: {saved}" in out
               for out in read_again(*ways))
    # Its own file made anew since is no longer the one they have.
    [row] = json.loads(record.read_text(encoding="utf-8"))["files"]
    Path(row["source"]).write_text("milk, eggs and bread", encoding="utf-8")
    assert str(saved) not in read_again(ways[0])[0]


def test_a_kept_copy_is_found_where_the_home_is_now(workspace, tmp_path):
    here = scratch.made(workspace.home, "c1")
    for name in ("report.txt", "Plan #1.txt"):
        with open(os.path.join(here, name), "wb") as f:
            f.write(b"the report")
        library.keep(workspace.home, "c1", "t1", os.path.join(here, name), True)
    # As version 0.5.0 kept them, the place of the copy written out.
    record = library.root(workspace.home) / "turns" / "t1.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    for row in data["files"]:
        del row["stored"]
    record.write_text(json.dumps(data), encoding="utf-8")
    moved = tmp_path / "another computer" / "mibo"
    shutil.copytree(library.root(workspace.home), library.root(moved))
    shutil.rmtree(library.root(workspace.home))
    places = Grants(moved / "runtime" / "desktop", moved).places
    assert [f["name"] for f in library.listed(moved, "t1", places)] == ["report.txt", "Plan #1.txt"]
    assert library.kept(moved, "t1")["report.txt"] == str(library.root(moved) / "files" / "t1" / "report.txt")
    # A list someone changed leads to no file outside its turn's own folder.
    (moved / "settings.json").write_text("{}", encoding="utf-8")
    data["files"][0]["stored"] = "../../../settings.json"
    (library.root(moved) / "turns" / "t1.json").write_text(json.dumps(data), encoding="utf-8")
    assert [f["name"] for f in library.listed(moved, "t1", places)] == ["Plan #1.txt"]


def test_a_copy_is_kept_under_a_name_every_system_takes_and_shown_by_its_own(workspace, monkeypatch):
    # "#" stands for what Windows refuses and another system takes, so the same files can be made on each.
    monkeypatch.setattr(library, "NOT_IN_NAMES", re.compile("[#]"))
    here = scratch.made(workspace.home, "c1")
    paths = [os.path.join(here, name) for name in ("Plan #1.txt", "Plan _1.txt")]
    for path in paths:
        with open(path, "wb") as f:
            f.write(b"the plan")
        assert library.keep(workspace.home, "c1", "t1", path, True)["name"] == os.path.basename(path)
    kept = library.kept(workspace.home, "t1")
    assert {name: os.path.basename(path) for name, path in kept.items()} == {
        "Plan #1.txt": "Plan _1.txt", "Plan _1.txt": "Plan _1 (2).txt"}
    # One an earlier version kept under its own name is given such a name before a backup.
    folder, record = library.root(workspace.home) / "files" / "t2", library.root(workspace.home) / "turns" / "t2.json"
    folder.mkdir()
    (folder / "Old #2.txt").write_bytes(b"old")
    record.write_text(json.dumps({"chat": "c1", "files": [{"name": "Old #2.txt", "path": str(folder / "Old #2.txt"),
                                                           "source": "x", "kept": True}]}), encoding="utf-8")
    library.fit_names(workspace.home)
    assert library.kept(workspace.home, "t2") == {"Old #2.txt": str(folder / "Old _2.txt")}
    assert (folder / "Old _2.txt").read_bytes() == b"old"


@pytest.mark.parametrize("name, stored", [
    ("报告.docx", "报告.docx"), ("Meeting 10:30.md", "Meeting 10_30.md"), ('a<b>"c|d?e*.txt', "a_b__c_d_e_.txt"),
    ("aux.txt", "_aux.txt"), ("notes. ", "notes"), ("...", "_"), ("a\tb.txt", "a_b.txt")])
def test_a_name_another_system_refuses_is_changed(name, stored):
    assert library._fitting(name) == stored and library.fits(stored)


def test_a_read_only_file_given_twice_is_kept_and_goes_with_its_chat(workspace):
    path = Path(scratch.made(workspace.home, "c1")) / "fixed.txt"
    path.write_bytes(b"first")
    path.chmod(0o444)
    for _ in range(2):
        kept = Path(library.keep(workspace.home, "c1", "t1", str(path), True)["path"])
        assert kept.read_bytes() == b"first" and os.access(kept, os.W_OK)
    path.chmod(0o644)


def _judged(job: dict, grants, cwd: str):
    return reading.judge(reading.Reading(files.call(job), cwd, files.acts(job, cwd), []), grants)


def test_the_kept_copies_are_read_by_the_file_tools_and_never_changed(workspace, tmp_path):
    here = scratch.made(workspace.home, "c1")
    with open(os.path.join(here, "deck.txt"), "wb") as f:
        f.write(b"the deck")
    kept = library.keep(workspace.home, "c1", "t1", os.path.join(here, "deck.txt"), True)["path"]
    scratch.forget(workspace.home, "c1")
    work = tmp_path / "work"
    work.mkdir()
    (work / "b.txt").write_text("x", encoding="utf-8")
    grants = Grants(workspace.desktop, workspace.home)
    assert grants.add(str(work)) == ""
    folder, cwd = os.path.dirname(kept), str(work)
    assert library.kept(workspace.home, "t1") == {"deck.txt": kept}
    assert _judged({"op": "read", "path": kept, "folder": folder}, grants, cwd).action == "run"
    assert _judged({"op": "list", "path": folder, "folder": folder, "recursive": False, "sort": "name", "pattern": ""},
                   grants, cwd).action == "run"
    assert "deck.txt" in files.listing(folder, grants.places)
    assert "the deck" in files.read(kept)
    # The library's copies are the file tools' alone: to anything else they are the app's own.
    assert grants.places.blocked(norm(kept), False) == "app" and grants.places.blocked(norm(kept), False, kept=True) == ""
    refused = [{"op": "write", "kind": kind, "path": path, "folder": folder}
               for kind in ("write", "edit") for path in (kept, os.path.join(folder, "new.txt"))]
    refused += [{"op": "delete", "paths": [kept]},
                {"op": "move", "copy": True, "moves": [{"from": str(work / "b.txt"), "to": kept, "folder": ""}]},
                {"op": "move", "copy": False, "moves": [{"from": kept, "to": str(work / "c.txt"), "folder": ""}]},
                # The library's own folder and its records stay the app's own.
                {"op": "list", "path": str(library.root(workspace.home) / "files"), "folder": folder,
                 "recursive": False, "sort": "name", "pattern": ""},
                {"op": "read", "path": str(library.root(workspace.home) / "turns" / "t1.json"), "folder": folder},
                {"op": "read", "path": os.path.join(folder, "..", "..", "..", "settings.json"), "folder": folder}]
    for job in refused:
        assert _judged(job, grants, cwd).action == "refuse", job
    if sys.platform == "win32":
        for command in (f"Set-Content -Path '{kept}' -Value x", f"Remove-Item '{kept}'",
                        f"Copy-Item '{work / 'b.txt'}' '{folder}'", f"Add-Content '{kept}' x"):
            verdict = reading.judge(reading.read(command, cwd), grants)
            assert verdict.action == "refuse", (command, [a.why for a in verdict.reasons])
        # Only the file tools read a kept copy: a command reading it is refused as the app's own, and the home's
        # command guard would refuse it as it runs too.
        verdict = reading.judge(reading.read(f"Get-Content '{kept}'", cwd), grants)
        assert verdict.action == "refuse" and [a.what for a in verdict.reasons] == ["app"]
        assert guards.guarded(kept, workspace.home).why == "app"


@pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
def test_no_command_reads_a_kept_copy_by_any_spelling_and_no_file_tool_reaches_the_librarys_records(
        client, workspace, tmp_path):
    import _winapi
    import ctypes
    here = scratch.made(workspace.home, "c1")
    with open(os.path.join(here, "deck.txt"), "wb") as f:
        f.write(b"the deck")
    kept = library.keep(workspace.home, "c1", "t1", os.path.join(here, "deck.txt"), True)["path"]
    work = tmp_path / "work"
    work.mkdir()
    grants = Grants(workspace.desktop, workspace.home)
    assert grants.add(str(work)) == ""
    folder, cwd, records = os.path.dirname(kept), str(work), library.root(workspace.home)
    # A junction from a granted folder into the library, a pattern, the path past Win32's parsing, and its 8.3
    # name where the volume makes them.
    _winapi.CreateJunction(folder, str(work / "lib"))
    short = ctypes.create_unicode_buffer(32768)
    spellings = [str(work / "lib" / "deck.txt"), os.path.join(folder, "*.txt"), str(records / "files" / "*" / "*"),
                 "\\\\?\\" + kept]
    if ctypes.windll.kernel32.GetShortPathNameW(kept, short, len(short)) and short.value != kept:
        spellings.append(short.value)
    for spelled in spellings:
        for command in (f"Get-Content '{spelled}'", f"Copy-Item '{spelled}' '{work / 'out.txt'}'"):
            verdict = reading.judge(reading.read(command, cwd), grants)
            assert verdict.action == "refuse", (command, [a.why for a in verdict.reasons])
    # The library itself and its records, listed or searched to any depth, are the app's own; so is a record given.
    for job in ({"op": "list", "path": str(records), "recursive": True}, {"op": "list", "path": str(records / "turns"),
                                                                         "recursive": False},
                {"op": "search", "path": str(records), "recursive": True, "text": "deck"},
                {"op": "search", "path": str(records / "turns"), "recursive": True, "text": "deck"}):
        assert _judged({"folder": job["path"], "sort": "name", "pattern": "", **job}, grants, cwd).action == "refuse", job
    assert _present(client, str(records / "turns" / "t1.json"))["shown"] == []
