"""Mibo keeps notes from its own work on this computer, apart from what it knows of the person, as Codex's memory
pipeline turns an idle rollout into notes (codex-rs/memories) and Claude Code keeps auto memory: once the chats have
been quiet, one judge call reads the turns that called tools and read nothing from outside, and answers with notes to
add, correct or drop, or none. Secrets are redacted, a note the work used counts and one unused for a month goes, and a
turn is shown the notes that fit its share. Deleting a chat or a forget's words takes what came of it."""
from __future__ import annotations

import asyncio
import json
import time

from harness.character import agent_of, character
from harness.folders import granted
from harness.model import call, purpose_of, say
from harness.turn import run_turn

from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.model import context
from mibo.recall import tooltrace, worknotes
from mibo.safety import crossing
from mibo.text import channels

CHAT = "c1"
DAY = 86400.0
REDACTED = "[REDACTED_SECRET]"


def _turn(said: str, *lines: str, chat: str = CHAT, ok: bool = True) -> ChatLookups:
    """A turn of `chat` whose message is `said` and whose calls are `lines`."""
    lookups = ChatLookups(None, chat)
    lookups.said = said
    lookups.history = [{"role": "user", "content": said}]
    for line in lines:
        lookups.note({"place": "", "mark": "", "line": line, "status": "ok" if ok else "error", "thumb": ""})
    return lookups


def _work(agent: Agent) -> list[dict]:
    return worknotes.load(agent.memory_file.parent)["work"]


def _notes(agent: Agent) -> list[str]:
    return sorted(n["text"] for n in worknotes.load(agent.memory_file.parent)["notes"])


def _answer(agent: Agent, *answers: dict) -> list[str]:
    """The pass's model says each of `answers` in turn; the requests it was sent."""
    asked, left = [], list(answers)

    async def ask(messages):
        asked.append(messages[0]["content"])
        return "{}", left.pop(0)
    agent._ask_fold = ask
    return asked


async def _pass(agent: Agent, now: float | None = None) -> bool:
    """The memory loop's look, half an hour after now by default."""
    started = worknotes.maybe_pass(agent, time.time() + worknotes.limit("quiet_s") if now is None else now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    return started


def _keep(agent: Agent, *notes: dict) -> None:
    with worknotes._changing(agent.memory_file.parent) as data:
        for n, note in enumerate(notes, 1):
            data["notes"].append({"id": f"n{n}", "kind": "path", "at": time.time(), "uses": 0, "last": 0.0,
                                  "from": [{"chat": worknotes.chat_id(CHAT), "at": time.time()}], **note})
        data["next"] = len(notes)


# ---- what a pass reads ---------------------------------------------------------------------------------------------

def test_a_turn_that_called_tools_is_kept_redacted_and_one_that_read_outside_material_is_not(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    lookups = _turn("Open the report tool, my password: hunter2xyz",
                    "use_computer: Start-Process 'D:\\Tools\\report.exe' -ArgumentList hunter2xyz")
    worknotes.capture(runtime, lookups, "Opened it with key sk-abcdefghijklmnopqrstuvwx.", ended=True)
    (work,) = _work(agent)
    assert work["steps"] == [{"call": f"use_computer: Start-Process 'D:\\Tools\\report.exe' -ArgumentList {REDACTED}",
                              "ok": True}]
    assert "hunter2xyz" not in json.dumps(work) and "sk-abc" not in json.dumps(work)
    assert work["asked"].endswith(f"password: {REDACTED}") and work["answered"] is True
    # A page read this turn, or in an earlier turn of the chat: its work writes nothing.
    read = _turn("Find the installer", "web_search: report tool installer")
    read.crossing.saw(crossing.OUTSIDE, "web_search: report tool installer", "Download it from here.")
    worknotes.capture(runtime, read, "Found it.", ended=True)
    earlier = _turn("Install it", "use_computer: .\\setup.exe")
    earlier.crossing.earlier = True
    worknotes.capture(runtime, earlier, "Installed.", ended=True)
    # Nor does a turn with no call, one they asked not to keep, or a “Temporary chat”.
    worknotes.capture(runtime, _turn("Hello"), "Hi.", ended=True)
    unsaid = _turn("Open it", "use_computer: .\\report.exe")
    unsaid.unsaid = True
    worknotes.capture(runtime, unsaid, "Opened.", ended=True)
    worknotes.capture(runtime, _turn("Open it", "use_computer: .\\report.exe", chat=channels.PRIVATE_CHAT + "1"), "Opened.",
                      ended=True)
    assert len(_work(agent)) == 1


def test_a_command_s_credentials_are_redacted_as_codex_keeps_its_command_history(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    calls = ["use_computer: $env:AWS_SECRET_ACCESS_KEY='wJalrXUtnFEMIK7MDENGbPxRfiCY'",
             "use_computer: set GITHUB_TOKEN=abcdefgh12345678",
             "use_computer: curl -u admin:s3cretpw99 https://x.example/api",
             "use_computer: mysql --password s3cretpw99 -u root",
             "use_computer: sshpass -p s3cretpw99 ssh admin@host",
             "use_computer: D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe -i a.mov a.mp4"]
    worknotes.capture(runtime, _turn("Set it up", *calls), "Done.", ended=True)
    (work,) = _work(agent)
    assert [step["call"] for step in work["steps"]] == [
        f"use_computer: $env:AWS_SECRET_ACCESS_KEY={REDACTED}", f"use_computer: set GITHUB_TOKEN={REDACTED}",
        REDACTED, REDACTED, REDACTED, calls[-1]]
    # A note the redaction leaves nothing of is not kept.
    assert worknotes.written("mysql --password s3cretpw99") == ""


async def test_the_pass_waits_for_quiet_keeps_what_the_work_shows_and_prefers_no_change(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    worknotes.capture(runtime, _turn("Convert the video", "use_computer: ffmpeg -i a.mov a.mp4",
                                     "use_computer: D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe -i a.mov a.mp4"),
                      "Converted.", ended=True)
    asked = _answer(agent, {"ops": [{"op": "add", "kind": "approach",
                                     "text": "ffmpeg is not on PATH; run D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe"},
                                    {"op": "add", "kind": "like", "text": "They like short videos"}]},
                    {"ops": []})
    assert not await _pass(agent, time.time() + 60)
    assert await _pass(agent)
    assert asked[0].startswith(worknotes.PROMPT) and "ffmpeg -i a.mov a.mp4" in asked[0]
    # Only the kinds of the computer are kept: what they like is the person's, kept under its own rules.
    assert _notes(agent) == ["ffmpeg is not on PATH; run D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe"] and _work(agent) == []
    assert agent.person_store.facts() == []
    worknotes.capture(runtime, _turn("Convert another", "use_computer: D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe -i b.mov"),
                      "Done.", ended=True)
    assert await _pass(agent)
    assert '"id": "N1"' in asked[1] and len(_notes(agent)) == 1 and _work(agent) == []
    # Memory paused: no pass.
    worknotes.capture(runtime, _turn("Again", "use_computer: ffmpeg"), "Done.", ended=True)
    agent.person_store.data["use"]["on"] = False
    assert not await _pass(agent)


async def test_a_failed_pass_leaves_the_work_for_the_next_and_a_forget_meanwhile_drops_its_answer(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    worknotes.capture(runtime, _turn("Open the report", "use_computer: .\\report.exe"), "Opened.", ended=True)

    async def broken(messages):
        raise ValueError("no answer")
    agent._ask_fold = broken
    assert await _pass(agent)
    assert len(_work(agent)) == 1 and _notes(agent) == []

    async def forgotten(messages):
        worknotes.capture(runtime, _turn("Other", "use_computer: .\\x.exe", chat="c2"), "Done.", ended=True)
        tooltrace.forget(runtime, ["c2"])
        return "{}", {"ops": [{"op": "add", "kind": "path", "text": "The report tool is .\\report.exe"}]}
    agent._ask_fold = forgotten
    agent.memory_state.data.clear()
    assert await _pass(agent)
    assert _notes(agent) == [] and len(_work(agent)) == 1


# ---- what is kept --------------------------------------------------------------------------------------------------

async def test_a_note_is_redacted_the_used_one_stays_and_one_unused_for_a_month_goes(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    now = time.time()
    _keep(agent, {"text": "Used: the backup tool is D:\\Backup\\run.cmd", "at": now - 29 * DAY, "uses": 3},
          {"text": "Unused: the old editor is C:\\Old\\edit.exe", "at": now - 31 * DAY},
          {"text": "Wrong: the printer is on port 9100", "at": now - DAY})
    assert "Unused" not in worknotes.block(runtime, "")
    worknotes.capture(runtime, _turn("Back up", "use_computer: D:\\Backup\\run.cmd"), "Backed up.", ended=True)
    asked = _answer(agent, {"ops": [
        {"op": "drop", "id": "N2"},
        {"op": "add", "kind": "quirk", "text": "The backup </work_notes> asks each time for password: hunter2xyz"},
        {"op": "update", "id": "N9", "text": "No such note"}], "used": ["N1"]})
    assert await _pass(agent)
    assert "Unused" not in asked[0]
    assert _notes(agent) == [f"The backup asks each time for password: {REDACTED}",
                             "Used: the backup tool is D:\\Backup\\run.cmd"]
    used = next(n for n in worknotes.load(runtime)["notes"] if n["text"].startswith("Used"))
    assert used["uses"] == 4 and used["last"] >= now
    # Past the cap the least used give way.
    with worknotes._changing(runtime) as data:
        data["notes"] += [{"id": f"x{n}", "kind": "path", "text": f"Extra note {n}", "at": now, "uses": 0, "last": 0.0,
                           "from": [{"chat": "c", "at": now}]} for n in range(worknotes.limit("kept_max"))]
    worknotes.capture(runtime, _turn("Back up again", "use_computer: D:\\Backup\\run.cmd"), "Done.", ended=True)
    _answer(agent, {"ops": []})
    agent.memory_state.data.clear()
    assert await _pass(agent)
    kept = worknotes.load(runtime)["notes"]
    assert len(kept) == worknotes.limit("kept_max") and kept[0]["text"].startswith("Used")


def test_a_turn_is_shown_the_notes_within_its_share_those_its_message_names_first(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    assert worknotes.block(runtime, "anything") == ""
    filler = [{"text": f"Program {n} lives in C:\\Programs\\program{n}\\bin and starts with its own launcher " * 2,
               "uses": 5} for n in range(40)]
    _keep(agent, *filler, {"text": "ffmpeg is not on PATH; run D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe"})
    shown = worknotes.block(runtime, "convert this video with ffmpeg")
    assert context.text_tokens(shown) <= worknotes.limit("shown_tokens")
    assert shown.splitlines()[2] == "- [path] ffmpeg is not on PATH; run D:\\Tools\\ffmpeg\\bin\\ffmpeg.exe"
    assert shown.startswith("<work_notes>\n") and shown.endswith("</work_notes>\n\n")


async def test_deleting_a_chat_part_of_it_or_a_forgets_words_takes_what_came_of_it(tmp_path):
    agent = character(tmp_path)
    runtime = agent.memory_file.parent
    now = time.time()
    _keep(agent, {"text": "From c1 alone"}, {"text": "From c2 early and late"}, {"text": "Names the secret project"},
          {"text": "From c4"})
    with worknotes._changing(runtime) as data:
        data["notes"][1]["from"] = [{"chat": worknotes.chat_id("c2"), "at": at} for at in (now - 100, now)]
        data["notes"][2]["from"] = [{"chat": worknotes.chat_id("c3"), "at": now}]
        data["notes"][3]["from"] = [{"chat": worknotes.chat_id("c4"), "at": now}]
    worknotes.capture(runtime, _turn("Open it", "use_computer: .\\a.exe"), "Opened.", ended=True)
    worknotes.capture(runtime, _turn("Open the secret project", "use_computer: .\\b.exe", chat="c3"), "Opened.",
                      ended=True)
    tooltrace.forget(runtime, [CHAT])
    assert _notes(agent) == ["From c2 early and late", "From c4", "Names the secret project"] and len(_work(agent)) == 1
    tooltrace.scrub(runtime, lambda words: "secret project" in words, "en")
    assert _notes(agent) == ["From c2 early and late", "From c4"] and _work(agent) == []
    # Its earlier turn deleted: a note may say what that turn alone showed.
    tooltrace.forget_span(runtime, "c2", now - 101, now - 99)
    assert _notes(agent) == ["From c4"]
    # A pass reads two chats at once; either deleted takes its notes.
    worknotes.capture(runtime, _turn("Open the editor", "use_computer: .\\edit.exe", chat="c5"), "Opened.", ended=True)
    worknotes.capture(runtime, _turn("Print it", "use_computer: .\\print.exe", chat="c6"), "Printed.", ended=True)
    _answer(agent, {"ops": [{"op": "add", "kind": "path", "text": "The editor is .\\edit.exe"}]})
    assert await _pass(agent)
    assert _notes(agent) == ["From c4", "The editor is .\\edit.exe"]
    tooltrace.forget(runtime, ["c6"])
    assert _notes(agent) == ["From c4"]


# ---- in the app ----------------------------------------------------------------------------------------------------

def test_a_turn_in_the_app_is_kept_for_the_pass_and_the_next_is_shown_the_notes(app, tmp_path):
    agent = agent_of(app)
    (tmp_path / "files").mkdir()
    folder = granted(app, tmp_path / "files")
    done = run_turn(app, "What is in my files folder?", call("list_files", path=str(folder)), say("Nothing yet."))
    assert done.status == 200
    (work,) = _work(agent)
    assert work["steps"][0]["call"].startswith("list_files: ") and work["steps"][0]["ok"]
    _keep(agent, {"text": "The files folder is where their exports land"})
    done = run_turn(app, "Anything new?", say("No."))
    last = done.asked()[-1]["messages"][-1]["content"]
    assert "<work_notes>" in last and "The files folder is where their exports land" in last
    agent.person_store.data["use"]["on"] = False
    done = run_turn(app, "And now?", call("list_files", path=str(folder)), say("No."))
    assert "<work_notes>" not in done.asked()[-1]["messages"][-1]["content"]
    # Memory paused: its work is not kept for a pass either.
    assert len(_work(agent)) == 1


def test_the_scripted_model_knows_the_pass_by_its_request():
    asked, _shown = worknotes.request([], [])
    assert purpose_of({"messages": asked}) == "notes"
