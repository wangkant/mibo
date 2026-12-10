"""Their own folders are granted from the start on every system, as Windows' six known folders are: on macOS the home's
standard folders, on Linux the XDG user dirs (user-dirs.dirs, else its defaults). Settings lists them, backups go to
the same Desktop and Documents, and a change there goes by rule, while one elsewhere in the profile is the reviewer's
first. The profile is a stand-in under tmp (HOME): nothing of the computer the test runs on is read."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from mibo.panels import desk
from mibo.shell import files, grants
from mibo.shell import read as reading
from mibo.shell.grants import DIRS_ENV, Grants, norm
from mibo.shell.panel import _reviewable

posix = pytest.mark.skipif(sys.platform == "win32", reason="the rule for macOS and Linux, read from the real paths")
# The six as each system names them in the home folder: Linux's Documents moved by user-dirs.dirs.
NAMES = {"mac": {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads", "pictures": "Pictures",
                 "music": "Music", "videos": "Movies"},
         "linux": {"desktop": "Desktop", "documents": "Papers", "downloads": "Downloads", "pictures": "Pictures",
                   "music": "Music", "videos": "Videos"}}


@pytest.fixture(params=["mac", "linux"])
def profile(request, tmp_path, monkeypatch):
    """A home holding each system's six folders and one more, with Linux's user-dirs.dirs, and the system named."""
    root = tmp_path / "profile"
    for name in [*NAMES[request.param].values(), "Notes"]:
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / ".config").mkdir()
    (root / ".config" / "user-dirs.dirs").write_text(
        '# This file is written by xdg-user-dirs-update\nXDG_DESKTOP_DIR="$HOME/Desktop"\n'
        'XDG_DOCUMENTS_DIR="$HOME/Papers"\n', encoding="utf-8")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(root))
    for name in (DIRS_ENV, "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(grants, "MAC", request.param == "mac")
    return root, {key: root / name for key, name in NAMES[request.param].items()}


def test_off_windows_their_own_folders_are_known_from_the_start_and_backups_go_to_the_same(profile, monkeypatch):
    _, own = profile
    monkeypatch.setattr(grants, "WINDOWS", False)
    assert {row["key"]: norm(row["path"]) for row in grants.known_folders()} == {k: norm(v) for k, v in own.items()}
    for kind in ("desktop", "documents"):
        assert desk._known_folder(kind) == Path(grants.known_folder(dict(grants.KNOWN)[kind])) == Path(own[kind])


@posix
def test_off_windows_a_change_in_their_own_folders_goes_by_rule_and_elsewhere_in_the_profile_is_the_reviewers(
        profile):
    root, own = profile
    mine = Grants(root / "mibo" / "runtime" / "desktop", root / "mibo")
    assert {norm(p) for p in mine.roots(write=True)} == {norm(p) for p in own.values()}

    def judged(job: dict):
        cwd = str(root)
        return reading.judge(reading.Reading(files.call(job), cwd, files.acts(job, cwd), []), mine)

    for key, folder in own.items():
        made = judged({"op": "write", "kind": "write", "path": str(folder / "new.txt"), "folder": str(folder)})
        assert made.action == "run", key
    elsewhere = judged({"op": "write", "kind": "write", "path": str(root / "Notes" / "new.txt"),
                        "folder": str(root / "Notes")})
    assert elsewhere.action == "ask" and _reviewable(elsewhere)
    assert [a.kind for a in elsewhere.reasons] == ["outside"]
