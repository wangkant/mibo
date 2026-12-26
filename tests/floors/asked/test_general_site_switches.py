"""A no the person once said to an earlier version, for a site or for every site, still holds: from the first start without the
browser that version had, a Never allow row of the rule table stands for it (app/pastbrowser.py). It is taken back only from
the app's own page, never by the character, and a row they gave the site since is no way round it."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo import acting, cardwait, welcome
from mibo import setup_wizard as sw
from mibo.app import pastbrowser
from mibo.rules import EVERY, Rules
from mibo.web import gate

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
SITE = "douyin.com"


def said_no(desktop, site: str, how: str) -> None:
    """The no as the earlier version kept it, for one site or with "" for every one."""
    desktop.mkdir(parents=True, exist_ok=True)
    name, kept = (pastbrowser.SITES, {site: {"state": "in", how: False}}) if site else (pastbrowser.EVERY_SITE, {how: False})
    (desktop / name).write_text(json.dumps(kept), encoding="utf-8")


@pytest.mark.parametrize("how", pastbrowser.REFUSED)
@pytest.mark.parametrize("site", ["", SITE])
def test_a_no_to_reading_a_site_becomes_a_row_that_closes_it(tmp_path, site, how):
    desktop = tmp_path / "runtime" / "desktop"
    said_no(desktop, site, how)
    Rules(desktop).put({"kind": "site", "key": SITE, "decision": "allow", "by": "question"})
    pastbrowser.keep_refusals(desktop)
    assert gate.Allowed(desktop).decision(SITE) == "deny"
    assert gate.Allowed(desktop).decision("bilibili.com") == ("" if site else "deny")
    assert [(row["key"], row["by"]) for row in Rules(desktop).rows("site") if row["decision"] == "deny"] == [(site or EVERY, "earlier")]


def test_a_site_they_said_no_such_thing_of_gets_no_row(tmp_path):
    desktop = tmp_path / "runtime" / "desktop"
    desktop.mkdir(parents=True)
    (desktop / pastbrowser.SITES).write_text(json.dumps({SITE: {"state": "in", "how": "signin", "task": True}}), encoding="utf-8")
    pastbrowser.keep_refusals(desktop)
    assert Rules(desktop).rows() == []


@pytest.mark.parametrize("site", ["", SITE])
def test_it_is_taken_back_only_from_the_apps_own_page_and_never_by_the_character(tmp_path, monkeypatch, site):
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": "把任务中读取打开", "at": 0}])  # copy: voice

    async def never(*args, **kwargs):
        raise AssertionError("nothing to ask: the character cannot change it")

    monkeypatch.setattr(cardwait.Card, "ask", never)
    workspace = welcome.Workspace(tmp_path / "home")
    said_no(workspace.desktop, site, "task")
    pastbrowser.keep_refusals(workspace.desktop)
    try:
        app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
        app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", notify=lambda *_a, **_k: None)
        client = TestClient(app, base_url="http://127.0.0.1")
        tried = client.post("/api/settings", headers=HEADERS, json={
            "conversation": "main", "do": "change", "item": "privacy/rules", "value": "on"}).json()
        assert tried["status"] != "changed"
        (row,) = Rules(workspace.desktop).rows("site")
        refused = client.post("/api/rules", headers=HEADERS, json={"remove": row["id"]})
        assert refused.json()["error"] == "local_only" and gate.Allowed(workspace.desktop).decision(SITE) == "deny"
        taken = client.post("/api/rules", headers={**HEADERS, "X-Mibo-Window": "own"}, json={"remove": row["id"]})
        assert taken.status_code == 200 and gate.Allowed(workspace.desktop).decision(SITE) == ""
    finally:
        workspace.close()
