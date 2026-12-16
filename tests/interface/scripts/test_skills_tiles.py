"""Settings › Skills (setup/skills.js): the installed skills are tiles in a grid, each tile holds its own text and
its own switch, and a skill with no title in the page's language is shown by its name; the built-in skills are a tab
of their own, in groups, with a switch and no remove, and one a folder of the person's own replaces says so."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from harness.page import measured

from mibo.panels import skills as panel

pytestmark = pytest.mark.browser

LONG = "a-very-long-skill-title-" * 6
# Each tile's boxes against the tile's own: the tile's columns, and what of its text sits outside it.
TILES = """
(() => {
  const tiles = [...document.querySelectorAll(".skm-pane:not([hidden]) .skm-grid > .skm-card")];
  const outside = tiles.flatMap((tile) => {
    const box = tile.getBoundingClientRect();
    return [...tile.querySelectorAll("*")].filter((node) => {
      const r = node.getBoundingClientRect();
      return r.width && (r.left < box.left - 1 || r.right > box.right + 1 || r.bottom > box.bottom + 1);
    }).map((node) => node.className);
  });
  return { count: tiles.length, columns: new Set(tiles.map((tile) => Math.round(tile.getBoundingClientRect().left))).size, outside };
})()
"""


def test_installed_skills_are_a_grid_of_tiles_that_keep_their_text_and_each_switch_turns_its_skill_off(app, browser, monkeypatch):
    # No model is asked for a Chinese title: the skill without one is shown as it is.
    async def no_titles(*args):
        return None

    monkeypatch.setattr(panel, "_title", no_titles)
    for name, about in (("packing-list", "Pack for a trip."), (LONG[:60], "A very long description. " * 40),
                        ("notes-helper", "x" * 300), ("plain-skill", "No Chinese title."),
                        ("trip-plan", "Plan a trip my way.")):
        folder = Path(os.environ["AGENT_HOME"]) / "skills" / name
        folder.mkdir(parents=True)
        titled = "" if name == "plain-skill" else "metadata:\n  mibo-title-zh: 行李清单\n  mibo-description-zh: 说明\n"
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {about}\n{titled}---\n\nSteps.\n",
                                         encoding="utf-8")
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="zh", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".skm-grid > .skm-card").first.wait_for()
    page.settle()

    shown = p.evaluate(TILES)
    # Installed holds what was added, no built-in skill among them.
    assert shown["count"] == 5 and shown["columns"] >= 3
    assert shown["outside"] == []
    assert p.locator(".skm-pane:not([hidden]) [data-item^='builtin-']").count() == 0

    # No title in Chinese: its name, once.
    plain = p.locator("[data-item=skill-plain-skill]")
    assert plain.locator(".skm-card-title").inner_text() == "plain-skill"
    assert plain.locator(".skm-card-by").inner_text() == ""

    switch = p.locator("#setup-switch-skill-packing-list")
    assert switch.is_checked()
    switch.click()
    page.settle()
    assert not p.locator("#setup-switch-skill-packing-list").is_checked()
    assert {row["name"]: row["on"] for row in app.get("/api/skills").json()["skills"]}["packing-list"] is False

    # “Built in”: the built-in skills under their group headings, a switch on each and no remove.
    p.locator(".skm-head .setup-segment[data-value=builtin]").click()
    page.settle()
    built = p.evaluate(TILES)
    assert built["count"] == len(app.get("/api/skills").json()["builtin"]) and built["outside"] == []
    assert p.locator(".skm-pane:not([hidden]) .skm-group-title").count() == len(panel.GROUPS)
    assert p.locator(".skm-pane:not([hidden]) .setup-word-off").count() == 0
    research = p.locator("[data-item=builtin-research-brief]")
    # Its title from the interface's own words, its name under it.
    assert research.locator(".skm-card-title").inner_text() == "调研与比较"
    assert research.locator(".skm-card-by").inner_text() == "research-brief"
    assert research.locator(".skm-tag").count() == 0
    research.locator(".setup-switch").click()
    page.settle()
    assert {row["name"]: row["on"] for row in app.get("/api/skills").json()["builtin"]}["research-brief"] is False
    # The one their own folder replaces: no switch, and the words that say so.
    replaced = p.locator("[data-item=builtin-trip-plan]")
    assert replaced.locator(".setup-switch").count() == 0
    assert replaced.locator(".skm-tag").inner_text() == "已由同名的自定义技能取代"
    assert page.errors == [] and page.refused == []
