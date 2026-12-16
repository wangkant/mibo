"""The developers' record of a turn's tool calls (recall/tooltrace.py) is a file on this computer alone: never on the reply,
in the page's copy or any chat API, with no arguments, results or secrets in it; none for a “Temporary chat”; a
deleted chat takes its records, a forget its words, a backup leaves it out and a reset takes it; it rolls over at
its size. tools/tool_trace.py prints from it the turns where the model struggled."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.model import call, say, think

from mibo.engine.loop import ChatLookups
from mibo.engine.pagechat import PageChat
from mibo.panels import desk
from mibo.recall import tooltrace
from mibo.shell.grants import Grants
from mibo.store import db

TOOL = Path(__file__).resolve().parents[3] / "tools" / "tool_trace.py"
PASSWORD = "Qx7mibo2291"
PET = "Sesame"


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    (place / "old.txt").write_text("old\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place)) == ""
    return place


def _kept(runtime: Path) -> str:
    return "".join(file.read_text(encoding="utf-8") for file in tooltrace.files(runtime))


def _records(app) -> list[dict]:
    return [json.loads(line) for line in _kept(app.home / "runtime").splitlines()]


def _calls(record: dict) -> list[dict]:
    return [one for entry in record["rounds"] for one in entry["calls"]]


def test_a_turns_calls_go_to_the_local_record_alone(app, turn, folder):
    invalid = call("subagent", name="private-marker")
    done = turn("Check the folder.", [think("First check."), invalid], [think("Try a different call."), invalid],
                [think("Hand it over."), call("subagent", name="Reviewer", task="List the folder.")],
                call("list_files", folder=str(folder)), say("private report"), say("Done."))
    (record,) = _records(app)
    calls = _calls(record)
    assert [(c["tool"], c["state"], c["attempt"]) for c in calls] == [
        ("subagent", "invalid", 1), ("subagent", "invalid", 2), ("subagent", "returned", 1),
        ("list_files", "returned", 1)]
    assert calls[0]["field"] == "task" and calls[3]["helper"] == 1 and "helper" not in calls[2]
    assert all(isinstance(c["ms"], int) for c in calls)
    assert [entry.get("reasoning") for entry in record["rounds"]] == [
        "First check.", "Try a different call.", "Hand it over.", None]
    assert (record["outcome"], record["model"]) == ("detour", "scripted")
    assert record["chat"] == tooltrace.chat_id(app.workspace._main.conversation)
    # The calls' arguments and results are not in it, the helper's name included.
    kept = _kept(app.home / "runtime")
    assert "private" not in kept and str(folder.name) not in kept and "Reviewer" not in kept
    # Nothing of it is on the reply, in the page's copy or in what the chat's API returns.
    stored = [body for (body,) in app.workspace.db.read("SELECT body FROM page_messages")]
    for said in (json.dumps(done.entries), app.get("/api/chat/history").text, *stored):
        assert '"attempt"' not in said and '"rounds"' not in said and '"diagnostics"' not in said


def test_a_call_not_run_after_a_failure_leaves_the_turn_unresolved(app, turn):
    turn("Check.", [call("subagent", name="Missing"), call("subagent", name="Next", task="Check.")], say("Stopped."))
    (record,) = _records(app)
    assert [c["state"] for c in _calls(record)] == ["invalid", "skipped"] and record["outcome"] == "unresolved"


def test_a_turn_whose_calls_return_is_finished_and_a_turn_without_calls_leaves_nothing(app, turn, folder):
    turn("Hello.", say("Hello."))
    assert not tooltrace.files(app.home / "runtime")
    turn("What is in the folder?", call("list_files", folder=str(folder)), say("old.txt."))
    (record,) = _records(app)
    assert record["outcome"] == "finished" and record["rounds"] == [{"calls": [_calls(record)[0]]}]


def test_the_reasoning_kept_is_masked_as_the_page_masks_it(app, turn, folder):
    turn(f"My password is {PASSWORD}; what is in the folder?",
         [think(f"They gave {PASSWORD}. I will list the folder."), call("list_files", folder=str(folder))],
         say("old.txt."))
    (record,) = _records(app)
    assert PASSWORD not in _kept(app.home / "runtime")
    assert record["rounds"][0]["reasoning"] == "They gave ****. I will list the folder."


def test_a_temporary_chat_leaves_no_record(app, turn):
    ident = app.post("/api/chats", {"private": True}).json()["id"]
    turn("Check.", call("subagent", name="Missing"), say("Stopped."), conversation=ident)
    assert not tooltrace.files(app.home / "runtime")


def test_deleting_a_chat_takes_its_records_and_leaves_the_others(app, turn, folder):
    turn("In the main chat.", call("list_files", folder=str(folder)), say("Done."))
    ident = app.post("/api/chats").json()["id"]
    turn("In another chat.", call("list_files", folder=str(folder)), say("Done."), conversation=ident)
    assert len(_records(app)) == 2
    assert app.post("/api/chats/delete", {"id": ident}).status_code == 200
    assert [r["chat"] for r in _records(app)] == [tooltrace.chat_id(app.workspace._main.conversation)]


def test_a_forget_takes_its_words_out_of_the_reasoning_kept(app, turn, folder):
    turn(f"My cat is called {PET}. What is in the folder?",
         [think(f"They told me: my cat is called {PET}. Look at the folder."), call("list_files", folder=str(folder))],
         say("old.txt."))
    turn(f"Remember: my cat is called {PET}", call("memory", action="add", words=f"My cat is called {PET}",
                                                  kind="life", quote=f"my cat is called {PET}"), say("Remembered."))
    kept = next(item for item in app.get("/api/person").json()["facts"] if PET in item["text"])
    assert app.post("/api/person/forget_chats", {"id": kept["id"]}).status_code == 200
    assert PET not in _kept(app.home / "runtime")
    assert _records(app)[0]["rounds"][0]["reasoning"].endswith("Look at the folder.")


def _lookups(reasoning: str) -> SimpleNamespace:
    return SimpleNamespace(rounds=[{"reasoning": reasoning, "calls": [
        {"tool": "read_file", "state": "returned", "attempt": 1, "ms": 3}]}], said="", history=None, unsaid=False,
        cut_short=False)


def test_the_record_rolls_over_at_its_size_and_keeps_two_older_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tooltrace, "MAX_BYTES", 700)
    for n in range(12):
        tooltrace.write(tmp_path, "c1", _lookups(f"{n:02d} " + "x" * 200), "m", True)
    assert sorted(p.name for p in (tmp_path / "desktop").iterdir()) == sorted(tooltrace.NAMES)
    assert all(file.stat().st_size < 700 for file in tooltrace.files(tmp_path))
    # The latest turn is in the current file, the oldest kept in the last one.
    assert json.loads(tooltrace.path(tmp_path).read_text(encoding="utf-8").splitlines()[-1])["rounds"][0][
        "reasoning"].startswith("11 ")


def test_a_secret_an_earlier_message_named_is_masked_in_later_reasoning(tmp_path):
    # A turn that did not finish leaves their words unmasked in what the next turn reads.
    lookups = _lookups(f"Sign in with {PASSWORD} again.")
    lookups.said, lookups.history = "Try the router again.", [
        {"role": "user", "content": f"The router password is {PASSWORD}"}, {"role": "assistant", "content": "Stopped."},
        {"role": "user", "content": "Try the router again."}]
    tooltrace.write(tmp_path, "c1", lookups, "m", True)
    kept = tooltrace.path(tmp_path).read_text(encoding="utf-8")
    assert PASSWORD not in kept and "Sign in with **** again." in kept


def test_a_line_cut_short_by_a_crash_stops_neither_a_delete_nor_a_read(tmp_path):
    tooltrace.write(tmp_path, "c1", _lookups("one"), "m", True)
    with tooltrace.path(tmp_path).open("a", encoding="utf-8") as file:
        file.write('{"at": "2026-12-10T00:00:00+00:00", "chat": "')
    # The next line joins the cut one, and goes with it.
    tooltrace.write(tmp_path, "c2", _lookups("two"), "m", True)
    tooltrace.write(tmp_path, "c3", _lookups("three"), "m", True)
    assert [r["chat"] for r in tooltrace.read(tooltrace.path(tmp_path))] == [tooltrace.chat_id(c) for c in ("c1", "c3")]
    tooltrace.forget(tmp_path, ["c1"])
    assert [json.loads(line)["chat"] for line in tooltrace.path(tmp_path).read_text(encoding="utf-8").splitlines()] == [
        tooltrace.chat_id("c3")]


def test_a_backup_leaves_the_record_out_and_a_reset_takes_it(tmp_path):
    for name in tooltrace.NAMES:
        assert desk._left_out(f"runtime/desktop/{name}"), name
    home = tmp_path / "home"
    for n in range(3):
        tooltrace.write(home / "runtime", "c1", _lookups(str(n)), "m", True)
    assert tooltrace.files(home / "runtime")
    desk._reset(home)
    assert not tooltrace.files(home / "runtime")


def test_records_an_earlier_build_kept_on_replies_leave_the_chat(tmp_path):
    store = db.at(tmp_path)
    with store.write() as conn:
        conn.execute("INSERT INTO page_chats VALUES (?,?,?,?,?)", ("main", "c1", "", "", 1))
        conn.execute("INSERT INTO page_messages(chat, seq, body) VALUES (?,?,?)", ("main", 1, json.dumps(
            {"role": "assistant", "text": "Done.", "seq": 1, "diagnostics": [{"tool": "read_file"}]})))
    chat = PageChat(store, "main", ("c1", "", "", 1), [(1, store.read("SELECT body FROM page_messages")[0][0])])
    assert chat.history == [{"role": "assistant", "text": "Done.", "seq": 1}]
    assert "diagnostics" not in store.read("SELECT body FROM page_messages")[0][0]


def _script():
    spec = importlib.util.spec_from_file_location("tool_trace", TOOL)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_a_failure_is_followed_by_the_same_helpers_next_batch(tmp_path):
    main = ChatLookups(None, "main")
    first = main.helper("private name", reads_only=True)
    second = main.helper("private name", reads_only=True)

    def batch(run, *events):
        tooltrace.open_round(run, [{"id": n} for n in range(len(events))])
        for n, (tool, state) in enumerate(events):
            run.events[n].update(tool=tool, state=state)

    batch(main, ("read_page", "timeout"), ("subagent", "returned"))
    batch(first, ("list_files", "error"))
    batch(second, ("read_file", "returned"))
    batch(main, ("web_search", "returned"), ("look", "returned"))
    batch(first, ("find_files", "returned"))
    tooltrace.write(tmp_path, "main", main, "m", True)
    (record,) = tooltrace.read(tooltrace.path(tmp_path))
    assert "private name" not in _kept(tmp_path)
    assert [c.get("helper") for c in _calls(record)] == [None, None, 1, 2, None, None, 1]
    assert [line.strip() for line in _script().turn_lines(record) if line.strip().startswith("then ")] == [
        "then web_search  returned | look  returned", "then find_files  returned  by helper 1"]


@pytest.mark.parametrize("limit", [1, 2])
def test_a_record_cut_in_or_between_rounds_never_claims_a_success(tmp_path, monkeypatch, limit):
    monkeypatch.setattr(tooltrace, "CALLS_MAX", limit)
    main = ChatLookups(None, "main")
    tooltrace.open_round(main, [{"id": "a"}, {"id": "b"}])
    for event in main.events.values():
        event.update(tool="read_file", state="returned")
    tooltrace.open_round(main.helper("private", reads_only=True), [{"id": "c"}])
    tooltrace.open_round(main, [{"id": "d"}])
    assert not main.events and len(main.rounds) == 1
    tooltrace.write(tmp_path, "main", main, "m", True)
    (record,) = tooltrace.read(tooltrace.path(tmp_path))
    assert record["outcome"] == "partial" and len(_calls(record)) == limit
    assert "later calls omitted" in _script().turn_lines(record)[-1]


def test_line_separators_in_a_summary_survive_a_rewrite_and_a_stop_is_unresolved(tmp_path):
    words = "Check\u2028the facts\u2029first."
    tooltrace.write(tmp_path, "main", _lookups(words), "m", True, stopped=True)
    tooltrace.write(tmp_path, "other", _lookups("gone"), "m", True)
    tooltrace.forget(tmp_path, ["other"])
    (record,) = tooltrace.read(tooltrace.path(tmp_path))
    assert record["outcome"] == "unresolved" and record["rounds"][0]["reasoning"] == words


def test_the_developers_script_shows_where_the_model_struggled_and_where_it_went_next(tmp_path, capsys):
    script = _script()
    runtime = tmp_path / "home" / "runtime"
    smooth = _lookups("fine")
    rough = SimpleNamespace(rounds=[
        {"reasoning": "Try it.", "calls": [{"tool": "read_page", "state": "timeout", "attempt": 1, "ms": 40000}]},
        {"reasoning": "Search instead.", "calls": [{"tool": "web_search", "state": "returned", "attempt": 1, "ms": 900}]}],
        said="", history=None, unsaid=False, cut_short=False)
    tooltrace.write(runtime, "c1", smooth, "m", True)
    tooltrace.write(runtime, "c1", rough, "m", True)
    assert script.main([str(tmp_path / "home")]) == 0
    out = capsys.readouterr().out
    assert out.count("chat ") == 1 and "detour" in out and '"Search instead."' in out
    assert "! read_page  timeout  40000 ms" in out and "then web_search  returned  900 ms" in out
    assert "answered after 1 failed or repeated call" in out
    assert "2 turns: 1 finished, 1 detour, 0 unresolved" in out and "failed or repeated: read_page 1" in out


def test_the_developers_script_counts_what_each_guardrail_and_the_reviewer_did_by_set_and_model(tmp_path, capsys):
    script = _script()
    runtime = tmp_path / "home" / "runtime"

    def turn(*calls):
        return SimpleNamespace(rounds=[{"reasoning": "", "calls": [
            {"tool": "act", "state": "returned", "attempt": 1, "ms": 5, **call} for call in calls]}],
            said="", history=None, unsaid=False, cut_short=False)
    asked = {"guards": [{"id": "mind.unnamed_outside", "did": "asked"}], "answer": "yes"}
    tooltrace.write(runtime, "c1", turn(asked, asked), "old", True, turn="t1", sets={"full"}, reviewer="old")
    noted = {"guards": [{"id": "mind.unnamed_outside", "did": "noted"}], "review": "go"}
    tooltrace.write(runtime, "c1", turn(noted), "strong", True, turn="t2", sets={"lean"}, reviewer="strong")
    tooltrace.undone(runtime, "t2")
    assert script.main([str(tmp_path / "home")]) == 0
    out = capsys.readouterr().out
    assert "mind.unnamed_outside  full  old: 2 asked, 2 yes" in out
    assert "mind.unnamed_outside  lean  strong: 1 noted" in out
    assert "review  lean  strong: 1 go, 1 passed, then undone or stopped" in out
