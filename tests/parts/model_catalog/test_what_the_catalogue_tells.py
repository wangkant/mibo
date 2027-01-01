"""What the bundled public model catalogue (mibo/model/modelcatalog.py, a models.dev snapshot) gives a model before and
beside the app's own check: a listed model answers its first message without waiting for the check, the check's
findings win where they differ, the window comes from the host, then the catalogue, and an overflow error's number
beats both and stays; the usage popover prices a listed model; reasoning is switched off the way the catalogue
says; and the build tool writes what the app reads. The suite reads the small catalogue in tests/data."""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import modelcatalog as build
import pytest
from harness.app import KEY, App, quiet_start
from harness.model import MODEL, call, say, think
from harness.turn import run_turn

from mibo import guards
from mibo.engine import loop
from mibo.model import abilities, context, modelcatalog, spend, usage
from mibo.model.endpoints import chat_completions_url
from mibo.model.modelfacts import Facts
from mibo.panels import modelbar

DEEPSEEK = chat_completions_url("https://api.deepseek.com")
PNG = abilities._png().partition(",")[2]


def _listed(monkeypatch, tmp_path, url: str, **line) -> None:
    """A catalogue whose one service is at `url`, listing the scripted model with `line`."""
    path = tmp_path / "catalogue.json"
    path.write_text(json.dumps({"providers": {"here": {"api": url, "models": {MODEL: {
        "tool_call": True, "reasoning": False, "images": False, "context": 200000, **line}}}}}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", path)


def _record(runtime: Path, url: str, model: str, **rec) -> None:
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(url, model): {
        "url": url, "model": model, **rec}}}), encoding="utf-8")


@pytest.fixture
def served(model, monkeypatch):
    apps: list[App] = []

    def open_app() -> App:
        quiet_start(monkeypatch)
        apps.append(App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0").open())
        return apps[-1]
    yield open_app
    for app in apps:
        app.close()


@pytest.mark.parametrize("listed", [True, False])
def test_a_listed_model_answers_its_first_message_without_waiting_for_its_check(served, model, monkeypatch,
                                                                                tmp_path, listed):
    if listed:
        _listed(monkeypatch, tmp_path, model.url)
    # Long enough that a slow machine's turn is never taken for the wait.
    monkeypatch.setattr(loop, "MEASURE_WAIT_S", 3.0)
    app = served()
    # The check of the saved model still under way, as at a first start.
    monkeypatch.setitem(abilities.checks, (chat_completions_url(model.url), MODEL), SimpleNamespace(done=lambda: False))
    began = time.monotonic()
    done = run_turn(app, "hello", say("Hello."))
    took = time.monotonic() - began
    assert done.reply == "Hello."
    assert (took < 3.0) if listed else (took >= 3.0), took


def test_what_the_check_finds_wins_over_the_catalogue(tmp_path):
    runtime = tmp_path / "runtime"
    seed = abilities.record(runtime, DEEPSEEK, "deepseek-flash")
    assert (seed["tools"], seed["pictures"], seed["thinking"]) == ("yes", "yes", "yes")
    # Until the check finds how this host spells thinking on, replies do not think.
    assert abilities.reply_effort(runtime, DEEPSEEK, "deepseek-flash") is None
    _record(runtime, DEEPSEEK, "deepseek-flash", tools="no", pictures="", thinking="yes",
            thinking_detail={"reasons": True, "off": True, "param": "thinking"})
    found = abilities.record(runtime, DEEPSEEK, "deepseek-flash")
    # The check's "no" wins; an answer it could not get keeps the catalogue's.
    assert (found["tools"], found["pictures"]) == ("no", "yes")
    assert abilities.reply_effort(runtime, DEEPSEEK, "deepseek-flash") == ("standard", "thinking")
    assert abilities.record(runtime, DEEPSEEK, "unlisted-model") is None


def test_what_the_service_answered_beats_the_check_which_beats_the_catalogue_which_beats_the_default(tmp_path):
    runtime = tmp_path / "runtime"
    listed = Facts(DEEPSEEK, "deepseek-flash", runtime)
    assert listed.thinking_switch() is True and listed.lowest_effort() == "" and listed.measured is None
    refused = Facts(DEEPSEEK, "deepseek-flash", seen={("thinking", DEEPSEEK, "deepseek-flash"): False})
    assert refused.thinking_switch(default=True) is False
    assert Facts(DEEPSEEK, "unlisted-model").thinking_switch() is None
    assert Facts(DEEPSEEK, "unlisted-model").thinking_switch(default=True) is True
    assert Facts(chat_completions_url("https://api.openai.com/v1"), "gpt-luna").lowest_effort() == "none"
    _record(runtime, DEEPSEEK, "deepseek-flash", tools="no", pictures="")
    found = Facts(DEEPSEEK, "deepseek-flash", runtime)
    assert found.measured["tools"] == "no" and found.line["tool_call"] is True
    assert (found.record["tools"], found.record["pictures"]) == ("no", "yes")


def test_the_window_comes_from_the_host_then_the_catalogue_and_an_overflow_beats_both(tmp_path):
    runtime = tmp_path / "runtime"
    caller = SimpleNamespace(runtime=runtime, learned={}, fresh=False)
    assert context.known_window(caller, DEEPSEEK, "deepseek-flash") == (1048576, "catalogue")
    assert context.known_window(caller, DEEPSEEK, "unlisted-model") == (context.ASSUMED, "assumed")
    _record(runtime, DEEPSEEK, "deepseek-flash", context=131072)
    assert context.known_window(caller, DEEPSEEK, "deepseek-flash") == (131072, "host")
    _record(runtime, DEEPSEEK, "deepseek-flash")
    context.overflowed(caller, DEEPSEEK, "deepseek-flash", "This model's maximum context length is 65536 tokens.")
    again = SimpleNamespace(runtime=runtime, learned={}, fresh=False)
    assert context.known_window(again, DEEPSEEK, "deepseek-flash") == (65536, "error")
    assert context.known_window(again, DEEPSEEK, "deepseek-flash", setting=40000) == (40000, "setting")


def test_a_window_an_overflow_stated_stays_through_a_fresh_check(model, monkeypatch, tmp_path):
    _listed(monkeypatch, tmp_path, model.url)
    home = tmp_path / "home"
    values = {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL}
    url = chat_completions_url(model.url)
    _record(home / "runtime", url, MODEL, tools="yes", context_error=16384)
    # The check: a tool round, two pictures it cannot see and JSON mode.
    model.script(call("get_time"), say("none"), say("none"), say('{"ok": true}'))
    rec = asyncio.run(abilities.check(home, values))
    assert rec["tools"] == "yes" and rec["context_error"] == 16384
    assert context.window(abilities.record(home / "runtime", url, MODEL)) == (16384, "error")


@pytest.mark.parametrize("line, asked", [({"images": True}, 3), ({"images": True, "reasoning": True}, 4)],
                         ids=["does not reason", "reasons"])
def test_a_model_just_connected_is_asked_only_what_its_answers_need(model, monkeypatch, tmp_path, line, asked):
    # Free models give few requests a day. One round for its tools, one picture, JSON mode, and thinking where it has it;
    # the character built right after asks nothing more.
    from mibo.model import drafting
    _listed(monkeypatch, tmp_path, model.url, **line)
    home, url = tmp_path / "home", chat_completions_url(model.url)
    values = {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL}
    model.script(call("get_time"), say('{"x": 896, "y": 560}'), say('{"ok": true}'),
                 *([[think("391 is 17 times 23."), say("No.")]] if asked == 4 else []))
    before = len(model.requests)

    async def nothing():
        return None

    async def connected() -> None:
        monkeypatch.setattr(abilities, "checks", {})
        await abilities.start_check(home, values, url, MODEL)
        models = drafting.page_client(home, values)
        await abilities.start_up(SimpleNamespace(enabled=True, models=models, model=MODEL, llm_judge_model=MODEL,
                                                 vectors=SimpleNamespace(probe=nothing)))
    asyncio.run(connected())
    rec = abilities.measured(home / "runtime", url, MODEL)
    assert (rec["tools"], rec["pictures"], rec["pointing"], rec["json"]) == ("yes", "yes", "px", "yes")
    assert rec["thinking"] == ("yes" if asked == 4 else "no")
    assert len(model.requests) - before == asked


def _told(home: Path, url: str) -> tuple[str, str]:
    """What a person is told of the scripted model's tools and pictures."""
    view = modelbar._view(abilities.record(home / "runtime", url, MODEL))
    return view["tools"], view["pictures"]


def test_what_a_check_leaves_open_is_as_the_catalogue_has_it_and_asked_no_further(model, monkeypatch, tmp_path):
    _listed(monkeypatch, tmp_path, model.url, images=True)
    home, url = tmp_path / "home", chat_completions_url(model.url)
    values = {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL}
    # Words where a tool was asked for, and a circle put in the wrong place: one request each, two each before.
    model.script(say("It is noon."), say('{"x": 5, "y": 5}'), say('{"ok": true}'))
    asyncio.run(abilities.check(home, values))
    assert _told(home, url) == ("yes", "yes") and model.left() == 0


def test_a_model_no_list_knows_is_told_as_it_answered_and_as_it_does_in_use(model, tmp_path):
    from mibo.model import drafting
    home, url = tmp_path / "home", chat_completions_url(model.url)
    values = {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL}
    model.script(say("It is noon."), say("It is noon."), say("I see it."), say("bored"), say('{"ok": true}'),
                 *[say("No.")] * 2)
    asyncio.run(abilities.check(home, values))
    # A picture it took and named wrongly is neither: nothing is said of it.
    assert _told(home, url) == ("no", "")
    model.script(call("get_time"))
    asyncio.run(drafting.page_client(home, values).tool_round("", [{"role": "user", "content": "Go."}], MODEL,
                                                              [abilities._TOOL], timeout=20))
    assert _told(home, url) == ("yes", "")


def test_an_ability_refused_in_use_is_asked_about_again_later_and_alone(model, monkeypatch, tmp_path):
    from mibo.model import drafting
    _listed(monkeypatch, tmp_path, model.url, images=True)
    home, url = tmp_path / "home", chat_completions_url(model.url)
    values = {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL}
    _record(home / "runtime", url, MODEL, tools="yes", pictures="yes", json="yes", at=1.0, quirks=[["temperature", True]])
    caller = drafting.page_client(home, values)
    caller.remember_refusal(url, MODEL, "images")
    assert _told(home, url) == ("yes", "no")

    def due(later: float) -> tuple:
        return abilities.due(abilities.measured(home / "runtime", url, MODEL), time.time() + later)
    assert due(1e6) == (), "nobody needed it since"
    abilities.needed(caller, url, MODEL, "tools")
    abilities.needed(caller, url, MODEL, "pictures")
    assert due(0) == () and due(abilities.AGAIN_S[0] + 1) == ("pictures",)
    before = len(model.requests)
    model.script(say('{"x": 896, "y": 560}'))
    asyncio.run(abilities.check(home, values, names=("pictures",)))
    assert len(model.requests) - before == 1 and _told(home, url) == ("yes", "yes") and due(1e6) == ()
    # What else was learned stays, and the client that runs takes pictures again.
    assert abilities.measured(home / "runtime", url, MODEL)["quirks"] == [["temperature", True]]
    abilities.seed(caller)
    assert ("images", url, MODEL) not in caller.quirks
    # Refused once more, the next question waits longer.
    caller.remember_refusal(url, MODEL, "images")
    abilities.needed(caller, url, MODEL, "pictures")
    assert due(abilities.AGAIN_S[0] + 1) == () and due(abilities.AGAIN_S[1] + 1) == ("pictures",)


def test_a_picture_sent_to_a_model_that_may_not_see_is_answered_at_once_and_has_it_asked_again(served, model, monkeypatch):
    app = served()
    url = chat_completions_url(model.url)
    _record(app.home / "runtime", url, MODEL, tools="yes", pictures="unstable", json="yes", thinking="no")
    done = run_turn(app, "What is this?", say("A shore."), attachments=[{"kind": "picture", "name": "a.png", "data": PNG}])
    assert done.reply == "A shore." and len(done.requests) == 1
    started = []
    monkeypatch.setattr(abilities, "start_check", lambda home, values, url, name, first, names=(): started.append(names))
    modelbar.state(app.workspace)
    assert started == []
    monkeypatch.setattr(abilities, "AGAIN_S", (0, 0))
    modelbar.state(app.workspace)
    assert started == [("pictures",)]


def test_the_usage_popover_prices_a_listed_model_and_leaves_an_unlisted_one_in_tokens(tmp_path):
    home = tmp_path / "home"

    def view(base: str, model: str) -> dict:
        values = {"LLM_BASE_URL": base, "LLM_API_KEY": "sk-x", "LLM_MODEL": model}
        runtime = home / "runtime"
        for name in (usage.USAGE_FILE, usage.PAGE_USAGE_FILE, spend.FILE):
            (runtime / name).unlink(missing_ok=True)
        book = usage.UsageBook(runtime / usage.PAGE_USAGE_FILE)
        book.add(model, {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}, time.time(), "reply")
        book.flush(time.time())
        return asyncio.run(spend.view(home, values))["usage"]["today"]

    assert view("https://open.bigmodel.cn/api/paas/v4", "glm-paid")["cost"] == pytest.approx(5.0)
    # The coding plan on the same host is priced as its own address lists it.
    assert view("https://open.bigmodel.cn/api/coding/paas/v4", "glm-paid")["cost"] == 0.0
    unpriced = view("https://open.bigmodel.cn/api/paas/v4", "glm-unlisted")
    assert unpriced["tokens"] == 2_000_000 and unpriced["cost"] is None


@pytest.mark.parametrize("line, sent, left_out", [
    ({"reasoning": True, "reasoning_options": [{"type": "toggle"}]}, {"thinking": {"type": "disabled"}},
     ("reasoning_effort",)),
    ({"reasoning": True, "reasoning_options": [{"type": "effort", "values": ["none", "low", "high"]}]},
     {"reasoning_effort": "none"}, ("thinking",)),
    ({"reasoning": False}, {}, ("thinking", "reasoning_effort")),
])
def test_reasoning_is_switched_off_the_way_the_catalogue_says(served, model, monkeypatch, tmp_path, line, sent,
                                                               left_out):
    _listed(monkeypatch, tmp_path, model.url, **line)
    done = run_turn(served(), "hello", say("Hello."))
    asked = done.asked()[0]
    assert done.reply == "Hello." and all(asked.get(k) == v for k, v in sent.items())
    assert not set(left_out) & set(asked), sorted(asked)


def test_a_model_that_sets_its_own_temperature_is_sent_none(model, monkeypatch, tmp_path):
    from mibo.model import drafting
    _listed(monkeypatch, tmp_path, model.url, temperature=False)
    caller = drafting.page_client(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL})
    model.script(say("ok"))
    asyncio.run(caller.post(chat_completions_url(model.url), KEY,
                            {"model": MODEL, "temperature": 0.3, "messages": [{"role": "user", "content": "hi"}]},
                            timeout=10))
    assert "temperature" not in model.asked()[0]["body"]


def test_a_reply_and_an_inner_call_ask_no_more_than_the_model_s_output_limit(served, model, monkeypatch, tmp_path):
    from mibo.model import drafting
    # A window whose design answer (25000) is above the limit.
    _listed(monkeypatch, tmp_path, model.url, output=2000)
    done = run_turn(served(), "hello", say("Hello."))
    assert done.reply == "Hello." and done.asked()[0]["max_tokens"] == 2000
    caller = drafting.page_client(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL})
    model.script(say("ok"))
    asyncio.run(caller.ask("", [{"role": "user", "content": "hi"}], MODEL, max_tokens=4096))
    assert model.asked()[-1]["body"]["max_tokens"] == 2000


def test_the_build_tool_writes_what_the_app_reads(tmp_path, monkeypatch):
    raw = {
        "deepseek": {"api": "https://api.deepseek.com", "models": {"deepseek-flash": {
            "id": "deepseek-flash", "name": "DeepSeek Flash", "description": "long words", "tool_call": True,
            "reasoning": True, "reasoning_options": [{"type": "toggle"}], "temperature": True,
            "modalities": {"input": ["text", "image"], "output": ["text"]}, "limit": {"context": 1000, "output": 10},
            "cost": {"input": 2.0, "output": 4.0, "cache_write": 2.5}, "release_date": "2026-10-17", "family": "deepseek-flash",
            "status": "deprecated", "knowledge": "2026-06"}}},
        # The catalogue carries no address for a service its AI SDK package knows.
        "openai": {"models": {"gpt-luna": {"tool_call": True, "reasoning": False,
                                           "modalities": {"input": ["text"]}, "limit": {"context": 5}}}},
        # A service's address for the rest of the world is one the list in Settings offers too.
        "zai": {"api": "https://api.z.ai/api/paas/v4", "models": {
            "glm-voice": {"modalities": {"input": ["audio"], "output": ["text"]}},
            "glm-image": {"modalities": {"input": ["text"], "output": ["image"]}},
            "glm-chat": {"modalities": {"input": ["text"], "output": ["text", "image"]}}}},
        "elsewhere": {"api": "https://api.elsewhere.example/v1", "models": {"m": {"tool_call": True}}},
    }
    providers = build.trim(raw)
    assert sorted(providers) == ["deepseek", "openai", "zai"]
    assert {name: line.get("chat") for name, line in providers["zai"]["models"].items()} == {
        "glm-voice": False, "glm-image": False, "glm-chat": None}
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps({"providers": providers}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", path)
    assert modelcatalog.entry("https://api.deepseek.com/v1/chat/completions", "DeepSeek-Flash") == {
        "tool_call": True, "reasoning": True, "reasoning_options": [{"type": "toggle"}], "temperature": True,
        "images": True, "name": "DeepSeek Flash", "context": 1000, "output": 10, "released": "2026-10-17", "status": "deprecated",
        "cost": [2.0, 4.0, None, 2.5]}
    assert modelcatalog.price("https://api.deepseek.com", "deepseek-flash") == pytest.approx((2e-6, 4e-6, None, 2.5e-6))
    assert modelcatalog.abilities("https://api.openai.com/v1", "gpt-luna")["pictures"] == "no"
    # The output limit by name at a relay too; a model that states none has none.
    assert modelcatalog.abilities("https://relay.example/v1", "router/deepseek-flash")["output_catalogue"] == 10
    assert modelcatalog.abilities("https://api.openai.com/v1", "gpt-luna")["output_catalogue"] == 0


def test_what_a_list_tells_of_a_model_is_only_what_is_known(tmp_path, monkeypatch):
    here, path = "https://api.here.example/v1", tmp_path / "catalogue.json"
    line = {"tool_call": True, "images": False, "context": 1000, "cost": [0.1, 0.4, None], "released": "2026-12-01"}
    path.write_text(json.dumps({"providers": {"here": {"api": here, "models": {
        "one": line, "old": {**line, "status": "deprecated"}, "voice": {"images": False, "context": 0, "chat": False}}}}}),
        encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", path)
    told = {"context": 1000, "price": [0.1, 0.4], "pictures": False, "tools": True, "released": "2026-12-01"}
    assert modelcatalog.facts(here, "one") == told and modelcatalog.facts(here, "old") == {**told, "retiring": True}
    assert modelcatalog.facts(here, "voice") == {"pictures": False, "chat": False}
    # By name alone at another service: neither its price nor its retiring there is known.
    assert modelcatalog.facts("https://relay.example/v1", "maker/old") == {k: v for k, v in told.items() if k != "price"}
    assert modelcatalog.facts(here, "never-seen") == {}


def test_the_snapshot_keeps_only_fields_the_app_reads():
    lines = [line for _, _, models in modelcatalog._load(modelcatalog.PATH) for line in models.values()]
    assert lines and not any("family" in line for line in lines)


def test_a_model_is_called_by_the_name_the_catalogue_has_for_that_very_id_and_by_none_made_up(monkeypatch, tmp_path):
    named = {"id": "reef-4-flash-1214", "name": "Reef 4 Flash 1214 (free)", "limit": {}}
    assert build.trim_model(named)["name"] == "Reef 4 Flash 1214"
    assert "name" not in build.trim_model({"id": "reef-4", "name": "reef-4", "limit": {}})
    path = tmp_path / "catalogue.json"
    path.write_text(json.dumps({"providers": {
        "here": {"api": "https://api.here.example/v1", "models": {"reef-4-flash": {"name": "Reef 4 Flash"}, "reef-5": {}}},
        "router": {"api": "https://router.example/v1", "models": {"maker/reef-4-flash-1214": build.trim_model(named),
                                                                  "maker/reef-5": {"name": "Reef 5"}}}}}), encoding="utf-8")
    monkeypatch.setattr(modelcatalog, "PATH", path)
    here = chat_completions_url("https://api.here.example/v1")
    said = {model: modelcatalog.facts(here, model).get("name")
            for model in ("reef-4-flash", "reef-4-flash-1214", "reef-5", "reef-4-flash-1017", "tide-1")}
    # One dated otherwise than any listed keeps its id: under the plain name two of them would look the same.
    assert said == {"reef-4-flash": "Reef 4 Flash", "reef-4-flash-1214": "Reef 4 Flash 1214", "reef-5": "Reef 5",
                    "reef-4-flash-1017": None, "tide-1": None}


def test_a_refresh_names_the_new_models_no_guardsets_row_places(tmp_path, monkeypatch):
    rows = tmp_path / "guardsets.json"
    rows.write_text(json.dumps({"strong": [{"match": "placed-2"}]}), encoding="utf-8")
    monkeypatch.setattr(guards, "PATH", rows)
    providers = {"here": {"api": "https://api.here.example/v1", "models": {
        "placed-2": {"released": "2026-12-01"}, "vendor/placed-2-mini": {"released": "2026-12-01"},
        "new-one": {"released": "2026-11-01"}, "router/new-one:free": {"released": "2026-11-01"},
        "old-one": {"released": "2026-09-01"}, "retired-one": {"released": "2026-12-10", "status": "deprecated"},
        "undated": {}, "this-month-only": {"released": "2026-10"}, "month-before": {"released": "2026-09"}}}}
    assert build.unplaced(providers, datetime.date(2026, 12, 14)) == ["new-one", "placed-2-mini", "this-month-only"]


def test_the_bundled_snapshot_names_its_source_and_every_service_its_address():
    shipped = json.loads(Path(modelcatalog.__file__).with_name("modelcatalog.json").read_text(encoding="utf-8"))
    assert shipped["source"] == "https://models.dev/api.json" and len(shipped["sha256"]) == 64
    assert shipped["providers"] and all(p["api"].startswith("https://") and p["models"]
                                        for p in shipped["providers"].values())


def test_a_check_that_got_no_answer_is_run_once_more_in_a_run_and_one_that_measured_is_not(monkeypatch, tmp_path):
    started: list[tuple] = []
    monkeypatch.setattr(abilities, "start_check", lambda home, values, url, name, first: started.append((url, name)))
    monkeypatch.setattr(abilities, "checks", {})
    monkeypatch.setattr(modelbar, "_again", set())
    kept = {"error": "unreachable"}
    monkeypatch.setattr(abilities, "measured", lambda runtime, url, name: kept)
    workspace = SimpleNamespace(home=tmp_path, config=lambda: {
        "LLM_BASE_URL": "https://relay.example/v1", "LLM_MODEL": "some-model", "LLM_API_KEY": "k"},
        character=SimpleNamespace(page_first=None))
    for _ in range(3):
        modelbar.state(workspace)
    assert len(started) == 1
    kept.clear()
    kept.update(tools="yes")
    monkeypatch.setattr(modelbar, "_again", set())
    modelbar.state(workspace)
    assert len(started) == 1


def test_the_model_that_answers_in_the_chat_is_measured_beside_the_main_one_and_its_abilities_are_told(monkeypatch, tmp_path):
    started: list[str] = []
    monkeypatch.setattr(abilities, "start_check", lambda home, values, url, name, first: started.append(name))
    monkeypatch.setattr(abilities, "checks", {})
    monkeypatch.setattr(modelbar, "_again", set())
    monkeypatch.setattr(abilities, "measured", lambda runtime, url, name: None)
    workspace = SimpleNamespace(home=tmp_path, character=SimpleNamespace(page_first=None), config=lambda: {
        "LLM_BASE_URL": "https://relay.example/v1", "LLM_MODEL": "main-model", "LLM_DM_MODEL": "chat-model", "LLM_API_KEY": "k"})
    assert modelbar.state(workspace)["replies"] == "chat-model" and started == ["main-model", "chat-model"]
    monkeypatch.setattr(abilities, "measured", lambda runtime, url, name: {"tools": "no" if name == "chat-model" else "yes"})
    told = modelbar.state(workspace)
    assert (told["model"], told["abilities"]["tools"]) == ("main-model", "no") and len(started) == 2


def test_a_model_the_catalogue_now_tells_something_else_of_is_checked_once_more(monkeypatch, tmp_path):
    started: list[str] = []
    monkeypatch.setattr(abilities, "start_check", lambda home, values, url, name, first: started.append(name))
    monkeypatch.setattr(abilities, "checks", {})
    monkeypatch.setattr(modelbar, "_again", set())
    kept = {"tools": "yes", "listed": abilities.listed(DEEPSEEK, "deepseek-flash")}
    monkeypatch.setattr(abilities, "measured", lambda runtime, url, name: kept)
    workspace = SimpleNamespace(home=tmp_path, character=SimpleNamespace(page_first=None), config=lambda: {
        "LLM_BASE_URL": "https://api.deepseek.com", "LLM_MODEL": "deepseek-flash", "LLM_API_KEY": "k"})
    modelbar.state(workspace)
    assert started == []
    kept["listed"] = {**kept["listed"], "pictures": "no"}
    for _ in range(3):
        modelbar.state(workspace)
    assert started == ["deepseek-flash"]
