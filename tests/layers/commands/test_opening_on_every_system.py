"""open on macOS and Linux: a file opens in its own program once the gate let it through, one that runs code there is
asked about as on Windows, a page goes to the person's own browser where the app has none, and "Show in folder" reaches
the file manager. The system and its programs are stood in for."""
from __future__ import annotations

import os
import sys
import webbrowser
from types import SimpleNamespace

import pytest
from harness.app import TOKEN
from harness.model import call, say

from mibo.app import welcome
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


@pytest.mark.parametrize("window", [None, SimpleNamespace(pane=None)])
def test_a_page_opens_in_their_own_browser_where_the_app_has_none(app, turn, monkeypatch, window):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *how: opened.append(url) or True)
    app.app.state.window = window
    done = turn("Open YouTube", call("open", name="YouTube", show=True), say("It is open."))
    result = done.result_of(done.calls()[0]["id"])
    assert len(opened) == 1, result
    assert opened[0].startswith("https://www.youtube.com")
    assert result.startswith(f"Opened {opened[0]} for them in their own browser") and "cannot read" in result
    # Opened to read, it has nowhere to go, and nothing is opened over their screen.
    done = turn("Look something up there", call("open", name="YouTube"), say("I cannot."))
    assert done.result_of(done.calls()[0]["id"]).startswith("Error: the app's browser is not open") and len(opened) == 1


def test_a_page_no_browser_takes_is_not_said_to_be_open(app, turn):
    app.app.state.window = None
    done = turn("Open YouTube", call("open", name="YouTube", show=True), say("It did not open."))
    assert done.result_of(done.calls()[0]["id"]).startswith("Error: the app's browser is not open")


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
    kept.after([], [])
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
