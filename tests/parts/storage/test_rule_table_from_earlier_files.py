"""The rule table (safety/rules.py) reads the files earlier versions kept the same choices in once, each with a fallback:
folders granted, set to view only and taken back, programs always allowed in a folder, programs' tiers and the
person's never words, sites let through, connector tools and groups, standing rules. Each file is retired after (the
connectors' file keeping what is no rule), so a row deleted later never comes back. A missing or damaged file gives
no rows and the others still count; a damaged table is kept aside and read as no rows; a damaged row is skipped."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from harness.folders import Profile

from mibo.connectors import mcp_tools
from mibo.safety import rules, standing
from mibo.safety.rules import Rules
from mibo.shell.grants import Grants, norm
from mibo.store.appfiles import told_damaged
from mibo.web import gate


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    Profile(tmp_path / "profile", monkeypatch)
    place = tmp_path / "home" / "runtime" / "desktop"
    place.mkdir(parents=True)
    return place


def write(path, value) -> None:
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def test_each_file_an_earlier_version_kept_is_read_once_into_the_table(desktop, tmp_path):
    work, photos, gone = (str(tmp_path / name) for name in ("work", "photos", "gone"))
    for place in (work, photos, gone):
        (tmp_path / place).mkdir()
    write(desktop / rules.SHELL, {"folders": [work, photos], "read_only": [photos], "removed": [gone],
                                  "rules": [{"program": "c:\\py\\python.exe", "shown": "python", "folder": work,
                                             "at": 5.0}]})
    write(desktop / rules.DESK, {"grants": [{"key": "c:\\tools\\paint.exe", "name": "Paint",
                                             "exe": "C:\\Tools\\Paint.exe", "tier": "click", "signer": "Paint Co"}],
                                 "block": ["bank"]})
    write(desktop / rules.SITES, {"weibo.com": ["act"], "chat.example.com": ["like"]})
    write(desktop / rules.CONNECTORS, {"form": 2, "start": {"demo": "key"}, "bound": {"TOKEN": {"demo": "key"}},
                                       "tools": {"tracker/create_issue": {"mode": "always", "fp": "f1", "at": 7.0},
                                                 "tracker/delete_issue": {"mode": "never", "fp": "f2"}},
                                       "groups": {"tracker": {"write": "never"}}})
    write(desktop / rules.STANDING, {"rules": [{"id": 4, "text": "以后整理下载文件夹不用问我", "at": 9.0,  # copy: voice
                                                "conversation": "main", "about": ["整理下载文件夹？"]}]})  # copy: voice
    rows = Rules(desktop).rows()
    got = [(r["kind"], r["key"], r["decision"], r.get("access") or r.get("within") or r.get("tool")
            or r.get("group") or r.get("tier") or "") for r in rows]
    assert got == [
        ("folder", work, "allow", "change"), ("folder", photos, "allow", "read"), ("folder", gone, "ask", ""),
        ("program", "c:\\py\\python.exe", "allow", work), ("program", "c:\\tools\\paint.exe", "allow", "click"),
        ("program", "bank", "deny", ""), ("site", "weibo.com", "allow", ""),
        ("connector", "tracker", "allow", "create_issue"), ("connector", "tracker", "deny", "delete_issue"),
        ("connector", "tracker", "deny", "write"), ("said", "以后整理下载文件夹不用问我", "allow", "")]  # copy: voice
    assert all(r["by"] == "earlier" for r in rows) and [r["id"] for r in rows] == list(range(1, len(rows) + 1))
    assert rows[3]["at"] == 5.0 and rows[-1]["about"] == ["整理下载文件夹？"]  # copy: voice
    # Each file retired: renamed, the connectors' keeping the starts allowed and where each value goes.
    for name in (rules.SHELL, rules.DESK, rules.SITES, rules.STANDING):
        assert not (desktop / name).exists() and (desktop / f"{name}{rules.MIGRATED}").exists()
    assert json.loads((desktop / rules.CONNECTORS).read_text(encoding="utf-8")) == {
        "form": 2, "start": {"demo": "key"}, "bound": {"TOKEN": {"demo": "key"}}}
    # The rows keep what the files meant.
    grants = Grants(desktop, desktop.parent.parent)
    assert grants.held_back(norm(gone), False) and grants.held_back(norm(photos), True)
    assert norm(work) in grants.roots(write=True) and grants.allowed("c:\\py\\python.exe", norm(work))
    assert gate.Allowed(desktop).all() == {"weibo.com": ["act"]}
    assert [r["text"] for r in standing.rules(SimpleNamespace(home=desktop.parent.parent))] == [
        "以后整理下载文件夹不用问我"]  # copy: voice
    assert mcp_tools.Grants(desktop.parent.parent).group("tracker") == mcp_tools.NEVER
    # Read once: a row deleted later stays deleted, the earlier file being gone.
    Rules(desktop).drop(lambda row: row["kind"] == "site")
    assert gate.Allowed(desktop).all() == {}


def test_a_missing_or_damaged_file_gives_no_rows_and_the_others_still_count(desktop):
    write(desktop / rules.SHELL, "{not json")
    write(desktop / rules.SITES, {"weibo.com": ["act"]})
    write(desktop / rules.STANDING, {"rules": [{"text": ""}, "a string", {"text": "以后不用问我", "at": "noon"}]})  # copy: voice
    write(desktop / rules.CONNECTORS, ["not", "a", "dict"])
    rows = Rules(desktop).rows()
    assert [(r["kind"], r["key"]) for r in rows] == [("site", "weibo.com"), ("said", "以后不用问我")]  # copy: voice
    assert isinstance(rows[1]["at"], float)
    # The damaged one is retired with the others: never read again.
    assert (desktop / f"{rules.SHELL}{rules.MIGRATED}").read_text(encoding="utf-8") == "{not json"
    # No earlier file at all: nothing is written until the first change.
    fresh = desktop.parent / "fresh"
    fresh.mkdir()
    assert Rules(fresh).rows() == [] and not (fresh / rules.FILE).exists()


def test_a_damaged_table_with_no_earlier_copy_is_kept_aside_and_the_defaults_hold(desktop):
    # An earlier file already retired is never read again.
    write(desktop / f"{rules.SITES}{rules.MIGRATED}", {"weibo.com": ["act"]})
    write(desktop / rules.FILE, "garbage")
    assert Rules(desktop).rows() == []
    (aside,) = desktop.glob(f"{rules.FILE}.corrupted.*")
    assert aside.read_text(encoding="utf-8") == "garbage"
    assert told_damaged(desktop) == [("rulesLost", aside.name)]
    assert json.loads((desktop / rules.FILE).read_text(encoding="utf-8")) == {"form": rules.FORM, "rows": []}
    # A row that is not whole is skipped; the others hold.
    write(desktop / rules.FILE, {"form": 1, "rows": [
        {"id": 1, "kind": "site", "key": "weibo.com", "decision": "allow", "by": "question", "at": 1.0},
        {"id": 2, "kind": "site", "key": "x.com", "decision": "maybe"}, {"id": "3", "kind": "folder", "key": "C:\\"},
        {"id": 4, "kind": "said", "key": "以后都不用问我", "decision": "deny"}, "a string"]})  # copy: voice
    assert [r["key"] for r in Rules(desktop).rows()] == ["weibo.com"]


def test_a_table_saved_with_a_byte_order_mark_is_read_as_it_is(desktop):
    row = {"id": 1, "kind": "site", "key": "weibo.com", "decision": "deny", "by": "settings", "at": 1.0}
    (desktop / rules.FILE).write_text(json.dumps({"form": 1, "rows": [row]}), encoding="utf-8-sig")
    assert [(r["key"], r["decision"]) for r in Rules(desktop).rows()] == [("weibo.com", "deny")]
    assert list(desktop.glob(f"{rules.FILE}.corrupted.*")) == []


def test_a_table_in_another_encoding_is_kept_aside_like_a_damaged_one(desktop):
    row = {"id": 1, "kind": "folder", "key": "D:\\照片", "decision": "deny", "by": "settings", "at": 1.0}
    saved = json.dumps({"form": 1, "rows": [row]}, ensure_ascii=False).encode("gbk")
    (desktop / rules.FILE).write_bytes(saved)
    assert Rules(desktop).rows() == []
    (aside,) = desktop.glob(f"{rules.FILE}.corrupted.*")
    assert aside.read_bytes() == saved


@pytest.mark.skipif(sys.platform != "win32", reason="a file another program holds cannot be read on Windows")
def test_a_table_another_program_holds_keeps_its_last_rows_and_is_never_read_as_empty(desktop, tmp_path, monkeypatch):
    import ctypes
    from ctypes import wintypes
    monkeypatch.setattr(rules.time, "sleep", lambda seconds: None)
    folder = tmp_path / "private"
    folder.mkdir()
    grants = Grants(desktop, desktop.parent.parent)
    assert grants.set_folder(str(folder), "deny") == ""
    assert grants.denied(norm(str(folder / "a.txt")))
    # Changed by hand, then held by another program with no sharing.
    path = desktop / rules.FILE
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    held = k32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    assert held != wintypes.HANDLE(-1).value
    try:
        assert grants.denied(norm(str(folder / "a.txt")))
        # Nothing read yet in this run: the gate fails rather than read the table as empty.
        rules._READ.clear()
        with pytest.raises(PermissionError):
            grants.denied(norm(str(folder / "a.txt")))
    finally:
        k32.CloseHandle(held)
    assert grants.denied(norm(str(folder / "a.txt")))


def test_a_folder_to_change_inside_one_to_view_only_is_still_changed_after_the_move(desktop, tmp_path):
    documents, work = tmp_path / "documents", tmp_path / "documents" / "work"
    work.mkdir(parents=True)
    write(desktop / rules.SHELL, {"folders": [str(work)], "read_only": [str(documents)]})
    grants = Grants(desktop, desktop.parent.parent)
    assert grants.open(norm(str(work / "notes.txt")), True)
    assert grants.open(norm(str(documents / "notes.txt"))) and not grants.open(norm(str(documents / "notes.txt")), True)
