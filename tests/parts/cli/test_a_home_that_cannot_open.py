"""A start whose data folder cannot be opened, or whose disk is full, says so in the person's words: with no terminal in
a dialog, since no log can be kept there (app/running.py)."""
from __future__ import annotations

import errno
import io
import sqlite3
import sys
from pathlib import Path

import pytest

from mibo.app import running
from mibo.text import i18n, langs
from mibo.window import app


@pytest.fixture
def told(monkeypatch) -> list[str]:
    """What the dialogs of a start with no terminal said."""
    said: list[str] = []
    monkeypatch.setattr(app, "alert", said.append)
    monkeypatch.setattr(langs, "unheard", lambda: True)
    return said


@pytest.mark.parametrize("number, key", [(errno.ENOENT, "start.noHome"), (errno.EACCES, "start.noHome"),
                                         (errno.ENOSPC, "start.diskFull")])
def test_a_home_that_cannot_be_opened_is_named_with_the_reason(tmp_path, monkeypatch, told, capsys, number, key):
    home = tmp_path / "gone" / "home"
    monkeypatch.setenv("AGENT_HOME", str(home))

    def refused(path: Path) -> None:
        raise OSError(number, "the reason", str(path))

    monkeypatch.setattr(running, "secure_home", refused)
    assert running.main([]) == 1
    assert told == [i18n.t(key, "en", path=home, reason="the reason")]
    assert capsys.readouterr().out.strip() == told[0] and not home.exists()


class Full(io.StringIO):
    def write(self, text: str) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")


@pytest.mark.parametrize("error", [OSError(errno.ENOSPC, "No space left on device"),
                                   sqlite3.OperationalError("database or disk is full")])
def test_a_full_disk_is_said_although_the_log_takes_nothing(tmp_path, monkeypatch, told, error):
    desktop = tmp_path / "home" / "runtime" / "desktop"
    monkeypatch.setattr(sys, "stderr", Full())
    try:
        raise error
    except Exception:
        assert running.broken(desktop, "en") == 1
    assert told == [i18n.t("start.diskFull", "en", path=tmp_path / "home")]


def test_any_other_error_names_the_log(tmp_path, told, capsys):
    try:
        raise RuntimeError("something else")
    except RuntimeError:
        assert running.broken(tmp_path, "en") == 1
    assert told == [i18n.t("cli.broken", "en", log=tmp_path / "app.log")]
    assert "something else" in capsys.readouterr().err
