"""Settings › About's third-party notices (GET /api/runtime/notices, mibo/notices.py): in a frozen copy the file its
freeze wrote beside the program, or in mibo.app's Resources; in a pip or checkout copy built from what is installed,
with the checkout's added texts; and like every API answer, only with the page's token."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from harness.app import TOKEN

from mibo import notices
from mibo.app import welcome

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


def test_a_checkout_shows_what_is_installed_here_with_the_texts_it_adds(client) -> None:
    answer = client.get("/api/runtime/notices", headers=HEADERS)
    assert answer.status_code == 200 and answer.headers["content-type"].startswith("text/plain")
    text = answer.text
    assert text.startswith("mibo ") and f"{notices.RULE}\nPython " in text
    # A dependency's own licence, and a text only packaging/notices/ holds.
    assert f"{notices.RULE}\nfastapi " in text and "https://github.com/deedy5/primp/" in text
    assert client.get("/api/runtime/notices").status_code == 403


def test_a_frozen_copy_shows_the_file_its_freeze_wrote(client, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "mibo" / "mibo.exe"))
    notices.shipped().parent.mkdir(parents=True, exist_ok=True)
    notices.shipped().write_text("mibo 9.9.9 includes the software below.\r\n", encoding="utf-8")
    assert client.get("/api/runtime/notices", headers=HEADERS).text == "mibo 9.9.9 includes the software below."


@pytest.mark.parametrize(("system", "program", "folder"), [
    ("win32", "C:/Program Files/mibo/mibo.exe", "C:/Program Files/mibo"),
    ("darwin", "/Applications/mibo.app/Contents/MacOS/mibo", "/Applications/mibo.app/Contents/Resources"),
])
def test_the_file_is_where_the_freeze_puts_it(monkeypatch, system, program, folder) -> None:
    monkeypatch.setattr(sys, "executable", program)
    monkeypatch.setattr(sys, "platform", system)
    assert notices.shipped() == Path(folder) / notices.THIRD_PARTY
