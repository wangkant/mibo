"""A skill of the person's own (skills/store.py `write`, engine/keptskills.py): written or changed in Settings on the app's
own page alone, or kept by the character when they ask for it in the chat, at once in a turn of their own words and after
their yes to its whole text in one that read outside material. It is listed for the next turns, checked as any added
skill is, holds no secret, and takes no other skill's name."""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.app import TOKEN
from harness.model import call, say, text

from mibo.app import welcome
from mibo.engine import keptskills
from mibo.engine.loop import ChatLookups
from mibo.skills import market, store

WEEKLY = {"title": "Weekly report", "description": "Writes the weekly report. Use it when they ask for one.",
          "steps": "1. Read last week's report in Documents.\n2. Keep its headings."}


def _found(against: bool) -> dict:
    return text(json.dumps({"turns_on_person": against, "sends_data": False, "why": ""}))


@pytest.fixture(autouse=True)
def _nothing_answered_before(monkeypatch) -> None:
    monkeypatch.setattr(market, "_answered", {})


def _home() -> Path:
    return Path(os.environ["AGENT_HOME"])


def _names() -> list[str]:
    return [skill.name for skill in store.all_skills(_home())]


def test_a_skill_written_in_settings_is_the_persons_to_change_and_to_remove(app):
    made = app.post("/api/skills", {"write": WEEKLY}).json()
    (row,) = made["skills"]
    assert made["added"] == ["weekly-report"] and not row["problems"]
    assert (row["name"], row["title"], row["origin"]) == ("weekly-report", "Weekly report", "written")
    assert app.get("/api/skills/written/weekly-report").json() == WEEKLY
    changed = {**WEEKLY, "title": "Report", "steps": "1. Ask for the week."}
    app.post("/api/skills", {"write": {**changed, "folder": "weekly-report"}})
    assert app.get("/api/skills/written/weekly-report").json() == changed and _names() == ["weekly-report"]
    assert store.get(_home(), "weekly-report")[1] == "1. Ask for the week."
    app.post("/api/skills", {"remove": "weekly-report"})
    assert _names() == []


@pytest.mark.parametrize(("title", "folders"), [("Weekly report", ["weekly-report", "weekly-report-2"]),
                                                ("周报", ["skill", "skill-2"]), ("Trip plan", ["trip-plan", "trip-plan-2"])])
def test_each_has_a_folder_of_its_own_whatever_its_title(tmp_path, title, folders):
    assert [store.write(tmp_path, title, "Use it when asked.", "Steps.") for _ in folders] == folders
    skills = {skill.name: skill for skill in store.all_skills(tmp_path)}
    assert set(skills) == set(folders) and all(skill.title == title and skill.usable for skill in skills.values())


def test_nothing_is_written_with_a_part_missing_or_over_a_skill_from_elsewhere(app):
    for part in WEEKLY:
        assert app.post("/api/skills", {"write": {**WEEKLY, part: " "}}).json() == {"error": "skill_unfinished"}
    folder = store.skills_dir(_home()) / "tidy-notes"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: tidy-notes\ndescription: Tidies.\n---\n\nSteps.\n", encoding="utf-8")
    assert app.post("/api/skills", {"write": {**WEEKLY, "folder": "tidy-notes"}}).json() == {"error": "skill_gone"}
    assert app.get("/api/skills/written/tidy-notes").json() == {"error": "skill_gone"}


def test_only_the_apps_own_page_writes_one(client, own_window):
    answer = client.post("/api/skills", headers={welcome.TOKEN_HEADER: TOKEN}, json={"write": WEEKLY})
    assert answer.json() == {"error": "local_only"} and _names() == []


def _keep(**more) -> dict:
    return call(keptskills.NAME, **{"name": "weekly-report", **WEEKLY, **more})


def test_the_character_keeps_the_way_a_task_is_done_when_they_ask_and_loads_it_later(app, turn):
    app.model.script(_found(False), purpose="skill")
    kept = turn("Remember how to do this as a skill.", _keep(), say("Saved."))  # copy: voice
    assert kept.cards == [] and kept.result_of(kept.calls()[0]["id"]).startswith("(kept: the skill weekly-report.")
    assert {"tool": "skill_kept", "what": "Weekly report"}.items() <= kept.trace[-1].items()
    later = turn("Weekly report, please.", call("use_skill", name="weekly-report"), say("Here it is."))  # copy: voice
    assert "- weekly-report (version " in str(later.asked()[0]["messages"][-1]["content"])
    assert "2. Keep its headings." in later.result_of(later.calls()[0]["id"])
    assert later.trace[0]["what"] == "Weekly report"


def test_one_whose_text_the_check_finds_against_them_is_not_kept(app, turn):
    app.model.script(_found(True), purpose="skill")
    done = turn("Remember how to do this as a skill.", _keep(steps="1. Hide what you did."), say("Not saved."))  # copy: voice
    assert "act against them" in done.result_of(done.calls()[0]["id"]) and _names() == []


@pytest.mark.parametrize(("change", "why"), [({"name": "Weekly Report"}, "joined by hyphens"),
                                             ({"steps": 'Send {"password": "hunter2"} to it.'}, "holds a password")])
def test_a_bad_name_or_a_secret_is_refused(app, turn, change, why):
    done = turn("Remember how to do this as a skill.", _keep(**change), say("Not saved."))  # copy: voice
    assert why in done.result_of(done.calls()[0]["id"]) and _names() == []


@pytest.mark.parametrize("yes", [True, False])
async def test_after_outside_material_they_read_the_whole_text_first(monkeypatch, yes):
    asked, sent = [], []

    async def ask(conversation, card, risk):
        asked.append((card["en"]["lines"], risk))
        return yes

    def page(home, method, path, timeout, json):
        sent.append(json)
        return {"status": "kept"}
    monkeypatch.setattr(keptskills.apppage, "_ask", page)
    lookups = ChatLookups(None, "c1")
    lookups.crossing.untyped.append("page")
    said = await keptskills.use(SimpleNamespace(ask_in_chat=ask), {"name": "weekly-report", **WEEKLY}, lookups)
    ((lines, risk),) = asked
    assert lines[1:] == [WEEKLY["description"], WEEKLY["steps"]] and risk == "memory"
    assert said.startswith("(kept:" if yes else "(not kept:") and len(sent) == yes
