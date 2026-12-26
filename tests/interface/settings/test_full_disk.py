"""A full disk is what the page says, for a setting that could not be written and for a message (store/storage.py
disk_full), in place of an internal error or a fault of the app."""
from __future__ import annotations

import errno
import sqlite3

import pytest
from harness.app import TOKEN
from harness.turn import run_turn

from mibo.app import workspace as workspaces
from mibo.model import spend
from mibo.store.appfiles import TOKEN_HEADER

FULL = [OSError(errno.ENOSPC, "No space left on device"), sqlite3.OperationalError("database or disk is full")]


def _refusing(monkeypatch, error: Exception) -> None:
    def refuse(runtime, value):
        raise error

    monkeypatch.setattr(spend, "set_limit", refuse)


@pytest.mark.parametrize("error", FULL)
def test_a_setting_that_found_no_room_is_refused_for_it(client, monkeypatch, error):
    _refusing(monkeypatch, error)
    refused = client.post("/api/usage/limit", json={"limit": None}, headers={TOKEN_HEADER: TOKEN})
    assert (refused.status_code, refused.json()) == (507, {"error": "disk_full"})


def test_any_other_failure_of_the_disk_is_not_taken_for_it(client, monkeypatch):
    _refusing(monkeypatch, PermissionError(errno.EACCES, "held"))
    with pytest.raises(PermissionError):
        client.post("/api/usage/limit", json={"limit": None}, headers={TOKEN_HEADER: TOKEN})


@pytest.mark.parametrize("error", FULL)
def test_a_message_that_found_no_room_says_so_and_not_that_the_app_is_at_fault(error):
    assert workspaces.chat_failure(error) == "disk_full"
    assert workspaces.chat_failure(TypeError("a fault")) == "app_failed"


@pytest.mark.parametrize("error", FULL)
def test_a_reply_that_found_no_room_says_so_and_not_that_the_model_is_at_fault(app, monkeypatch, error):
    async def no_room(self, history, pkey):
        raise error
    monkeypatch.setattr(type(app.workspace.character.agent), "_past", no_room)
    assert run_turn(app, "Hello?").status == 502
    (asked,) = app.get("/api/chat/history").json()["messages"]
    assert asked["failed"] == "disk_full"
