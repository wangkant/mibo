"""open on macOS and Linux: a file opens in its own program once the gate let it through, one that runs code there is
asked about as on Windows, a page goes to the person's own browser where the app has none, and "Show in folder" reaches
the file manager. The program a file opens in is told by the name the system shows for it. The system and its programs are
stood in for."""
from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from types import SimpleNamespace

import pytest
from harness.app import TOKEN
from harness.model import call, say

from mibo.app import welcome
from mibo.engine import surface
from mibo.panels import shell as shell_routes
from mibo.safety import crossing
from mibo.shell import filejob, files, library, made
from mibo.system import shown

OWN = {welcome.TOKEN_HEADER: TOKEN, "X-Mibo-Window": "own"}


def _kinds(path) -> list[str]:
    return [act.kind for act in files.acts({"op": "open", "path": str(path)}, os.path.dirname(str(path)))]


@pytest.mark.parametrize("system", ["darwin", "linux"])
@pytest.mark.parametrize("name", ["setup.command", "Tool.app", "install.pkg", "disk.dmg", "Notes.desktop", "run.AppImage",
                                  "notepad.sh", "report.docm", "place.fileloc", "tool.flatpakref"])
def test_a_file_that_runs_code_there_is_no_plain_reading(tmp_path, monkeypatch, system, name):
    place = tmp_path / name
    place.write_bytes(b"x")
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(crossing, "from_web", lambda path: True)
    assert set(_kinds(place)) <= {"program", "install"}
    # Nor does the card's own Open start it, nor is one from the web opened in the full set.
    assert not made.opens(name) and crossing.downloaded(str(place))


@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_a_document_is_read_and_a_link_or_a_mark_that_makes_it_a_program_is_seen(tmp_path, monkeypatch, system):
    plan, bare, evil = tmp_path / "plan.docx", tmp_path / "tool", tmp_path / "evil.command"
    for place in (plan, bare, evil):
        place.write_bytes(b"x")
    monkeypatch.setattr(sys, "platform", system)
    marked: set = set()
    access, real = os.access, os.path.realpath
    monkeypatch.setattr(files.os, "access", lambda path, mode: str(path) in marked if mode == os.X_OK else access(path, mode))
    assert _kinds(plan) == ["read"] and _kinds(bare) == ["read"]
    # Every file of some disks has the mark: a document stays one, a file of no kind is what macOS runs.
    marked.update((str(plan), str(bare)))
    assert _kinds(plan) == ["read"] and _kinds(bare) == ["program"]
    # A name that looks like a document and leads to a script.
    monkeypatch.setattr(files.os.path, "realpath", lambda path, **how: str(evil) if str(path) == str(plan) else real(path, **how))
    assert _kinds(plan) == ["program"]


@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_a_file_and_a_folder_open_in_the_systems_own_programs(tmp_path, monkeypatch, system):
    ran = []
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(shown, "_run", lambda *command: ran.append(command) or True)
    for place in (tmp_path / "budget.xlsx", tmp_path):
        assert filejob._open(str(place), tmp_path) == f"Opened {place} with its default program."
    program = "open" if system == "darwin" else "xdg-open"
    assert ran == [(program, str(tmp_path / "budget.xlsx")), (program, str(tmp_path))]


def test_a_page_opens_in_their_own_browser(app, turn, monkeypatch):
    # Where no page can be worked: on Windows open gives it a window of the character's own (engine/surface.py).
    monkeypatch.setattr(surface, "WORKS_PAGES", False)
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *how: opened.append(url) or True)
    done = turn("Open YouTube", call("open", name="YouTube", show=True), say("It is open."))
    result = done.result_of(done.calls()[0]["id"])
    assert len(opened) == 1, result
    assert opened[0].startswith("https://www.youtube.com")
    assert result.startswith(f"Opened {opened[0]} for them in their own browser") and "read_page reads it" in result


def test_a_page_no_browser_takes_is_not_said_to_be_open(app, turn, monkeypatch):
    monkeypatch.setattr(surface, "WORKS_PAGES", False)
    monkeypatch.setattr(webbrowser, "open", lambda url, *how: False)
    done = turn("Open YouTube", call("open", name="YouTube", show=True), say("It did not open."))
    assert done.result_of(done.calls()[0]["id"]).startswith("Error: no browser on this computer opened it")


def test_show_in_folder_reaches_the_file_manager_and_says_when_it_did_not(client, workspace, tmp_path, monkeypatch, own_window):
    revealed = []
    monkeypatch.delenv("SHELL_OPEN_DRY", raising=False)
    monkeypatch.setattr(shell_routes.shown_to_them, "reveal", revealed.append)
    place = tmp_path / "plan.md"
    place.write_bytes(b"plan")
    client.app.state.shell = shell = shell_routes.Shell(client.app, workspace)
    kept = shell.checkpoints.turn("t1", "c1")
    kept.before([str(place)])
    place.write_bytes(b"the plan")
    kept.after()
    library.keep(workspace.home, "c1", "t1", str(place), False)
    pressed = (("/api/shell/reveal", {"turn": "t1", "n": 0}), ("/api/shell/made/reveal", {"turn": "t1", "n": 0}))
    for route, body in pressed:
        assert client.post(route, headers=OWN, json=body).json() == {"ok": True}
    assert [os.path.normcase(p) for p in revealed] == [os.path.normcase(str(place))] * 2

    def fails(path) -> None:
        raise OSError("no file manager")
    monkeypatch.setattr(shell_routes.shown_to_them, "reveal", fails)
    for route, body in pressed:
        assert client.post(route, headers=OWN, json=body).status_code == 400


@pytest.mark.skipif(sys.platform == "linux", reason="asked of the system itself; Linux' own is below")
def test_a_program_is_told_by_the_name_the_system_shows(tmp_path):
    if sys.platform == "darwin":
        # It comes with the app's window (pyproject), not with the tests.
        pytest.importorskip("AppKit")
    note, none = tmp_path / "note.html", tmp_path / "note.noprogramopensthis"
    for place in (note, none):
        place.write_text("x", encoding="utf-8")
    named = shown._windows_program if sys.platform == "win32" else shown._mac_program
    name = named(str(note))
    assert name and not name.endswith((".app", ".exe")) and named(str(none)) == ""


def test_on_linux_a_program_is_told_by_its_menu_entry(tmp_path, monkeypatch):
    entries = tmp_path / "applications"
    entries.mkdir()
    (entries / "impress.desktop").write_text("[Desktop Entry]\nName=LibreOffice Impress\nExec=soffice %U\n"
                                             "[Desktop Action New]\nName=New deck\n", encoding="utf-8")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    default = {"answer": "impress.desktop\n"}

    def run(command, **how):
        return SimpleNamespace(stdout="application/deck\n" if command[2] == "filetype" else default["answer"])
    monkeypatch.setattr(shown.subprocess, "run", run)
    assert shown._linux_program("plan.pptx") == "LibreOffice Impress"
    default["answer"] = ""
    assert shown._linux_program("plan.pptx") == ""


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS' own mark of a download")
def test_on_a_mac_a_download_is_told_by_the_mark_browsers_leave_and_a_file_of_their_own_is_not(tmp_path):
    def mark(name: str, value: str) -> str:
        place = tmp_path / name
        place.write_text("echo hi\n", encoding="utf-8")
        if value:
            subprocess.run(["/usr/bin/xattr", "-w", "com.apple.quarantine", value, str(place)], check=True)
        return str(place)

    # Chrome's and Safari's downloads; a script written in TextEdit, which the system marks as a sandboxed program's.
    assert crossing.downloaded(mark("chrome.sh", "0081;65f0a1b2;Chrome;")) and crossing.from_web(
        mark("safari.command", "0183;65f0a1b2;Safari;F643CD5F-6071-46AB-83AB-390BA944DEC5"))
    assert not crossing.from_web(mark("own.sh", "0082;65f0a1b2;TextEdit;")) and not crossing.from_web(mark("plain.sh", ""))
    assert not crossing.from_web(str(tmp_path / "gone.sh"))
    # What a command fetched gets the same mark, which the system's own tools read.
    fetched = mark("fetched.sh", "")
    crossing.mark_from_web(fetched, "example.com")
    said = subprocess.run(["/usr/bin/xattr", "-p", "com.apple.quarantine", fetched], check=True, capture_output=True, text=True)
    assert crossing.downloaded(fetched) and said.stdout.startswith("0081;") and said.stdout.strip().endswith(";Mibo;")
    with pytest.raises(OSError, match="No such file"):
        crossing.mark_from_web(str(tmp_path / "gone.sh"))
