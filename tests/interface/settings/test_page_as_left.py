"""panels/appsettings.py: how the page was left, for its next start (PAGE), kept with the app's own settings, each value
checked as it is written and as it is read; and a setting the chat is asked to change on a system where it does nothing."""
from __future__ import annotations

import pytest
from harness.app import TOKEN

from mibo.app import welcome

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


def _left(client) -> dict:
    return client.get("/api/state", headers=HEADERS).json()["page"]


def test_what_the_page_kept_comes_back_with_the_state_beside_the_other_settings(client, workspace) -> None:
    assert _left(client) == {}
    welcome.save_app_settings(workspace.desktop, pet="mibo")
    for change in ({"read": 12}, {"side": "collapsed"}, {"read": 14}):
        assert client.post("/api/page", json=change, headers=HEADERS).json() == {"ok": True}
    assert _left(client) == {"read": 14, "side": "collapsed"}
    # Another window tells late of what it had shown before: read stays read.
    assert client.post("/api/page", json={"read": 13, "side": "open"}, headers=HEADERS).json() == {"ok": True}
    assert _left(client) == {"read": 14, "side": "open"}
    assert welcome.app_settings(workspace.desktop)["pet"] == "mibo"


@pytest.mark.parametrize("change", [{"read": -1}, {"read": "12"}, {"read": True}, {"side": "wide"},
                                    {"links": "system"}, {"side": "open", "toured": True}])
def test_a_value_that_is_none_of_the_pages_is_refused_whole(client, workspace, change) -> None:
    assert client.post("/api/page", json=change, headers=HEADERS).status_code == 400
    assert _left(client) == {} and "page" not in welcome.app_settings(workspace.desktop)


@pytest.mark.parametrize("kept, read", [({"read": "x", "side": "open", "z": 1}, {"side": "open"}), ([1], {}), ("x", {})])
def test_a_file_changed_by_hand_gives_only_what_the_page_can_take(client, workspace, kept, read) -> None:
    welcome.save_app_settings(workspace.desktop, page=kept)
    assert _left(client) == read
