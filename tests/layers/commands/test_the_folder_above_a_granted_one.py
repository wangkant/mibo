"""A step in the folder above one the person granted: the first time it is pointed back to the granted folder with
no question, as a badly built path would be; named again in the same turn, the folder above is what the task needs,
and the person is asked for it (panel.judged). Before, it could never be asked for, and a task whose files were
there stopped."""
from __future__ import annotations

import pytest
from harness.folders import Profile
from harness.model import call, say

from mibo.shell import posixplaces
from mibo.shell.grants import Grants


@pytest.fixture
def closed(tmp_path, monkeypatch):
    """tmp_path outside every place open with no grant: the profile beside it, its drive Windows' own, no temporary
    folder open elsewhere, and on a Mac not counted as inside /private."""
    Profile(tmp_path / "profile", monkeypatch)
    monkeypatch.setenv("SystemDrive", tmp_path.drive)
    monkeypatch.setattr(posixplaces, "TEMPS", ())
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(posixplaces, "_SYSTEM_PLACES", tuple(p for p in posixplaces._SYSTEM_PLACES if p != "/private"))


def test_the_folder_above_a_granted_one_is_pointed_back_once_and_then_asked_for(app, turn, tmp_path, closed):
    place = tmp_path / "work"
    (place / "docs").mkdir(parents=True)
    # The folder above is open to no step without their yes; docs they granted.
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place / "docs")) == ""

    def write():
        return call("write_file", path="out.txt", content="x\n", folder=str(place))

    done = turn("Write out.txt in work", write(), write(), say("Written."), cards="yes")  # copy: voice
    first, second = (done.result_of(c["id"]) for c in done.calls())
    assert "holds the ones they granted" in first and str(place / "docs") in first
    # One question, for the folder above, at the second call; then the file is written there.
    assert [c["card"]["type"] for c in done.cards] == ["folder"]
    assert second.startswith("write_file (working folder") and (place / "out.txt").read_text(encoding="utf-8") == "x\n"
