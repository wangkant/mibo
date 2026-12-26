"""read_file on documents: a Word document's paragraphs with each table row on one line and its headers after the
body, what was tracked away and a text box's older copy left out, a deck's slides as it shows them, the same text from a
copy kept under another name, and a PDF's text page by page, its scanned pages as pictures, with a plain sentence when a PDF
cannot be shown, asks for a password or is damaged."""
from __future__ import annotations

import base64
import io
import re
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import parse_xml
from PIL import EpsImagePlugin, Image
from pptx import Presentation
from pptx.util import Inches

from mibo.shell import files, office


def _pdf(pages: list[str | bytes | None]) -> bytes:
    """A PDF whose pages carry these lines of text (an empty one is a page with no text, as a scan's is; None is a
    page that is only a picture; bytes are the page's own commands)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               "<< /Type /Pages /Kids [" + " ".join(f"{5 + 2 * n} 0 R" for n in range(len(pages)))
               + f"] /Count {len(pages)} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               "<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 "
               "/Length 1 >>\nstream\n\x80\nendstream"]
    for n, words in enumerate(pages):
        stream = words.decode("latin-1") if isinstance(words, bytes) else \
            f"BT /F1 12 Tf 72 720 Td ({words}) Tj ET" if words else "q 612 0 0 792 0 0 cm /Im1 Do Q" if \
            words is None else ""
        picture = "/XObject << /Im1 4 0 R >> " if words is None else ""
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> "
                       f"{picture}>> /Contents {6 + 2 * n} 0 R >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for n, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f"{n} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    start = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return out.getvalue()


def test_a_word_document_reads_as_paragraphs_rows_and_its_header(tmp_path: Path):
    data = office.make(".docx", "# 报价单\n\n说明\t附件\n\n| 品名 | 数量 |\n|---|---|\n| 纸张 | 20 |\n")
    document = Document(io.BytesIO(data))
    document.sections[0].header.paragraphs[0].text = "某某公司"
    out = io.BytesIO()
    document.save(out)
    path = tmp_path / "报价单.docx"
    path.write_bytes(out.getvalue())
    text = files.read(str(path))
    assert "text of the Word document" in text
    body = [line.split("\t", 1)[1] for line in text.splitlines()[1:]]
    # The page number in the footer is left out; a tab stays a tab, as edit_file matches it.
    assert body == ["报价单", "说明\t附件", "| 品名 | 数量 |", "| 纸张 | 20 |", "[header]", "某某公司"]


_NAMES = " ".join(f'xmlns:{name}="http://schemas.{at}"' for name, at in (
    ("w", "openxmlformats.org/wordprocessingml/2006/main"), ("mc", "openxmlformats.org/markup-compatibility/2006"),
    ("wps", "microsoft.com/office/word/2010/wordprocessingShape"),
    ("w16se", "microsoft.com/office/word/2015/wordml/symex"))) + ' xmlns:v="urn:schemas-microsoft-com:vml"'


def _in_word(*inside: str) -> list[str]:
    """What is read of a document whose first paragraph holds these elements after its own words, and of an edit in it."""
    document = Document()
    paragraph = document.add_paragraph("First. ")
    for element in inside:
        paragraph._p.append(parse_xml(element.replace(" ", f" {_NAMES} ", 1) if element[2:].split(">")[0].count(" ")
                                      else element.replace(">", f" {_NAMES}>", 1)))
    return _said(document)


def _said(document) -> list[str]:
    out = io.BytesIO()
    document.save(out)
    return files.document_lines("a.docx", out.getvalue())


def test_what_is_tracked_as_deleted_or_moved_away_is_not_read_and_what_came_there_is():
    assert _in_word('<w:del w:id="1" w:author="A"><w:r><w:delText>100</w:delText><w:tab/><w:br/></w:r></w:del>',
                    '<w:moveFrom w:id="2" w:author="A"><w:r><w:t>gone </w:t></w:r></w:moveFrom>',
                    '<w:ins w:id="3" w:author="A"><w:r><w:t>200 </w:t></w:r></w:ins>',
                    '<w:moveTo w:id="4" w:author="A"><w:r><w:t>well</w:t><w:noBreakHyphen/><w:t>known</w:t></w:r></w:moveTo>'
                    ) == ["First. 200 well-known"]


def test_a_text_box_is_read_once_after_its_paragraph_and_a_symbol_and_a_reading_as_their_characters():
    box = "<w:txbxContent><w:p><w:r><w:t>Call 555-0100</w:t></w:r></w:p></w:txbxContent>"
    assert _in_word(f'<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wps:txbx>{box}</wps:txbx></w:drawing>'
                    f"</mc:Choice><mc:Fallback><w:pict><v:textbox>{box}</v:textbox></w:pict></mc:Fallback></mc:AlternateContent>"
                    "</w:r>", "<w:r><w:t>Last.</w:t></w:r>") == ["First. Last.", "Call 555-0100"]
    assert _in_word('<w:r><mc:AlternateContent><mc:Choice Requires="w16se"><w16se:symEx w16se:font="Segoe UI Emoji" '
                    'w16se:char="1F60A"/></mc:Choice><mc:Fallback><w:t>\U0001f60a</w:t></mc:Fallback></mc:AlternateContent></w:r>',
                    "<w:r><w:ruby><w:rt><w:r><w:t>とうきょう</w:t></w:r></w:rt><w:rubyBase><w:r><w:t>東京</w:t></w:r>"
                    "</w:rubyBase></w:ruby></w:r>") == ["First. \U0001f60a東京"]


def test_a_sign_of_a_symbol_font_is_read_as_what_it_shows():
    signs = (("Symbol", "F0B3"), ("Symbol", "F062"), ("Wingdings", "F0FE"), ("Wingdings", "F0E0"), ("Arial", "20AC"),
             ("Webdings", "F021"))
    assert _in_word(*(f'<w:r><w:sym w:font="{font}" w:char="{code}"/></w:r>' for font, code in signs)) == [
        "First. ≥β☑→€\ufffd"]


def test_the_lines_of_a_cell_stay_apart_and_a_table_inside_one_is_read_there_alone():
    document = Document()
    table = document.add_table(2, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Main Street 5\nBerlin", "outer"
    inner = table.cell(0, 1).add_table(1, 2)
    inner.cell(0, 0).text, inner.cell(0, 1).text = "in one", "in two"
    table.cell(1, 0).text = "after"
    # A cell kept in a content control, as a form's is.
    cell = table.cell(1, 1)._tc
    cell.getparent().replace(cell, parse_xml(f"<w:sdt {_NAMES}><w:sdtContent><w:tc><w:p><w:r><w:t>chosen</w:t></w:r></w:p>"
                                             "</w:tc></w:sdtContent></w:sdt>"))
    assert _said(document) == ["| Main Street 5 Berlin | outer in one in two |", "| after | chosen |"]


def test_a_document_is_found_by_the_name_its_program_gave_it():
    data = office.make(".docx", "Body text")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            target.writestr(name.replace("word/document.xml", "word/document2.xml"),
                            source.read(name).replace(b"word/document.xml", b"word/document2.xml"))
    assert files.document_lines("a.docx", out.getvalue()) == ["Body text"]
    assert files.document_lines("a.before", out.getvalue()) == ["Body text"]


@pytest.mark.parametrize(("ext", "text", "read"), [(".docx", "Body text", "Body text"), (".pptx", "# Title\n- a point", "a point")])
def test_a_file_saved_as_strict_open_xml_is_read_and_said_not_to_be_changed(ext, text, read):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(office.make(ext, text))) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            target.writestr(name, re.sub(
                rb"http://schemas.openxmlformats.org/(\w+)/2006/(main|relationships)", lambda found: b"http://purl.oclc.org/ooxml/"
                + found[1] + b"/" + found[2], source.read(name)))
    assert read in files.document_lines("a" + ext, out.getvalue())
    with pytest.raises(ValueError, match="Strict Open XML, which is read here but not changed"):
        office.replaced(ext, out.getvalue(), read, "x", False)


def test_a_decks_slides_are_read_as_it_shows_them_a_line_break_parting_two_lines():
    deck = Presentation()
    for n in (1, 2, 3):
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = f"Made {n}"
        slide.notes_slide.notes_text_frame.text = f"Say {n}\vand wait"
    slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame.text = "Line one\vLine two"
    order = deck.slides._sldIdLst
    order.insert(0, order[2])
    order.remove(order[2])
    out = io.BytesIO()
    deck.save(out)
    lines = files.document_lines("a.pptx", out.getvalue())
    assert lines[lines.index("[slide 1]"):] == ["[slide 1]", "Made 3", "Line one", "Line two", "> Say 3", "> and wait",
                                                "[slide 2]", "Made 1", "> Say 1", "> and wait"]


def test_a_copy_kept_under_another_name_reads_as_the_document_it_is(tmp_path: Path):
    copy = tmp_path / "1700000000.before"
    copy.write_bytes(office.make(".docx", "第一段\n\n第二段"))
    assert files.document_lines(str(copy)) == ["第一段", "第二段"]
    assert files.document_lines(str(tmp_path / "a.zip"), b"PK\x03\x04 not really") is None
    (tmp_path / "notes.before").write_text("plain text", encoding="utf-8")
    assert files.document_lines(str(tmp_path / "notes.before")) is None


def test_a_pdf_reads_page_by_page(tmp_path: Path):
    path = tmp_path / "report.pdf"
    path.write_bytes(_pdf(["Quarterly report", "Revenue grew 24 percent"]))
    text = files.read(str(path))
    assert "text of the PDF" in text
    body = [line.split("\t", 1)[1] for line in text.splitlines()[1:]]
    assert body == ["[page 1]", "Quarterly report", "[page 2]", "Revenue grew 24 percent"]


def test_a_picture_page_among_text_pages_says_so_and_a_blank_one_stays_a_bare_page(tmp_path: Path):
    path = tmp_path / "contract.pdf"
    path.write_bytes(_pdf(["Contract", None, "", "Signed"]))
    body = [line.split("\t", 1)[1] for line in files.read(str(path)).splitlines()[1:]]
    assert body == ["[page 1]", "Contract", "[page 2: no text, a picture]", "[page 3]", "[page 4]", "Signed"]
    assert "4 pages read" in files.read(str(path)).splitlines()[0]


def test_a_picture_no_reader_could_decode_does_not_stop_the_pages_with_text(tmp_path: Path):
    # Pictures written into the page's own commands: one that claims to be a JPEG and is not, a mask with no depth
    # given, and data that does not inflate. Whether a page is a picture is read from its commands alone.
    broken = [b"q 100 0 0 100 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 /F /DCT ID \xff\xd8not-a-jpeg\xff\xd9 EI Q",
              b"q 100 0 0 100 0 0 cm BI /W 8 /H 1 /IM true ID \x80 EI Q",
              b"q 100 0 0 100 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 /F /Fl ID not-deflated EI Q"]
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf(["Contract", *broken, "Signed"]))
    body = [line.split("\t", 1)[1] for line in files.read(str(path)).splitlines()[1:]]
    assert body == ["[page 1]", "Contract", *(f"[page {n}: no text, a picture that could not be drawn]" for n in (2, 3, 4)),
                    "[page 5]", "Signed"]


COLOURS = [(200, 30, 30), (30, 200, 30), (30, 30, 200), (200, 200, 30), (30, 200, 200), (200, 30, 200)]


def _scan(path: Path) -> None:
    first, *others = (Image.new("RGB", (620, 877), colour) for colour in COLOURS)
    first.save(path, save_all=True, append_images=others)


def _colours(pictures: list[str]) -> list[int]:
    """Which of COLOURS each picture is."""
    shown = [Image.open(io.BytesIO(base64.b64decode(picture))).getpixel((300, 300)) for picture in pictures]
    return [next(n for n, colour in enumerate(COLOURS) if all(abs(a - b) < 12 for a, b in zip(colour, one))) for one in shown]


def test_the_pages_of_a_scanned_pdf_are_shown_a_few_at_a_time_and_none_is_passed_over(tmp_path: Path):
    path = tmp_path / "scan.pdf"
    _scan(path)
    text, pictures, _ = files.taken(str(path))
    assert _colours(pictures) == [0, 1, 2, 3] and "a scanned PDF of 6 pages, 4 of them at a time; a signature" in text
    assert "lines 1-4 of 6" in text.splitlines()[0]
    assert [line.split("\t")[1] for line in text.splitlines()[1:5]] == [f"[page {n}: no text, a picture]" for n in range(1, 5)]
    assert text.endswith("[2 more lines: read again with offset 5]")
    text, pictures, _ = files.taken(str(path), 5)
    assert _colours(pictures) == [4, 5] and "lines 5-6 of 6" in text
    assert _colours(files.taken(str(path), 3, 1)[1]) == [2]
    assert "is past its end" in files.taken(str(path), 7)[0]


def test_the_scanned_pages_among_text_ones_are_shown_with_the_lines_they_stand_in(tmp_path: Path):
    from pypdf import PdfReader, PdfWriter

    _scan(tmp_path / "scan.pdf")
    (tmp_path / "text.pdf").write_bytes(_pdf(["Contract", "Signed"]))
    writer, scan, words = PdfWriter(), PdfReader(tmp_path / "scan.pdf"), PdfReader(tmp_path / "text.pdf")
    for page in (words.pages[0], *scan.pages[:5], words.pages[1], scan.pages[5]):
        writer.add_page(page)
    path = tmp_path / "mixed.pdf"
    writer.write(path)
    text, pictures, _ = files.taken(str(path))
    assert _colours(pictures) == [0, 1, 2, 3] and "text of the PDF, 8 pages read" in text
    assert [line.split("\t")[1] for line in text.splitlines()[1:]] == [
        "[page 1]", "Contract", *(f"[page {n}: no text, a picture]" for n in range(2, 6)),
        "[page 6: no text, a picture given with offset 7]", "[page 7]", "Signed",
        "[page 8: no text, a picture given with offset 10]"]
    assert _colours(files.taken(str(path), 7)[1]) == [4, 5] and _colours(files.taken(str(path), 8)[1]) == [5]


@pytest.mark.parametrize("name", ["photo.png", "photo.tiff"])
def test_a_picture_file_that_is_a_program_is_not_run(name, tmp_path: Path, monkeypatch):
    ran = []
    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", lambda *args: ran.append(args) or Image.new("RGB", (40, 40)).im)
    path = tmp_path / name
    path.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 40 40\n%%EndComments\nshowpage\n%%EOF\n")
    assert files.picture(str(path)) is None and ran == []
    Image.new("RGB", (40, 40), "teal").save(path)
    assert re.search(r"is a picture: (PNG|TIFF), 40 x 40", files.picture(str(path))[0])


def test_a_pdf_of_pictures_that_cannot_be_drawn_says_it_holds_no_text(tmp_path: Path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf(["", ""]))
    text = files.read(str(path))
    assert text.startswith("scan.pdf is a PDF of 2 pages with no text in it") and "open with show true" in text


def test_a_damaged_pdf_is_said_to_be_so(tmp_path: Path):
    path = tmp_path / "发票.pdf"
    path.write_bytes(b"%PDF-1.4\n%\xe5\x8f\x91\xe7\xa5\xa8\n")
    assert files.read(str(path)).startswith("发票.pdf could not be read as a PDF")
