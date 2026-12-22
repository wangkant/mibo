"""An update begins only where its drives have room for it (mibo/updates.py _room): the download and, for the
installer, a program of this one's size beside this one. Otherwise nothing is downloaded, the app stays open, and
the page names the space it takes."""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest
from harness.releases import API_HOST, INSTALLER, Releases
from harness.wait import until

from mibo import updates

NEW = "99.0.0"


@pytest.fixture
def program(tmp_path: Path, monkeypatch) -> Path:
    """An installed copy of 3000 bytes: the program and its libraries."""
    folder = tmp_path / "app"
    (folder / "_internal" / "lib").mkdir(parents=True)
    (folder / "mibo.exe").write_bytes(b"x" * 1000)
    (folder / "_internal" / "lib" / "one.dll").write_bytes(b"x" * 2000)
    monkeypatch.setattr(sys, "executable", str(folder / "mibo.exe"))
    return folder


def _free(monkeypatch, amount: int) -> None:
    monkeypatch.setattr(updates.shutil, "disk_usage", lambda folder: types.SimpleNamespace(free=amount))


def test_the_download_and_the_new_program_are_counted_together_on_one_drive(tmp_path, program, monkeypatch):
    whole = 500 + 3000 + updates.SPARE
    _free(monkeypatch, whole)
    updates._room(tmp_path, 500, "installer")
    _free(monkeypatch, whole - 1)
    with pytest.raises(updates.Refused, match="update_no_room") as refused:
        updates._room(tmp_path, 500, "installer")
    assert refused.value.need == whole
    # The disk image is only downloaded: the person drags the app out of it.
    updates._room(tmp_path, 500, "macos")


def test_an_update_without_room_downloads_nothing_and_leaves_the_app_open(tmp_path, program, monkeypatch, site, web):
    monkeypatch.setattr(updates, "way", lambda: "installer")
    releases = Releases(monkeypatch, site, web)
    releases.publish(NEW)
    releases.found(tmp_path, NEW)
    _free(monkeypatch, updates.SPARE)
    left = []
    updates.start(tmp_path, leave=lambda: left.append(True))
    until(lambda: updates.job(tmp_path)["state"] == "failed")
    job = updates.job(tmp_path)
    updates._jobs.clear()
    assert (job["error"], job["need"]) == ("update_no_room", len(INSTALLER) + 3000 + updates.SPARE)
    assert [host for host, _url in releases.hops] == [API_HOST], "the listing alone was read"
    assert releases.launched == [] and left == [] and not (tmp_path / "runtime" / "updates").exists()
