"""An agent's avatar (engine/agentlooks.py): a kind of work, a colour and a finish kept with it. The model says the kind in
the mark that names a new agent, in no request more; without it the kind is the one whose own name, in any language of
the interface, the agent's name or instructions hold, else "other". No two agents look alike, only the person changes a
look, and an agent of an earlier version is given one the same way."""
from __future__ import annotations

import json
import re
import time
from types import SimpleNamespace

import pytest
from harness.model import call, say

from mibo.engine import agentlooks, kepthelpers
from mibo.store.appfiles import ASSETS
from mibo.text import chatlangs, i18n

FIRST = "Compare what the shops ask for a graphics card and tell me the lowest"
STANDING = "Tidy the desk."


def _look(app, ident: str) -> dict:
    return next(a for a in app.get("/api/agents").json()["agents"] if a["id"] == ident)["look"]


def _made(app, name: str, task: str = STANDING) -> str:
    return app.post("/api/agents", {"name": name, "task": task}, own_page=True).json()["id"]


def _begun(app, turn, reply: str, first: str = FIRST) -> dict:
    chat = app.post("/api/agents/new", {}, own_page=True).json()["chat"]["id"]
    done = turn(first, say(reply), conversation=chat)
    assert len(done.asked()) == 1
    return {**next(a for a in app.get("/api/chats").json()["agents"] if a["chat"] == chat), "reply": done.reply}


@pytest.mark.parametrize("kind", agentlooks.KINDS)
def test_as_many_agents_of_one_kind_as_there_may_be_all_look_different(kind):
    taken = []
    for n in range(kepthelpers.MOST):
        taken.append(agentlooks.choose(kind, taken, ident=str(n)))
    assert len({tuple(look.values()) for look in taken}) == kepthelpers.MOST and {look["kind"] for look in taken} == {kind}
    offered = agentlooks.near(taken[0], taken[1:])
    assert not any(look in taken for look in offered) and len({tuple(look.values()) for look in offered}) == 5
    assert [look["kind"] for look in offered[:2]] == [kind, kind] and len({look["kind"] for look in offered}) == 4


def test_the_second_of_a_kind_differs_by_its_finish_before_its_colour():
    first = agentlooks.choose("travel", [])
    second = agentlooks.choose("travel", [first])
    third = agentlooks.choose("travel", [first, second])
    fourth = agentlooks.choose("travel", [first, second, third])
    assert [look["finish"] for look in (first, second, third, fourth)] == ["painted", "white", "deep", "painted"]
    assert first["colour"] == second["colour"] == third["colour"] != fourth["colour"]


def test_every_look_the_app_may_choose_is_drawn_and_named():
    drawn = (ASSETS / "agentlooks.js").read_text(encoding="utf-8")
    assert set(re.findall(r"^    (\w+): \{ face:", drawn, re.M)) == set(agentlooks.KINDS)
    assert re.findall(r"^    (\w+): \{ body:", drawn, re.M) == list(agentlooks.COLOURS)
    kinds: dict[str, str] = {}
    for code in chatlangs.CODES:
        said = i18n.catalog(code)["agents"]["looks"]
        assert set(said["kinds"]) == set(agentlooks.KINDS), code
        assert list(said["colours"]) == list(agentlooks.COLOURS) and list(said["finishes"]) == list(agentlooks.FINISHES), code
        assert len(set(said["kinds"].values())) == len(agentlooks.KINDS), code
        for kind, name in said["kinds"].items():
            assert kinds.setdefault(name.casefold(), kind) == kind, (code, name)


@pytest.mark.parametrize(("said", "name", "task", "kind"), [
    ("travel", "Papers", "", "travel"), ("cat", "Papers", "", "papers"), ("", "论文摘要", "整理邮件", "papers"),
    ("", "Summary", "Read my MAIL and list the news", "mail"), ("", "Helper", "Give her a paperclip", "other"),
    ("", "帮手", "用code翻译", "code"), ("", "Assistant", "Kochen und Einkauf", "cooking")])
def test_the_kind_is_what_the_model_says_else_the_first_that_its_words_name(said, name, task, kind):
    assert agentlooks.kind_of(said, name, task) == kind


def test_the_reply_that_names_a_new_agent_gives_its_kind_and_later_words_leave_it(app, turn):
    made = _begun(app, turn, f'<agent_setup name="Card prices" kind="price">{STANDING}</agent_setup>Which card?')
    assert made["reply"] == "Which card?" and (made["name"], made["task"]) == ("Card prices", STANDING)
    look = {"kind": "price", "colour": "green", "finish": "painted"}
    assert made["look"] == look
    # Whichever comes first, a name of its own is no kind, and the second of a kind is told apart.
    other = _begun(app, turn, f'<agent_setup kind="Price" name="Cook">{STANDING}</agent_setup>Which?')
    assert (other["name"], other["look"]) == ("Cook", {**look, "finish": "white"})
    turn("Also the news", say('<agent_setup kind="news">Read the news.</agent_setup>Done.'), conversation=made["chat"])
    app.post("/api/agents/edit", {"id": made["id"], "name": "Cooking", "task": "Cook."}, own_page=True)
    assert _look(app, made["id"]) == look
    # Another agent gone frees its look and changes no other's.
    app.post("/api/agents/delete", {"id": made["id"]}, own_page=True)
    assert _look(app, other["id"]) == other["look"]


@pytest.mark.parametrize(("reply", "first", "kind"), [
    ("Which shop?", FIRST, "other"), ("Which shop?", "Summarise three Papers a day", "papers"),
    (f'<agent_setup name="Weekly Reports">{STANDING}</agent_setup>Which week?', FIRST, "reports"),
    (f'<agent_setup name="Helper" kind="robot">{STANDING}</agent_setup>Which?', FIRST, "other")])
def test_a_model_that_says_no_kind_leaves_it_to_the_agents_words(app, turn, reply, first, kind):
    made = _begun(app, turn, reply, first)
    assert made["look"]["kind"] == kind and "agent_setup" not in made["reply"]


def test_until_its_first_reply_a_new_agent_is_other_and_a_look_they_chose_meanwhile_stays(app):
    folder = app.workspace.helpers_folder()
    before = kepthelpers.begin(folder, "a1", FIRST, "New", time.time())
    assert before["look"]["kind"] == "other"
    kepthelpers.told(folder, before, "Prices", STANDING, "1", "price")
    assert _look(app, "a1")["kind"] == "price"
    second = kepthelpers.begin(folder, "a2", FIRST, "New", time.time())
    chosen = kepthelpers.wear(folder, "a2", kind="cooking")["look"]
    kepthelpers.told(folder, second, "Prices of cards", STANDING, "1", "price")
    assert _look(app, "a2") == chosen and chosen["kind"] == "cooking"


def test_a_look_is_changed_from_the_apps_own_page_and_never_to_another_agents(app):
    first, second = _made(app, "Travel"), _made(app, "Travel by train")
    offered = app.get(f"/api/agents/looks?id={first}").json()
    assert offered["own"] == _look(app, first) and [look["kind"] for look in offered["all"]] == list(agentlooks.KINDS)
    assert _look(app, second) not in [*offered["near"], *offered["all"]]
    for look in (offered["near"][0], offered["all"][7]):
        app.post("/api/agents/look", {"id": first, **look}, own_page=True)
        assert _look(app, first) == look
    # Part of a look alone leaves the rest; another agent's own gives the next free one.
    app.post("/api/agents/look", {"id": first, "colour": "pink"}, own_page=True)
    assert _look(app, first) == {**offered["all"][7], "colour": "pink"}
    app.post("/api/agents/look", {"id": first, **_look(app, second)}, own_page=True)
    assert _look(app, first)["kind"] == "travel" and _look(app, first) != _look(app, second)
    app.app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    assert app.post("/api/agents/look", {"id": first, "kind": "mail"}).json() == {"error": "local_only"}
    for wrong, code in (({"id": first, "kind": "cat"}, "agent_look"), ({"id": first, "kind": "blue"}, "agent_look"),
                        ({"id": "none", "kind": "mail"}, "agent_gone")):
        assert app.post("/api/agents/look", wrong, own_page=True).json() == {"error": code}


def test_an_agent_the_model_keeps_on_their_yes_takes_the_kind_it_says(app, turn):
    turn("以后查机票交给一个专门的助手", call(kepthelpers.NAME, action="keep", name="查机票", task=STANDING, kind="travel"),  # copy: voice
         say("好的。"), cards="yes")  # copy: voice
    assert kepthelpers.load(app.workspace.helpers_folder())["kept"][0]["look"]["kind"] == "travel"


def test_agents_kept_without_a_look_are_given_one_that_then_stays(tmp_path):
    kept = [("Trip", "Plan my travel", 3.0), ("论文摘要", "总结", 1.0), ("Papers", "", 2.0), ("Helper", "Help", 4.0)]
    (tmp_path / kepthelpers.FILE).write_text(json.dumps({"kept": [
        {"name": name, "task": task, "at": at, "used": 9.0, "tone": 3} for name, task, at in kept]}), encoding="utf-8")

    def looks() -> dict:
        return {h["name"]: h["look"] for h in kepthelpers.load(tmp_path)["kept"]}
    given = looks()
    assert given == looks() and [given[name]["kind"] for name, *_ in kept] == ["travel", "papers", "papers", "other"]
    # The first made is painted, and the next of its kind white.
    assert (given["论文摘要"]["finish"], given["Papers"]["finish"]) == ("painted", "white")
    kepthelpers.drop(tmp_path, kepthelpers.named(tmp_path, "论文摘要")["id"])
    kepthelpers.change(tmp_path, kepthelpers.named(tmp_path, "Trip")["id"], name="Mail")
    assert looks() == {"Mail": given["Trip"], "Papers": given["Papers"], "Helper": given["Helper"]}
    assert "tone" not in (tmp_path / kepthelpers.FILE).read_text(encoding="utf-8")
