"""The reply model's tool loop, through whole turns: what the tools did and what reached the model, the loop's own
errors and reminders, the ceilings, and a stop."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import itertools
import json
import threading
import time
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
from harness.model import call, fail, hang, object_call, say, tokens
from harness.page import measured
from harness.turn import run_turn
from harness.wait import until
from PIL import Image

from mibo.app import welcome
from mibo.engine import character, lookups, loop, places, schedule_tool, surface
from mibo.recall import pastchats
from mibo.safety import acting
from mibo.safety.review import Verdict
from mibo.shell import tool as shell_tool
from mibo.shell.grants import Grants
from mibo.text import i18n


def _tools_hash(body: dict) -> str:
    return hashlib.sha256(json.dumps(body["tools"], sort_keys=True).encode()).hexdigest()


def _plan(step: str) -> dict:
    return call("update_plan", steps=[{"step": step, "status": "in_progress"}])


def test_the_turn_ends_on_the_first_answer_with_no_call_and_the_tools_stay_the_same(app, site, turn):
    page = f"{site.url}/og"
    first = turn(f"What does {page} say?", call("read_page", url=page), say("It is about tide pools."))
    second = turn("And a plan for the weekend?", _plan("pick a beach"), say("Pick a beach first."))
    assert (first.reply, second.reply) == ("It is about tide pools.", "Pick a beach first.")
    bodies = first.asked() + second.asked()
    assert len(bodies) == 4 and len({_tools_hash(b) for b in bodies}) == 1
    assert {b["tool_choice"] for b in bodies} == {"auto"}
    assert all("response_format" not in b for b in bodies)
    # The read's page is a source under the reply, and the trace names it.
    assert [s["url"] for s in first.sources] == [page] and [s["tool"] for s in first.trace] == ["read"]


def test_reads_run_side_by_side_and_acting_calls_in_the_models_order(app, site, turn):
    page = f"{site.url}/og"
    done = turn("Read it twice and plan", [call("read_page", url=page), _plan("first"), call("read_page", url=page),
                                           _plan("second")], say("Done."))
    calls = done.calls()
    assert [c["name"] for c in calls] == ["read_page", "update_plan", "read_page", "update_plan"]
    # Every call is answered, beside the call it answers and in the model's order.
    last = done.asked()[1]["messages"]
    assert [m.get("tool_call_id") for m in last[-4:]] == [c["id"] for c in calls]
    assert site.log.count("GET /og") == 2
    plan = next(s for s in done.trace if s["tool"] == "plan")
    assert plan["what"] == "second"


def test_duplicate_ids_cannot_take_another_calls_result_even_when_the_suffix_is_in_use(turn):
    batch = [call("read_page"), call("read_page", url=7), call("read_page")]
    for request, ident in zip(batch, ("a", "a", "a_1")):
        request["call"]["id"] = ident
    done = turn("Check the pages.", batch, say("No pages."))
    sent = done.asked()[1]["messages"]
    ids = [one["id"] for one in sent[-4]["tool_calls"]]
    assert len(set(ids)) == 3 and ids[0] == "a" and ids[2] == "a_1"
    assert [message["tool_call_id"] for message in sent[-3:]] == ids
    assert done.result_of(ids[0]) == "Error: invalid arguments: url is required"
    assert done.result_of(ids[1]) == "Error: invalid arguments: url must be a string"
    assert done.result_of(ids[2]) == "Error: invalid arguments: url is required"


def test_the_loops_own_errors_are_said_in_one_wording(turn):
    done = turn("Try these", [call("no_such_tool", x=1), call("read_page"), call("read_page", url=7)],
                say("Those did not work."))
    unknown, missing, wrong = done.calls()
    # An unknown name is answered with the tools sent, as LangGraph's ToolNode answers one.
    sent = [t["function"]["name"] for t in done.asked()[0]["tools"]]
    assert done.result_of(unknown["id"]) == (f'Error: unknown tool "no_such_tool"; your tools are: {", ".join(sent)}'
                                             + ("; find_tools finds the rest" if "find_tools" in sent else ""))
    assert done.result_of(missing["id"]) == "Error: invalid arguments: url is required"
    assert done.result_of(wrong["id"]) == "Error: invalid arguments: url must be a string"
    assert done.reply == "Those did not work."
    # Each call has its entry under the reply, the unknown one with no area to mark it.
    activity = done.entries[-1]["activity"]
    assert [(a["mark"], a["line"], a["status"]) for a in activity] == [
        ("", "no_such_tool", "error"), ("web", "read_page", "error"), ("web", "read_page", "error")]


def test_on_a_small_window_a_found_tool_joins_the_next_request_and_is_called_by_its_own_name(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    steps = [{"step": "pick a beach", "status": "in_progress"}]
    done = turn("Plan the weekend", call("find_tools", query="update_plan"), call("update_plan", steps="pick a beach"),
                call("no_such_tool"), call("update_plan", steps=steps), say("Planned."))
    bodies = done.asked()
    first = [t["function"]["name"] for t in bodies[0]["tools"]]
    assert "update_plan" not in first and {"find_tools", "use_tool"} <= set(first)
    # From the request after the search on, the tools block is the first one with the found definition after it.
    assert all(b["tools"] == [*bodies[0]["tools"], shell_tool.PLAN_TOOL] for b in bodies[1:])
    # Every request fits the window with its answer's room.
    assert all(tokens(b) + b["max_tokens"] <= 16384 for b in bodies)
    find, wrong, unknown, _ = done.calls()
    assert done.result_of(find["id"]) == "Now in your list; call them by their own names: update_plan"
    # Checked against its own schema, and an unknown name is answered with the tools the next request sends.
    assert done.result_of(wrong["id"]) == "Error: invalid arguments: steps must be an array"
    assert done.result_of(unknown["id"]) == (f'Error: unknown tool "no_such_tool"; your tools are: '
                                             f'{", ".join([*first, "update_plan"])}; find_tools finds the rest')
    assert next(s for s in done.trace if s["tool"] == "plan")["what"] == "pick a beach"
    assert [(a["mark"], a["status"]) for a in done.entries[-1]["activity"]][-1] == ("computer", "ok")


def test_every_call_of_one_answer_is_run_however_many(turn):
    done = turn("Plan a lot", [_plan(f"step {n}") for n in range(loop.CALLS + 2)], say("Planned."))
    calls = done.calls()
    assert len(calls) == loop.CALLS + 2
    assert all(done.result_of(c["id"]).startswith("Plan kept") for c in calls)


def test_an_identical_call_is_run_again_with_a_growing_reminder(turn):
    done = turn("Plan it", *[_plan("same") for _ in range(5)], say("Planned."))
    results = [done.result_of(c["id"]) for c in done.calls()]
    assert "<system-reminder>" not in results[0] + results[1]
    assert "made this exact call 3 times" in results[2] and "made this exact call 5 times" in results[4]
    assert "<system-reminder>" not in results[3]


def _pages(monkeypatch, acted, looked) -> None:
    """act and look on a page of a stand-in: each answers with the next of its texts and a new snapshot number."""
    numbers = itertools.count(1)

    def tool(texts):
        async def answer(agent, args, lookups):
            return f"Place p1 · snapshot {next(numbers)}\n{next(texts)}"
        return answer
    monkeypatch.setattr(surface, "act", tool(acted))
    monkeypatch.setattr(surface, "look", tool(looked))


NEXT = call("act", steps=[{"do": "click", "ref": 48, "what": "next page"}])


def test_pressing_next_again_and_looking_again_after_it_are_no_repeat(turn, monkeypatch):
    _pages(monkeypatch, (f"rows {n}" for n in itertools.count()), itertools.repeat("the same frame"))
    done = turn("Go through the list", *[one for _ in range(6) for one in (NEXT, call("look"))], say("All read."))
    assert all("exact call" not in done.result_of(c["id"]) for c in done.calls())


def test_a_press_that_changes_nothing_is_a_repeat_whatever_its_snapshot_is_called(turn, monkeypatch):
    _pages(monkeypatch, itertools.repeat("the last page"), itertools.repeat("the last page"))
    done = turn("Go through the list", *[one for _ in range(3) for one in (NEXT, call("look"))], say("That is all."))
    results = [done.result_of(c["id"]) for c in done.calls()]
    assert "exact call 3 times" in results[4] and all("exact call" not in r for r in results[:4])


def test_an_invalid_or_unknown_call_made_again_and_again_gets_the_same_reminder(turn):
    done = turn("Read it", *[call("read_page") for _ in range(3)], *[call("no_such_tool", x=1) for _ in range(3)],
                say("I could not."))
    results = [done.result_of(c["id"]) for c in done.calls()]
    assert results[0].startswith("Error: invalid arguments") and results[3].startswith('Error: unknown tool')
    assert ["made this exact call 3 times" in r for r in results] == [False, False, True, False, False, True]


def _faulty(runs: list, error: Exception):
    """A tool's runner with a fault of the app's own, which notes each run."""
    async def use(agent, called, lookups):
        runs.append(called)
        raise error
    return use


def test_a_read_that_fails_in_the_app_is_told_to_the_model_which_may_try_once_more(turn, monkeypatch, caplog):
    runs: list = []
    monkeypatch.setattr(pastchats, "use", _faulty(runs, KeyError("C:/Users/kim/secret.txt")))
    caplog.set_level("WARNING", logger="agent")
    done = turn("What did we say about tides?", call(pastchats.NAME, query="tides"),
                call(pastchats.NAME, query="tide pools"), call(pastchats.NAME, query="beach"),
                say("I could not search our past chats."))
    assert (done.status, done.reply) == (200, "I could not search our past chats.")
    first, second, third = (done.result_of(c["id"]) for c in done.calls())
    assert first == loop.FAULT_READ.format(name=pastchats.NAME, error="KeyError")
    # The second fault ends the tool's calls this turn: the third is not run.
    assert second == third == loop.FAULT_AGAIN_READ.format(name=pastchats.NAME)
    assert len(runs) == 2
    # The class alone reaches the model; the traceback is in the app's log.
    assert all("secret" not in r for r in (first, second, third))
    assert "search_past_chats failed in the app" in caplog.text and "Traceback" in caplog.text
    assert [a["status"] for a in done.entries[-1]["activity"]] == ["error"] * 3


def test_an_acting_call_that_fails_in_the_app_is_told_to_the_model_as_of_unknown_outcome(turn, monkeypatch):
    monkeypatch.setattr(schedule_tool, "use", _faulty([], OSError("disk full")))
    done = turn("pause my morning task", call("schedule_edit", id="t1", action="pause"),
                call("schedule_edit", id="t1", action="pause"), say("I could not tell whether it paused."))
    edit, again = done.calls()
    assert done.status == 200
    assert done.result_of(edit["id"]) == loop.FAULT_ACTED.format(name="schedule_edit", error="OSError")
    # Its second fault may have acted as well, and says so.
    assert done.result_of(again["id"]).startswith(loop.FAULT_AGAIN_ACTED.format(name="schedule_edit"))
    assert all("may have acted" in done.result_of(c["id"]) for c in (edit, again))


def test_after_a_tool_failed_in_the_app_the_turn_is_kept_and_the_next_message_comes_alone(turn, monkeypatch):
    monkeypatch.setattr(schedule_tool, "use", _faulty([], OSError("disk full")))
    turn("pause my morning task", call("schedule_edit", id="t1", action="pause"), say("It may not have paused."))
    done = turn("what is the weather?", say("Sunny."))
    last = done.asked()[0]["messages"][-1]["content"]
    assert "what is the weather?" in last and "pause my morning task" not in last
    assert any(m["role"] == "assistant" and "It may not have paused." in str(m["content"])
               for m in done.asked()[0]["messages"])


def test_arguments_a_host_sends_as_an_object_are_taken(turn):
    done = turn("Plan it", object_call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}]),
                say("Planned."))
    (plan,) = done.calls()
    assert (done.status, done.reply) == (200, "Planned.")
    assert done.result_of(plan["id"]).startswith("Plan kept")
    # Sent back as JSON text, as the chat completions format has it.
    assert json.loads(plan["arguments"]) == {"steps": [{"step": "pick a beach", "status": "in_progress"}]}


def test_an_act_with_no_steps_or_a_step_that_is_not_an_object_is_an_argument_error(turn, monkeypatch):
    async def front(home, conversation, ident):
        return places.Place("p1", "page", "Tides", "tab-1")
    monkeypatch.setattr(surface, "_place_of", front)
    done = turn("Click it", call("act", steps=[]), call("act", steps=["click"]), say("I could not."))
    assert [done.result_of(c["id"]) for c in done.calls()] == [
        "Error: invalid arguments: steps must be a list of one or more step objects"] * 2


def test_at_fifty_rounds_one_last_call_answers_with_no_tool(turn):
    done = turn("Plan forever", *[_plan(f"step {n}") for n in range(loop.ROUNDS)], say("Here is where it stands."))
    bodies = done.asked()
    assert len(bodies) == loop.ROUNDS + 1
    last = bodies[-1]
    assert last["tool_choice"] == "none" and last["messages"][-1]["content"] == loop.ANSWER_NOW
    assert done.reply == "Here is where it stands."


def test_out_of_time_the_last_call_goes_without_tools_where_none_is_refused(app, turn, monkeypatch):
    monkeypatch.setattr(lookups, "WITHIN_S", 4.0)
    # The endpoint is known to take no thinking switch, so the refusal is not first tried without one.
    measured(app, quirks=[["thinking", False]])
    refused = fail(400, {"error": {"message": "tool_choice none is not supported"}})
    done = turn("Plan it", refused, say("Nothing was done yet."))
    first, second = done.asked()
    assert first["tool_choice"] == "none" and "tools" not in second and "tool_choice" not in second
    assert done.reply == "Nothing was done yet."


def test_a_service_that_refuses_tool_calls_has_them_written_from_the_same_turn(app, turn):
    measured(app, quirks=[["thinking", False]])
    refused = fail(400, {"error": {"message": "This model does not support tools."}})
    # The round with tools, then the plainest request with a tool, both refused: the same round goes on in writing.
    done = turn("Plan the weekend", refused, refused, _FIRST_ROUNDS["written"], say("Planned it."))
    native, probe, written, after = done.asked()
    assert native["tools"] and probe["tools"] and "tools" not in written and "tools" not in after
    # The plainest request asks as the round did, so its refusal is of the same request.
    assert probe["tool_choice"] == native["tool_choice"] == "auto"
    assert "update_plan" in written["messages"][0]["content"]
    assert [s["tool"] for s in done.trace] == ["plan"] and done.reply.endswith("Planned it.")


def test_the_reviewer_ends_acting_at_three_refusals_in_a_row_or_twenty_in_a_turn():
    lookups = loop.ChatLookups()
    lookups.verdicts = [Verdict("refuse", "no", "review") for _ in range(loop.REFUSALS - 1)]
    assert not lookups.refused()
    lookups.verdicts.append(Verdict("refuse", "no", "review"))
    assert lookups.refused()
    assert loop.ChatLookups().refused() is False
    stopped = loop.ChatLookups()
    stopped.verdicts = [Verdict("refuse", "no", "review", stop=True)]
    assert stopped.refused()


def _long_page(n: int, chars: int = 20_000) -> str:
    # A page of distinct Chinese lines, none repeated, so no line is dropped as the page's chrome.
    lines = ("".join(chr(0x4E00 + (n * 997 + i * 131 + j * 7) % 20000) for j in range(100))
             for i in range(chars // 100))
    body = "".join(f"<p>{line}</p>" for line in lines)
    return f"<html><head><title>{n}</title></head><body>{body}</body></html>"


def _rewrites(bodies: list) -> dict:
    """How many times each result changed after it was first sent."""
    sent: dict = {}
    for body in bodies:
        for message in body["messages"]:
            if message.get("role") == "tool":
                sent.setdefault(message["tool_call_id"], []).append(message["content"])
    return {ident: sum(a != b for a, b in pairwise(seen)) for ident, seen in sent.items()}


@pytest.mark.parametrize("window", [16384, 65536])
def test_ten_long_page_reads_at_once_still_get_an_answer_within_the_window(app, site, turn, window):
    app.model.window = window
    measured(app, context=window)
    pages = [site.put(f"/long{n}", _long_page(n)) for n in range(10)]
    done = turn("读这十个页面", [call("read_page", url=page) for page in pages], say("读完了。"))
    assert done.reply == "读完了。"
    # The stand-in refuses a request past its window: every one fitted, with its answer's room.
    assert all(tokens(b) + b["max_tokens"] <= window for b in done.asked())
    assert all(done.result_of(c["id"]) for c in done.calls())


def test_reads_after_reads_each_result_is_cut_at_most_once_and_the_newest_reads_stay_whole(
        app, site, turn):
    app.model.window = 65536
    measured(app, context=65536)
    # Each page fits one result's room at the endpoint's own count, so it comes whole and is cut once, when later
    # reads need the room.
    pages = [site.put(f"/long{n}", _long_page(n, 10_000)) for n in range(12)]
    # The person names the site: an address on it is theirs to give, round after round.
    done = turn(f"一轮一轮地读 {site.url} 上的页面", *[[call("read_page", url=page) for page in pages[k:k + 3]] for k in range(0, 12, 3)],
                say("读完了。"))
    bodies = done.asked()
    assert done.reply == "读完了。" and all(tokens(b) + b["max_tokens"] <= 65536 for b in bodies)
    rewrites = _rewrites(bodies)
    assert max(rewrites.values()) == 1
    last = [m for m in bodies[-1]["messages"] if m.get("role") == "tool"]
    older = [m["content"] for m in last[:-3] if rewrites[m["tool_call_id"]]]
    assert older and min(len(m["content"]) for m in last[-3:]) > max(map(len, older))


def test_a_message_whose_files_pass_the_window_is_cut_when_it_comes_in_and_answered_with_its_tools(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    logs = [{"kind": "file", "name": f"log{k}.txt", "data": base64.b64encode(" ".join(
        f"line {n} of log {k}" for n in range(470)).encode()).decode()} for k in range(3)]
    done = turn("Where does it fail?", say("That log is long; the error is near the end."), attachments=logs)
    # One call, with the tools, that fits the window with its answer's room: the message keeps its head and tail.
    (body,) = done.asked()
    sent = body["messages"][-1]["content"]
    assert body["tools"] and tokens(body) + body["max_tokens"] <= 16384
    assert "Where does it fail?" in sent and "line 469 of log 2" in sent and "line 235 of log 1" not in sent
    assert done.reply == "That log is long; the error is near the end."


def test_the_pictures_they_attach_reach_the_model_whole(turn):
    shots = []
    for shade in range(4):
        out = io.BytesIO()
        Image.new("L", (8, 8), shade * 60).save(out, "PNG")
        shots.append({"kind": "picture", "data": base64.b64encode(out.getvalue()).decode()})
    done = turn("Which of these four is sharpest?", say("The third."), attachments=shots)
    parts = done.asked()[0]["messages"][-1]["content"]
    assert [p["type"] for p in parts].count("image_url") == 4


def test_two_reads_with_acting_off_ask_once_and_the_yes_carries_the_second_folder(app, turn, tmp_path):
    acting.Modes(app.workspace.desktop).set("off")
    for name, words in (("a", "alpha"), ("b", "beta")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "note.txt").write_text(words, encoding="utf-8")
    done = turn("Read both notes", [call("read_file", path="note.txt", folder=str(tmp_path / "a")),
                                    call("read_file", path="note.txt", folder=str(tmp_path / "b"))], say("Read."))
    first, second = done.calls()
    assert "alpha" in done.result_of(first["id"]) and "beta" in done.result_of(second["id"])
    # One question, for the first folder, which also turned acting on; the second folder is an open place (another
    # drive or the profile), read with no grant.
    shown = [Path(c["card"]["folder"]).name for c in done.cards]
    granted = sorted(Path(f).name for f in Grants(app.workspace.desktop, app.home).folders()
                     if Path(f).parent.resolve() == tmp_path.resolve())
    assert len(shown) == 1 and granted == ["a"]


_STEPS = '[{"step": "pick a beach", "status": "in_progress"}]'
# The same first round three ways: a native call, a call written in a <tool_call> block, and in DeepSeek's markup.
_FIRST_ROUNDS = {
    "native": [{"content": "Let me plan it first."}, _plan("pick a beach")],
    "written": {"content": 'Let me plan it first. <tool_call>{"name": "update_plan", "arguments": {"steps": '
                           + _STEPS + "}}</tool_call>"},
    "deepseek": {"content": 'Let me plan it first.\n<｜DSML｜function_calls>\n<｜DSML｜invoke name="update_plan">'
                            '<｜DSML｜parameter name="steps" string="false">' + _STEPS + "</｜DSML｜parameter>"
                            "</｜DSML｜invoke>\n</｜DSML｜function_calls>"},
}


@pytest.mark.parametrize("how", sorted(_FIRST_ROUNDS))
def test_a_stop_ends_the_turn_with_what_was_said_and_done(app, how):
    done: dict = {}
    first = _FIRST_ROUNDS[how]
    worker = threading.Thread(target=lambda: done.update(result=run_turn(app, "Plan the weekend", first, hang())),
                              daemon=True)
    worker.start()
    doing = app.workspace.desktop / "chat-doing.json"
    _asked(app, 2)
    seen = json.loads(doing.read_text(encoding="utf-8"))
    assert [(e["mark"], e["status"]) for e in seen["entries"]] == [("computer", "ok")]
    assert app.post("/api/chat/stop", {"why": "stopped"}).json() == {"stopped": True}
    worker.join(30)
    result = done["result"]
    assert result.reply == "Let me plan it first.\n\n" + i18n.t("loop.stoppedDone", "en")
    assert [s["tool"] for s in result.trace] == ["plan"]


def _asked(app, count: int) -> None:
    until(lambda: len(app.model.asked()) >= count, 10, 0.05, f"{count} model requests")


def test_a_turn_the_page_gave_up_waiting_on_says_so_and_not_that_they_stopped_it(app):
    done: dict = {}
    worker = threading.Thread(target=lambda: done.update(
        result=run_turn(app, "Plan the weekend", _FIRST_ROUNDS["native"], hang())), daemon=True)
    worker.start()
    _asked(app, 2)
    assert app.post("/api/chat/stop", {"why": "timeout"}).json() == {"stopped": True}
    worker.join(30)
    result = done["result"]
    assert result.reply == "Let me plan it first.\n\n" + i18n.t("chat.timedOutDone", "en")
    assert [s["tool"] for s in result.trace] == ["plan"]


def test_their_stop_ends_the_turn_at_once(app):
    worker = threading.Thread(target=lambda: run_turn(app, "Plan the weekend", hang()), daemon=True)
    worker.start()
    _asked(app, 1)
    began = time.monotonic()
    assert app.post("/api/chat/stop", {"why": "stopped"}).json() == {"stopped": True}
    worker.join(30)
    assert not worker.is_alive() and time.monotonic() - began < 2


def test_a_stop_pressed_before_the_reply_can_be_stopped_is_asked_again(app, monkeypatch):
    # The window between a message arriving and its model call beginning: the first ask finds nothing to cancel.
    real, asks = character.Character.stop, []

    def early(self, conversation):
        asks.append(conversation)
        return real(self, conversation) if len(asks) > 1 else False

    monkeypatch.setattr(character.Character, "stop", early)
    worker = threading.Thread(target=lambda: run_turn(app, "Plan the weekend", hang()), daemon=True)
    worker.start()
    _asked(app, 1)
    assert app.post("/api/chat/stop", {"why": "stopped"}).json() == {"stopped": True}
    worker.join(30)
    assert len(asks) == 2 and not worker.is_alive()
    assert app.get("/api/chat/doing").json()["busy"] is False


def test_closing_the_app_with_a_reply_under_way_ends_within_the_stop_time(app):
    # Nothing answers the model, so the request under way never ends by itself: the server stops waiting at STOP_S.
    app.model.script(hang())

    def send() -> None:
        with contextlib.suppress(httpx.HTTPError):
            app.post("/api/chat", {"text": "Plan the weekend", "chat": "main", "attachments": []})

    threading.Thread(target=send, daemon=True).start()
    _asked(app, 1)
    began = time.monotonic()
    app.close()
    assert welcome.STOP_S <= time.monotonic() - began < welcome.STOP_S + 10
    # Nothing was wrong with the model: the message says the app closed on it.
    (said,) = app.workspace.main_chat.history
    assert said["failed"] == "interrupted"


def test_a_stop_that_arrives_before_its_message_waits_for_the_reply_and_stops_it(app):
    # On a slow computer the page's stop can be handled before the message it was pressed for has been taken in.
    stopped: dict = {}
    press = threading.Thread(target=lambda: stopped.update(app.post("/api/chat/stop", {"why": "stopped"}).json()),
                             daemon=True)
    press.start()
    time.sleep(0.5)
    worker = threading.Thread(target=lambda: run_turn(app, "Plan the weekend", hang()), daemon=True)
    worker.start()
    press.join(30)
    worker.join(30)
    assert stopped == {"stopped": True} and not worker.is_alive()
    assert app.get("/api/chat/doing").json()["busy"] is False


@pytest.mark.parametrize("arguments,error", [
    ('{"url": "x"', "Error: invalid arguments: not valid JSON"),
    ("[1]", "Error: invalid arguments: expected an object"),
    ('{"sort": "colour"}', "Error: invalid arguments: sort must be one of name, size, date"),
])
def test_arguments_are_checked_against_the_tools_parameters(arguments, error):
    schema = {"type": "object", "properties": {"url": {"type": "string"},
                                               "sort": {"type": "string", "enum": ["name", "size", "date"]}}}
    assert loop.invalid(arguments, schema) == ({}, error)


def test_a_nested_object_or_list_sent_as_json_text_is_taken_as_it():
    schema = {"type": "object", "properties": {"arguments": {"type": "object"}, "paths": {"type": "array"}}}
    sent = json.dumps({"arguments": json.dumps({"q": "tide"}), "paths": json.dumps(["a.txt"])})
    assert loop.invalid(sent, schema) == ({"arguments": {"q": "tide"}, "paths": ["a.txt"]}, "")
    assert loop.invalid(json.dumps({"arguments": "tide"}), schema) == (
        {}, "Error: invalid arguments: arguments must be an object")


def test_a_step_that_says_how_long_it_has_run_is_written_with_that_time(tmp_path):
    record = tmp_path / "chat-doing.json"
    lookups = loop.ChatLookups(record, "c1")
    lookups.doing("shell", "Listing the files in Kim")
    assert "seconds" not in json.loads(record.read_text(encoding="utf-8"))
    lookups.doing("shell", "Listing the files in Kim", seconds=24, last="notes.txt")
    seen = json.loads(record.read_text(encoding="utf-8"))
    assert (seen["tool"], seen["what"], seen["seconds"], seen["last"]) == (
        "shell", "Listing the files in Kim", 24, "notes.txt")
    # The words stay the step's own: the time is not written into them.
    assert lookups.trace == []


def test_each_call_of_a_turn_is_in_the_apps_log_by_name_and_outcome_without_its_content(turn, caplog):
    caplog.set_level("INFO", logger="agent")
    turn("Plan the weekend, then read the note", _plan("pick a secret beach"), call("no_such_tool"), say("Done."))
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[Agent] call ")]
    assert [line.rsplit(" (", 1)[0] for line in said] == ["[Agent] call update_plan -> ok",
                                                          "[Agent] call (unknown) -> error"]
    assert "secret" not in caplog.text and "no_such_tool" not in caplog.text
