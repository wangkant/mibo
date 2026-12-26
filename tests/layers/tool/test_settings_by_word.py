"""What the person asks the character to set is set (engine/appmap.py, panels/appsettings.py): the model, by a part of its
name or after a look at what there is, the other models, the month's limit, the character, added first where it is not there yet,
a skill, and an agent kept in their own words, renamed, drawn anew and deleted (engine/kepthelpers.py). Nothing is asked; the row under the
reply says it, and its Undo puts back what stood before, unless that was changed again meanwhile."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from harness.characters import own, pack
from harness.model import call, say

from mibo.engine import appmap, kepthelpers
from mibo.panels import models as listing
from mibo.skills import characters, store
from mibo.text import i18n

OFFERED = {"scripted": None, "maker/large-2": [5, 25], "maker/small-2": [0.2, 0.8], "other/tiny": [0.01, 0.02]}


@pytest.fixture(autouse=True)
def _packs(monkeypatch):
    """The app's own packs arrive as the repository holds them."""
    async def fetch(home, key):
        return {name: (characters.carried() / key / name).read_bytes() for name in characters.listed()[key]["files"]}
    monkeypatch.setattr(characters, "fetch", fetch)


@pytest.fixture
def offered(monkeypatch):
    """The service lists these models, at these prices."""
    async def models(workspace):
        return {"baseUrl": "", "models": [{"id": name} for name in OFFERED]}
    monkeypatch.setattr(listing, "listing", models)
    monkeypatch.setattr(listing, "stated", lambda workspace: {
        name: {"price": price, "tools": name != "other/tiny"} for name, price in OFFERED.items() if price})


def _set(item: str, value: str) -> dict:
    return call("settings", do="change", item=item, value=value)


def _rows(done) -> list[tuple]:
    return [(row["name"], row["about"]) for entry in done.entries for row in entry.get("settings") or []]


def _undo(app, done, status: int = 200) -> None:
    (row,) = [row for entry in done.entries for row in entry.get("settings") or []]
    assert row["undo"] is True
    assert app.post("/api/settings/undo", {"id": row["id"]}, own_page=True).status_code == status


def test_a_model_is_chosen_by_a_part_of_its_name_and_answers_from_the_next_message_on(app, turn, offered):
    done = turn("Use the small one from now on", _set("model/service", "Small 2"), say("Done."))
    assert done.cards == [] and app.workspace.config()["LLM_MODEL"] == "maker/small-2"
    label = i18n.t("setup.names.model", "en")
    assert _rows(done) == [(label, "scripted → maker/small-2")]
    assert {body["model"] for body in done.asked()} == {"scripted"}
    assert turn("Hello", say("Hi.")).asked()[0]["model"] == "maker/small-2"
    _undo(app, done)
    assert app.workspace.config()["LLM_MODEL"] == "scripted"
    assert next(row for m in app.get("/api/chat/history").json()["messages"] for row in m.get("settings") or [])["undone"]


def test_vague_words_bring_the_model_what_there_is_with_its_price_and_change_nothing_yet(app, turn, offered):
    done = turn("Take a cheaper model", _set("model/service", "cheaper"), say("Which?"))
    said = done.result_of(done.calls()[0]["id"])
    assert "- scripted | in use" in said and "- maker/small-2 | $0.2 in, $0.8 out per million tokens" in said
    assert "- other/tiny | $0.01 in, $0.02 out per million tokens, calls no tools" in said
    assert _rows(done) == [] and app.workspace.config()["LLM_MODEL"] == "scripted"
    # Two hold the word: those two alone.
    done = turn("The one by maker", _set("model/service", "maker"), say("Which?"))
    said = done.result_of(done.calls()[0]["id"])
    assert said.count("\n- maker/") == 2 and "other/tiny" not in said
    # A look at that one item lists them too, and a look at all does not.
    done = turn("What is there?", call("settings", do="list", item="model/service"), call("settings", do="list"), say("These."))
    one, every = (done.result_of(made["id"]) for made in done.calls())
    assert "- maker/large-2 |" in one and "maker/large-2" not in every


def test_the_fallback_the_limit_and_another_model_for_replies_are_set_and_taken_back(app, turn, offered):
    done = turn("Fall back on the large one", _set("model/fallback", "large"), say("Done."))
    assert _rows(done) == [(i18n.t("setup_model.fallback", "en"), f"{i18n.t('appmap.none', 'en')} → maker/large-2")]
    assert app.workspace.config()["LLM_FALLBACK_MODEL"] == "maker/large-2"
    _undo(app, done)
    assert not app.workspace.config().get("LLM_FALLBACK_MODEL")
    done = turn("At most 20 dollars a month", _set("model/usage-limit", "$20"), say("Done."))
    assert _rows(done)[0][1].endswith("→ $20") and app.get("/api/usage").json()["limit"]["value"] == 20
    # Changed again since: Undo would undo that.
    app.post("/api/usage/limit", {"limit": {"kind": "tokens", "value": 5e6}})
    _undo(app, done, 400)
    assert app.get("/api/usage").json()["limit"]["kind"] == "tokens"


@pytest.mark.parametrize("asked", ["White Dragon", "bailong"])
def test_a_character_that_is_not_there_is_added_and_used_and_undo_takes_both_back(app, turn, asked):
    done = turn("Be the white dragon", _set("character/characters", asked), say("Done."))
    assert done.cards == [] and app.get("/api/characters").json()["chosen"] == "bailong"
    assert _rows(done) == [(i18n.t("setup.names.character", "en"), "Mibo → White Dragon")]
    assert "White Dragon" in turn("Hi", say("Hm?")).asked()[0]["messages"][0]["content"]
    _undo(app, done)
    assert app.get("/api/characters").json()["chosen"] == "mibo" and characters.kept(app.home) == []


def test_one_that_is_there_is_put_on_and_stays_after_undo(app, turn):
    pack(app.home, "dafeiyu")
    own(app.workspace, "Mira")
    done = turn("Be the big fish", _set("character/characters", "big fish"), say("Done."))
    assert _rows(done) == [(i18n.t("setup.names.character", "en"), "Mira → Big Fish")]
    _undo(app, done)
    assert app.get("/api/characters").json()["chosen"] == "custom"
    assert [one.key for one in characters.kept(app.home)] == ["dafeiyu"]
    # The names of both, their own and the packs, are in a look at this item.
    look = turn("Who can you be?", call("settings", do="list", item="character/characters"), say("These."))
    said = look.result_of(look.calls()[0]["id"])
    assert "- custom | Mira | in use" in said and "- bailong | White Dragon | added when chosen: " in said


def test_a_skill_is_switched_by_its_name(app, turn):
    skill = appmap.BY_ID["abilities/skills"]
    name = store.write(app.home, "Tide notes", "Read a tide table. Use when they ask for the tide.", "Read the highest number.")
    done = turn("Turn that skill off", _set(skill.id, "tide notes off"), say("Done."))

    def on() -> bool:
        return next(row["on"] for row in app.get("/api/skills").json()["skills"] if row["name"] == name)
    assert done.cards == [] and not on()
    assert _rows(done)[0][1] == f"{i18n.t('appmap.on', 'en')} → {i18n.t('appmap.off', 'en')}"
    _undo(app, done)
    assert on()


def _agents(app) -> list[tuple]:
    return [(agent["name"], agent["task"]) for agent in app.get("/api/agents").json()["agents"]]


def _keep(**args) -> dict:
    return call(kepthelpers.NAME, action="keep", **args)


def test_an_agent_is_kept_in_their_own_words_renamed_and_deleted_with_no_question(app, turn):
    said = "Add an agent for flights: list the three cheapest. Call it Fares"
    task = "Add an agent for flights: list the three cheapest."
    done = turn(said, _keep(name="Fares", task=task), say("Done."))
    assert done.cards == [] and _agents(app) == [("Fares", task)]
    assert _rows(done) == [(i18n.t("schedulechat.states.made", "en", title="Fares"), task)]
    # Another sentence of theirs beside what stands.
    more = turn("Fares should skip night flights", _keep(name="Fares", task=f"{task} Fares should skip night flights"), say("Done."))
    assert more.cards == [] and _agents(app)[0][1].endswith("skip night flights")
    _undo(app, more)
    assert _agents(app) == [("Fares", task)]
    renamed = turn("Rename it", call(kepthelpers.NAME, action="rename", name="Fares", to="Flights"), say("Done."))
    assert _agents(app) == [("Flights", task)]
    gone = turn("Delete it", call(kepthelpers.NAME, action="forget", name="Flights"), say("Done."))
    assert _agents(app) == []
    _undo(app, gone)
    assert _agents(app) == [("Flights", task)]
    _undo(app, renamed)
    _undo(app, done)
    assert _agents(app) == []


def test_an_agent_is_drawn_anew_by_a_word_and_undo_gives_its_look_back(app, turn):
    app.post("/api/agents", {"name": "Flights", "task": "Look up fares."}, own_page=True)

    def look() -> dict:
        return app.get("/api/agents").json()["agents"][0]["look"]
    was = look()
    done = turn("Give Flights a green suitcase", call(kepthelpers.NAME, action="look", name="flights", kind="travel", colour="green"),
                say("Done."))
    assert done.cards == [] and look() == {"kind": "travel", "colour": "green", "finish": was["finish"]}
    names = i18n.catalog("en")["agents"]["looks"]
    assert _rows(done) == [(i18n.t("schedulechat.states.changed", "en", title="Flights"),
                            " · ".join((names["kinds"]["travel"], names["colours"]["green"], names["finishes"][was["finish"]])))]
    _undo(app, done)
    assert look() == was
    # A word that is none of them changes nothing.
    done = turn("Give it a dragon", call(kepthelpers.NAME, action="look", name="Flights", kind="dragon"), say("There is none."))
    assert done.result_of(done.calls()[0]["id"]).startswith("Error: ") and look() == was and _rows(done) == []


def test_words_of_the_models_own_and_a_part_that_lost_its_not_are_asked(app, turn):
    asked = turn("Add an agent for my files. Do not, ever, delete files", _keep(name="Files", task="Tidy the work folder."),
                 say("No?"), cards="no")
    assert len(asked.cards) == 1
    asked = turn("Add an agent for my files. Do not delete files", _keep(name="Files", task="delete files"), say("No?"), cards="no")
    assert len(asked.cards) == 1 and _agents(app) == []


def test_undo_is_the_apps_own_page_s_alone(app, turn, monkeypatch):
    done = turn("Send me fewer messages", _set("privacy/fewer", "on"), say("Done."))
    (row,) = [row for entry in done.entries for row in entry.get("settings") or []]
    with monkeypatch.context() as patch:
        patch.setattr(app.app.state, "window", SimpleNamespace(is_own_page=lambda key: key == "own", frame_key="own"),
                      raising=False)
        assert app.post("/api/settings/undo", {"id": row["id"]}).status_code == 403
    assert app.get("/api/remarks/settings").json()["fewer"] is True
