"""`mibo quit` closes the app that runs for the home, by the app's own way out, and says when it stayed: what the
installer and the uninstaller ask before they touch the program (packaging/windows/mibo.iss)."""
from __future__ import annotations

import json
import types
from pathlib import Path

import httpx
import pytest

from mibo import cli
from mibo.app import running
from mibo.store.storage import FileLock

PAGE = "http://127.0.0.1:4321"


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def app(home: Path):
    """The home's lock, held as the running app holds it."""
    lock = running.take(home, restart=False)
    assert lock is not None
    yield lock
    lock.release()


@pytest.fixture
def clock(monkeypatch):
    """The wait in no time: what a sleep would take passes at once."""
    now = types.SimpleNamespace(at=0.0, then=lambda: None)

    def sleep(seconds: float) -> None:
        now.at += seconds
        now.then()

    monkeypatch.setattr(running, "time", types.SimpleNamespace(monotonic=lambda: now.at, sleep=sleep))
    return now


def _opened(home: Path) -> None:
    running.page_info(home).write_text(json.dumps({"url": f"{PAGE}/#token=abc"}), encoding="utf-8")


def _answering(monkeypatch, answers) -> list[tuple[str, str]]:
    asked = []

    def post(url, *, json, timeout, trust_env, headers):
        asked.append((url, headers[running.TOKEN_HEADER]))
        return answers()

    monkeypatch.setattr(running.httpx, "post", post)
    return asked


def test_the_open_app_is_asked_with_its_own_token_and_waited_for(home, app, clock, monkeypatch):
    _opened(home)
    asked = _answering(monkeypatch, lambda: httpx.Response(200, json={"ok": True}))
    # The app lets its home go a second after its answer.
    clock.then = lambda: clock.at >= 1 and app.release()
    assert cli.main(["quit"]) == 0
    assert asked == [(f"{PAGE}/api/exit", "abc")], "asked once"
    assert clock.at >= 1


def test_an_app_finishing_a_reply_for_an_update_is_waited_for_as_long_as_it_says_so(home, app, clock, monkeypatch):
    """The installer asks once the new version is unpacked; a reply begun meanwhile is not cut off (updates.finishing)."""
    _opened(home)
    asked = _answering(monkeypatch, lambda: httpx.Response(
        200, json={"ok": True, "finishing": clock.at < 2 * running.QUIT_WAIT_S}))
    clock.then = lambda: clock.at >= 2.5 * running.QUIT_WAIT_S and app.release()
    assert cli.main(["quit"]) == 0
    assert len(asked) > 1 and clock.at >= 2.5 * running.QUIT_WAIT_S


def test_an_app_still_opening_is_asked_once_it_has_its_address(home, app, clock, monkeypatch):
    asked = _answering(monkeypatch, lambda: app.release() or httpx.Response(200, json={"ok": True}))
    clock.then = lambda: clock.at >= 1 and not asked and _opened(home)
    assert cli.main(["quit"]) == 0 and len(asked) == 1


def test_an_app_that_stays_is_said_and_not_taken_for_closed(home, app, clock, monkeypatch, capsys):
    def refuse():
        raise httpx.ConnectError("no answer")

    _opened(home)
    asked = _answering(monkeypatch, refuse)
    assert cli.main(["quit"]) == 1
    assert len(asked) > 1 and capsys.readouterr().out.strip()
    assert clock.at >= running.QUIT_WAIT_S


def test_with_nothing_running_there_is_nothing_to_do(home, monkeypatch):
    asked = _answering(monkeypatch, lambda: httpx.Response(200, json={"ok": True}))
    assert cli.main(["quit"]) == 0
    assert not home.exists(), "no home is made for it"
    running.take(home, restart=False).release()
    _opened(home)
    assert cli.main(["quit"]) == 0 and asked == []
    # The home is left free for the next start.
    FileLock(running.page_info(home).with_suffix(".lock"), timeout=0).acquire().release()
