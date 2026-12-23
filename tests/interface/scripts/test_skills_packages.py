"""Settings › Skills › Market (setup/skills.js): skills a publisher ships as one plugin are one tile, which says how
many skills it holds, its licences (mixed said as such) and the worst scan among them; the tile opens to its
skills, each installable on its own; a search still finds a skill in a package and names its package; installing
the rest installs what is missing and names the skill that failed."""
from __future__ import annotations

import hashlib
import json

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.safety import acting
from mibo.skills import market

pytestmark = pytest.mark.browser

COMMIT = "a" * 40
CATEGORY, SUB = "work", "plan"
# Each tile's boxes against the tile's own, for the tiles under `scope`: the tile's columns, and what of its text
# sits outside it (as test_skills_tiles.py measures the installed tiles).
TILES = """
(scope) => {
  const tiles = [...document.querySelectorAll(scope)];
  const outside = tiles.flatMap((tile) => {
    const box = tile.getBoundingClientRect();
    return [...tile.querySelectorAll("*")].filter((node) => {
      const r = node.getBoundingClientRect();
      return r.width && (r.left < box.left - 1 || r.right > box.right + 1 || r.bottom > box.bottom + 1);
    }).map((node) => node.className);
  });
  return { count: tiles.length, outside };
}
"""
GRID = ".skm-pane:not([hidden]) .skm-grid:not([hidden]) > .skm-card"
MEMBERS = ".skm-pane:not([hidden]) .skm-package-skills .skm-grid > .skm-card"
TYPED = """(text) => {
  const search = document.querySelector(".setup-section-skills .skm-search-input");
  search.value = text;
  search.dispatchEvent(new Event("input", { bubbles: true }));
}"""


def _files(name: str) -> dict[str, bytes]:
    return {"SKILL.md": f"---\nname: {name}\ndescription: Does {name}.\n---\n\nSteps.\n".encode()}


def _entry(name: str, zh: str, spdx: str = "MIT", risk: str = "none", commit: str = COMMIT) -> dict:
    listed = {path: hashlib.sha256(data).hexdigest() for path, data in _files(name).items()}
    return {"id": f"someone/{name}", "name": name, "title": {"zh": zh, "en": name},
            "about": {"zh": f"{zh}的说明。", "en": f"Does {name}."}, "publisher": "Someone",
            "source": {"repo": "someone/skills", "path": f"skills/{name}", "commit": commit,
                       "url": f"https://github.com/someone/skills/tree/{commit}/skills/{name}"},
            "licence": {"spdx": spdx, "installable": True}, "fit": "ready", "files": listed,
            "hash": market.listed_hash(listed), "scan": {"risk": risk, "notes": []},
            "category": CATEGORY, "sub": SUB, "popularity": {"stars": 40}, "updated": "2026-11-01"}


def _catalog(home, commit: str = COMMIT) -> None:
    """A refreshed catalog newer than the shipped one: three skills of one plugin, and one skill on its own."""
    skills = [_entry("tidy-notes", "整理笔记", commit=commit), _entry("sort-mail", "分拣邮件", risk="low", commit=commit),
              _entry("plan-week", "安排一周", spdx="Apache-2.0", commit=commit),
              _entry("loose-one", "单独技能", commit=commit)]
    package = {"id": "someone/tidy-kit", "name": "tidy-kit", "title": {"zh": "整理工具", "en": "Tidy kit"},
               "about": {"zh": "整理笔记、邮件与日程。", "en": "Tidies notes, mail and plans."}, "publisher": "Someone",
               "source": {"repo": "someone/skills", "path": "", "commit": COMMIT,
                          "manifest": ".claude-plugin/marketplace.json",
                          "url": f"https://github.com/someone/skills/tree/{COMMIT}"},
               "skills": [s["id"] for s in skills[:3]], "held": 5}
    kept = market._cache_path(home)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"version": market.VERSION, "built_at": "9999", "sources": [], "skills": skills,
                                "packages": [package]}), encoding="utf-8")


def test_a_package_is_one_tile_that_opens_to_its_skills_and_installs_what_is_missing_naming_the_one_that_failed(
        app, browser, monkeypatch):
    _catalog(app.home)
    failing = {"someone/plan-week"}

    async def fetched(home, one):
        if one["id"] in failing:
            raise ValueError("market_fetch_failed")
        return _files(one["name"])

    async def nothing(*args, **kwargs):
        return None

    read = []

    async def reviewer(system, messages):
        read.append(messages[-1]["content"])
        return json.dumps({"turns_on_person": False, "sends_data": False, "why": ""})

    # Nothing leaves the computer: no catalog refresh, no SKILL.md preview, no publisher picture, and the reviewer
    # that reads each skill's text before it is installed is a stand-in that finds nothing.
    monkeypatch.setattr(market, "fetch", fetched)
    for name in ("refresh", "preview", "changed", "mark"):
        monkeypatch.setattr(market, name, nothing)
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    monkeypatch.setattr(market, "_answered", {})
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="zh", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-tabs-line .setup-segments:visible .setup-segment[data-value=market]").click()
    p.locator(".skm-card-package").wait_for()
    page.settle()

    # Looking around: the package's tile and the skill on its own; the package's skills have no tiles of their own.
    shown = p.evaluate(TILES, GRID)
    assert shown == {"count": 2, "outside": []}
    tile = p.locator("[data-package='someone/tidy-kit']")
    assert tile.locator(".skm-card-title").inner_text() == "整理工具"
    assert tile.locator(".skm-card-by").inner_text() == "Someone · 3 个技能"
    assert tile.locator(".skm-badge").all_inner_texts() == ["许可证各不相同", "含低风险项"]
    assert tile.locator("button").inner_text() == "全部安装"

    # A search finds a skill of the package and names the package on its tile.
    p.locator(".skm-search-input").fill("sort-mail")
    p.locator(".skm-card-pack").wait_for()
    assert p.evaluate(TILES, GRID)["count"] == 1
    assert p.locator(".skm-card-pack").inner_text() == "属于技能包“整理工具”"
    p.locator(".skm-search-input").fill("")
    tile.wait_for()

    # The package's own view: its skills as tiles, what the plugin holds beyond them, each licence with its count.
    tile.locator(".skm-card-title").click()
    p.locator(MEMBERS).first.wait_for()
    assert p.locator(".skm-detail-title").inner_text() == "整理工具"
    assert p.evaluate(TILES, MEMBERS) == {"count": 3, "outside": []}
    lead = p.locator(".skm-detail-lead").inner_text()
    assert "该插件共含 5 个技能，市场审核后列出其中 3 个。" in lead
    facts = p.locator(".skm-facts").inner_text()
    assert "许可证各不相同" in facts and "MIT（2）、Apache-2.0（1）" in facts

    # One skill installed on its own: the package is partly installed and offers the rest.
    p.locator(MEMBERS).filter(has_text="整理笔记").locator("button").click()
    page.settle()
    # Its button went with the press: the keys stay on the tile.
    expect(p.locator(MEMBERS).filter(has_text="整理笔记")).to_be_focused()
    assert p.locator(".skm-detail-act .skm-view-only").inner_text() == "已安装 1/3"
    rest = p.locator(".skm-detail-act button")
    assert rest.inner_text() == "安装其余（2）"
    assert sorted(market.installed(app.home)) == ["someone/tidy-notes"]
    assert len(read) == 1 and "name: tidy-notes" in read[0]

    # A skill opened from the package goes back to it, and names it.
    p.locator(MEMBERS).filter(has_text="分拣邮件").locator(".skm-card-title").click()
    back = p.locator(".skm-back")
    assert back.inner_text() == "返回“整理工具”"
    assert p.locator(".skm-facts button", has_text="整理工具").count() == 1
    back.click()
    p.locator(MEMBERS).first.wait_for()

    # The rest: each installed on its own; the one whose download fails is named with why, the other is kept.
    p.locator(".skm-detail-act button").click()
    page.settle()
    failed = p.locator(".skm-detail .skm-failed")
    assert failed.inner_text().splitlines() == ["以下技能未安装：", "安排一周：无法从来源下载。请检查网络后重试。"]
    assert p.locator(".skm-detail-act .skm-view-only").inner_text() == "已安装 2/3"
    assert sorted(market.installed(app.home)) == ["someone/sort-mail", "someone/tidy-notes"]

    # Once it can be fetched, the last one completes the package.
    failing.clear()
    p.locator(".skm-detail-act button").click()
    page.settle()
    assert p.locator(".skm-detail-act .skm-installed").inner_text() == "已全部安装"
    p.locator(".skm-back").click()
    tile.wait_for()
    assert tile.locator(".skm-installed").inner_text() == "已全部安装"
    assert page.missing_words("zh") == []
    assert page.errors == [] and page.refused == []


def test_updating_every_skill_goes_on_past_one_that_fails_and_names_it(app, browser, monkeypatch):
    failing: set[str] = set()

    async def fetched(home, one):
        if one["id"] in failing:
            raise ValueError("market_fetch_failed")
        return _files(one["name"])

    async def nothing(*args, **kwargs):
        return None

    async def reviewer(system, messages):
        return json.dumps({"turns_on_person": False, "sends_data": False, "why": ""})

    monkeypatch.setattr(market, "fetch", fetched)
    for name in ("refresh", "preview", "changed", "mark"):
        monkeypatch.setattr(market, name, nothing)
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    monkeypatch.setattr(market, "_answered", {})
    _catalog(app.home)
    for name in ("tidy-notes", "sort-mail", "plan-week"):
        assert app.post("/api/skills/market", {"install": f"someone/{name}"}).status_code == 200
    _catalog(app.home, "b" * 40)
    failing.add("someone/tidy-notes")
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="zh", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.get_by_role("button", name="全部更新（3）").click()
    named = p.locator(".setup-section-skills .skm-failed")
    named.wait_for()
    page.settle()
    assert named.inner_text().splitlines() == ["以下技能未更新：", "整理笔记：无法从来源下载。请检查网络后重试。"]
    assert {ident: mine["commit"][0] for ident, mine in market.installed(app.home).items()} == {
        "someone/tidy-notes": "a", "someone/sort-mail": "b", "someone/plan-week": "b"}
    # Once it can be fetched, the one left is updated and the line goes.
    failing.clear()
    p.get_by_role("button", name="全部更新（1）").click()
    named.wait_for(state="hidden")
    page.settle()
    assert market.installed(app.home)["someone/tidy-notes"]["commit"] == "b" * 40
    assert page.missing_words("zh") == [] and page.errors == []


def test_a_market_search_waits_until_the_typing_stops(app, browser, monkeypatch):
    _catalog(app.home)

    async def nothing(*args, **kwargs):
        return None

    for name in ("refresh", "preview", "changed", "mark"):
        monkeypatch.setattr(market, name, nothing)
    monkeypatch.setattr(market, "_answered", {})
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="zh", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-tabs-line .setup-segments:visible .setup-segment[data-value=market]").click()
    p.locator(".skm-card-package").wait_for()
    page.settle()
    # Stopped before typing: an installed clock otherwise moves on with real time.
    p.clock.install()
    p.clock.pause_at(p.evaluate("() => Date.now()") + 1000)
    tiles = f"() => document.querySelectorAll('{GRID}').length"
    p.evaluate(TYPED, "sort")
    p.clock.run_for(100)
    p.evaluate(TYPED, "sort-mail")
    p.clock.run_for(119)
    assert p.evaluate(tiles) == 2
    p.clock.run_for(1)
    assert p.evaluate(tiles) == 1
