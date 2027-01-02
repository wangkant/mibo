"""A helper's model and scope as data (engine/subagent.py, engine/kepthelpers.py): a saved agent runs on its own model, in
its own chat as when the main chat starts it; a helper that only reads runs on the smaller model its reply model's profile
names, where the service lists it (data/modelprofiles.json helper_models); a saved agent keeps to the connectors and
skills it names, under the same gates. A helper that only reads may run in the background: the turn goes on, its report
comes to a later round of the same turn as a notice, and one still at work when the turn ends is dropped."""
from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace

import pytest
from harness.model import call, say

from mibo.engine import catalog, kepthelpers, mcp_offer, subagent
from mibo.engine.agent import Agent
from mibo.engine.lookups import ChatLookups
from mibo.model import context, modelcatalog, modelprofile, turns
from mibo.skills import store
from mibo.skills import tool as skill_tool
from mibo.store import paths
from mibo.text.textproc import fence_user_data

OFFER = {"names": ["notes", "mail"], "servers": [
    {"name": server, "state": "connected", "tools": 1, "tool_names": [tool], "shown": [
        {"tool": tool, "title": "", "description": "Stand-in.", "parameters": {"type": "object", "properties": {}}}]}
    for server, tool in (("notes", "add_note"), ("mail", "send"))]}


def _named(body: dict) -> list[str]:
    return [t["function"]["name"] for t in body.get("tools") or []]


@pytest.fixture
def smaller(app, monkeypatch, tmp_path):
    """The scripted model's profile names "scripted-mini" for reading helpers, and the catalogue lists it at its
    service."""
    default = json.loads(modelprofile.PATH.read_text(encoding="utf-8"))["default"]
    table = tmp_path / "profiles.json"
    table.write_text(json.dumps({"default": default, "rows": [
        {"match": ["scripted"], "helper_models": ["scripted-nano", "scripted-mini"]}]}), encoding="utf-8")
    monkeypatch.setattr(modelprofile, "PATH", table)
    modelprofile.profile.cache_clear()
    listed = tmp_path / "catalogue.json"
    listed.write_text(json.dumps({"providers": {"here": {"api": app.model.url, "models": {"scripted-mini": {
        "tool_call": True, "context": 200000}}}}}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", listed)
    yield
    modelprofile.profile.cache_clear()


def test_a_reading_helper_runs_on_the_smaller_model_its_service_lists_and_others_on_the_reply_model(app, turn, smaller):
    both = [call(subagent.NAME, task="Find the weather in Tokyo.", name="东京", reads_only=True)]
    done = turn("东京天气怎么样", both, say("Sunny."), say("晴天。"))  # copy: voice
    first, helper, last = done.asked()
    # The first of its helper_models the catalogue lists at this service; the turn's own rounds on the reply model.
    assert helper["model"] == "scripted-mini"
    assert first["model"] == last["model"] == "scripted"
    acting = turn("帮我整理一下", call(subagent.NAME, task="Tidy up.", name="整理"), say("Done."), say("好了。"))  # copy: voice
    assert acting.asked()[1]["model"] == "scripted"


def test_a_saved_agent_runs_on_its_own_model_started_by_name_and_in_its_own_chat(app, turn, smaller):
    made = app.post("/api/agents", {"name": "查资料", "task": "Look things up.", "readsOnly": True, "model": "agent-model"},
                    own_page=True).json()
    (agent,) = [a for a in made["agents"] if a["id"] == made["id"]]
    assert agent["model"] == "agent-model" and agent["connectors"] is None and made["modelMax"] == kepthelpers.MODEL_MAX
    # Its own model before any the profile names.
    done = turn("查一下", call(subagent.NAME, task="Look it up.", name="查资料", reads_only=True),  # copy: voice
                say("Found."), say("找到了。"))
    assert done.asked()[1]["model"] == "agent-model"
    chat = app.post("/api/agents/chat", {"id": agent["id"]}).json()["chat"]["id"]
    assert turn("你好", say("你好。"), conversation=chat).asked()[0]["model"] == "agent-model"  # copy: voice
    # Set on its page, blank again for the chat's.
    app.post("/api/agents/edit", {"id": agent["id"], "model": ""}, own_page=True)
    assert turn("你好", say("你好。"), conversation=chat).asked()[0]["model"] == "scripted"  # copy: voice
    too_long = app.post("/api/agents/edit", {"id": agent["id"], "model": "m" * (kepthelpers.MODEL_MAX + 1)}, own_page=True)
    assert too_long.status_code == 400 and too_long.json()["error"] == "agent_model_long"


def test_a_scoped_agent_sees_and_reaches_only_its_connectors_and_skills(monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: OFFER)
    skills = [SimpleNamespace(name=name, model_invocable=True) for name in ("pdf", "slides")]
    monkeypatch.setattr(store, "usable", lambda home: skills)
    monkeypatch.setattr(store, "get", lambda home, name: next((s, "Steps.") for s in skills if s.name == name))
    asked = []
    monkeypatch.setattr(mcp_offer, "_ask", lambda *args, **kwargs: asked.append(args) or {"status": "done"})

    def seen() -> tuple[set, list, list]:
        tools = {t["function"]["name"] for t in catalog.offered(context.budget(128_000)).tools}
        return ({name for name in tools if name.startswith(mcp_offer.PREFIX)}, mcp_offer.servers(),
                [s.name for s in skill_tool.offered_to_model(paths.ROOT)])
    assert seen() == ({"mcp__notes__add_note", "mcp__mail__send"}, ["notes", "mail"], ["pdf", "slides"])
    scope = kepthelpers.scope({"connectors": ["notes"], "skills": []})
    token = turns.in_scope.set(scope)
    try:
        assert seen() == ({"mcp__notes__add_note"}, ["notes"], [])
        lookups = ChatLookups()
        said = asyncio.run(mcp_offer.use(None, {"name": "mcp__mail__send", "arguments": "{}"}, lookups))
        assert said == mcp_offer.OUT_OF_SCOPE.format(server="mail") and asked == []
        assert asyncio.run(mcp_offer.use(None, {"name": mcp_offer.FIND, "arguments": json.dumps({"server": "mail"})},
                                         lookups)) == mcp_offer.OUT_OF_SCOPE.format(server="mail")
        used = asyncio.run(skill_tool.use(None, {"name": "pdf"}, lookups))
        assert used.startswith("Error: unknown skill")
        # Nor a prompt of a server it leaves out, typed in its chat, nor one of its resources.
        held = turns.chat_lookups.set(lookups)
        try:
            asyncio.run(mcp_offer.prepare("/mcp__mail__digest today"))
        finally:
            turns.chat_lookups.reset(held)
        read = asyncio.run(mcp_offer.use(None, {"name": mcp_offer.USE, "arguments": json.dumps(
            {"server": "mail", "tool": mcp_offer.READ_RESOURCE, "arguments": {"uri": "mail://inbox"}})}, lookups))
        assert read == mcp_offer.OUT_OF_SCOPE.format(server="mail")
        assert asked == [] and getattr(lookups, "prompted", None) is None
    finally:
        turns.in_scope.reset(token)
    # A helper's scope is never wider than the run it starts in.
    inner = kepthelpers.scope({"connectors": ["notes", "mail"]}, scope)
    assert inner == {"connectors": frozenset({"notes"}), "skills": frozenset()}
    assert kepthelpers.scope({"connectors": None, "skills": None}) is None


def test_a_saved_agents_helper_run_is_offered_only_its_connectors(app, turn, monkeypatch):
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: OFFER)
    kepthelpers.make(paths.runtime_dir(), "记笔记", "Keep notes.", False, 0.0, connectors=["notes"])
    done = turn("记一下", call(subagent.NAME, task="Note milk.", name="记笔记"), say("Noted."), say("记好了。"))  # copy: voice
    first, helper = done.asked()[:2]
    assert "mcp__mail__send" in _named(first)
    assert "mcp__notes__add_note" in _named(helper) and "mcp__mail__send" not in _named(helper)
    told = subagent.SCOPED.format(connectors=fence_user_data("notes"), skills="all")
    assert told in helper["messages"][0]["content"] and told not in first["messages"][0]["content"]


def test_a_background_helpers_report_reaches_the_same_turn_before_its_reply(app, turn, monkeypatch):
    release = threading.Event()
    real = Agent._reply

    async def reply(self, system, messages, model, lookups, said=""):
        if system.endswith(subagent.HELPER):
            await asyncio.to_thread(release.wait, 30)
            return "Tokyo: sunny."
        return await real(self, system, messages, model, lookups, said=said)
    monkeypatch.setattr(Agent, "_reply", reply)
    # Let go once the turn has taken the round that ends without a call: that answer waits for the report.
    threading.Thread(target=lambda: (_wait(lambda: len(app.model.asked()) >= 2), release.set()), daemon=True).start()
    background = call(subagent.NAME, task="Find the weather in Tokyo.", name="东京", reads_only=True, background=True)
    done = turn("东京天气怎么样，你先忙", background, say("我在等结果。"), say("东京晴天。"))  # copy: voice
    started = next(c for c in done.calls() if c["name"] == subagent.NAME)
    assert done.result_of(started["id"]) == subagent.STARTED.format(name="东京")
    notice = subagent.NOTICE.format(report=subagent.REPORT.format(name="东京", report="Tokyo: sunny."))
    rounds = done.asked()
    assert [m["content"] for m in rounds[2]["messages"][-2:]] == ["我在等结果。", notice]
    assert all(notice not in json.dumps(body, ensure_ascii=False) for body in rounds[:2])
    assert done.reply == "东京晴天。"
    assert {"tool": "helper", "what": "东京", "out": "", "status": "done"} in done.trace


def test_their_stop_while_the_reply_waits_on_a_background_helper_stops_the_helper_too(app, monkeypatch):
    began, ended = threading.Event(), threading.Event()
    real = Agent._reply

    async def reply(self, system, messages, model, lookups, said=""):
        if not system.endswith(subagent.HELPER):
            return await real(self, system, messages, model, lookups, said=said)
        began.set()
        try:
            await asyncio.Event().wait()
        finally:
            ended.set()
    monkeypatch.setattr(Agent, "_reply", reply)
    app.model.script(call(subagent.NAME, task="Watch the prices.", name="价格", reads_only=True, background=True),
                     say("我在等结果。"))  # copy: voice
    sent = threading.Thread(target=app.post, daemon=True, args=(
        "/api/chat", {"text": "盯一下价格", "chat": "main", "attachments": [], "mark": "m"}))  # copy: voice
    sent.start()
    # The answer without a call waits for the helper, which is still at work.
    _wait(lambda: began.is_set() and len(app.model.asked()) >= 2)
    assert not ended.is_set()
    assert app.post("/api/chat/stop", {"chat": "main", "mark": "m"}).json().get("stopped") is not False
    sent.join(30)
    _wait(ended.is_set)
    assert ended.is_set()


def _wait(done) -> None:
    for _ in range(600):
        if done():
            return
        threading.Event().wait(0.05)


async def test_a_background_helper_still_at_work_when_the_turn_ends_is_dropped(tmp_path):
    gate = asyncio.Event()

    class Stand:
        memory_file = tmp_path / "memory.json"
        llm_dm_model = "m"
        models = SimpleNamespace(endpoint_for=lambda model: ("https://relay.example/v1", "k"))

        async def _reply(self, *args, **kwargs):
            await gate.wait()
            return "late"
    lookups = ChatLookups()
    acting = await subagent.use(Stand(), {"task": "t", "name": "n", "background": True}, lookups)
    assert acting.startswith("Error: only a helper that only reads")
    said = await subagent.use(Stand(), {"task": "t", "name": "n", "reads_only": True, "background": True}, lookups)
    assert said == subagent.STARTED.format(name="n")
    await asyncio.sleep(0.05)
    assert subagent.arrived(lookups) == []
    subagent.dropped(lookups)
    gate.set()
    await asyncio.sleep(0.05)
    assert subagent.arrived(lookups) == []
    assert lookups.trace[-1] == {"tool": "helper", "what": "n", "status": "error"}


def test_an_agent_kept_in_the_chat_keeps_no_more_than_it_had(tmp_path):
    runtime = tmp_path
    before = kepthelpers.make(runtime, "邮件", "Sort mail.", False, 0.0, connectors=["mail", "notes"], skills=["pdf"])
    # Narrowed, never widened: a connector it never had, or "all", stays out.
    terms = kepthelpers._asked_terms({"connectors": ["mail", "drive"], "model": "small"}, before)
    assert terms == {"model": "small", "connectors": ["mail"], "skills": ["pdf"]}
    assert kepthelpers._asked_terms({"connectors": None}, before)["connectors"] == ["mail", "notes"]
    lines = kepthelpers._term_lines({"model": "small", "connectors": [], "skills": ["pdf"]}, "en")
    assert lines == ["Model: small", "Connectors: none", "Skills: pdf"]
    # Any change to its model or scope is another agent than the one a yes was given to.
    assert not kepthelpers.same(before, {**before, "model": "small"})


def test_an_agent_kept_in_their_words_on_a_model_they_did_not_name_is_asked(app, turn):
    said = "Add an agent for flights: list the three cheapest. Call it Fares"
    task = "Add an agent for flights: list the three cheapest."
    keep = call(kepthelpers.NAME, action="keep", name="Fares", task=task, model="maker/large-2")
    # Another model may cost them more: the card names it, and a no keeps nothing.
    asked = turn(said, keep, say("No?"), cards="no")
    assert len(asked.cards) == 1 and "Model: maker/large-2" in json.dumps(asked.cards, ensure_ascii=False)
    assert kepthelpers.named(paths.runtime_dir(), "Fares") is None
    # Named in their own words, it is theirs like the rest.
    named = turn(f"{said}. Use maker/large-2", keep, say("Done."))
    assert named.cards == [] and kepthelpers.named(paths.runtime_dir(), "Fares")["model"] == "maker/large-2"
