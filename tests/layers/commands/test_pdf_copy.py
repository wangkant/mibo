"""“Save as PDF” on a deck or a Word document the reply gave (panels/pdfcopy.py): the installed browser prints what the
panel draws, each page or slide on one of its own size, its words as text and none of them lost. It comes only from the
app's own page and goes only where the person chose. A file the panel does not draw whole or as it is, and a computer with
no browser to print it, are named as the reason."""
from __future__ import annotations

import io
import itertools
import re
from types import SimpleNamespace

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pypdf import PdfReader

from mibo.app import welcome
from mibo.panels import pdfcopy
from mibo.shell import library, office
from mibo.web import installed_browser

TOKEN = "test-local-capability"
HEADERS = {welcome.TOKEN_HEADER: TOKEN}
OWN = {**HEADERS, "X-Mibo-Window": "own"}
REPORT = ("---\nprimary: #1F4E79\npaper: a4\n---\n# Sales 2026\n\n## By shop\n\n| Shop | Sold |\n|---|---:|\n"
          + "".join(f"| Shop {n} | {n * 7} |\n" for n in range(1, 91)) + "\nThe end of it.\n")
DECK = "# Launch plan\nSpring 2027\n\n# Three numbers\n<!-- layout: stats -->\n- 180: visitors a day\n- 45%: return\n"


@pytest.fixture
def workspace(tmp_path):
    value = welcome.Workspace(tmp_path / "home")
    yield value
    value.close()


@pytest.fixture
def saves(tmp_path):
    return {"asked": [], "target": str(tmp_path / "chosen.pdf")}


@pytest.fixture
def press(workspace, saves, tmp_path):
    """The press on the one file, `name` holding `data`, that a turn of its own gave."""
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)

    def pick_save(name: str) -> str:
        saves["asked"].append(name)
        return saves["target"]

    app.state.window = SimpleNamespace(is_own_page=lambda key: key == "own", pick_save=pick_save)
    client, turns = TestClient(app, base_url="http://127.0.0.1"), itertools.count(1)

    def pressed(name: str, data: bytes, headers=OWN):
        path = tmp_path / "work" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        turn = f"t{next(turns)}"
        library.keep(workspace.home, "c1", turn, str(path), False)
        # The cards under the reply are listed before one can be pressed.
        assert client.get(f"/api/shell/made/list?turn={turn}", headers=HEADERS).status_code == 200
        return client.post("/api/shell/made/pdf", headers=headers, json={"turn": turn, "n": 0})
    return pressed


@pytest.mark.browser
@pytest.mark.slow
def test_a_document_and_a_deck_become_pdfs_of_their_own_pages_with_every_word(press, saves, tmp_path):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    assert press("Sales.docx", office.make(".docx", REPORT)).json() == {"saved": True}
    assert saves["asked"] == ["Sales.pdf"]
    pdf = PdfReader(tmp_path / "chosen.pdf")
    sizes = {(round(float(page.mediabox.width)), round(float(page.mediabox.height))) for page in pdf.pages}
    assert sizes == {(595, 842)} and len(pdf.pages) == 3
    pages = [page.extract_text() for page in pdf.pages]
    words = " ".join(" ".join(pages).split())
    assert all(f"Shop {n} {n * 7}" in words for n in range(1, 91)) and "The end of it." in pages[-1]
    # The header stands over the table's part on every page, and each page has its number.
    assert all("Shop" in page and "Sold" in page for page in pages)
    assert [page.split()[-1] == str(n) or str(n) in page.split() for n, page in enumerate(pages, 1)] == [True] * 3

    assert press("Plan.pptx", office.make(".pptx", DECK)).json() == {"saved": True}
    pdf = PdfReader(tmp_path / "chosen.pdf")
    assert [(round(float(page.mediabox.width)), round(float(page.mediabox.height))) for page in pdf.pages] == [(960, 540)] * 2
    # The slide's own ground, 1280 by 720, starts at the page's edge.
    assert re.findall(rb"(\S+) \S+ 1280 720 re", pdf.pages[0].get_contents().get_data())[0] == b"0"
    assert "Launch plan" in pdf.pages[0].extract_text() and "visitors a day" in " ".join(pdf.pages[1].extract_text().split())


def test_it_comes_from_the_apps_own_page_and_goes_where_the_person_chose(press, saves, tmp_path, monkeypatch):
    async def standin(home, kind, view):
        return b"%PDF-1.7 " + kind.encode()
    monkeypatch.setattr(pdfcopy, "_print", standin)
    data = office.make(".docx", REPORT)
    refused = press("Sales.docx", data, HEADERS)
    assert refused.status_code == 403 and refused.json() == {"error": "local_only"} and saves["asked"] == []
    chosen, saves["target"] = saves["target"], ""
    assert press("Sales.docx", data).json() == {"saved": False}
    assert not (tmp_path / "chosen.pdf").exists()
    saves["target"] = chosen
    assert press("Sales.docx", data).json() == {"saved": True}
    assert (tmp_path / "chosen.pdf").read_bytes() == b"%PDF-1.7 pages"
    # A folder that is not there: said as not finished, never as saved.
    saves["target"] = str(tmp_path / "none" / "chosen.pdf")
    assert press("Sales.docx", data).json() == {"error": "generic"}


def _saved(document) -> bytes:
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _document(xml: str) -> bytes:
    document = Document()
    document.add_paragraph("Text ")._p.append(parse_xml(xml))
    return _saved(document)


def _sideways() -> bytes:
    """A document whose second section lies on its side."""
    document = Document()
    document.add_paragraph("Text")
    wide = document.add_section()
    wide.page_width, wide.page_height = wide.page_height, wide.page_width
    return _saved(document)


def _form() -> bytes:
    """A table whose cell holds its words in a content control, as Word's invoice templates do."""
    document = Document()
    document.add_table(1, 1).cell(0, 0)._tc.append(parse_xml(
        f'<w:sdt {nsdecls("w")}><w:sdtContent><w:p><w:r><w:t>Invoice 17</w:t></w:r></w:p></w:sdtContent></w:sdt>'))
    return _saved(document)


def _deck(fill) -> bytes:
    deck = Presentation()
    fill(deck.slides.add_slide(deck.slide_layouts[6]).shapes)
    return _saved(deck)


def _chart(labels: bool):
    """A chart; with no `labels` its values can be read off its axis alone."""
    def fill(shapes) -> None:
        numbers = CategoryChartData()
        numbers.categories = ["May", "June"]
        numbers.add_series("Sold", (120, 90))
        chart = shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 5000000, 4000000, numbers).chart
        chart.has_title, chart.plots[0].has_data_labels = False, labels
    return fill


def _vector(shapes) -> None:
    """A picture of a kind the panel cannot draw, such as an EMF."""
    small = io.BytesIO()
    Image.new("RGB", (8, 8)).save(small, "PNG")
    picture = shapes.add_picture(small, 0, 0)
    picture.part.related_part(picture._element.blip_rId)._blob = b"\x01\x00\x00\x00" + bytes(100)


@pytest.mark.parametrize("name, data", [
    ("note.docx", _document(f'<w:r {nsdecls("w")}><w:footnoteReference w:id="2"/></w:r>')),
    ("box.docx", _document(f'<w:r {nsdecls("w")}><w:pict/></w:r>')),
    ("notes.docx", _document(f'<w:r {nsdecls("w")}><w:rPr><w:vanish/></w:rPr><w:t>For us only</w:t></w:r>')),
    ("plan.docx", _sideways()),
    ("invoice.docx", _form()),
    ("film.pptx", _deck(lambda shapes: shapes.add_movie(io.BytesIO(b"film"), 0, 0, 900000, 900000, mime_type="video/mp4"))),
    ("logo.pptx", _deck(_vector)),
    ("sums.xlsx", office.make(".xlsx", "# May\n| a |\n|---|\n| 1 |\n")),
], ids=["footnote", "text-box", "hidden-text", "two-page-sizes", "content-control", "film", "vector-picture",
        "workbook"])
def test_a_file_the_panel_does_not_draw_whole_is_left_to_its_program(press, saves, name, data):
    answer = press(name, data)
    assert answer.status_code == 400 and answer.json() == {"error": "pdf_parts"} and saves["asked"] == []


@pytest.mark.parametrize("fill", [lambda shapes: shapes.add_shape(MSO_SHAPE.STAR_5_POINT, 0, 0, 900000, 900000), _chart(False), _chart(True)],
                         ids=["free-shape", "chart-with-an-axis", "chart-with-labels"])
def test_a_free_shape_and_a_chart_are_drawn_whole(press, monkeypatch, fill):
    async def standin(home, kind, view):
        return b"%PDF-1.7"
    monkeypatch.setattr(pdfcopy, "_print", standin)
    assert press("sales.pptx", _deck(fill)).json() == {"saved": True}


def test_a_computer_with_no_browser_is_told_what_it_needs(press, monkeypatch, tmp_path):
    monkeypatch.setattr(installed_browser, "find_browser", lambda: None)
    answer = press("Sales.docx", office.make(".docx", REPORT))
    assert answer.json() == {"error": "pdf_browser"} and not (tmp_path / "chosen.pdf").exists()
