"""On Windows with no stand-in given, the guards on PowerShell's profile folders sit in the Documents folder that
Windows names (shell/grants.known_folder, read when the guards are listed), so a Documents moved elsewhere is
guarded where it is. Nothing is guarded: the guards are only listed."""
from __future__ import annotations

import os
import sys

import pytest

from mibo.shell import grants, guards

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own Documents folder")


def test_the_powershell_profile_guards_sit_in_the_documents_folder_windows_names(tmp_path, monkeypatch):
    documents = str(tmp_path / "Moved Documents")
    monkeypatch.delenv(guards.PLACES_ENV)
    monkeypatch.setattr(grants, "known_folder", lambda guid: documents if guid == grants.KNOWN[1][1] else None)
    listed = {place.path for place in guards.places(tmp_path / "home")}
    assert {os.path.join(documents, "WindowsPowerShell"), os.path.join(documents, "PowerShell")} <= listed
