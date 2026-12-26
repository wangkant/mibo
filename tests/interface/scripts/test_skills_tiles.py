"""Settings › Skills (setup/skills.js): the installed skills are rows, each holds its own text and its own switch; one
from the available ones is called as it is there, and another with no title in the page's language by its name. Under them the
available ones keep the catalog's order, less what is installed. A skill is written, and changed, in a
form on the page, which asks for each part."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.panels import skills as panel
from mibo.skills import market, store

pytestmark = pytest.mark.browser

LONG = "a-very-long-skill-title-" * 6
# The rows in sight, how far down each starts, and what of their text sits outside them.
ROWS = """
(() => {
  const rows = [...document.querySelectorAll(".skm-list > .skm-entry")];
  const outside = rows.flatMap((row) => {
    const box = row.getBoundingClientRect();
    // The cross hangs over the edge so that its mark stands on it.
    return [...row.querySelectorAll("*:not(.setup-word-off, .setup-word-off *)")].filter((node) => {
      const r = node.getBoundingClientRect();
      return r.width && (r.left < box.left - 1 || r.right > box.right + 1 || r.bottom > box.bottom + 1);
    }).map((node) => node.className);
  });
  return { count: rows.length, tops: new Set(rows.map((row) => Math.round(row.getBoundingClientRect().top))).size, outside };
})()
"""


@pytest.fixture(autouse=True)
def _no_titles(monkeypatch):
    """No model is asked for a Chinese title: a skill without one is shown as it is."""
    async def none(*args):
        return None
    monkeypatch.setattr(panel, "_title", none)


def test_installed_skills_are_rows_that_keep_their_text_and_each_switch_turns_its_skill_off(app, browser):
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
    p.locator(".skm-list > .skm-entry").first.wait_for()
    page.settle()

    shown = p.evaluate(ROWS)
    assert shown["count"] == shown["tops"] == 5
    assert shown["outside"] == []

    # No title in Chinese: its name, once.
    plain = p.locator("[data-skill=plain-skill]")
    assert plain.locator(".skm-open").inner_text() == "plain-skill"

    switch = p.locator("#setup-switch-skill-packing-list")
    assert switch.is_checked()
    switch.click()
    page.settle()
    assert not p.locator("#setup-switch-skill-packing-list").is_checked()
    assert {row["name"]: row["on"] for row in app.get("/api/skills").json()["skills"]}["packing-list"] is False

    # On its page: where it came from, and the way to take it out, which leads back to the list, the keys on its search.
    rows = p.locator(".skm-list > .skm-entry")
    for left in range(4, -1, -1):
        (rows if left < 4 else p.locator("[data-skill=plain-skill]")).locator(".skm-open").first.click()
        detail = p.locator(".setup-section-skills .skm-detail")
        if left == 4:
            assert detail.locator(".skm-top .setup-option-text").inner_text() == "来自文件夹"
        detail.get_by_role("button", name="移除", exact=True).click()
        p.locator("dialog.confirm[open] .confirm-ok").click()
        expect(rows).to_have_count(left)
        expect(p.locator(".skm-search-input:visible")).to_be_focused()
    assert page.errors == [] and page.refused == []


def test_an_installed_skill_is_called_as_in_the_marketplace_whose_tiles_keep_the_chosen_order(app, browser):
    home = Path(os.environ["AGENT_HOME"])
    data = market.catalog(home)[0]
    chosen = next(one for one in data["skills"] if one["id"] == "anthropics/audit-xls")
    folder = store.skills_dir(home) / chosen["name"]
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {chosen['name']}\ndescription: x\n---\n\nSteps.\n", encoding="utf-8")
    here = {"id": chosen["id"], "commit": chosen["source"]["commit"], "hash": chosen["hash"]}
    store._save(home, {"sources": {chosen["name"]: {"origin": "market", "market": here}}})
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="de", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    row = p.locator(f"[data-skill={chosen['name']}]")
    expect(row.locator(".skm-open")).to_have_text(chosen["title"]["de"])
    expect(row.locator(".setup-option-text")).to_have_text(chosen["about"]["de"])
    tiles = p.locator(".skm-grid:visible .skm-open")
    within = {ident: pack for pack in data["packages"] for ident in pack["skills"]}
    order = list(dict.fromkeys(within.get(one["id"], one)["title"]["de"] for one in data["skills"] if one is not chosen))
    expect(tiles).to_have_text(order)
    # Nothing is said of the catalog while it is up to date.
    expect(p.locator(".setup-section-skills .setup-under")).to_be_hidden()
    assert page.errors == []


def test_a_skill_is_written_and_changed_in_a_form_that_asks_for_each_part(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", width=1400, settle=False)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    pane = p.locator(".setup-section-skills")
    # Nothing installed yet: the available ones, and the ways to add one a press away.
    expect(pane.locator(".skm-grid")).to_be_visible()
    expect(pane.locator(".skm-list")).to_be_hidden()
    pane.locator(".skm-add summary").click()
    pane.get_by_role("button", name="Write a skill").click()
    save = pane.get_by_role("button", name="Save")
    name, purpose, steps = pane.get_by_label("Name", exact=True), pane.get_by_label("When to use it"), pane.get_by_label("Instructions")
    name.fill("Weekly report")
    save.click()
    # What is missing is said at its field, and nothing is saved.
    expect(purpose).to_be_focused()
    assert app.get("/api/skills").json()["skills"] == []
    purpose.fill("Writes the weekly report. Use it when I ask for one.")
    steps.fill("1. Read last week's.")
    save.click()
    pane.locator(".skm-list .skm-open", has_text="Weekly report").click()
    expect(pane.locator(".skm-top")).to_contain_text("Written in Mibo")
    pane.get_by_role("button", name="Edit").click()
    expect(steps).to_have_value("1. Read last week's.")
    steps.fill("1. Ask for the week.")
    save.click()
    expect(steps).to_be_hidden()
    assert app.get("/api/skills/written/weekly-report").json()["steps"] == "1. Ask for the week."
    assert page.errors == []
