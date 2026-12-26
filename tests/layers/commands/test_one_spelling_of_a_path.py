"""On macOS a file is found by any case of its name and in either Unicode form, and the person's folders also lie under
/System/Volumes/Data, while realpath there keeps the spelling it was given. The app's own files, the key places and a
folder they never allow are held in every spelling (system/spelling.py, grants.norm). The rule is read here with
macOS's answers to sys.platform, normcase and realpath, on whichever system the tests run."""
from __future__ import annotations

import os
import sys
import unicodedata

import pytest

from mibo.safety import crossing
from mibo.shell import filejob, grants, read
from mibo.shell.acts import Act
from mibo.shell.grants import DIRS_ENV, Grants, norm
from mibo.system import spelling

BUDGET = "예산 é"


def _decomposed(path) -> str:
    return unicodedata.normalize("NFD", str(path))


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """A stand-in profile with the app's home in it, on a system that names itself macOS."""
    profile = tmp_path / "Lin"
    (profile / "Mibo").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(profile))
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv(DIRS_ENV, os.pathsep)
    # TEMP may be written in short names, which the realpath below leaves as they are.
    for name in ("TEMP", "TMP"):
        if name in os.environ:
            monkeypatch.setenv(name, os.path.realpath(os.environ[name]))
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os.path, "normcase", os.fspath)
    # Windows' own realpath gives the name as the disk holds it.
    monkeypatch.setattr(os.path, "realpath", lambda path, **_: os.path.abspath(path))
    return profile


def _grants(profile) -> Grants:
    return Grants(profile / "Mibo" / "runtime" / "desktop", profile / "Mibo")


def test_the_apps_own_files_are_closed_in_every_spelling(mac):
    places = _grants(mac).places
    for name in ("settings.json", "rules.json", "runtime/desktop/rules.json", "runtime/desktop/welcome.json"):
        for home in ("Mibo", "mibo", "MIBO"):
            path = os.path.join(mac, home, *name.split("/"))
            assert places.blocked(norm(path), False) == "app", path
            assert places.blocked(norm(path), True) == "app", path
    # Full case folding, as APFS folds: a long s is an s.
    assert places.blocked(norm(mac / "Documents" / "id_r\N{LATIN SMALL LETTER LONG S}a"), False) == "secrets"


def test_a_folder_they_never_allow_is_held_in_both_cases_and_both_unicode_forms(mac):
    for kept in (BUDGET, _decomposed(BUDGET)):
        folder = mac / "Documents" / kept
        folder.mkdir(parents=True, exist_ok=True)
        mine = _grants(mac)
        assert mine.set_folder(str(folder), "deny") == ""
        for spelled in (BUDGET, _decomposed(BUDGET), BUDGET.upper(), _decomposed(BUDGET).upper()):
            path = os.path.join(mac, "documents", spelled, "a.txt")
            assert mine.denied(norm(path)), ascii((kept, spelled))
            job = {"op": "read", "path": path, "folder": os.path.dirname(path)}
            verdict = read.judge(read.Reading("", str(mac), [Act("read", "read", "reads it", paths=[path])], []), mine)
            assert verdict.action == "refuse", ascii((job["path"], verdict))


def test_the_person_s_folders_under_the_data_volume_are_the_same_folders(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os.path, "normcase", os.fspath)
    assert spelling.one_path("/System/Volumes/Data/Users/Lin/Mibo") == spelling.one_path("/Users/lin/mibo")
    assert spelling.one_path("/System/Volumes/Data") == "/"
    assert spelling.one_path("/System/Volumes/Database/a") == "/system/volumes/database/a"


def test_what_a_recursive_change_reaches_is_held_in_every_spelling(mac):
    # A folder copied whole with the app's home inside it, walked from a spelling of its own.
    outer = mac / "Work"
    (outer / "Mibo" / "Runtime").mkdir(parents=True)
    (outer / "Mibo" / "Runtime" / "app.log").write_text("x", encoding="utf-8")
    mine = Grants(outer / "Mibo" / "Runtime" / "desktop", outer / "Mibo")
    assert read._inside_protected(str(outer), False, mine.places)
    # And a folder with nothing of the app's or of the keys in it is not held.
    (mac / "Other" / "Sub").mkdir(parents=True)
    (mac / "Other" / "Sub" / "a.txt").write_text("x", encoding="utf-8")
    assert read._inside_protected(str(mac / "Other"), False, mine.places) == ""


def test_other_systems_keep_the_spelling_they_had(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os.path, "normcase", os.fspath)
    path = "/home/Lin/" + _decomposed(BUDGET)
    assert spelling.one_path(path) == path


def test_a_file_from_their_downloads_is_outside_material_in_every_spelling(mac, monkeypatch):
    # By its place alone: the disk's own mark of a download is macOS' to read.
    monkeypatch.setattr(crossing, "_quarantined", lambda path: False)
    for profile in (str(mac), str(mac).upper(), str(mac).lower()):
        assert crossing.came_in(os.path.join(profile, "DOWNLOADS", "a.txt")), profile


def test_a_volume_that_keeps_case_apart_is_still_looked_at(mac):
    """What is read off the disk to judge a place is read under the name the disk holds, not the folded one."""
    repo = mac / "Projects" / "App" / ".git"
    repo.mkdir(parents=True)
    (repo / "config").write_text('[remote "o"]\n  url = https://me:secret@example.org/a.git\n', encoding="utf-8")
    kept_apart = grants.on_disk(norm(repo / "config"))
    assert os.path.samefile(kept_apart, repo / "config")
    mine = _grants(mac)
    assert mine.places.blocked(norm(repo / "config"), False) == "secrets"
    # And a folder there can be granted.
    assert mine.add(str(mac / "Projects")) == ""


def test_a_name_changed_in_case_alone_is_a_rename(mac):
    (mac / "Documents").mkdir()
    (mac / "Documents" / "notes.txt").write_text("x", encoding="utf-8")
    job = filejob.prepare("move", {"moves": [{"from": "notes.txt", "to": "Notes.txt"}]}, str(mac / "Documents"),
                          _grants(mac))
    assert os.path.basename(job["moves"][0]["to"]) == "Notes.txt"


@pytest.mark.skipif(sys.platform != "darwin", reason="reads macOS's own file system")
def test_macos_itself_finds_the_app_s_file_by_the_spellings_that_are_closed(tmp_path):
    home = tmp_path / "Mibo"
    home.mkdir()
    (home / "settings.json").write_text("{}", encoding="utf-8")
    places = Grants(home / "runtime" / "desktop", home).places
    for path in (tmp_path / "mibo" / "SETTINGS.json", tmp_path / "Mibo" / "\N{LATIN SMALL LETTER LONG S}ettings.json",
                 "/System/Volumes/Data" + os.path.realpath(home / "settings.json")):
        if os.path.exists(path):
            assert os.path.samefile(path, home / "settings.json")
            assert places.blocked(norm(path), False) == "app", ascii(path)
    assert os.path.exists(tmp_path / "mibo")
