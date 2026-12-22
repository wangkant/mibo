"""A folder searched for words reads the PDFs and the Office files in it too, the PDFs after the rest, and names what it
could not read, by which its answer is no longer one that found nothing."""
from __future__ import annotations

import time

import pytest
from harness.folders import granted
from harness.model import call, say
from openpyxl import Workbook

from mibo.shell import files, office, panel
from mibo.shell import tool as shell_tool
from mibo.shell.grants import Grants


@pytest.fixture
def places(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return Grants(home / "runtime" / "desktop", home).places


def _pdf(words: str, pages: int = 1) -> bytes:
    """A PDF whose every page carries `words`; none for a page with no text, as a scan's is."""
    stream = f"BT /F1 12 Tf 72 720 Td ({words}) Tj ET" if words else ""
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


@pytest.fixture
def contracts(tmp_path):
    folder = tmp_path / "contracts"
    folder.mkdir()
    (folder / "a lease.pdf").write_bytes(_pdf("Rental agreement with Globex about the flat"))
    (folder / "loan.docx").write_bytes(office.make(".docx", "# Loan\n\nBetween Globex and them\n"))
    (folder / "notes.txt").write_text("ask Globex\n", encoding="utf-8")
    return folder


def test_the_pdfs_of_a_folder_are_read_too_and_after_the_rest(contracts, places):
    out = files.search(str(contracts), "globex", places)
    assert out.split("\n") == [
        f"Searched 3 files under {contracts} for 'globex': 3 files hold it", "loan.docx:2: Between Globex and them",
        "notes.txt:1: ask Globex", "a lease.pdf:2: Rental agreement with Globex about the flat"]
    assert files.nothing(files.search(str(contracts), "initech", places))


def test_what_was_not_read_is_named_and_the_answer_is_not_that_nothing_holds_it(contracts, places, monkeypatch):
    (contracts / "scan.pdf").write_bytes(_pdf(""))
    (contracts / "broken.pdf").write_bytes(b"%PDF-1.4\nnothing more")
    (contracts / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x00")
    out = files.search(str(contracts), "initech", places)
    assert out == (f"Searched 3 files under {contracts} for 'initech': 0 files hold it; looked at by name only: 2 PDFs "
                   "with no text that can be read")
    assert not files.nothing(out)
    monkeypatch.setattr(files, "TEXT_MAX", 8)
    (contracts / "short.txt").write_text("hay\n", encoding="utf-8")
    # A long text or document is named, a picture as large holds no words to miss.
    assert files.search(str(contracts), "initech", places).endswith("by name only: 5 files over 10 MB")


def test_a_pdf_not_reached_in_time_is_counted_and_the_text_files_are_all_searched(contracts, places, monkeypatch):
    real, moved, read = time.monotonic, [0.0], files.pdf_lines
    monkeypatch.setattr(files.time, "monotonic", lambda: real() + moved[0])

    def slow(path):
        moved[0] += files.SEARCH_S + 1
        return read(path)
    monkeypatch.setattr(files, "pdf_lines", slow)
    (contracts / "b lease.pdf").write_bytes(_pdf("Globex again"))
    out = files.search(str(contracts), "globex", places)
    assert "a lease.pdf:2:" in out and "notes.txt:1:" in out and "b lease.pdf:" not in out
    assert "looked at by name only: 1 PDF not reached in 20 s (narrow with path or pattern)" in out


def test_a_pdf_read_only_in_part_does_not_make_a_search_that_found_nothing(contracts, places, monkeypatch):
    monkeypatch.setattr(files, "PDF_PAGES", 2)
    (contracts / "long.pdf").write_bytes(_pdf("Terms", pages=3))
    for only in ("", "long.pdf"):
        out = files.search(str(contracts), "initech", places, only=only)
        assert "0 files hold it; read to page 2 only: 1 PDF" in out and not files.nothing(out)


def test_the_apps_own_marks_in_a_documents_lines_are_not_its_words(contracts, places):
    book = Workbook()
    book.active.append([2, "=A1*2"])
    book.save(contracts / "sums.xlsx")
    for word in ("page", "Excel", "formula"):
        assert files.nothing(files.search(str(contracts), word, places)), word
    assert "sums.xlsx:2:" in files.search(str(contracts), "=a1*2", places)


def test_the_words_a_search_takes_from_a_download_are_outside_material_as_a_read_ones_are(app, turn, contracts, monkeypatch):
    granted(app, contracts)
    lease = str(contracts / "a lease.pdf")
    monkeypatch.setattr(panel, "came_in", lambda path: path == lease)
    seen = []
    real = shell_tool._changed
    monkeypatch.setattr(shell_tool, "_changed", lambda lookups, outcome, home: (
        seen.append(outcome.get("came_in")), real(lookups, outcome, home)))
    turn("Look there", call("search_files", path=str(contracts), text="lease"),
         call("search_files", path=str(contracts), text="Globex"), say("It names Globex."))
    # Found by its name, none of its words were read.
    assert seen == [[], [lease]]
