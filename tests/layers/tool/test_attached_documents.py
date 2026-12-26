"""A document the person attaches (Word, Excel, PowerPoint, PDF) goes to the model by its text, as read_file gives it, and
the file itself is laid in the chat's scratch folder: the model changes it there with no question and gives it back whole.
A long file's first part goes with the message, and read_file goes on from the very next line, in a notebook too. A text
file is read in the encoding of the system it comes from. The pages of a scanned PDF go as pictures with every part the
scanner put on them, to a model that takes none read out by the vision model. A file that is damaged, protected, too large
or of another kind is refused, a long name keeps its extension, and a message is stopped while its files are read."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import threading
import zipfile
from pathlib import Path

import pytest
from docx import Document
from harness.app import App, quiet_start
from harness.model import call, say, text
from harness.page import measured
from harness.turn import run_turn
from harness.wait import until
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, BooleanObject, DictionaryObject, NameObject, NumberObject, StreamObject

from mibo.engine import chatmedia
from mibo.see import scan
from mibo.shell import files, office, scratch

LETTER = "# Offer\n\nThe price is 1,200 EUR.\n\n| Item | Days |\n|---|---|\n| Survey | 3 |\n"


def _attached(name: str, data: bytes) -> dict:
    return {"kind": "file", "name": name, "data": base64.b64encode(data).decode()}


def _shown(body: dict) -> tuple[str, list[str]]:
    """The words and the pictures of the person's message in a request."""
    parts = [m for m in body["messages"] if m["role"] == "user"][-1]["content"]
    if isinstance(parts, str):
        return parts, []
    return ("".join(p["text"] for p in parts if p["type"] == "text"),
            [p["image_url"]["url"] for p in parts if p["type"] == "image_url"])


def _page(mark: str, size: tuple[int, int] = (827, 1169)) -> Image.Image:
    """A scanned page: a black bar as long as `mark` says, near its top left corner."""
    page = Image.new("L", size, "white")
    ImageDraw.Draw(page).rectangle((80, 80, 80 + int(mark) * 100, 140), fill="black")
    return page


def _scan(*marks: str) -> bytes:
    out = io.BytesIO()
    first, *rest = [_page(mark) for mark in marks]
    first.save(out, "PDF", resolution=100, save_all=True, append_images=rest)
    return out.getvalue()


def _bar(picture: bytes) -> int:
    """How long the bar at the top left of a page's picture is, in hundredths of the page's width."""
    with Image.open(io.BytesIO(picture)) as page:
        grey = page.convert("L")
    row = round(110 / 1169 * grey.height)
    return round(sum(grey.getpixel((x, row)) < 128 for x in range(grey.width)) / grey.width * 8.27)


def test_an_attached_document_is_read_changed_and_given_back_with_no_question(app, turn):
    data = office.make(".docx", LETTER)
    done = turn("Make the price 1,350 EUR", call("read_file", path="offer.docx", folder="scratch"),
                call("edit_file", path="offer.docx", old_string="1,200", new_string="1,350"),
                call("present_files", paths=["offer.docx"], folder="scratch"), say("Done."),
                attachments=[_attached("offer.docx", data)])
    words = _shown(done.asked()[0])[0]
    head = re.search(r"\[file: offer\.docx, its text; the file itself: (.+)\]", words)
    assert head and "The price is 1,200 EUR." in words and "| Survey | 3 |" in words
    path = Path(head[1])
    assert path.name == "offer.docx" and path.parent == scratch.folder(app.home, app.workspace.main_chat.conversation)
    assert done.cards == []
    changed = Document(str(path))
    assert [p.text for p in changed.paragraphs if p.text] == ["Offer", "The price is 1,350 EUR."]
    assert changed.tables[0].cell(1, 0).text == "Survey"
    assert any(step.get("tool") == "presented" for step in done.trace)
    (kept,) = next(m for m in done.messages if m["role"] == "user")["attachments"]
    assert (kept["file"], kept["size"], kept["at"], kept["clipped"]) == ("offer.docx", len(data), "offer.docx", False)


def test_a_long_file_is_read_on_from_the_line_after_the_part_that_went_with_the_message(app, turn):
    rows = [f"{n},{'item ' * 6}{n * 7}" for n in range(1, 1201)]
    whole = [n for n in range(len(rows)) if len("\n".join(rows[:n])) <= chatmedia.ATTACH_TEXT][-1]
    done = turn("Add up the last column", call("read_file", path="sales.csv", folder="scratch", offset=whole + 1),
                say("Done."), attachments=[_attached("sales.csv", "\r\n".join(rows).encode())])
    words = _shown(done.asked()[0])[0]
    told = re.search(r"\[cut here: the last \d+ characters were not sent: read_file goes on with offset (\d+)\]", words)
    assert told and int(told[1]) == whole + 1, words[-400:]
    assert [line for line in words.split("[cut here")[0].splitlines() if line in rows] == rows[:whole]
    assert f"{whole + 1}\t{rows[whole]}\n" in done.result_of(done.calls()[0]["id"])


def test_a_workbooks_rows_are_counted_as_read_file_counts_them(tmp_path):
    # A cell of two lines is one row of read_file's.
    from openpyxl import Workbook
    book = Workbook()
    for n in range(400):
        book.active.append([n, f"first line {n}\nsecond line", "x" * 20])
    out = io.BytesIO()
    book.save(out)
    media = chatmedia.ChatMedia(tmp_path / "desktop", list)
    records = media.keep(chatmedia.read_attachments([_attached("stock.xlsx", out.getvalue())], tmp_path))
    (part,) = media.parts(records, tmp_path)
    offset = int(re.search(r"with offset (\d+)\]", part["text"])[1])
    lines = files.document_lines(str(tmp_path / "stock.xlsx"))
    for line in lines[:offset - 1]:
        assert line in part["text"]
    assert lines[offset] not in part["text"]


def test_a_notebook_goes_by_its_cells_and_is_read_on_from_the_line_it_was_cut_at(tmp_path):
    cells = [{"cell_type": "code", "source": [f"row_{n} = {n}\n", f"print(row_{n})"], "outputs": []} for n in range(400)]
    data = json.dumps({"cells": cells, "nbformat": 4, "nbformat_minor": 5, "metadata": {}}, indent=1).encode()
    media = chatmedia.ChatMedia(tmp_path / "desktop", list)
    (part,) = media.parts(media.keep(chatmedia.read_attachments([_attached("sales.ipynb", data)], tmp_path)), tmp_path)
    assert part["text"].startswith("[cell 1: code]\nrow_0 = 0\nprint(row_0)\n[cell 2: code]")
    offset = int(re.search(r"with offset (\d+)\]", part["text"])[1])
    last = part["text"].split("\n[cut here")[0].splitlines()[-1]
    out = files.read(str(tmp_path / "sales.ipynb"), offset - 1, 2).splitlines()
    assert out[1] == f"{offset - 1:>5}\t{last}" and out[2].startswith(f"{offset:>5}\t")


@pytest.mark.parametrize("words, encoding", [
    ("Kunde;Größe;Preis\r\nMüller;groß;1.234,50 €\r\nJäger;klein;99,00 €\r\n", "cp1252"),
    ("Prénom;Montant\r\nHélène;12,50\r\nFrançois;8,00\r\n", "cp1252"),
    ("顧客,金額\r\n東京支店,1200\r\n大阪支店,800\r\n", "cp932"), ("고객,금액\r\n서울 지점,1200\r\n부산 지점,800\r\n", "cp949"),
    ("Клиент;Сумма\r\nИванов;1200\r\n", "cp1251"), ("客户,金额\r\n上海分公司,1200\r\n北京,300\r\n", "gb18030")])
def test_a_spreadsheets_text_is_read_in_the_encoding_of_the_system_it_was_saved_on(monkeypatch, words, encoding):
    # On a system of the same encoding; a Western and a Chinese one on a system of the other too.
    for system in {encoding, {"cp1252": "gb18030", "gb18030": "cp1252"}.get(encoding, encoding)}:
        monkeypatch.setattr(files, "_older", lambda data, system=system: (data.decode(system, "replace"), system))
        assert chatmedia.file_text(words.encode(encoding)) == words


def test_a_message_is_stopped_while_its_files_are_read_and_says_that_it_reads_them(app, monkeypatch):
    gate, read = threading.Event(), chatmedia.files._document_text

    def slow(path, info):
        gate.wait(30)
        return read(path, info)
    monkeypatch.setattr(chatmedia.files, "_document_text", slow)
    answers = []
    sent = {"text": "What is it?", "chat": "main", "mark": "m1",
            "attachments": [_attached("offer.docx", office.make(".docx", LETTER))]}
    sending = threading.Thread(target=lambda: answers.append(app.post("/api/chat", sent).json()), daemon=True)
    sending.start()
    try:
        until(lambda: app.get("/api/chat/history?mark=m1").json().get("waiting") == {"reading": True}, 10, 0.02, "the reading")
        assert app.post("/api/chat/stop", {"chat": "main", "mark": "m1"}).json() == {"stopped": True}
        sending.join(10)
    finally:
        gate.set()
    assert answers == [{"error": "stopped"}] and app.model.asked() == []
    assert app.get("/api/chat/history").json()["messages"] == []


def test_the_pages_of_a_scan_are_shown_in_order_and_stay_with_the_message(app, turn):
    app.model.window = 262144
    measured(app, context=262144)
    done = turn("What do these say?", say("Three receipts."), attachments=[_attached("receipts.pdf", _scan("2", "5", "3"))])
    words, pictures = _shown(done.asked()[0])
    assert ("[file: receipts.pdf, its text; pages 1, 2, 3: pictures, shown to you in order (a signature, stamp or note "
            "added to the scan in the file is not in them); the file itself: ") in words
    assert "[3 pages, no text in the file]" in words
    assert [_bar(base64.b64decode(url.split(",", 1)[1])) for url in pictures] == [2, 5, 3]
    (kept,) = next(m for m in done.messages if m["role"] == "user")["attachments"]
    assert kept["pages"] == [1, 2, 3] and kept["count"] == 3
    assert {app.get(f"/api/chat/picture/{name}").status_code for name in kept["frames"]} == {200}


def test_a_vision_model_reads_the_first_pages_of_a_scan_out_for_a_model_that_takes_none(model, monkeypatch):
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", VISION_MODEL="scripted-vision",
                 VISION_API_KEY="sk-vision-key", VISION_BASE_URL=model.url).open()
    try:
        model.script(*[text(f"Receipt {n}.") for n in range(1, 5)], purpose="vision")
        done = run_turn(served, "What do these say?", say("Six receipts."),
                        attachments=[_attached("receipts.pdf", _scan("1", "2", "3", "4", "5", "6"))])
        words, pictures = _shown(done.asked()[0])
        assert pictures == [] and "pages 1, 2, 3, 4: pictures, read out here" in words
        assert "[page 4: Receipt 4.]" in words and "[6 pages, no text in the file]" in words
    finally:
        served.close()


def test_a_page_is_drawn_upright_and_whole_however_the_scanner_laid_it(tmp_path):
    writer = PdfWriter()
    # As placed, turned on its side with the page's own turn, and in two halves one under the other.
    writer.append(io.BytesIO(_scan("4")))
    side = io.BytesIO()
    _page("4").rotate(90, expand=True).save(side, "PDF", resolution=100)
    writer.append(side)
    writer.pages[1].rotate(90)
    whole, halves = _page("4"), io.BytesIO()
    top, foot = whole.crop((0, 0, 827, 500)), whole.crop((0, 500, 827, 1169))
    top.save(halves, "PDF", resolution=100, save_all=True, append_images=[foot])
    pieces = PdfReader(halves)
    sheet = writer.add_blank_page(827 * 0.72, 1169 * 0.72)
    from pypdf import Transformation
    sheet.merge_transformed_page(pieces.pages[1], Transformation())
    sheet.merge_transformed_page(pieces.pages[0], Transformation().translate(0, 669 * 0.72))
    with open(tmp_path / "scan.pdf", "wb") as file:
        writer.write(file)
    count, drawn = scan.pages(str(tmp_path / "scan.pdf"), range(1, 21))
    assert count == 3 and [_bar(drawn[n]) for n in (1, 2, 3)] == [4, 4, 4]
    with Image.open(io.BytesIO(drawn[3])) as page:
        assert page.size[0] < page.size[1] == scan.LONG_EDGE


def _placing(writer: PdfWriter, commands: bytes, objects: dict, form: bool = False):
    """A page of 200 by 300 points, or a form for one, of `commands` over the named `objects`."""
    held = DictionaryObject({NameObject(name): one for name, one in objects.items()})
    drawn = StreamObject() if form else writer.add_blank_page(200, 300)
    drawn[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): held})
    if form:
        drawn[NameObject("/Subtype")] = NameObject("/Form")
        drawn._data = commands
        return writer._add_object(drawn)
    stream = StreamObject()
    stream._data = commands
    drawn[NameObject("/Contents")] = writer._add_object(stream)
    return drawn


def _image(writer: PdfWriter, picture: Image.Image):
    """`picture` as an image of a PDF; one of black and white as a stencil, painted where it is black."""
    made = StreamObject()
    made._data = picture.tobytes()
    made.update({NameObject("/Subtype"): NameObject("/Image"), NameObject("/Width"): NumberObject(picture.width),
                 NameObject("/Height"): NumberObject(picture.height),
                 NameObject("/BitsPerComponent"): NumberObject(1 if picture.mode == "1" else 8),
                 NameObject("/ImageMask" if picture.mode == "1" else "/ColorSpace"):
                     BooleanObject(True) if picture.mode == "1" else NameObject("/DeviceRGB")})
    return writer._add_object(made)


def test_a_scan_in_layers_or_in_forms_is_whole_and_a_drawn_page_is_not_taken_for_a_scan(tmp_path):
    writer, whole = PdfWriter(), b"q 200 0 0 300 0 0 cm "
    words = Image.new("1", (200, 300), 1)
    ImageDraw.Draw(words).rectangle((20, 20, 180, 60), fill=0)
    ground, layer = _image(writer, Image.new("RGB", (20, 30), (120, 200, 255))), _image(writer, words)
    logo = _image(writer, Image.new("RGB", (40, 40), (255, 0, 0)))
    # The ground as one picture and the words over it as a stencil, as scanners that save room write a page.
    _placing(writer, whole + b"/Ground Do Q 1 0 0 rg " + whole + b"/Words Do Q", {"/Ground": ground, "/Words": layer})
    # One picture on the page itself, one in a form turned and moved by its own matrix.
    form = _placing(writer, b"q 100 0 0 100 0 0 cm /Inner Do Q", {"/Inner": ground}, form=True)
    form.get_object()[NameObject("/Matrix")] = ArrayObject([NumberObject(n) for n in (1, 0, 0, 1, 50, 50)])
    _placing(writer, b"q 40 0 0 40 10 250 cm /Logo Do Q /Form Do", {"/Logo": logo, "/Form": form})
    # Words drawn as outlines beside a logo: a picture of the logo alone would say that nothing else is there.
    _placing(writer, b"q 40 0 0 40 10 250 cm /Logo Do Q 10 100 m 20 120 30 130 40 100 c h f", {"/Logo": logo})
    with open(tmp_path / "scan.pdf", "wb") as file:
        writer.write(file)
    count, drawn = scan.pages(str(tmp_path / "scan.pdf"), range(1, 21))
    assert count == 3 and sorted(drawn) == [1, 2]

    def near(n: int, x: float, y: float, colour: tuple[int, int, int]) -> bool:
        with Image.open(io.BytesIO(drawn[n])) as page:
            seen = page.getpixel((round(x / 200 * page.width), round(y / 300 * page.height)))
        return all(abs(a - b) < 24 for a, b in zip(seen, colour))
    assert near(1, 100, 40, (255, 0, 0)) and near(1, 100, 150, (120, 200, 255))
    assert near(2, 30, 30, (255, 0, 0)) and near(2, 100, 200, (120, 200, 255)) and near(2, 100, 120, (255, 255, 255))


def test_only_the_scanned_pages_of_a_mixed_pdf_go_as_pictures(tmp_path, monkeypatch):
    monkeypatch.setattr(chatmedia.files, "pdf_lines", lambda path: ["[page 1]", "Contents", "[page 2: no text, a picture]"])
    ((record, stored),) = chatmedia.read_attachments([_attached("report.pdf", _scan("1", "6"))], tmp_path)
    assert record["pages"] == [2] and "count" not in record
    assert _bar(stored[record["frames"][0]]) == 6 and stored[record["name"]].decode().startswith("[page 1]\nContents")


def _swollen() -> bytes:
    """A document of a few kilobytes that unpacks to more than office.UNPACKED_MOST."""
    out = io.BytesIO(office.make(".docx", LETTER))
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as package, package.open("word/more.xml", "w") as part:
        for _ in range(9):
            part.write(bytes(1 << 20))
    return out.getvalue()


def _locked() -> bytes:
    writer = PdfWriter()
    writer.append(io.BytesIO(_scan("1")))
    writer.encrypt("secret")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("name, data, why", [
    ("plan.doc", b"\xd0\xcf\x11\xe0", "file_type"),
    ("plan.docx", b"\xd0\xcf\x11\xe0 protected", "file_unreadable"),
    ("plan.xlsx", b"PK\x03\x04 cut off", "file_unreadable"),
    ("plan.pdf", b"%PDF-1.7 cut off", "file_unreadable"),
    ("plan.pdf", _locked, "file_unreadable"),
    ("plan.docx", _swollen, "file_unreadable"),
    ("plan.pdf", b"%PDF" + bytes(chatmedia.ATTACH_DOCUMENT), "file_too_large"),
    ("notes.txt", bytes(chatmedia.ATTACH_FILE + 1), "file_too_large"),
], ids=["old-kind", "protected-word", "damaged-excel", "damaged-pdf", "protected-pdf", "swollen-word", "large-pdf",
        "large-text"])
def test_a_file_that_cannot_be_read_is_refused(tmp_path, monkeypatch, name, data, why):
    monkeypatch.setattr(office, "UNPACKED_MOST", 8 << 20)
    with pytest.raises(ValueError, match=why):
        chatmedia.read_attachments([_attached(name, data() if callable(data) else data)], tmp_path)


def test_a_document_too_long_to_be_read_here_is_refused_as_that(tmp_path, monkeypatch):
    monkeypatch.setattr(chatmedia, "ATTACH_XML", 1000)
    with pytest.raises(ValueError, match="file_too_long"):
        chatmedia.read_attachments([_attached("stock.xlsx", office.make(".xlsx", "# May\n| a |\n|---|\n| 1 |\n"))], tmp_path)
    assert os.listdir(tmp_path) == []


def test_a_file_is_laid_under_its_own_name_a_long_one_with_its_extension(tmp_path):
    data = office.make(".docx", LETTER)
    long = "二〇二六年第四季度" * 12 + ".docx"
    names = ["offer.docx", "offer.docx", "../up:1.docx", long]
    other = office.make(".docx", LETTER.replace("1,200", "900"))
    taken = chatmedia.read_attachments([_attached(names[0], data), _attached(names[1], other), _attached(names[2], data),
                                        _attached(names[3], data)], tmp_path)
    at = [record["at"] for record, _ in taken]
    assert at[:3] == ["offer.docx", "offer (2).docx", ".._up_1.docx"]
    assert at[3].endswith(".docx") and len(at[3]) == chatmedia.FILE_LABEL and long.startswith(at[3][:-5])
    assert sorted(os.listdir(tmp_path)) == sorted(at)
    # The same file attached again is the one already there.
    ((again, _),) = chatmedia.read_attachments([_attached("offer.docx", data)], tmp_path)
    assert again["at"] == "offer.docx" and len(os.listdir(tmp_path)) == 4
