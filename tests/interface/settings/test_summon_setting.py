"""The shortcut that opens the small chat over any program, as Settings and the chat set it (panels/summon.py), and what
the small chat may add with a press: the window that was in front, given to the app's own page alone."""
from __future__ import annotations

import types

import pytest
from harness.app import TOKEN

from mibo.app import welcome
from mibo.panels import compose
from mibo.panels.page import WINDOW_HEADER

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


class Keys:
    """window/summon.Summon as the page asks it; `others` are the keys that cannot be had, and why."""

    def __init__(self, **others) -> None:
        self.others, self.on, self.keys = others, True, "Ctrl+Alt+Space"

    def state(self) -> dict:
        return {"on": self.on, "keys": self.keys, "why": self.others.get(self.keys, "") if self.on else ""}

    def turn(self, on: bool) -> None:
        self.on = on

    def change(self, keys: str) -> None:
        if keys in self.others:
            raise ValueError(f"summon_{self.others[keys]}")
        self.on, self.keys = True, keys


@pytest.fixture
def keys(client):
    made = Keys(**{"Ctrl+Alt+Q": "taken"})
    client.app.state.window = types.SimpleNamespace(summon=made, front_window=0, frame_key="own", compact_key="small",
                                                    is_own_page=lambda key: key == "own")
    return made


def test_without_a_window_that_can_have_keys_there_is_none_to_set(client) -> None:
    assert client.get("/api/summon", headers=HEADERS).json() == {"available": False}
    refused = client.post("/api/summon", json={"on": True}, headers=HEADERS)
    assert (refused.status_code, refused.json()) == (400, {"error": "summon_unavailable"})


def test_it_is_turned_off_and_on_and_its_keys_are_changed(client, keys) -> None:
    def save(**change):
        return client.post("/api/summon", json=change, headers=HEADERS)

    assert client.get("/api/summon", headers=HEADERS).json() == {"available": True, "on": True, "keys": "Ctrl+Alt+Space", "why": ""}
    assert save(on=False).json()["on"] is False
    assert save(keys="Ctrl+Alt+M").json() == {"available": True, "on": True, "keys": "Ctrl+Alt+M", "why": ""}
    refused = save(keys="Ctrl+Alt+Q")
    assert (refused.status_code, refused.json()) == (400, {"error": "summon_taken"}) and keys.keys == "Ctrl+Alt+M"


def test_the_chat_changes_the_keys_as_the_person_names_them(client, keys) -> None:
    def change(item: str, value: str) -> str:
        return client.post("/api/settings", headers=HEADERS, json={
            "conversation": "main", "do": "change", "item": item, "value": value}).json()["status"]

    assert change("device/summon-keys", "ctrl + alt + m") == "changed" and keys.keys == "Ctrl+Alt+M"
    assert change("device/summon-keys", "Ctrl+Alt+Q") == "failed" and keys.keys == "Ctrl+Alt+M"
    assert change("device/summon", "off") == "changed" and keys.on is False


def test_the_window_in_front_is_pictured_only_as_the_apps_own_page_asks(client, keys, monkeypatch) -> None:
    taken = []
    monkeypatch.setattr(compose, "clipboard_kind", lambda: "")
    monkeypatch.setattr(compose, "window_picture", lambda hwnd: taken.append(hwnd) or b"picture")
    own = {**HEADERS, WINDOW_HEADER: "small"}
    # None was in front.
    assert client.post("/api/compose/window", json={}, headers=own).json() == {"error": "compose_unavailable"}
    client.app.state.window.front_window = 70
    # What can be added is listed without a look at it.
    assert "window" in client.get("/api/compose", headers=own).json() and taken == []
    assert client.post("/api/compose/window", json={}, headers=HEADERS).status_code == 400 and taken == []
    assert client.post("/api/compose/window", json={}, headers=own).json() == {"picture": "cGljdHVyZQ=="} and taken == [70]
