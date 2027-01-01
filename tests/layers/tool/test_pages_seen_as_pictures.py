"""read_file's pages, as Claude Code's Read takes a PDF's: the pages named, up to 20, are drawn as pictures with their text,
a PDF's by poppler's pdftoppm and a deck's, a document's or a workbook's as the app's panel draws them; without pdftoppm
the read says so, and a number past the last page, a range past 20 or pages of a text file come back to be fixed."""
from __future__ import annotations

import base64
import io
import shutil

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured
from PIL import Image

from mibo.shell import filejob, files, office
from mibo.shell.grants import Grants
from mibo.shell.office import look


def _pdf(pages: list[str]) -> bytes:
    """A PDF with a page of text for each of `pages`."""
    objects, kids = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"], []
    for words in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({words}) Tj ET"
        kids.append(f"{len(objects) + 1} 0 R")
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {len(objects) + 2} 0 R >>", f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 60), "teal").save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def report(tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(_pdf(["Cover of the report", "Revenue chart by quarter", "Costs table by region"]))
    return path


def _read(app, path, pages: str) -> tuple[dict, str]:
    grants = Grants(app.workspace.desktop, app.home)
    job = filejob.prepare("read", {"path": str(path), "pages": pages}, str(path.parent), grants)
    return job, filejob.perform(job, grants, app.home)


def test_chosen_pdf_pages_are_drawn_by_pdftoppm_with_their_text(app, report, monkeypatch):
    which, asked = shutil.which, []
    monkeypatch.setattr(files.shutil, "which", lambda name: "pdftoppm" if name == "pdftoppm" else which(name))
    monkeypatch.setattr(files, "_pdftoppm", lambda program, path, page: asked.append(page) or _jpeg())
    job, out = _read(app, report, "2-3")
    assert asked == [2, 3] and len(job["pictures"]) == 2
    assert "Revenue chart" in out and "Costs table" in out and "Cover" not in out and out.endswith(files.PAGES_DRAWN)
    # A page pdftoppm could not draw is named.
    monkeypatch.setattr(files, "_pdftoppm", lambda program, path, page: _jpeg() if page == 1 else None)
    job, out = _read(app, report, "1,3")
    assert len(job["pictures"]) == 1 and "[Not drawn: page 3]" in out
    # One past the last page is told how many there are.
    assert _read(app, report, "4")[1] == "report.pdf has 3 pages, slides or sheets: ask for numbers from 1 to 3."


def test_pages_past_the_text_read_of_a_long_pdf_are_still_drawn(app, report, monkeypatch):
    # Claude Code's Read takes pages for long PDFs; the text is read to PDF_PAGES only.
    which, asked = shutil.which, []
    monkeypatch.setattr(files, "PDF_PAGES", 2)
    monkeypatch.setattr(files.shutil, "which", lambda name: "pdftoppm" if name == "pdftoppm" else which(name))
    monkeypatch.setattr(files, "_pdftoppm", lambda program, path, page: asked.append(page) or _jpeg())
    job, out = _read(app, report, "3")
    assert asked == [3] and len(job["pictures"]) == 1 and "[1 more pages not read]" in out and "Revenue" not in out
    job, out = _read(app, report, "2-3")
    assert asked == [3, 2, 3] and "Revenue chart" in out and "[1 more pages not read]" in out
    assert _read(app, report, "4")[1] == "report.pdf has 3 pages, slides or sheets: ask for numbers from 1 to 3."


def test_without_pdftoppm_the_read_says_so_and_gives_the_text(app, report, monkeypatch):
    which = shutil.which
    monkeypatch.setattr(files.shutil, "which", lambda name: None if name == "pdftoppm" else which(name))
    job, out = _read(app, report, "2")
    assert "pictures" not in job and "Revenue chart" in out and "pdftoppm (poppler) is not installed" in out


@pytest.mark.parametrize(("name", "pages", "said"), [
    ("report.pdf", "1-30", "at most 20 pages"), ("report.pdf", "two", "such as 3, 1-5 or 2,4-6"),
    ("report.pdf", "0", "numbers from 1"), ("report.pdf", "5-2", "numbers from 1"), ("notes.txt", "1", "pages is for PDF")])
def test_pages_are_checked_before_anything_is_read(app, report, name, pages, said):
    (report.parent / "notes.txt").write_text("a\n", encoding="utf-8")
    with pytest.raises(ValueError, match=said):
        filejob.prepare("read", {"path": name, "pages": pages}, str(report.parent), Grants(app.workspace.desktop, app.home))


@pytest.fixture
def deck(app, tmp_path):
    folder = tmp_path / "decks"
    folder.mkdir()
    (folder / "plan.pptx").write_bytes(office.make(".pptx", "# One\n- alpha\n\n# Two\n- beta\n"))
    granted(app, folder)
    return folder / "plan.pptx"


def test_slides_asked_for_are_drawn_as_the_panel_draws_them_for_a_model_that_looks(app, turn, deck, monkeypatch):
    drawn = []

    async def draw(home, path, only=None):
        drawn.append(only)
        return [base64.b64encode(_jpeg()).decode()]
    monkeypatch.setattr(look, "pictures", draw)
    reading = call("read_file", path=str(deck), pages="2")
    done = turn("What is on slide 2?", reading, say("Beta."), cards="no")
    result = done.result_of(done.calls()[0]["id"])
    # Nobody can look at them: none are drawn.
    assert drawn == [] and files.PAGES_UNDRAWN.strip() in result
    measured(app, pictures="yes")
    done = turn("What is on slide 2?", reading, say("Beta."), cards="no")
    result = done.result_of(done.calls()[0]["id"])
    assert drawn == [[2]] and "beta" in result and "alpha" not in result
    assert files.PAGES_DRAWN.strip() in result and "You are shown it after these results." in result
