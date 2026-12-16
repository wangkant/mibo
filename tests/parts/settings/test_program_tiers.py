"""Settings › Privacy & security, a kept program's tier (panels/programs.py /api/programs): fixed by the program's category
as Claude's computer use fixes it, so a tier above it is refused from every page, the app window's own included; one
an earlier version kept above it reads as the category's, and the page is told the most each row may be set to."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.shell import guards

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="other programs' windows are worked on Windows only")

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
OWN = {**HEADERS, "X-Mibo-Window": "own"}
BROWSER = {"key": "c:\\browsers\\chrome.exe", "name": "Chrome", "exe": "C:\\Browsers\\chrome.exe", "tier": "full"}
EDITOR = {"key": "c:\\editors\\code.exe", "name": "Code", "exe": "C:\\Editors\\Code.exe", "tier": "click"}
PAINT = {"key": "c:\\windows\\mspaint.exe", "name": "Paint", "exe": "C:\\Windows\\mspaint.exe", "tier": "view"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The app with a window whose own page sends the key "own", the programs an earlier version kept already in its
    home, and the guards placed on nothing."""
    from mibo.desk import grants as g
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    monkeypatch.setattr(guards.Keeper, "keep", lambda self: self.read())
    workspace = welcome.Workspace(tmp_path / "home")
    desktop = workspace.home / "runtime" / "desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    (desktop / g.DESK_FILE).write_text(json.dumps({"grants": [BROWSER, EDITOR, PAINT]}), encoding="utf-8")
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    yield TestClient(app, base_url="http://127.0.0.1")
    workspace.close()


def _tiers(client) -> dict:
    return {row["name"]: (row["tier"], row["most"]) for row in client.get("/api/programs", headers=HEADERS).json()[
        "grants"]}


def test_a_tier_above_the_programs_category_is_refused_from_every_page(client):
    # The browser an earlier version raised to full reads as its category's, look only.
    assert _tiers(client) == {"Chrome": ("view", "view"), "Code": ("click", "click"), "Paint": ("view", "full")}
    for key, tier in ((BROWSER["key"], "click"), (BROWSER["key"], "full"), (EDITOR["key"], "full")):
        for headers in (HEADERS, OWN):
            refused = client.post("/api/programs", headers=headers, json={"tier": {"key": key, "tier": tier}})
            assert refused.status_code in (400, 403), (key, tier)
    assert _tiers(client) == {"Chrome": ("view", "view"), "Code": ("click", "click"), "Paint": ("view", "full")}


def test_a_tier_is_lowered_from_this_computer_and_raised_back_to_its_category_only_from_the_own_page(client):
    lowered = client.post("/api/programs", headers=HEADERS, json={"tier": {"key": EDITOR["key"], "tier": "view"}})
    assert lowered.status_code == 200
    raise_ = {"tier": {"key": PAINT["key"], "tier": "full"}}
    assert client.post("/api/programs", headers=HEADERS, json=raise_).status_code == 403
    assert client.post("/api/programs", headers=OWN, json=raise_).status_code == 200
    assert _tiers(client) == {"Chrome": ("view", "view"), "Code": ("view", "click"), "Paint": ("full", "full")}
