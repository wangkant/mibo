"""Settings › Skills (setup/skills.js): a skill that brings its MCP server offers it once installed; declined, the skill
stays installed and its page keeps the offer, which opens the server's form among the connectors (setup/tools.js),
whose press installs it from the skill's entry and goes on to the sign-in."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from harness.wait import until

from mibo.connectors import mcp_hub, mcp_tools
from mibo.connectors.mcp_client import McpError
from mibo.safety import acting
from mibo.skills import market

pytestmark = pytest.mark.browser

COMMIT = "a" * 40
SKILL_ID = "someone/notes-digest"
FILES = {"SKILL.md": b"---\nname: notes-digest\ndescription: Sums up the week's notes.\n---\n\nUse the notes tools.\n"}
NOTES = {"server": {"name": "io.github.someone/notes", "description": "", "version": "",
                    "repository": {"url": "https://github.com/someone/kit"},
                    "remotes": [{"type": "streamable-http", "url": "https://mcp.notes.example/mcp"}]},
         "listing": {"name": "notes", "owner": "someone", "signin": True}}
WORDS = json.loads((Path(__file__).resolve().parents[3] / "mibo" / "locales" / "en.json").read_text(encoding="utf-8"))


def _catalog(home) -> None:
    listed = {path: hashlib.sha256(data).hexdigest() for path, data in FILES.items()}
    entry = {"id": SKILL_ID, "name": "notes-digest", "title": {"zh": "笔记摘要", "en": "Notes digest"},
             "about": {"zh": "汇总本周笔记。", "en": "Sums up the week's notes."}, "publisher": "Someone",
             "source": {"repo": "someone/kit", "path": "skills/notes-digest", "commit": COMMIT,
                        "url": f"https://github.com/someone/kit/tree/{COMMIT}/skills/notes-digest"},
             "licence": {"spdx": "MIT", "installable": True}, "fit": "ready", "files": listed,
             "hash": market.listed_hash(listed), "scan": {"risk": "none", "notes": []},
             "category": "work", "sub": "plan", "popularity": {"stars": 40}, "updated": "2026-11-01", "servers": [NOTES]}
    kept = market._cache_path(home)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"version": market.VERSION, "built_at": "9999", "sources": [], "skills": [entry]}),
                    encoding="utf-8")


def test_a_skill_offers_its_server_once_installed_and_its_page_keeps_the_offer(app, browser, monkeypatch):
    async def fetched(home, one):
        return dict(FILES)

    async def nothing(*args, **kwargs):
        return None

    async def reviewer(system, messages):
        return json.dumps({"turns_on_person": False, "sends_data": False, "why": ""})

    async def refused(self, timeout):
        raise McpError("oauth", "401")
    signed = []
    # Nothing leaves the computer: no catalog refresh or preview, a reviewer that finds nothing, a server that asks for
    # a sign-in, and the sign-in kept rather than opened.
    monkeypatch.setattr(market, "fetch", fetched)
    for name in ("refresh", "preview", "changed"):
        monkeypatch.setattr(market, name, nothing)
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    monkeypatch.setattr(market, "_answered", {})
    monkeypatch.setattr(mcp_hub.Connection, "open", refused)
    monkeypatch.setattr(mcp_hub.Hub, "sign_in", lambda self, name, callback, lang: signed.append(name))
    _catalog(app.home)
    app.post("/api/look/toured")
    page = browser.open(app, lang="en", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    tile = p.locator(f"[data-entry='{SKILL_ID}']")
    tile.wait_for()
    page.settle()

    # Installed, the skill offers its server; declined, the skill alone stays installed.
    tile.locator(".setup-button").click()
    ask = p.locator("dialog.confirm")
    ask.wait_for()
    skills = WORDS["setup_skills"]
    assert ask.locator(".confirm-title").inner_text() == skills["serverAsk"]
    assert "Notes digest works with notes" in ask.locator(".confirm-text").inner_text()
    assert ask.locator(".confirm-ok").inner_text() == skills["serverOk"]
    ask.locator(".confirm-btn:not(.confirm-ok)").click()
    assert sorted(market.installed(app.home)) == [SKILL_ID]
    assert mcp_tools.load_config(app.home)["mcpServers"] == {}

    # Its page keeps the offer, which opens the server's own form, named as the skill's publisher's.
    p.locator(".skm-list [data-skill='notes-digest'] .skm-open").click()
    detail = p.locator(".setup-section-skills .skm-detail")
    offer = detail.locator(".skm-fact button", has_text=skills["connectorGet"].replace("{name}", "notes"))
    offer.click()
    form = p.locator(".setup-section-tools .skm-detail")
    form.wait_for()
    assert WORDS["setup_tools"]["skillNote"] in form.inner_text()
    assert "https://mcp.notes.example/mcp" in form.inner_text()
    form.locator(".setup-button-primary").click()
    until(lambda: "notes" in mcp_tools.load_config(app.home)["mcpServers"], seconds=15, step=0.1, what="the server")
    until(lambda: signed == ["notes"], seconds=15, step=0.1, what="the sign-in")
    assert app.get("/api/skills/market").json()["skills"][0]["servers"][0]["installed"] == "notes"
    assert page.missing_words("en") == []
    assert page.errors == [] and page.refused == []
