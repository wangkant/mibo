"""read_file, list_files and search_files given what a model commonly gives them: a folder to read_file is listed, a
file to list_files is listed alone and none of its text given, a file to search_files is searched alone, as
read_file shows its text, and says so when it cannot be searched, and a pattern
written as a coding agent's Glob takes one ("**/*.md", "sub/*.txt", "*.jpg;*.png") finds what it names. None of them
answers that nothing is there when something is."""
from __future__ import annotations

import os
import time

import pytest
from harness.model import call, say

from mibo.shell import filejob, files
from mibo.shell.grants import Grants


@pytest.fixture
def folder(app, tmp_path):
    """A folder granted to change in: notes.txt, two pictures, and sub with a.md, b.txt and deeper/c.md."""
    place = tmp_path / "work"
    (place / "sub" / "deeper").mkdir(parents=True)
    (place / "notes.txt").write_text("one\ntwo needle\nthree\n", encoding="utf-8")
    (place / "other.txt").write_text("a needle here too\n", encoding="utf-8")
    (place / "shot.jpg").write_bytes(b"not a picture")
    (place / "scan.png").write_bytes(b"not a picture")
    (place / "sub" / "a.md").write_text("# a\nneedle in a\n", encoding="utf-8")
    (place / "sub" / "b.txt").write_text("b\n", encoding="utf-8")
    (place / "sub" / "deeper" / "c.md").write_text("needle in c\n", encoding="utf-8")
    (place / "sub" / "notes.txt").write_text("a needle below\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    return place


def _results(done) -> list[str]:
    return [done.result_of(c["id"]) for c in done.calls()]


def _done(app, op: str, base, **args) -> tuple[dict, str]:
    # The job as the gate is given it, and what came of it.
    grants = Grants(app.home / "runtime" / "desktop", app.home)
    job = filejob.prepare(op, args, str(base), grants)
    return job, filejob.perform(job, grants, app.home)


def _names(out: str) -> set[str]:
    # The names a listing shows, as written from the folder listed: after its date and its size, before its kind.
    return {line[29:].split("  [")[0] for line in out.split("\n")[1:] if line[:4].isdigit()}


# ---------------------------------------------------------------- the other kind of path

def test_read_file_on_a_folder_gives_its_listing_and_not_a_correction(turn, folder):
    done = turn("What is in work?", call("read_file", path=str(folder)), say("Notes."))  # copy: voice
    [listed] = _results(done)
    assert f"{folder}: 4 files (" in listed and "notes.txt" in listed and "sub  [folder, 4 files]" in listed
    assert "is a folder, not a file" not in listed


def test_list_files_on_a_file_gives_its_row_as_its_folder_lists_it_and_none_of_its_text(app, turn, folder):
    notes = folder / "notes.txt"
    # A path written inside the file is not thereby found by a tool (the upload floor trusts what a listing says).
    notes.write_text(f"one\ntwo needle\n{folder / 'sub' / 'b.txt'}\n", encoding="utf-8")
    done = turn("What is notes.txt?", call("list_files", path="notes.txt", folder=str(folder)),  # copy: voice
                say("A file."))
    [listed] = _results(done)
    lines = listed.split("\n")
    at = lines.index(f"{notes} is a file, not a folder (read_file reads it). As {folder} lists it:")
    places = Grants(app.home / "runtime" / "desktop", app.home).places
    [in_folder] = [line for line in files.listing(str(folder), places).split("\n") if line.endswith("  notes.txt")]
    assert lines[at + 1] == in_folder and _names(listed) == {"notes.txt"}
    assert "needle" not in listed and "b.txt" not in listed


def test_list_files_on_a_file_opens_nothing(app, folder, monkeypatch):
    opened = open

    def guarded(path, *args, **kwargs):
        assert os.path.basename(str(path)) != "notes.txt", "the file listed was opened"
        return opened(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", guarded)
    _, out = _done(app, "list", folder, path="notes.txt")
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(folder / "notes.txt")))
    assert out.split("\n")[1] == f"{stamp}  {files.size(os.path.getsize(folder / 'notes.txt')):>9}  notes.txt"


def test_search_files_on_a_file_searches_that_file_alone_and_does_not_say_nothing_is_there(turn, folder):
    done = turn("Where is the needle?", call("search_files", text="needle", path=str(folder / "notes.txt")),  # copy: voice
                say("Line 2."))
    [found] = _results(done)
    assert f"Searched 1 files under {folder} for 'needle': 1 files hold it" in found
    assert "notes.txt:2: two needle" in found
    # Neither the file beside it nor the one of its name in a folder below is opened.
    assert "other.txt" not in found and "below" not in found
    assert "There is no folder" not in found and "Nothing by that name was found on this computer" not in found


def test_search_files_on_a_pdf_searches_the_text_read_file_shows(app, folder, monkeypatch):
    (folder / "paper.pdf").write_bytes(b"%PDF-1.4 stand-in")
    asked = []
    monkeypatch.setattr(files, "pdf_lines", lambda path: asked.append(path) or ["[page 1]", "hay", "a needle here"])
    assert "a needle here" in files.read(str(folder / "paper.pdf"))
    _, out = _done(app, "search", folder, path="paper.pdf", text="needle")
    assert out.split("\n") == [f"Searched 1 files under {folder} for 'needle': 1 files hold it",
                               "paper.pdf:3: a needle here"]
    # The text the read took is the text searched: extracted once.
    assert len(asked) == 1


def test_search_files_on_a_file_it_cannot_search_says_so_and_not_that_nothing_holds_the_text(app, folder,
                                                                                            monkeypatch):
    def searched(name: str) -> str:
        out = _done(app, "search", folder, path=name, text="needle")[1]
        assert not files.nothing(out) and "0 files hold it" not in out
        assert out.startswith(f"{folder / name} was not searched for 'needle': ")
        return out[len(f"{folder / name} was not searched for 'needle': "):]

    (folder / "scan.pdf").write_bytes(b"%PDF-1.4 stand-in")
    monkeypatch.setattr(files, "pdf_lines", lambda path: "scan.pdf is a PDF with no text in it.")
    assert searched("scan.pdf") == "its text could not be read. scan.pdf is a PDF with no text in it."
    (folder / "shot.jpg").write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" * 20)
    assert searched("shot.jpg") == "it is not text (a image/jpeg), so only its name was looked at."
    monkeypatch.setattr(files, "TEXT_MAX", 10)
    assert searched("notes.txt") == (f"it is {files.size(os.path.getsize(folder / 'notes.txt'))}, larger than the "
                                     "10 MB searched as text; only its name was looked at.")
    # Its name is still matched.
    (folder / "needle log.txt").write_text("x" * 40, encoding="utf-8")
    assert searched("needle log.txt").split("\n")[1:] == ["needle log.txt: (the name holds it)"]


def test_search_files_on_a_file_kept_online_only_says_it_was_not_opened(app, folder, monkeypatch):
    monkeypatch.setattr(files, "_online_only", lambda stat: True)
    opened = open

    def guarded(path, *args, **kwargs):
        assert os.path.basename(str(path)) != "notes.txt", "an online-only file was opened"
        return opened(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", guarded)
    _, out = _done(app, "search", folder, path="notes.txt", text="needle")
    assert out == (f"{folder / 'notes.txt'} was not searched for 'needle': it is kept online only, not on this "
                   "computer, so only its name was looked at.")
    assert not files.nothing(out)


def test_search_files_on_a_file_with_a_comma_in_its_name_still_searches_only_it(app, folder):
    (folder / "a,other.txt").write_text("needle with a comma\n", encoding="utf-8")
    _, out = _done(app, "search", folder, path="a,other.txt", text="needle")
    assert out.split("\n")[1:] == ["a,other.txt:1: needle with a comma"]


# ---------------------------------------------------------------- patterns as Glob takes them

def test_a_double_star_pattern_lists_the_matching_files_in_every_folder_inside(turn, folder):
    done = turn("Which Markdown files are there?", call("list_files", path=str(folder), pattern="**/*.md"),  # copy: voice
                say("Two."))
    [listed] = _results(done)
    assert f"{folder}: 2 files (" in listed and "matching *.md, everything inside" in listed
    assert _names(listed) == {os.path.join("sub", "a.md"), os.path.join("sub", "deeper", "c.md")}
    assert not files.nothing(listed) and "Nothing by that name was found on this computer" not in listed


def test_a_pattern_naming_a_folder_lists_that_folder_alone(app, folder):
    job, listed = _done(app, "list", folder, pattern="sub/*.txt")
    # The folder the gate judges is the one listed, and nothing below it is asked for.
    assert job["path"] == job["folder"] == str(folder / "sub") and job["recursive"] is False
    assert _names(listed) == {"b.txt", "notes.txt"}
    job, listed = _done(app, "list", folder, pattern="sub\\**\\*.md")
    assert job["path"] == str(folder / "sub") and job["recursive"] is True
    assert _names(listed) == {"a.md", os.path.join("deeper", "c.md")}


def test_several_patterns_in_one_list_every_kind_named(app, folder):
    _, listed = _done(app, "list", folder, pattern="*.jpg;*.png")
    assert _names(listed) == {"shot.jpg", "scan.png"}
    _, listed = _done(app, "list", folder, pattern="*.jpg, *.md")
    assert _names(listed) == {"shot.jpg"}
    job, listed = _done(app, "list", folder, pattern="**/*.md;**/*.png")
    assert job["path"] == str(folder) and job["recursive"] is True
    assert _names(listed) == {os.path.join("sub", "a.md"), os.path.join("sub", "deeper", "c.md"), "scan.png"}


def test_a_plain_name_pattern_is_matched_as_it_always_was(app, folder):
    job, listed = _done(app, "list", folder, pattern="*.TXT")
    assert job["path"] == str(folder) and job["pattern"] == "*.TXT" and job["recursive"] is False
    assert _names(listed) == {"notes.txt", "other.txt"}
    # A name with a comma in it is still found by its whole name.
    (folder / "plan, final.txt").write_text("x\n", encoding="utf-8")
    assert _names(_done(app, "list", folder, pattern="plan, final.txt")[1]) == {"plan, final.txt"}


def test_a_pattern_with_a_full_path_lists_that_place_and_is_judged_as_it(app, folder, tmp_path):
    job, listed = _done(app, "list", tmp_path, pattern=str(folder / "sub" / "*.md"))
    assert job["path"] == str(folder / "sub") and _names(listed) == {"a.md"}
    # A folder above the one named is the path the gate is given, never one it was not shown.
    job = filejob.prepare("list", {"path": str(folder / "sub"), "pattern": "../*.txt"}, str(folder),
                          Grants(app.home / "runtime" / "desktop", app.home))
    assert job["path"] == job["folder"] == str(folder)
    assert [act.paths for act in files.acts(job, str(folder))] == [[str(folder)]]


def test_search_files_with_a_double_star_pattern_searches_the_files_it_names(turn, folder):
    done = turn("Which Markdown files mention the needle?",  # copy: voice
                call("search_files", text="needle", path=str(folder), pattern="**/*.md"), say("Two."))
    [found] = _results(done)
    assert f"Searched 2 files under {folder} for 'needle': 2 files hold it" in found
    assert os.path.join("sub", "a.md") + ":2: needle in a" in found and "notes.txt" not in found
    assert "Nothing by that name was found on this computer" not in found


def test_a_pattern_of_slashes_alone_names_nothing_and_lists_the_folder_as_it_is(app, folder):
    job, listed = _done(app, "list", folder, pattern="/")
    assert job["path"] == str(folder) and job["pattern"] == "" and job["recursive"] is False
    assert _names(listed) == {"notes.txt", "other.txt", "shot.jpg", "scan.png", "sub"}
