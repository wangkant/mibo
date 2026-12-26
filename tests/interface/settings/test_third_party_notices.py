"""Settings › About's third-party notices (POST /api/runtime/notices, mibo/notices.py), opened in the system's own text
program: in a frozen copy the file its freeze wrote beside the program, or in mibo.app's Resources; in a pip or checkout
copy one built from what is installed, with the checkout's added texts; and only with the page's token."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from harness.app import TOKEN

from mibo import notices
from mibo.app import welcome
from mibo.system import shown

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


@pytest.fixture
def opened(monkeypatch) -> list[Path]:
    """The files handed to the system's program, which is not started."""
    files: list[Path] = []
    monkeypatch.setattr(shown, "open_path", files.append)
    return files


def test_a_checkout_shows_what_is_installed_here_with_the_texts_it_adds(client, opened) -> None:
    assert client.post("/api/runtime/notices", headers=HEADERS, json={}).status_code == 200
    text = opened[0].read_text(encoding="utf-8")
    assert text.startswith("mibo ") and f"{notices.RULE}\nPython " in text
    # A dependency's own licence, and a text only packaging/notices/ holds.
    assert f"{notices.RULE}\nfastapi " in text and "https://github.com/deedy5/primp/" in text
    assert client.post("/api/runtime/notices", json={}).status_code == 403 and len(opened) == 1


def test_a_frozen_copy_shows_the_file_its_freeze_wrote(client, opened, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "mibo" / "mibo.exe"))
    assert client.post("/api/runtime/notices", headers=HEADERS, json={}).status_code == 200
    assert opened == [notices.shipped()]


@pytest.mark.parametrize(("system", "program", "folder"), [
    ("win32", "C:/Program Files/mibo/mibo.exe", "C:/Program Files/mibo"),
    ("darwin", "/Applications/mibo.app/Contents/MacOS/mibo", "/Applications/mibo.app/Contents/Resources"),
])
def test_the_file_is_where_the_freeze_puts_it(monkeypatch, system, program, folder) -> None:
    monkeypatch.setattr(sys, "executable", program)
    monkeypatch.setattr(sys, "platform", system)
    assert notices.shipped() == Path(folder) / notices.THIRD_PARTY
