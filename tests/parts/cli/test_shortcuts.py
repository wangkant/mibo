"""The Mibo shortcuts on the desktop, in the start menu and at sign-in (mibo/window/shortcut.py): they start this
install on this home with the app's icon, are written and removed in folders no code page spells, and a
removal that fails says so."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from mibo.shell import grants
from mibo.window import app as window
from mibo.window import shortcut

on_windows = pytest.mark.skipif(not shortcut.WINDOWS, reason="PowerShell writes and removes .lnk files")


def test_the_shortcut_runs_this_install_on_this_home_with_the_icon(tmp_path: Path) -> None:
    home = tmp_path / "it's home"
    source = shortcut.script(home, folders=[tmp_path / "Desktop"])
    program, arguments = shortcut.target(home)
    assert program.parent == Path(sys.executable).parent
    assert arguments == f'-m mibo start --home "{home}"'
    assert "it''s home" in source, "a quote in a path stays inside its PowerShell string"
    assert f"'{window.icon()}'" in source and "Mibo.lnk" in source
    assert "GetFolderPath('Desktop')" in shortcut.script(home)
    removal = shortcut.script(home, remove=True, folders=[tmp_path])
    assert "Remove-Item" in removal and "CreateShortcut" not in removal


@on_windows
def test_windows_writes_the_link_and_takes_it_away(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    # Three scripts at once: no system code page spells this folder's name.
    folder = tmp_path / "Desktop 桌面 바탕 デスク"
    folder.mkdir()
    assert shortcut.run(shortcut.script(home, folders=[folder])) == ""
    assert (folder / shortcut.LINK).is_file()
    assert shortcut.run(shortcut.script(home, remove=True, folders=[folder])) == ""
    assert not (folder / shortcut.LINK).exists()
    failed = shortcut.run(shortcut.script(home, folders=[tmp_path / "missing"]))
    assert failed and "CLIXML" not in failed, "the reason is a sentence, not PowerShell's envelope"


@on_windows
def test_windows_reads_a_link_in_a_folder_no_code_page_spells(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    folders = [tmp_path / name for name in ("桌面 바탕", "プログラム 程序", "起動 시작")]
    for folder in folders:
        folder.mkdir()
    monkeypatch.setenv(shortcut.DIRS_ENV, os.pathsep.join(map(str, folders)))
    assert shortcut.status(home) == {"desktop": "off", "programs": "off", "startup": "off"}
    assert shortcut.run(shortcut.script(home)) == ""
    assert shortcut.status(home) == {"desktop": "on", "programs": "on", "startup": "off"}
    assert not list(Path(os.environ.get("PUBLIC") or tmp_path).glob("mibo-*.lnk")), "no copy is left behind"


def test_powershell_is_started_only_where_there_is_a_link_to_read(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv(shortcut.DIRS_ENV, os.pathsep.join(str(tmp_path / kind) for kind in shortcut.SPECIAL))
    ran = []
    monkeypatch.setattr(shortcut, "_powershell", lambda source: ran.append(source) or ("[]", ""))
    assert shortcut.status(tmp_path) == dict.fromkeys(shortcut.SPECIAL, "off") and ran == []
    (tmp_path / "startup").mkdir()
    (tmp_path / "startup" / shortcut.LINK).touch()
    assert shortcut.status(tmp_path) == dict.fromkeys(shortcut.SPECIAL, "off") and len(ran) == 1


@on_windows
def test_the_folders_looked_in_first_are_the_ones_a_link_is_written_to(monkeypatch) -> None:
    monkeypatch.delenv(grants.DIRS_ENV)
    named, failed = shortcut._powershell("\n".join(f"[Environment]::GetFolderPath('{name}')" for name in shortcut.SPECIAL.values()))
    assert failed == ""
    # Asked of a new process: Windows keeps a process's known folders as USERPROFILE was when it first looked them up
    # (conftest._own_folders_of_the_test), and an earlier test of this worker may have moved it.
    known = subprocess.run(
        [sys.executable, "-c", "from mibo.shell import grants\nfrom mibo.window import shortcut\n"
         "print('\\n'.join(grants.known_folder(shortcut.PLACES[kind]) for kind in shortcut.SPECIAL))"],
        capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW).stdout
    assert [Path(line) for line in named.splitlines()] == [Path(line) for line in known.splitlines()]


@on_windows
def test_removing_absent_shortcuts_succeeds_and_a_failed_removal_says_so(tmp_path: Path) -> None:
    empty = tmp_path / "Desktop"
    empty.mkdir()
    assert shortcut.run(shortcut.script(tmp_path, remove=True, folders=[empty])) == ""
    stuck = tmp_path / "Programs"
    (stuck / shortcut.LINK).mkdir(parents=True)
    (stuck / shortcut.LINK / "keep.txt").write_text("x", encoding="utf-8")
    assert shortcut.run(shortcut.script(tmp_path, remove=True, folders=[stuck])) != ""


@on_windows
def test_a_public_folder_that_cannot_be_written_does_not_stop_a_link_in_a_folder_no_code_page_spells(
        tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    folder = tmp_path / "Desktop 桌面 바탕 デスク"
    folder.mkdir()
    monkeypatch.setenv("PUBLIC", str(tmp_path / "missing" / "public"))
    assert shortcut.run(shortcut.script(home, folders=[folder])) == ""
    assert (folder / shortcut.LINK).is_file()


def test_a_staging_folder_that_cannot_be_removed_never_fails_the_link() -> None:
    source = shortcut.script(Path("home"), folders=[Path("Desktop")]) + shortcut._PRIVATE_FOLDER
    for removal in [line for line in source.splitlines() if "Remove-Item" in line and "$staging" in line]:
        assert "-ErrorAction SilentlyContinue" in removal
