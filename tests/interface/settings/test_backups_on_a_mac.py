"""Settings › General on a Mac: the first look into the Desktop or Documents has macOS ask the person whether the app may,
so opening Settings looks into neither, until they ask for the backups there or save one."""
from __future__ import annotations

import os
import sys

import pytest
from harness.app import TOKEN

from mibo.app import welcome
from mibo.panels import desk

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


@pytest.fixture
def places(tmp_path, monkeypatch, workspace):
    """A backup in each place one may be, the Desktop and Documents under tmp."""
    monkeypatch.setattr(sys, "platform", "darwin")
    found = {"desktop": tmp_path / "Desktop", "documents": tmp_path / "Documents", "backups": workspace.home / "backups"}
    for folder in found.values():
        folder.mkdir()
        (folder / "mibo-backup-20260101-080000.zip").write_bytes(b"x")
    monkeypatch.setenv(desk.DIRS_ENV, os.pathsep.join([str(found["desktop"]), str(found["documents"])]))
    return found


def test_opening_settings_reads_neither_the_desktop_nor_documents_until_they_ask(client, places, monkeypatch) -> None:
    read, listdir = [], os.listdir
    monkeypatch.setattr(desk.os, "listdir", lambda folder: (folder in places.values() and read.append(folder)) or listdir(folder))

    def data() -> tuple[set, list]:
        read.clear()
        said = client.get("/api/desk/data", headers=HEADERS).json()
        return {one["place"] for one in said["backups"]}, said["unread"]
    assert data() == ({"backups"}, ["desktop", "documents"]) and read == [places["backups"]]
    # A backup saved to one: macOS asked for it then.
    assert client.post("/api/desk/backup", json={"to": "documents"}, headers=HEADERS).json()["unread"] == ["desktop"]
    assert data() == ({"backups", "documents"}, ["desktop"]) and places["desktop"] not in read
    assert client.post("/api/desk/look", json={}, headers=HEADERS).json()["unread"] == []
    assert data() == (set(places), [])


def test_a_place_macos_keeps_closed_is_named_so_and_not_as_one_without_a_backup(client, places, monkeypatch) -> None:
    """The person said no to macOS's question, which it does not put again."""
    listdir = os.listdir

    def refused(folder):
        if folder == places["desktop"]:
            raise PermissionError(1, "Operation not permitted")
        return listdir(folder)
    monkeypatch.setattr(desk.os, "listdir", refused)
    said = client.post("/api/desk/look", json={}, headers=HEADERS).json()
    assert said["closed"] == ["desktop"] and said["unread"] == []
    assert {one["place"] for one in said["backups"]} == {"documents", "backups"}


def test_elsewhere_every_place_is_looked_in_at_once(client, places, monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    said = client.get("/api/desk/data", headers=HEADERS).json()
    assert {one["place"] for one in said["backups"]} == set(places) and said["unread"] == []
