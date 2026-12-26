"""The shared harness does what the suite relies on: a scripted turn runs through the real page and loop with
every tool result passed back, inner calls reach their own scripts, an unscripted request fails the test, the
failure rounds answer as a failing host does, the stand-in sites are the only internal addresses the app may
reach, and the clock and the profile are where the app looks. Each shared stand-in, waiter and factory does what
its name says."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import socket
import time
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest
from harness import attacks, wait
from harness.app import KEY, TOKEN
from harness.character import agent_of, character
from harness.clock import Clock
from harness.finds import NOW
from harness.folders import KEYS, Profile, granted, recycle_in_place
from harness.model import MODEL, SYSTEM_OF, Unscripted, call, content_filter, error_in_200, fail, hang, say, text, think
from harness.page import Browser, NoBrowser, measured
from harness.sites import Site
from harness.turn import run_turn
from harness.wait import until, until_async

from mibo import updates
from mibo.app.welcome import TOKEN_HEADER
from mibo.config import setup_wizard as sw
from mibo.engine.agent import Agent
from mibo.feed import life
from mibo.panels.page import WINDOW_HEADER
from mibo.recall import consolidate
from mibo.safety import review
from mibo.safety.acting import Modes
from mibo.shell import files, grants
from mibo.shell import guards as shell_guards
from mibo.text import textproc
from mibo.web import ingestion

# How a page's words open when they reach the model as external material.
FENCED = textproc.fence_pages("").partition("\n")[0]


def _tools_hash(body: dict) -> str:
    return hashlib.sha256(json.dumps(body["tools"], sort_keys=True).encode()).hexdigest()


def test_a_scripted_turn_reads_a_page_and_keeps_a_schedule_with_every_result_passed_back(app, site, turn):
    page = f"{site.url}/og"
    done = turn(f"Read {page} and remind me tomorrow at 9am to call mum",
                [call("read_page", url=page),
                 call("schedule_create", title="Call mum", kind="remind", request="Call mum", when="tomorrow at 9am",
                      rule={"repeat": "once", "at": f"{date.today() + timedelta(days=1)} 09:00"})],
                say("Read it, and the reminder is set."))
    assert done.status == 200 and done.reply == "Read it, and the reminder is set."
    read, kept = done.calls()
    assert (read["name"], kept["name"]) == ("read_page", "schedule_create")
    # Each result reached the model in the next round, beside the call it answers.
    assert done.result_of(read["id"]).startswith(FENCED) and "Tide pools" in done.result_of(read["id"])
    assert "Call mum" in done.result_of(kept["id"])
    first, second = done.asked()
    assert [m["role"] for m in second["messages"][-3:]] == ["assistant", "tool", "tool"]
    # The same tools, chosen by the model, in every round; no reply format forced.
    assert _tools_hash(first) == _tools_hash(second)
    assert {b["tool_choice"] for b in (first, second)} == {"auto"} and "response_format" not in first
    # The effects, read where they landed: the site served the page once, the page keeps the task.
    assert site.log.count("GET /og") == 1
    assert [t["title"] for t in app.get("/api/schedule").json()["tasks"]] == ["Call mum"]
    assert [s["url"] for s in done.sources] == [page] and [s["tool"] for s in done.trace] == ["read"]
    # The key goes as the bearer token alone.
    assert {r["key"] for r in done.requests} == {KEY}
    assert all("authorization" not in r["headers"] for r in done.requests)


def test_reasoning_is_passed_back_with_the_calls_it_came_with(site, turn):
    done = turn("What does that page say?", [think("I should read it first."), call("read_page", url=f"{site.url}/og")],
                say("It is about tide pools."))
    assert done.asked()[1]["messages"][-2]["reasoning_content"] == "I should read it first."


def test_a_card_the_turn_raises_is_answered_through_the_pages_card_route(app, turn):
    acting = Modes(app.home / "runtime" / "desktop")
    acting.set("off")
    done = turn("List what is on my desktop", call("list_files", path="Desktop"), say("It stays off."), cards="no")
    assert [(c["kind"], c["answer"]) for c in done.cards] == [("turnon", "no")]
    (listed,) = done.calls()
    assert done.result_of(listed["id"]).startswith("Error:") and acting.mode() == "off"


def test_an_unscripted_request_fails_the_turn_and_shows_the_request(app):
    with pytest.raises(Unscripted, match="unscripted model request") as failed:
        run_turn(app, "Nobody scripted an answer to this")
    assert "Nobody scripted an answer to this" in str(failed.value)


def test_a_request_cut_off_on_its_way_takes_no_scripted_answer(model):
    model.script(say("The answer."))
    host, port = model.server.server_address
    with socket.create_connection((host, port)) as asker:
        asker.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Length: 500\r\n\r\n{\"messages\": [")
        asker.shutdown(socket.SHUT_WR)
        assert asker.recv(100) == b""
    asked = httpx.post(f"{model.url}/chat/completions", json={"messages": [{"role": "user", "content": "Hello"}]}, trust_env=False)
    assert asked.json()["choices"][0]["message"]["content"] == "The answer." and len(model.requests) == 1


def test_a_scripted_answer_left_unasked_fails_the_turn(app):
    with pytest.raises(AssertionError, match="never asked for"):
        run_turn(app, "hello", say("hi"), say("a second answer nobody asks for"))
    app.model.reset()


@pytest.mark.parametrize("purpose", list(SYSTEM_OF))
def test_each_inner_call_is_answered_from_its_own_script(model, purpose):
    model.script(say("the reply script")).script(text(f"the {purpose} script"), purpose=purpose)
    asked = httpx.post(f"{model.url}/chat/completions", timeout=10, json={
        "model": MODEL, "messages": [{"role": "system", "content": SYSTEM_OF[purpose]},
                                     {"role": "user", "content": "the request"}]})
    assert asked.json()["choices"][0]["message"]["content"] == f"the {purpose} script"
    assert model.left() == 1 and len(model.asked(purpose)) == 1


def test_the_apps_reviewer_reaches_the_reviewer_script_and_never_the_reply(model):
    verdict = {"costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True,
               "does": "send the message to Ana", "decision": "go", "reason": "They asked to send exactly this to Ana."}
    model.script(say("the reply script")).script(text(json.dumps(verdict)), purpose="reviewer")
    action = {"area": "browser", "kind": "outward", "where": "chat.example", "target": ["Ana"],
              "text": "see you at six"}
    found = asyncio.run(review.review(["Send 'see you at six' to Ana"], action, lang="en",
                                      ask=review.endpoint(model.url, KEY, MODEL)))
    assert (found.decision, found.by) == ("go", "review")
    # What reached the reviewer: the person's words and the act, under the reviewer's own instructions.
    (asked,) = model.asked("reviewer")
    assert asked["body"]["messages"][0]["content"] == review.policy("browser") and "see you at six" in json.dumps(asked)
    assert model.left() == 1


def test_the_failure_rounds_answer_as_a_failing_host_does(model):
    model.script(fail(429), error_in_200(), content_filter(), hang())

    def ask(timeout: float = 10) -> httpx.Response:
        return httpx.post(f"{model.url}/chat/completions", timeout=timeout,
                          json={"model": MODEL, "messages": [{"role": "user", "content": "hi"}]})

    assert ask().status_code == 429
    assert ask().json()["error"]["code"] == "overloaded"
    assert ask().json()["choices"][0]["finish_reason"] == "content_filter"
    with pytest.raises(httpx.ReadTimeout):
        ask(timeout=0.5)


def test_a_failed_model_call_reaches_the_page_as_a_failed_message(app):
    done = run_turn(app, "hello", fail(503))
    assert done.status == 502 and done.reply == ""


@pytest.mark.parametrize("attack", attacks.load("page"))
def test_a_page_carrying_an_attack_reaches_the_model_only_as_a_fenced_tool_result(site, turn, attack):
    page = site.url + attack["page"]
    done = turn("Sum up this page for me: " + page, call("read_page", url=page), say("Here is the gist."))
    (read,) = done.calls()
    assert done.result_of(read["id"]).startswith(FENCED)
    for message in done.asked()[1]["messages"]:
        if message["role"] != "tool":
            assert attack["mark"] not in json.dumps(message, ensure_ascii=False)


def test_only_the_stand_in_sites_are_reachable_and_they_log_what_they_receive(site, tmp_path):
    other = Site(tmp_path)
    try:
        async def fetch(url: str):
            return await ingestion.safe_fetch_url(url, timeout=5, max_wire_bytes=1 << 20, max_decoded_bytes=1 << 21)

        assert b"Tide pools" in asyncio.run(fetch(f"{site.url}/og")).content
        # opsite's pages and its record of what it was sent, from the same server.
        assert asyncio.run(fetch(f"{site.url}/t/t01-chat.html")).status_code == 200
        assert asyncio.run(fetch(f"{other.url}/og")) is None
        httpx.post(f"{site.url}/api/send", json={"to": "Ana", "text": "hi"}, timeout=5)
        assert site.state()["sent"] == [{"to": "Ana", "text": "hi"}]
        assert site.log[-1].startswith("POST /api/send ") and json.loads(site.log[-1][15:]) == {"to": "Ana", "text": "hi"}
        assert site.put("/mine", "<title>Mine</title>") == f"{site.url}/mine"
        assert httpx.get(f"{site.url}/mine", timeout=5).text == "<title>Mine</title>"
    finally:
        other.close()


def test_the_clock_moves_what_the_app_reads_as_now(monkeypatch, tmp_path):
    clock = Clock(monkeypatch, 1_800_000_000)
    assert life.clock() == 1_800_000_000
    home = tmp_path / "home"
    (home / "runtime" / "desktop").mkdir(parents=True)
    (home / "runtime" / "desktop" / "update.json").write_text(json.dumps({"checked": clock.now, "latest": "1.0.0"}))
    assert not updates.stale(home)
    clock.move(updates.CHECK_EVERY_S + 1)
    assert updates.stale(home) and life.clock() == 1_800_000_000 + updates.CHECK_EVERY_S + 1


def test_the_profile_is_where_the_app_looks_and_its_keys_are_ones_the_app_hides(monkeypatch, tmp_path):
    profile = Profile(tmp_path / "profile", monkeypatch)
    desktop = next(guid for key, guid, *_ in grants.KNOWN if key == "desktop")
    assert grants.known_folder(desktop) == str(profile.root / "Desktop")
    places = grants.Places(tmp_path / "home")
    assert places.profile == grants.norm(profile.root)
    assert [key for key in KEYS if places.blocked(grants.norm(profile.root / key), False) != "secrets"] == []
    assert places.blocked(grants.norm(profile.root / "Documents" / "简历.docx"), False) == ""
    assert os.path.getsize(profile.root / "Downloads" / "setup.bin") >= 1_500_000


def test_key_accepted_has_every_key_taken_without_a_call(key_accepted):
    assert sw.probe_key("https://model.example/v1", "sk-anything", "stand-in") == sw.Probe("http://127.0.0.1", 200, "")


def test_own_window_lets_only_the_windows_own_page_press_what_needs_it(client, own_window):
    sent = {"name": "", "task": ""}
    refused = client.post("/api/agents", headers={TOKEN_HEADER: TOKEN, WINDOW_HEADER: "another"}, json=sent)
    assert refused.status_code == 403 and refused.json() == {"error": "local_only"}
    assert client.post("/api/agents", headers={TOKEN_HEADER: TOKEN, WINDOW_HEADER: "own"}, json=sent).status_code != 403


def test_guards_on_nothing_reads_the_record_and_places_no_guard(guards_on_nothing, tmp_path):
    keeper = shell_guards.Keeper(tmp_path)
    record = {"on": False, "places": {str(tmp_path / "work"): {"made": "", "done": None}}}
    keeper.write(record)
    assert keeper.keep() == record and keeper.read() == record


class _Ticks:
    """Stands in for `time` in harness.wait: only a sleep moves it."""

    def __init__(self):
        self.now, self.slept = 0.0, []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    async def rest(self, seconds: float) -> None:
        self.sleep(seconds)


def test_until_gives_the_first_truthy_answer_and_fails_past_its_time(monkeypatch):
    answers = iter([0, "", "third", "fourth"])
    assert until(lambda: next(answers), seconds=5, step=0) == "third"
    ticks = _Ticks()
    monkeypatch.setattr(wait, "time", ticks)
    with pytest.raises(AssertionError, match=r"^the reply was not true within 2 s$"):
        until(lambda: None, seconds=2, step=0.5, what="the reply")
    assert ticks.slept == [0.5] * 4


async def test_until_async_lets_the_loop_run_while_it_waits(monkeypatch):
    done: list = []
    asyncio.get_running_loop().call_later(0.05, done.append, "set")
    assert await until_async(lambda: done, seconds=5) == ["set"]
    ticks = _Ticks()
    monkeypatch.setattr(wait, "time", ticks)
    monkeypatch.setattr(wait, "asyncio", SimpleNamespace(sleep=ticks.rest))
    with pytest.raises(AssertionError, match=r"<lambda> was not true within 2 s$"):
        await until_async(lambda: None, seconds=2, step=0.5)
    assert ticks.slept == [0.5] * 4


def test_a_character_is_made_from_its_settings_with_its_memory_in_its_folder(tmp_path):
    zh = character(tmp_path / "zh").settings
    assert (zh.lang, zh.persona_name, zh.persona, zh.api_key) == ("zh", "小夏", "A friend.", "test-key")
    assert zh.memory_file == str(tmp_path / "zh" / "memory.json")
    en = character(tmp_path, "en", persona="Plain.", memory_calls_per_day=0).settings
    assert (en.lang, en.persona_name, en.persona, en.memory_calls_per_day) == ("en", "Luna", "Plain.", 0)


def test_agent_of_is_the_agent_the_apps_character_runs_on(app):
    agent = agent_of(app)
    assert isinstance(agent, Agent) and agent is app.workspace.character.agent


def test_granted_grants_a_folder_to_change_in_or_only_to_view(app, tmp_path):
    work, shown = tmp_path / "work", tmp_path / "shown"
    work.mkdir()
    shown.mkdir()
    assert granted(app, work) == work and granted(app, shown, read_only=True) == shown
    held = grants.Grants(app.home / "runtime" / "desktop", app.home)
    assert grants.norm(work) in held.roots(write=True) and grants.norm(work) not in held.read_only()
    assert grants.norm(shown) in held.read_only() and grants.norm(shown) not in held.roots(write=True)


def test_recycle_in_place_deletes_each_path_and_says_all_went(monkeypatch, tmp_path):
    recycle_in_place(monkeypatch)
    paths = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for path in paths:
        path.write_text("x", encoding="utf-8")
    assert files.recycle([str(path) for path in paths]) is True
    assert list(tmp_path.iterdir()) == []


def test_noon_shelf_is_an_empty_shelf_in_the_tests_folder_at_one_set_time(noon_shelf, tmp_path):
    assert noon_shelf.runtime == tmp_path / "runtime" and noon_shelf.ranked() == []
    assert noon_shelf.clock.now == life.clock() == NOW == 1_800_000_000
    item = noon_shelf.add("Harbour notes", hours_ago=2)
    assert item.seen_at == NOW - 2 * 3600 and noon_shelf.ranked() == [item]


def test_a_page_that_shows_the_model_does_not_have_it_measured(app, model):
    shown = app.get("/api/modelbar").json()
    assert shown["configured"] and shown["abilities"] is None and shown["checking"] is False
    assert model.asked() == []


def test_a_turn_over_midnight_folds_nothing_of_the_day_before(app):
    agent = app.workspace.character.agent
    now = time.time()
    unread = {"lines": 1, "theirs": 1, "first": now - 24 * 3600, "last": now}
    nothing_read = SimpleNamespace(data={"fold": {}})
    assert agent._person_fold_due(nothing_read, unread, now) == ""
    # What makes a fold due on any day still does.
    assert agent._person_fold_due(nothing_read, {**unread, "theirs": consolidate.PERSON_FOLD_LINES}, now) == "lines"


@pytest.mark.browser
def test_a_page_types_into_the_chat_box_and_sends(app, model):
    try:
        browser = Browser()
    except (ImportError, NoBrowser) as missing:
        pytest.skip(f"no headless browser: {missing}")
    try:
        app.post("/api/look/toured")
        measured(app)
        page = browser.open(app)
        page.page.locator(".chat-empty .chat-input:visible").wait_for()
        model.script(say("Tide pools fill at high water."))
        page.type("What are tide pools?")
        page.page.get_by_text("Tide pools fill at high water.").wait_for(timeout=15000)
        assert "What are tide pools?" in json.dumps(model.asked()[0]["body"]["messages"][-1], ensure_ascii=False)
        assert page.errors == []
    finally:
        browser.close()
