"""A listing and a search answer in bounded time and say how to narrow them: a listing spends about two seconds on its
subfolders' totals, names the rest with no size and says in its head that it did, a search stops after twenty seconds and never opens a file kept
online only (which OneDrive would download). A long document read in parts is extracted once, and a text file past
10 MB is cut at a whole line, so valid UTF-8 is never shown as another encoding."""
from __future__ import annotations

import builtins
import os
import time

import pytest

from mibo.shell import files, office
from mibo.shell.grants import Grants


@pytest.fixture
def places(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return Grants(home / "runtime" / "desktop", home).places


@pytest.fixture
def clock(monkeypatch):
    """The time a listing and a search go by, moved on by adding to clock[0]."""
    real, moved = time.monotonic, [0.0]
    monkeypatch.setattr(files.time, "monotonic", lambda: real() + moved[0])
    return moved


# ---------------------------------------------------------------- a listing

def test_a_folder_reached_after_the_time_for_totals_is_listed_with_no_size_and_no_false_count(tmp_path, places,
                                                                                             clock, monkeypatch):
    folder = tmp_path / "work"
    for name in ("first", "second"):
        (folder / name).mkdir(parents=True)
        (folder / name / "in.txt").write_text("x" * 10, encoding="utf-8")
    (folder / "top.txt").write_text("top", encoding="utf-8")
    counted, total = [], files._folder_total

    def slow(path, *rest):
        counted.append(os.path.basename(path))
        try:
            return total(path, *rest)
        finally:
            clock[0] += files.TOTALS_S + 1

    monkeypatch.setattr(files, "_folder_total", slow)
    out = files.listing(str(folder), places)
    head, first, second, top = out.split("\n")
    assert head == (f"{folder}: 1 files (3 B), 2 folders or links, sorted by name; totals stopped early: "
                    "1 folders not sized")
    assert first.endswith("     10 B  first  [folder, 1 files]")
    # Named, but not walked: no size and no count, rather than "0 B" and "at least 0 files".
    assert counted == ["first"] and second.endswith("  second  [folder, size not counted]") and " B " not in second
    assert "at least" not in out and top.endswith("top.txt")
    # Sorted by size it is first: what was not counted is not known to be the smallest.
    by_size = files.listing(str(folder), places, sort="size")
    assert by_size.split("\n")[0].endswith("sorted by size; totals stopped early: 1 folders not sized")
    assert [line[29:].split("  [")[0] for line in by_size.split("\n")[1:]] == ["second", "first", "top.txt"]


def test_a_listing_whose_totals_all_fit_the_time_says_nothing_of_them(tmp_path, places):
    folder = tmp_path / "work"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "in.txt").write_text("x", encoding="utf-8")
    assert files.listing(str(folder), places).split("\n")[0] == f"{folder}: 0 files (0 B), 1 folders or links, " \
                                                                "sorted by name"


def test_a_folder_whose_total_ran_out_of_time_says_at_least(tmp_path, places, clock, monkeypatch):
    folder = tmp_path / "work"
    (folder / "deep" / "deeper").mkdir(parents=True)
    (folder / "deep" / "a.txt").write_text("x", encoding="utf-8")
    (folder / "deep" / "deeper" / "b.txt").write_text("x", encoding="utf-8")
    scandir = os.scandir

    def slow(path):
        # The time passes while the first folder inside is read.
        if os.path.basename(path) == "deep":
            clock[0] += files.TOTALS_S + 1
        return scandir(path)

    monkeypatch.setattr(files.os, "scandir", slow)
    head, deep = files.listing(str(folder), places).split("\n")
    assert deep.endswith("deep  [folder, at least 1 files]")
    assert head.endswith("sorted by name; totals stopped early: 1 folders sized only in part")


def test_a_listing_cut_at_its_rows_says_how_to_narrow_it(tmp_path, places):
    folder = tmp_path / "many"
    folder.mkdir()
    for n in range(files.LIST_ROWS + 1):
        (folder / f"f{n:04d}.txt").write_bytes(b"")
    out = files.listing(str(folder), places)
    assert out.endswith("\n[1 more not shown: narrow with pattern, or list a subfolder]")


# ---------------------------------------------------------------- a search

def test_a_file_kept_online_only_is_matched_by_its_name_and_never_opened(tmp_path, places, monkeypatch):
    folder = tmp_path / "onedrive"
    folder.mkdir()
    away = folder / "needle report.txt"
    away.write_text("the needle is in here\n", encoding="utf-8")
    (folder / "here.txt").write_text("a needle on this computer\n", encoding="utf-8")
    monkeypatch.setattr(files, "online_only", lambda stat: stat.st_size == away.stat().st_size)
    opened = builtins.open

    def guarded(path, *args, **kwargs):
        assert os.path.basename(str(path)) != away.name, "an online-only file was opened"
        return opened(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    out = files.search(str(folder), "needle", places)
    assert out.split("\n") == [
        f"Searched 1 files under {folder} (1 online-only files by name only) for 'needle': 2 files hold it",
        "here.txt:1: a needle on this computer", "needle report.txt: (the name holds it)"]


def test_a_search_that_found_nothing_beside_an_online_only_file_still_reads_as_nothing_found(tmp_path, places,
                                                                                            monkeypatch):
    folder = tmp_path / "onedrive"
    folder.mkdir()
    (folder / "report.txt").write_text("the needle is in here\n", encoding="utf-8")
    monkeypatch.setattr(files, "online_only", lambda stat: True)
    out = files.search(str(folder), "needle", places)
    assert out == f"Searched 0 files under {folder} (1 online-only files by name only) for 'needle': 0 files hold it"
    # So the person's MCP servers are still offered after it (tool._elsewhere).
    assert files.nothing(out)


def test_the_marks_a_system_gives_a_cloud_placeholder_are_what_online_only_reads(tmp_path):
    here = tmp_path / "here.txt"
    here.write_text("x", encoding="utf-8")
    assert not files.online_only(os.stat(here))
    for mark, away in ((0x1000, True), (0x400000, True), (0x20, False), (0x200, False)):
        assert files.online_only(type("Stat", (), {"st_file_attributes": mark})()) is away
    # On a Mac iCloud's mark is a file flag (SF_DATALESS); beside it, one that only hides a file.
    for flags, away in ((0x40000000, True), (0x40000020, True), (0x8000, False)):
        assert files.online_only(type("Stat", (), {"st_flags": flags})()) is away
    # On Linux a stat carries no such marks.
    assert not files.online_only(type("Stat", (), {})())


def test_a_search_past_its_time_stops_and_says_how_to_narrow_it(tmp_path, places, clock, monkeypatch):
    folder = tmp_path / "big"
    folder.mkdir()
    for name in ("a.txt", "b.txt", "c.txt"):
        (folder / name).write_text("needle\n", encoding="utf-8")
    decode = files.decode

    def slow(data):
        clock[0] += files.SEARCH_S + 1
        return decode(data)

    monkeypatch.setattr(files, "decode", slow)
    out = files.search(str(folder), "needle", places)
    assert out.split("\n") == [f"Searched 1 files under {folder} for 'needle': 1 files hold it", "a.txt:1: needle",
                               "[stopped after 20 s: narrow with path or pattern]"]
    # It did not look everywhere, so it does not read as nothing found.
    monkeypatch.setattr(files, "decode", decode)
    clock[0] = 0.0
    (folder / "a.txt").write_text("hay\n", encoding="utf-8")
    monkeypatch.setattr(files, "decode", slow)
    assert not files.nothing(files.search(str(folder), "nowhere", places))


def test_a_search_cut_at_its_rows_says_how_to_narrow_it(tmp_path, places):
    folder = tmp_path / "hits"
    folder.mkdir()
    (folder / "all.txt").write_text("needle\n" * (files.SEARCH_ROWS + 5), encoding="utf-8")
    assert files.search(str(folder), "needle", places).endswith("\n[5 more lines not shown: narrow with path or pattern]")


# ---------------------------------------------------------------- a long document, a large text file

def test_a_document_read_in_parts_is_extracted_once_and_again_after_it_changes(tmp_path, monkeypatch):
    report = tmp_path / "report.docx"
    report.write_bytes(office.make(".docx", "# Report\n\nfirst line\n\nsecond line\n", {}))
    whole = files.read(str(report))
    extracted, lines = [], files.document_lines

    def counted(path, data=None):
        extracted.append(os.path.basename(path))
        return lines(path, data)

    monkeypatch.setattr(files, "document_lines", counted)
    fresh = tmp_path / "fresh.docx"
    fresh.write_bytes(report.read_bytes())
    first, second = files.read(str(fresh), limit=1), files.read(str(fresh), offset=2)
    assert extracted == ["fresh.docx"]
    # What the parts show is what one read of the whole shows.
    body = [line for part in (first, second) for line in part.split("\n")[1:] if "\t" in line]
    assert body == [line for line in whole.split("\n")[1:] if "\t" in line] and len(body) >= 3
    # Written again, it is read as it now is.
    fresh.write_bytes(office.make(".docx", "# Report\n\nfirst line\n\nanother second line\n", {}))
    assert "another second line" in files.read(str(fresh)) and extracted == ["fresh.docx", "fresh.docx"]
    assert "another second line" in files.read(str(fresh), offset=2) and len(extracted) == 2


def test_only_the_last_few_documents_and_none_too_long_are_kept(tmp_path, monkeypatch):
    made = office.make(".docx", "words\n", {})
    for n in range(files.DOCS_KEPT + 2):
        (tmp_path / f"d{n}.docx").write_bytes(made)
        files.read(str(tmp_path / f"d{n}.docx"))
    assert len(files._DOCS) == files.DOCS_KEPT
    assert not any(key[0].endswith("d0.docx") for key in files._DOCS)
    monkeypatch.setattr(files, "DOC_KEPT_CHARS", 3)
    (tmp_path / "long.docx").write_bytes(made)
    assert "words" in files.read(str(tmp_path / "long.docx"))
    assert not any(key[0].endswith("long.docx") for key in files._DOCS)


def test_a_pdf_that_cannot_be_read_is_asked_again_each_time(tmp_path, monkeypatch):
    # Only a document's lines are kept; a sentence saying why there are none is not.
    asked = []
    monkeypatch.setattr(files, "pdf_lines", lambda path: asked.append(path) or "It could not be read as a PDF.")
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 no more")
    assert files.read(str(broken)) == files.read(str(broken)) == "It could not be read as a PDF."
    assert len(asked) == 2


def test_utf8_text_past_the_size_read_whole_is_cut_at_a_line_and_stays_utf8(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "TEXT_MAX", 1003)
    line = "汉字汉字\n".encode()
    log = tmp_path / "log.txt"
    log.write_bytes(line * 200)
    # The cut by bytes alone lands inside a character, which is what used to read the whole as the ANSI code page.
    with pytest.raises(UnicodeDecodeError):
        (line * 200)[:1003].decode("utf-8")
    out = files.read(str(log))
    head, *body = out.split("\n")
    assert head == f"{log} (2.5 KB, utf-8, first 10 MB only; lines 1-77 of 77)"
    assert body == [f"{n:>5}\t汉字汉字" for n in range(1, 78)] and "�" not in out
    # One line longer than that with no end is cut where it was before.
    long = tmp_path / "long.txt"
    long.write_bytes(b"x" * 3000)
    assert files.read(str(long)).split("\n")[1] == "    1\t" + "x" * 1003


def test_utf16_text_past_the_size_read_whole_is_cut_between_characters_as_it_was(tmp_path, monkeypatch):
    # Its line end is two bytes, so a cut after the first of them would leave half a character at the end.
    monkeypatch.setattr(files, "TEXT_MAX", 1002)
    log = tmp_path / "log.txt"
    log.write_bytes(b"\xff\xfe" + "汉字\n".encode("utf-16-le") * 400)
    out = files.read(str(log))
    head, *body = out.split("\n")
    assert head == f"{log} (2.3 KB, utf-16, first 10 MB only; lines 1-167 of 167)"
    assert body == [f"{n:>5}\t汉字" for n in range(1, 168)] and "�" not in out
