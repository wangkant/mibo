"""`mibo erase` leaves nothing of a person but their backups (panels/desk.py): what the uninstaller runs once they asked for
it, and what anybody can run who installed with pip or removes the macOS app."""
from __future__ import annotations

import sys
from pathlib import Path

import keyring
import pytest

from mibo import cli
from mibo.app import running
from mibo.panels import desk
from mibo.shell import netguard, scratch
from mibo.store import secretstore, settingsfile
from mibo.text import i18n
from mibo.window import autostart


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("AGENT_HOME", str(home))
    settingsfile.write(home, {"LLM_API_KEY": "sk-made-up", "PERSONA_NAME": "Mibo"})
    (home / "persona.txt").write_text("calm", encoding="utf-8")
    (home / "skills" / "mine").mkdir(parents=True)
    (home / "skills" / "mine" / "SKILL.md").write_text("x", encoding="utf-8")
    running.take(home, restart=False).release()
    secretstore.follow(home, desk.key_names(home))
    turned: list[bool] = []
    monkeypatch.setattr(autostart, "supported", lambda: True)
    monkeypatch.setattr(autostart, "status", lambda home: "on")
    monkeypatch.setattr(autostart, "set_login", lambda home, on: turned.append(on) or "")
    return home, turned


def test_nothing_is_left_in_the_home_the_store_or_the_sign_in(home):
    home, turned = home
    assert cli.main(["erase", "--yes"]) == 0
    assert not home.exists() and turned == [False]
    assert [name for name in (secretstore.MARK, "LLM_API_KEY")
            if keyring.get_password(secretstore.service(home), name)] == []
    assert cli.main(["erase", "--yes"]) == 0, "a second time there is nothing to do"


def test_a_clone_it_runs_from_keeps_the_program(home):
    home, _ = home
    (home / "mibo").mkdir()
    for name in ("pyproject.toml", "mibo/__init__.py"):
        (home / name).write_text("", encoding="utf-8")
    assert cli.main(["erase", "--yes"]) == 0
    assert sorted(path.name for path in home.iterdir()) == ["mibo", "pyproject.toml"]


@pytest.mark.skipif(sys.platform != "win32", reason="the stronger limits are Windows'")
def test_the_stronger_limits_go_too_or_their_record_stays_when_the_prompt_is_declined(home, monkeypatch, capsys):
    home, _ = home
    record = home / "runtime" / "desktop" / netguard.RECORD
    record.write_text('{"on": true}', encoding="utf-8")
    monkeypatch.setattr(netguard, "elevate", lambda on, desktop: "cancelled")
    assert cli.main(["erase", "--yes"]) == 1
    assert capsys.readouterr().out.strip() == str(record)
    assert [path for path in home.rglob("*") if path.is_file()] == [record]

    def off(on, desktop) -> str:
        record.write_text(f'{{"on": {str(on).lower()}}}', encoding="utf-8")
        return ""

    monkeypatch.setattr(netguard, "elevate", off)
    assert cli.main(["erase", "--yes"]) == 0 and not home.exists()


def test_the_files_the_chats_worked_on_outside_the_home_go(home):
    home, _ = home
    draft = Path(scratch.made(home, "c1")) / "tax return.txt"
    draft.write_text("private", encoding="utf-8")
    assert cli.main(["erase", "--yes"]) == 0
    assert not draft.exists() and not scratch.root(home).exists()


def test_the_backups_stay(home):
    home, _ = home
    (home / "backups").mkdir()
    (home / "backups" / "mibo-backup-1.zip").write_bytes(b"x")
    assert cli.main(["erase", "--yes"]) == 0
    assert [path.name for path in home.iterdir()] == ["backups"]


def test_without_a_yes_or_while_the_app_is_open_nothing_goes(home, capsys):
    home, turned = home
    assert cli.main(["erase"]) == 1
    assert capsys.readouterr().out.strip() == i18n.t("start.eraseAsk", "en", path=home)
    lock = running.take(home, restart=False)
    try:
        assert cli.main(["erase", "--yes"]) == 1
    finally:
        lock.release()
    assert (home / "persona.txt").is_file() and turned == []
