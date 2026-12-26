"""The home is its user's alone (mibo/store/homeperms.py), made so by Windows' own programs and never by a file of their
name in the folder the app was started in."""
from __future__ import annotations

import os
import stat

import pytest

from mibo.store import homeperms


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_a_home_others_could_open_is_closed_to_them(tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o755)
    homeperms.secure_home(home)
    assert stat.S_IMODE(home.stat().st_mode) == 0o700


@pytest.mark.skipif(os.name != "nt", reason="Windows looks in the current folder first")
def test_a_program_in_the_folder_it_is_started_in_does_not_stand_in_for_windows_own(tmp_path, monkeypatch):
    downloads, home = tmp_path / "downloads", tmp_path / "home"
    downloads.mkdir()
    for name in ("whoami.exe", "icacls.exe"):
        (downloads / name).write_bytes(b"no program")
    monkeypatch.chdir(downloads)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    homeperms.secure_home(home)
    assert homeperms._acl_protected(home)
