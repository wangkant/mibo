"""search_files and list_files as Claude Code's Grep and dsh's grep and glob work: words in any order, any of several or
a regular expression; the files alone or a count of their lines, and lines around each match; .git,
dependency folders and what a repository's .gitignore names passed over unless given as the path; and a list past its
rows kept whole in the spill folder, where read_file reads all of it."""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from pathlib import Path

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.engine import spill
from mibo.shell import filejob, files
from mibo.shell import tool as shell_tool
from mibo.shell.grants import Grants
from mibo.store.paths import spill_folder


@pytest.fixture
def places(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return Grants(home / "runtime" / "desktop", home).places


@pytest.fixture
def notes(tmp_path) -> Path:
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "a.txt").write_text("2024 budget draft\nbudget for 2023\nthe plan\n", encoding="utf-8")
    (folder / "b.txt").write_text("plan B\n", encoding="utf-8")
    return folder


def _rows(out: str) -> list[str]:
    return out.split("\n")[1:]


def test_words_match_in_any_order_any_of_them_as_written_or_as_a_pattern(notes, places):
    out = files.search(str(notes), "budget 2024", places)
    assert out.split("\n") == [f"Searched 2 files under {notes} for all of 'budget 2024', in any order: 1 files hold it",
                               "a.txt:1: 2024 budget draft"]
    assert _rows(files.search(str(notes), "2023 plan", places, how="any")) == [
        "a.txt:2: budget for 2023", "a.txt:3: the plan", "b.txt:1: plan B"]
    assert files.nothing(files.search(str(notes), "budget 2024", places, how="regex"))
    assert _rows(files.search(str(notes), r"20\d\d budget|plan b", places, how="regex")) == [
        "a.txt:1: 2024 budget draft", "b.txt:1: plan B"]
    # A name is matched the same way.
    assert _rows(files.search(str(notes), "txt b", places)) == ["b.txt: (the name holds it)"]
    # A pattern Python cannot read comes back before anything is looked at, for the model to fix.
    with pytest.raises(ValueError, match="not a regular expression"):
        filejob.prepare("search", {"path": str(notes), "text": "(draft", "match": "regex"}, str(notes),
                        Grants(notes / "desk", notes / "home"))


def test_files_alone_a_count_of_lines_and_lines_around_each(notes, places):
    assert _rows(files.search(str(notes), "plan budget", places, how="any", output="files")) == ["a.txt", "b.txt"]
    counted = files.search(str(notes), "plan budget", places, how="any", output="count")
    assert counted.split("\n")[0].endswith("2 files hold it, in 4 lines")
    assert _rows(counted) == ["a.txt: 3 lines", "b.txt: 1 line"]
    (notes / "long.txt").write_text("".join(f"line {n}\n" for n in range(1, 11)).replace("line 3\n", "hit\n")
                                    .replace("line 8\n", "hit\n").replace("line 9\n", "hit\n"), encoding="utf-8")
    assert _rows(files.search(str(notes), "hit", places, pattern="long.txt", around=1)) == [
        "long.txt-2- line 2", "long.txt:3: hit", "long.txt-4- line 4", "--",
        "long.txt-7- line 7", "long.txt:8: hit", "long.txt:9: hit", "long.txt-10- line 10"]


def test_a_pattern_that_backtracks_stops_with_the_search_and_leaves_the_app_running(notes, places, monkeypatch):
    # With Python's re, (a|a)+c on 28 a's backtracks for about 20 s holding the GIL; ripgrep's engine never does.
    (notes / "a.txt").write_text("a" * 28 + "\n", encoding="utf-8")
    monkeypatch.setattr(files, "SEARCH_S", 1)
    ticks, began = [], time.monotonic()
    ticker = threading.Thread(target=lambda: [ticks.append(time.sleep(0.05)) for _ in range(10)], daemon=True)
    ticker.start()
    out = files.search(str(notes), "(a|a)+c", places, pattern="a.txt", how="regex")
    ticker.join(5)
    assert time.monotonic() - began < 10 and len(ticks) == 10
    assert out.endswith("[stopped after 1 s: narrow with path or pattern]")


@pytest.fixture
def project(tmp_path) -> Path:
    """A Git repository with a dependency folder, a build folder and a log its .gitignore names, and its own source."""
    root = tmp_path / "project"
    for folder in (".git", "node_modules/lib", "build", "src"):
        (root / folder).mkdir(parents=True)
    (root / ".gitignore").write_text("build/\n*.log\n!keep.log\n", encoding="utf-8")
    for name in (".git/config", "node_modules/lib/index.js", "build/out.txt", "debug.log", "keep.log", "src/main.py"):
        (root / name).write_text("needle\n", encoding="utf-8")
    return root


def test_version_control_dependency_and_gitignored_places_are_passed_over_unless_given(project, places):
    out = files.search(str(project), "needle", places)
    assert out.split("\n")[0] == (
        f"Searched 3 files under {project} (passed over as version-control, dependency or gitignored: .git, build, "
        "node_modules, 1 gitignored file (give one as the path to look inside)) for 'needle': 2 files hold it")
    assert _rows(out) == ["keep.log:1: needle", os.path.join("src", "main.py") + ":1: needle"]
    listed = files.listing(str(project), places, recursive=True)
    assert "node_modules" not in listed.split("\n", 1)[1] and "main.py" in listed and "passed over" in listed
    # Listed one level, every folder is there to see.
    assert "node_modules" in files.listing(str(project), places)
    # Given as the path, an ignored folder is searched whole, a gitignored one too.
    assert _rows(files.search(str(project / "node_modules"), "needle", places))[0].endswith("index.js:1: needle")
    assert _rows(files.search(str(project / "build"), "needle", places)) == ["out.txt:1: needle"]
    # Outside a repository a .gitignore is only a file, as git and ripgrep take it.
    shutil.rmtree(project / ".git")
    assert "build" in "".join(_rows(files.search(str(project), "needle", places)))


def test_a_capped_listing_and_search_are_kept_whole_and_read_back(app, tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for n in range(files.LIST_ROWS + 5):
        (folder / f"f{n:04d}.txt").write_text("needle\n", encoding="utf-8")
    granted(app, folder)
    grants = Grants(app.workspace.desktop, app.home)
    for op, args, shown, more in (("list", {}, files.LIST_ROWS, "5 more not shown"),
                                  ("search", {"text": "needle"}, files.SEARCH_ROWS, f"{files.LIST_ROWS + 5 - files.SEARCH_ROWS} more lines not shown")):
        out = filejob.perform(filejob.prepare(op, {"path": str(folder), **args}, str(folder), grants), grants, app.home)
        assert len(_rows(out)) == shown + 1 and more in out
        kept = Path(re.search(r"The whole list is in the file (.+?): read it with read_file", out)[1])
        assert kept.parent == spill_folder(app.home)
        # Every row is in it, the last among them, and read_file reads it in parts.
        assert kept.read_text(encoding="utf-8").count("f0") == files.LIST_ROWS + 5
        assert f"f{files.LIST_ROWS + 4:04d}.txt" in files.read(str(kept), offset=files.LIST_ROWS)
    # Without a place to keep it, the answer says how to narrow it, as before.
    assert files.search(str(folder), "needle", grants.places).endswith("more lines not shown: narrow with path or pattern]")


def test_a_list_kept_whole_is_read_by_read_file_in_the_same_turn(app, turn, tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for n in range(files.LIST_ROWS + 1):
        (folder / f"f{n:04d}.txt").write_bytes(b"")
    granted(app, folder)
    listed = turn("List them", call("list_files", path=str(folder)), say("Listed."))
    kept = re.search(r"The whole list is in the file (.+?): read it", listed.result_of(listed.calls()[0]["id"]))[1]
    done = turn("Read the rest", call("read_file", path=kept, offset=files.LIST_ROWS), say("Read."), cards="no")
    assert f"f{files.LIST_ROWS:04d}.txt" in done.result_of(done.calls()[0]["id"]) and done.questions == []


def test_a_list_kept_whole_for_a_temporary_chat_goes_with_it(app, turn, tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for n in range(files.LIST_ROWS + 1):
        (folder / f"f{n:04d}.txt").write_bytes(b"")
    granted(app, folder)
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    done = turn("List them", call("list_files", path=str(folder)), say("Listed."), conversation=chat)
    kept = re.search(r"The whole list is in the file (.+?): read it", done.result_of(done.calls()[0]["id"]))[1]
    assert kept in spill.private(app.home)


def test_the_tool_offers_the_ways_the_search_takes():
    search = next(t["function"]["parameters"]["properties"] for t in shell_tool.FILE_TOOLS
                  if t["function"]["name"] == "search_files")
    assert tuple(search["match"]["enum"]) == files.MATCHES and tuple(search["output"]["enum"]) == files.OUTPUTS
