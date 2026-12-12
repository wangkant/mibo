"""Which guardrails hold: the lean set only when the model that acts and the review model are both on the list of
strong models and the person left the choice to the models; the full set for every other model and whenever anything
is unknown. The tool record says which set a turn ran under and what a guardrail did, never the content."""
from __future__ import annotations

import importlib
import json
import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN, App, quiet_start
from harness.folders import Profile
from harness.model import call, fail, say
from harness.turn import run_turn

from mibo import acting, appmap, guards, i18n, modelcatalog, tooltrace, welcome
from mibo import setup_wizard as sw
from mibo.shell import guards as shell_guards

BUNDLED = Path(guards.__file__).resolve().parents[1] / "data" / "guardsets.json"
STRONG, WEAK = "standin-strong-2", "standin-weak-2"


def test_lean_needs_both_models_on_the_list_and_the_person_s_choice(tmp_path):
    assert guards.resolve(STRONG, STRONG) == guards.LEAN
    # Through a router's prefix, a :suffix and a dated id alike.
    assert guards.resolve("router/Standin-Strong-2:free", "standin-strong-2-20261201") == guards.LEAN
    assert guards.resolve(WEAK, STRONG) == guards.FULL
    assert guards.resolve(STRONG, WEAK) == guards.FULL
    assert guards.resolve(STRONG, "") == guards.FULL
    assert guards.resolve(STRONG, STRONG, guards.FULL) == guards.FULL
    # A smaller variant is placed only by a row that spells it.
    assert guards.resolve("standin-strong-2-mini", STRONG) == guards.FULL
    # No choice made is by model; a choice that cannot be read is the full set.
    assert guards.chosen(tmp_path) == guards.BY_MODEL
    for written, choice in (("{", guards.FULL), (json.dumps({"choice": "none"}), guards.FULL),
                            (json.dumps({"choice": guards.BY_MODEL}), guards.BY_MODEL)):
        (tmp_path / guards.CHOICE_FILE).write_text(written, encoding="utf-8")
        assert guards.chosen(tmp_path) == choice
    # Outside a round, a page's gate reads the set from the turn record; none, or one it does not know, is full.
    workspace = SimpleNamespace(home=tmp_path)
    record = tmp_path / "runtime" / "desktop" / "chat-doing.json"
    with guards.serving(workspace):
        assert guards.now() == guards.FULL
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({"turn": "t1", "set": guards.LEAN}), encoding="utf-8")
        assert guards.now() == guards.LEAN
        record.write_text(json.dumps({"turn": "t1", "set": "none"}), encoding="utf-8")
        assert guards.now() == guards.FULL
    assert guards.now() == guards.FULL
    # The agent's round decides over any record.
    token = guards.ROUND.set(guards.LEAN)
    try:
        assert guards.now(workspace) == guards.LEAN
    finally:
        guards.ROUND.reset(token)


def test_the_list_and_the_tables_hold_only_what_exists():
    # Each row of the bundled list places a model the bundled catalogue knows, and says where that is stated.
    known = list(modelcatalog._by_name(Path(modelcatalog.__file__).with_name("modelcatalog.json")))
    for row in json.loads(BUNDLED.read_text(encoding="utf-8"))["strong"]:
        assert row["source"].startswith("https://") and row["says"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["checked"])
        assert any(guards.matches(row["match"], name) for name in known), row["match"]
    ids = [guard.id for area in guards.AREAS for guard in guards.table(area).GUARDS]
    assert len(ids) == len(set(ids))
    for guard in guards.declared().values():
        assert {guard.lean, guard.full} <= set(guards.CELLS), guard.id
        if guards.FACT in (guard.lean, guard.full):
            assert guard.fact in guards.FACTS, guard.id
        if {guards.ASK, guards.REFUSE} & {guard.lean, guard.full}:
            assert i18n.t(f"review.said.{guard.said}", "en") != f"review.said.{guard.said}", guard.id
        assert all((BUNDLED.parents[2] / node.split("::")[0]).is_file() for node in guard.floors), guard.id
    for area in guards.AREAS:
        assert set(guards.table(area).LIMITS) == set(guards.SETS)
    mind = guards.table("mind")
    assert set(mind.COSTLY) == set(mind.ALONE) == set(mind.COSTS) == set(guards.SETS)
    # The lean set asks of fewer kinds, never more; a binding agreement is asked in both.
    assert mind.COSTLY[guards.LEAN] <= mind.COSTLY[guards.FULL] and "bind" in mind.COSTLY[guards.LEAN]
    assert all(hasattr(importlib.import_module(module), "Older") for module in guards.OLDER.values())


def test_a_guardrail_s_cell_in_the_set_under_way_decides_and_the_record_keeps_no_content(guard_set, monkeypatch,
                                                                                         tmp_path):
    stand_in = guards.Guard("standin_sent", lean=guards.FACT, full=guards.ASK, fact="sent_before", said="stale")
    monkeypatch.setattr(guards.table("mind"), "GUARDS", (stand_in,))
    event = {"tool": "browser", "state": "returned", "attempt": 1, "ms": 3}
    action = {"area": "browser", "kind": "outward", "text": "my private line"}
    with guards.noting(event):
        verdict = guards.settle(guards.Finding("standin_sent"), action)
        guards.mark(review="go")
        guards.mark(answer="yes")
        # A gate that consults the same row again for the call, here or in the page, adds no second note.
        guards.mark("standin_sent", "asked" if guard_set == guards.FULL else "noted")
        guards.carry(json.dumps([{"guards": [{"id": "standin_sent", "did": event["guards"][0]["did"]}]}]))
    if guard_set == guards.FULL:
        assert verdict.decision == "ask" and verdict.guard == "standin_sent" and "facts" not in action
        assert event["guards"] == [{"id": "standin_sent", "did": "asked"}]
    else:
        assert verdict is None and action["facts"] == [guards.FACTS["sent_before"]]
        assert event["guards"] == [{"id": "standin_sent", "did": "noted"}]
    assert event["review"] == "go" and event["answer"] == "yes"
    lookups = SimpleNamespace(rounds=[{"reasoning": "", "calls": [event]}], said="", history=None, unsaid=False,
                              cut_short=False)
    tooltrace.write(tmp_path, "c1", lookups, STRONG, True, turn="t1", sets={guard_set}, reviewer=STRONG, stopped=True)
    tooltrace.undone(tmp_path, "t1")
    [record] = tooltrace.read(tooltrace.path(tmp_path))
    assert record["set"] == guard_set and record["reviewer"] == STRONG and record["stopped"] and record["undone"]
    assert record["rounds"] == [{"calls": [event]}]
    assert "private" not in tooltrace.path(tmp_path).read_text(encoding="utf-8")


def test_a_turn_the_unlisted_backup_model_answered_is_judged_under_the_full_set(model, monkeypatch, tmp_path):
    # Both main models listed and the backup not: a turn the main model answers is lean, one the backup answers full.
    quiet_start(monkeypatch)
    app = App(Path(os.environ["AGENT_HOME"]), model, LLM_MODEL=STRONG, LLM_FALLBACK_MODEL=WEAK,
              LLM_MAX_RETRIES="0").open()
    listed = call("list_files", folder=str(tmp_path))
    try:
        run_turn(app, "What is in this folder?", listed, say("Nothing much."))
        done = run_turn(app, "And now?", fail(503), listed, say("Still nothing."))
        assert [body["model"] for body in done.asked()] == [STRONG, WEAK, WEAK]
        runtime = app.home / "runtime"
        deadline = time.monotonic() + 10
        while len(records := [r for f in tooltrace.files(runtime) for r in tooltrace.read(f)]) < 2 and                 time.monotonic() < deadline:
            time.sleep(0.05)
        assert [(record["set"], record["reviewer"]) for record in records] == [(guards.LEAN, STRONG),
                                                                                (guards.FULL, STRONG)]
    finally:
        app.close()


@pytest.fixture
def client(tmp_path, monkeypatch):
    Profile(tmp_path / "profile", monkeypatch)
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    monkeypatch.setattr(shell_guards.Keeper, "keep", lambda self: self.read())
    workspace = welcome.Workspace(tmp_path / "app")
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    yield TestClient(app, base_url="http://127.0.0.1"), workspace
    workspace.close()


def test_only_the_apps_own_page_gives_the_choice_back_to_the_models(client, monkeypatch):
    client, workspace = client
    token = {welcome.TOKEN_HEADER: TOKEN}
    own = {**token, "X-Mibo-Window": "own"}
    models = {"LLM_MODEL": STRONG, "LLM_DM_MODEL": ""}
    monkeypatch.setattr(type(workspace), "config", lambda self: models)
    # Both models on the list and no choice made: the lean set, said with the model's name.
    assert client.get("/api/guardset", headers=token).json() == {
        "set": guards.LEAN, "why": "lean", "model": STRONG, "choice": guards.BY_MODEL}
    # More guardrails may be chosen from any page of this computer; fewer only from the app's own page.
    chosen = client.post("/api/guardset", headers=token, json={"choice": guards.FULL})
    assert chosen.status_code == 200 and chosen.json() == {
        "set": guards.FULL, "why": "full_chosen", "model": "", "choice": guards.FULL}
    assert guards.chosen(workspace._runtime() / "desktop") == guards.FULL
    back = client.post("/api/guardset", headers=token, json={"choice": guards.BY_MODEL})
    assert back.status_code == 403 and acting.guardrails(workspace)["set"] == guards.FULL
    assert client.post("/api/guardset", headers=token, json={"choice": "lean"}).status_code == 400
    assert client.post("/api/guardset", headers=own, json={"choice": guards.BY_MODEL}).json()["set"] == guards.LEAN
    # The line says which model keeps the full set: the one that acts, then the one that reviews.
    for acts, reviews, why, named in ((WEAK, STRONG, "full_model", WEAK), (STRONG, WEAK, "full_reviewer", WEAK),
                                      (WEAK, WEAK, "full_model", WEAK)):
        models.update(LLM_DM_MODEL=acts, LLM_MODEL=reviews)
        view = acting.guardrails(workspace)
        assert (view["set"], view["why"], view["model"]) == (guards.FULL, why, named)
        assert named in i18n.t(f"guards.{why}", "en", model=named)
    # The character can say which set holds and change nothing of it (appmap.py); no choice is "lean".
    (item,) = [item for item in appmap.ITEMS if item.key == "guards"]
    assert (item.route, item.body, item.parse) == ("", None, None)
    assert guards.CHOICES == (guards.BY_MODEL, guards.FULL)
