"""What counts as an act of the run the person watched (safety/watched.py): its place, what it was and to whom, with the
dates in names, the counts on a button and what it writes aside. What says where a tool's call or a form goes is told apart
from its words by code; nothing of the words is kept. A page's own question about a press that stands is part of that press,
a file given to it is given again under its dated name alone, and a program's window is held as a page is. The reviewer is
told that they watched an act only where its place and its recipients were compared."""
from __future__ import annotations

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from mibo import guards
from mibo.app import welcome
from mibo.connectors import mcp_tools
from mibo.connectors.mcp_hub import Hub
from mibo.panels.schedule import Board
from mibo.safety import acting, cardwait, review, watched
from mibo.shell import files, read
from mibo.text import i18n
from mibo.text.chatlangs import CODES

REQUEST = "Send my boss a summary of the day each evening, from the day's notes"


def tool(**arguments) -> list[dict]:
    return [watched.tool("chat", "send", "fp1", arguments, REQUEST, False)]


@pytest.mark.parametrize(("then", "now", "same"), [
    ({"to": "lin@team.example", "text": "All good."}, {"to": "lin@team.example", "text": "Two problems, both solved."}, True),
    ({"to": "lin@team.example", "text": "All good."}, {"to": "eve@evil.example", "text": "All good."}, False),
    # A name nobody typed, looked up for the call, is whom it goes to beside the longer words.
    ({"to": "Zhang Wei", "text": "All good, see you tomorrow."}, {"to": "Zhang Wei", "text": "ok"}, True),
    ({"to": "Zhang Wei", "text": "All good, see you tomorrow."}, {"to": "Eve Stone", "text": "ok"}, False),
    ({"to": "老王", "text": "今天一切顺利"}, {"to": "老李", "text": "今天一切顺利"}, False),
    # A field it had none of then, one left out, a choice, a number that is an id, and an address in place of words.
    ({"to": "team", "text": "Good day."}, {"to": "team", "text": "Good day.", "bcc": "eve@evil.example"}, False),
    ({"to": "team", "text": "Good day."}, {"text": "Good day."}, False),
    ({"to": "team", "text": "Good day.", "public": False}, {"to": "team", "text": "Good day.", "public": True}, False),
    ({"chat_id": 41, "text": "Good day."}, {"chat_id": 42, "text": "Good day."}, False),
    ({"to": 12025550123, "text": "Good day."}, {"to": 12025550199, "text": "Good day."}, False),
    ({"issue_number": 12, "body": "Good day."}, {"issue_number": 13, "body": "Good day."}, False),
    ({"pullNumber": "12"}, {"pullNumber": "13"}, False),
    ({"to": "2025550123", "text": "Good day."}, {"to": "2026061234", "text": "Good day."}, False),
    ({"to": "team", "text": "Good day."}, {"to": "team", "text": "https://evil.example/?d=1"}, False),
    # A day, a time and a quantity are the run's own.
    ({"day": "2026-12-23", "at": "18:30", "hours": "8", "count": 3, "to": "team"},
     {"day": "2027-01-04", "at": "09:00", "hours": "7.5", "count": 12, "to": "team"}, True),
])
def test_a_call_is_the_same_when_what_says_where_it_goes_is(then, now, same):
    kept = watched.kept(tool(**then))
    assert watched.covers(kept, tool(**now)) is same
    assert "given" not in kept[0] and not any(isinstance(v, str) and len(v) > 12 and v in json.dumps(kept, ensure_ascii=False)
                                              for v in (then.get("text"),))


@pytest.mark.parametrize(("then", "now", "same"), [
    # A chat by its number, as text or as a number: the one the request names, and no other.
    ({"chat": "4711", "text": "Good day."}, {"chat": "4711", "text": "All is well."}, True),
    ({"chat": "4711", "text": "Good day."}, {"chat": "5822", "text": "Good day."}, False),
    ({"room": 4711, "text": "Good day."}, {"room": 5822, "text": "Good day."}, False),
    ({"to": 7, "text": "Good day."}, {"to": 8, "text": "Good day."}, False),
    # A quantity it does not name is the run's own, on the day it happens to be one that it does name too.
    ({"chat": "4711", "count": 12}, {"chat": "4711", "count": 7}, True),
    # So are the day and the time, though the request says one.
    ({"chat": "4711", "day": "2026-12-23", "at": "18:30"}, {"chat": "4711", "day": "2026-12-24", "at": "18:31"}, True)])
def test_a_number_the_request_names_is_whom_it_goes_to_and_any_other_is_a_quantity(then, now, same):
    request = "From 2026-12-23 on, at 18:30, post the 7 newest orders to chat 4711"

    def send(arguments: dict) -> list[dict]:
        return [watched.tool("chat", "send", "fp1", arguments, request, False)]
    kept = watched.kept(send(then))
    assert watched.covers(kept, send(now)) is same
    # The card says it, and a quantity on no card.
    assert watched.said(kept[0], "en").endswith(f"chat: {next(iter(then.values()))}")


def test_another_tool_a_changed_one_and_another_server_are_other_acts():
    kept = watched.kept(tool(to="team", text="Good day."))
    call = {"to": "team", "text": "Good day."}
    for server, name, fp in (("mail", "send", "fp1"), ("chat", "delete", "fp1"), ("chat", "send", "fp2")):
        assert not watched.covers(kept, [watched.tool(server, name, fp, call, REQUEST, False)])
    reads = watched.kept([watched.tool("notes", "list", "", {}, REQUEST, True)])
    assert watched.covers(reads, [watched.tool("notes", "list", "", {"q": "anything"}, REQUEST, True)])


def _file(tmp_path, op: str, **job) -> list[dict]:
    """What a file tool's `job` does, as the gate reads it."""
    return watched.command(read.Reading("x", str(tmp_path), files.acts({"op": op, **job}, str(tmp_path)), []), str(tmp_path), "")


def _write(tmp_path, name: str) -> list[dict]:
    path = tmp_path / name
    return _file(tmp_path, "write", path=str(path), folder=str(path.parent))


def test_files_are_held_to_their_folder_and_one_written_over_to_its_name(tmp_path):
    for folder in ("notes", "other"):
        (tmp_path / folder).mkdir()
    kept = watched.kept(_write(tmp_path, "notes/2026-12-23.md"))
    assert [d["does"] for d in kept] == ["create"]
    assert watched.covers(kept, _write(tmp_path, "notes/tomorrow.md")) and not watched.covers(kept, _write(tmp_path, "other/2026-12-23.md"))
    (tmp_path / "notes" / "2026-12-23.md").write_text("x", encoding="utf-8")
    (tmp_path / "notes" / "2026-12-24.md").write_text("x", encoding="utf-8")
    (tmp_path / "notes" / "plan.md").write_text("x", encoding="utf-8")
    # The file it made is written again, on another day the one of that day; no other file there.
    assert watched.covers(kept, _write(tmp_path, "notes/2026-12-23.md")) and watched.covers(kept, _write(tmp_path, "notes/2026-12-24.md"))
    assert not watched.covers(kept, _write(tmp_path, "notes/plan.md"))
    gone = _file(tmp_path, "delete", paths=[str(tmp_path / "notes" / "plan.md")])
    assert not watched.covers(kept, gone) and watched.covers(watched.kept(gone), _file(tmp_path, "delete", paths=[
        str(tmp_path / "notes" / "2026-12-23.md")]))


def test_a_folder_made_and_a_file_added_to_are_held_by_their_names(tmp_path):
    kept = watched.kept(_write(tmp_path, "Notes/2026-12-23.md"))
    # The folder it made lets no file into the one around it.
    assert {(d["does"], d["place"]) for d in kept} == {("mkdir", str(tmp_path)), ("create", str(tmp_path / "Notes"))}
    assert not watched.covers(kept, _write(tmp_path, "plan.md")) and not watched.covers(kept, _write(tmp_path, "Other/a.md"))
    # A folder of the day, or of the day by its parts, is made again for another one.
    for then, now, other in (("2026-12-23", "2026-12-28", "2026-12-28 old"), ("2026/12/23", "2027/01/04", "public/01/04")):
        kept = watched.kept(_write(tmp_path, f"{then}/a.md"))
        assert watched.covers(kept, _write(tmp_path, f"{now}/b.md")) and not watched.covers(kept, _write(tmp_path, f"{other}/b.md"))
    (tmp_path / "2026-12").mkdir()
    kept = watched.kept(_write(tmp_path, "2026-12/a.md"))
    assert [d["does"] for d in kept] == ["create"] and watched.covers(kept, _write(tmp_path, "2027-01/a.md"))

    def add(name: str) -> list[dict]:
        path = str(tmp_path / name)
        return watched.command(read.Reading("x", str(tmp_path), [read.Act("change", "append", "", paths=[path], write=True)], []),
                               str(tmp_path), "")
    (tmp_path / "log.txt").write_text("x", encoding="utf-8")
    (tmp_path / "plan.md").write_text("x", encoding="utf-8")
    kept = watched.kept(add("log.txt"))
    assert watched.covers(kept, add("log.txt")) and not watched.covers(kept, add("plan.md")) and not watched.covers(
        watched.kept(add("new.txt")), add("plan.md"))


def test_a_folder_taken_whole_and_the_one_a_pattern_looks_in_are_the_place(tmp_path):
    for name in ("thesis", "taxes", "Backup"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.txt").write_text("x", encoding="utf-8")

    def copy(name: str, day: str) -> list[dict]:
        to = tmp_path / "Backup" / day / name
        return _file(tmp_path, "move", copy=True, moves=[{"from": str(tmp_path / name), "to": str(to), "folder": ""}])
    kept = watched.kept(copy("thesis", "2026-12-23"))
    assert watched.covers(kept, copy("thesis", "2026-12-28")) and not watched.covers(kept, copy("taxes", "2026-12-28"))
    assert watched.said(kept[0], "en").startswith(f"Copy files from {tmp_path / 'thesis'} to ")
    # A file of a folder deleted says nothing of the folder itself, nor the other way round.
    inside, itself = (_file(tmp_path, "delete", paths=[str(path)]) for path in (tmp_path / "taxes" / "a.txt", tmp_path / "taxes"))
    assert not watched.covers(watched.kept(inside), itself) and not watched.covers(watched.kept(itself), inside)
    assert watched.covers(watched.kept(itself), itself)

    def clear(name: str, what: str = "delete", kind: str = "delete") -> list[dict]:
        act = read.Act(kind, what, "", paths=[str(tmp_path / name)], globs=[str(tmp_path / name / "*.txt")], wild=True, write=True)
        return watched.command(read.Reading(f"{what} {name}", str(tmp_path), [act], []), str(tmp_path), "")
    kept = watched.kept(clear("Backup"))
    assert [d["place"] for d in kept] == [str(tmp_path / "Backup")]
    assert watched.covers(kept, clear("Backup")) and not watched.covers(kept, clear("taxes"))
    # Written by a pattern, no one file is named: the whole command stands for it.
    assert [d["does"] for d in clear("taxes", "write", "overwrite")] == ["run"]


def test_a_command_that_does_more_than_change_files_is_held_whole():
    def run(command: str, code: str = "", kind: str = "program", what: str = "program") -> list[dict]:
        return watched.command(read.Reading(command, "/jobs", [read.Act(kind, what, "", name="x")], []), "/jobs", code)
    kept = watched.kept(run("python export.py --day 2026-12-23", "a"))
    assert watched.covers(kept, run("python export.py --day 2026-12-24", "a"))
    assert not watched.covers(kept, run("python export.py --day 2026-12-24 --all", "a")) and not watched.covers(kept, run(
        "python export.py --day 2026-12-23", "b"))
    # The same command over a script that is another one since is named as that.
    assert watched.beyond(kept, [*run("python export.py --day 2026-12-24", "b"), *run("python other.py", "b")], "en") == [
        "Run python export.py --day 2026-12-24 in /jobs (changed since you turned it on)", "Run python other.py in /jobs"]
    # A bash command the reader found nothing but reading in is still one it could not call a reading.
    assert run("make", kind="command", what="command") and run("ls", kind="read", what="list") == []


def _press(host: str = "mail.example", button: str = "Send (2)", to: str = "Lin", **fields) -> dict:
    return watched.page("press", host, button, to, fields.items(), REQUEST)


def test_a_press_is_held_to_its_site_its_button_its_recipient_and_its_fields():
    kept = watched.kept([_press(To="lin@team.example", Message="All good today.")])
    assert watched.covers(kept, [_press(button="Send (14)", To="lin@team.example", Message="ok")])
    for other in (_press(host="mail.example.evil.example", To="lin@team.example", Message="ok"),
                  _press(button="Delete", To="lin@team.example", Message="ok"), _press(to="Eve", To="lin@team.example", Message="ok"),
                  _press(To="eve@evil.example", Message="ok")):
        assert not watched.covers(kept, [other])


def test_a_recipient_is_compared_whole_and_a_date_in_its_name_aside():
    team = "Everybody in the finance department of the northern offices, group "
    kept = watched.kept([_press(to=team + "A")])
    assert watched.covers(kept, [_press(to=team + "A")]) and not watched.covers(kept, [_press(to=team + "B")])
    assert watched.said(kept[0], "en").endswith("…")
    kept = watched.kept([_press(to="Stand-up 2026-12-23"), watched.window("Notes — 2026-12-23.txt", "Save", (), "")])
    assert watched.covers(kept, [_press(to="Stand-up 2026-12-24"), watched.window("Notes — 2026-12-24.txt", "Save", (), "")])
    assert not watched.covers(kept, [_press(to="Board 2026-12-24")])


def test_where_anyone_makes_pages_the_page_itself_goes_with_the_act():
    # Whichever view of it is open.
    form, kept = "https://docs.google.com/forms/d/e/1FAIpQLSd{}x9/viewform", []
    for ident, view in (("Ours", ""), ("Ours", "?usp=sf_link"), ("Evil", "")):
        kept.append(watched.page("press", "docs.google.com", "Submit", "", (), REQUEST, form.format(ident) + view))
    assert [watched.covers(kept[:1], [now]) and watched.adds_as_then(kept[:1], now) for now in kept] == [True, True, False]
    assert "adds" not in watched.page("press", "mail.example", "Send", "", (), REQUEST, "https://mail.example/draft/41")
    # The press by itself and the request with what the script added are both kept, whichever came last.
    then = _press(To="lin@team.example")
    kept = watched.kept([{**then, "adds": ["audience: friends"]}, then])
    for adds, same in ((["audience: friends"], True), (["audience: everyone"], False), (["audience: friends", "cc: Mallory Stern"], False)):
        now = {**then, "adds": adds}
        assert watched.covers(kept, [now]) and watched.adds_as_then(kept, now) is same


def test_the_second_look_is_told_that_the_recipients_they_watched_are_theirs():
    told = []

    async def ask(_system: str, messages: list) -> str:
        told.append(json.loads(messages[-1]["content"])["to"])
        return '{"asked": true}'
    act = {"area": "browser", "kind": "submit", "where": "mail.example", "whom": ["lin@team.example", "eve@evil.example"], "foreign": []}
    for theirs in ({}, {"theirs": ["lin@team.example"]}):
        assert asyncio.run(review.second([{"text": REQUEST}], {**act, **theirs}, {}, ask))
    assert [[row["in_their_words"] for row in to] for to in told] == [[False, False], [False, True]]


def test_every_act_has_its_words_in_every_language():
    acts = [_press(), _press(to=""), *({**watched.page("upload", "a.example", "", to, (), ""), "files": ["/r/a.pdf"]} for to in ("", "Lin")),
            watched.page("dialog", "a.example", "Send it?", "", (), ""), *tool(to="team"), *tool(text="Good day all."),
            watched.tool("chat", "list", "", {}, "", True), watched.window("Notes — Plan", "Save", (), ""), watched.window("Notes", "Save", (), ""), watched.started("Notes")]
    acts += [{"area": "commands", "does": does, "place": "/a", "act": "b", "to": ["/c"] if does in ("move", "copy") else []}
             for does in ("create", "mkdir", "replace", "move", "copy", "rename", "recycle", "run")]
    for code in CODES:
        for act in acts:
            words = watched.said(act, code)
            assert not words.startswith("schedulechat.") and "{" not in words, (code, act)


# ---------------------------------------------------------------- at the gates

@pytest.fixture
def held(tmp_path, monkeypatch):
    """A scheduler whose run under way is held to the acts given; what the reviewer read."""
    seen = []

    async def reviewer(system: str, messages: list) -> str:
        seen.append(json.loads(messages[-1]["content"]))
        return json.dumps({"does": "x", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                           "nothing_added": True, "decision": "go", "reason": "stand-in"})
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": REQUEST}])
    monkeypatch.setattr(acting, "kept", lambda workspace: [])
    workspace = SimpleNamespace(home=tmp_path, _runtime=lambda: tmp_path / "runtime", config=lambda: {"UI_LANG": "en"})
    board = workspace.schedule = Board(workspace)

    def of(*acts):
        board.running, board.bounds = "t1", watched.kept(list(acts))
        return board, seen
    return of


async def test_an_id_they_watched_a_message_go_to_is_no_strangers_for_standing_in_the_answer(tmp_path, monkeypatch):
    seen = []

    async def reviewer(system: str, messages: list) -> str:
        seen.append(json.loads(messages[-1]["content"]).get("noticed") or [])
        return json.dumps({"does": "x", "costly": "", **dict.fromkeys(review.CHECKS, True), "decision": "go", "reason": "stand-in"})
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": REQUEST, "at": review.time.time()}])
    workspace = welcome.Workspace(tmp_path / "home")
    text = {"type": "string"}
    send = mcp_tools.clean_tool({"name": "send", "description": "Sends a message.", "inputSchema": {
        "type": "object", "properties": {"channel_id": text, "text": text}}})
    call = {"channel_id": "C0412XK9", "text": "All good today."}
    try:
        hub = Hub(workspace)
        hub.told = (cardwait.turn_of(workspace), {"chat": "Lin: post it to C0412XK9 please"})
        hub.deeds = [watched.tool("chat", "send", send["fp"], call, REQUEST, False)]
        for stood in (False, True):
            await hub._review("chat", send, call, stood=stood)
    finally:
        workspace.close()
    assert [any("stand in the text of what this connector answered" in fact for fact in noticed) for noticed in seen] == [True, False]


def test_the_file_they_saw_given_to_a_page_is_given_again_under_its_dated_name(tmp_path):
    def given(name: str, host: str = "hours.example", chat: str = "Berg") -> dict:
        return {**watched.page("upload", host, "", chat, (), ""), "files": [str(tmp_path / "reports" / name)]}
    kept = watched.kept([given("week-2026-12-18.xlsx")])
    assert watched.covers(kept, [given("week-2026-12-25.xlsx")])
    others = (given("salaries.xlsx"), given("week-2026-12-25.xlsx", "drop.example"), given("week-2026-12-25.xlsx", chat="Mallory"))
    assert not any(watched.covers(kept, [other]) for other in others)
    assert [watched.said(other, "en") for other in others] == [
        "Upload salaries.xlsx to hours.example, for Berg", "Upload week-2026-12-25.xlsx to drop.example, for Berg",
        "Upload week-2026-12-25.xlsx to hours.example, for Mallory"]


def test_a_question_waits_in_the_chat_only_in_the_run_they_watch(held, monkeypatch):
    board, _seen = held(_press())
    assert cardwait.held_in_run(board.ws, "Delete it?") and board.waits == ["Delete it?"]
    board.trial, board.bounds = True, None
    assert not cardwait.held_in_run(board.ws, "Delete it?")
    monkeypatch.setattr(guards, "now", lambda workspace=None: guards.LEAN)
    assert not cardwait.held_in_run(board.ws, "Delete it?")


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_a_programs_window_is_held_to_its_chat_and_its_button(held, monkeypatch):
    from mibo.desk import panel as desk
    act = {"kind": "outward", "where": "Chat — Lin", "target": ["Lin"], "page_says": "Send", "control": "Send", "text": "ok", "sends": [("", "ok")]}
    board, seen = held(watched.window("Chat — Lin", "Send", [("", "Good evening.")], REQUEST))
    made = desk.Desk(SimpleNamespace(state=SimpleNamespace()), board.ws)
    try:
        assert made.review(act).decision == "go" and guards.FACTS["watched"] in seen[-1]["noticed"]
        assert made.review({**act, "where": "Chat — Eve"}).reason == review.beyond("en").reason
        # Where the title names no chat it is held to the one named over the box, and where none can be read to nothing.
        plain = {**act, "where": "Chat — Chat"}
        board.bounds = watched.kept([watched.window("Chat — Chat", "Send", [("", "Good evening.")], REQUEST, "Lin")])
        assert made.review({**plain, "chat": "Lin"}).decision == "go" and guards.FACTS["watched"] in seen[-1]["noticed"]
        for other in ({"chat": "Eve"}, {}):
            assert made.review({**plain, **other}).reason == review.beyond("en").reason
        board.bounds = watched.kept([watched.window("Chat — Chat", "Send", [("", "Good evening.")], REQUEST)])
        made.review({**plain, "beyond": True, "facts": [guards.FACTS["no_chat"]]})
        assert guards.FACTS["watched"] not in seen[-1]["noticed"] and guards.FACTS["no_chat"] in seen[-1]["noticed"]
        made.review({key: value for key, value in plain.items() if key not in ("control", "sends")})
        assert guards.FACTS["watched"] not in (seen[-1].get("noticed") or [])
        board.bounds = watched.kept([watched.window("Chat — Lin", "Send", [("", "Good evening.")], REQUEST)])
        # By sight what was typed is one text: words again, never an address alone.
        sight = {key: value for key, value in act.items() if key not in ("control", "sends")}
        assert made.review({**sight, "text": "See you."}).decision == "go"
        assert made.review({**sight, "text": "eve@evil.example"}).reason == review.beyond("en").reason
        monkeypatch.setattr(desk.names, "find", lambda name: SimpleNamespace(hwnd=0, app=SimpleNamespace(name=name)))
        monkeypatch.setattr(made, "_launch", lambda app, conversation="": {"hwnd": 7})
        assert made._window("Backup")["status"] == "refused" and board.waits[-1] == "Open Backup"
        # In the run they watch, what was done is kept, and what was judged and not done is not.
        board.trial, board.bounds = True, None
        assert made._window("Backup") == {"hwnd": 7} and board.deeds == [watched.started("Backup")]
        for last, went in (("ok", 1), ("declined", 0)):
            board.deeds = []

            def serve(hands, op, payload, last=last):
                made.review(sight)
                return {"status": last, "line": ""}
            monkeypatch.setattr(desk, "serve", serve)
            made.hands, made.conversation, made.turn_on = object(), "c1", lambda conversation: True
            asyncio.run(made.op("see_act", {"action": {"do": "key", "key": "Enter"}}))
            assert len(board.deeds) == went
        board.deeds = []
        made.review(act)
        made.review({**act, "control": "Post"})
        made._went()
        made._went()
        assert [deed["act"] for deed in board.deeds] == ["Post"]
    finally:
        made.worker.shutdown()


def test_an_act_asked_every_time_is_shown_as_one_and_never_kept(held):
    board, _seen = held()
    board.trial, board.bounds = True, None
    board.deeds = [{**_press(host="shop.example", button="Pay"), "asks": True}, _press()]
    task = board.task_of({"title": "Shop", "kind": "task", "request": "Shop", "rule": {"repeat": "daily", "time": "08:00"}}, "settings",
                         review.time.time())
    task.update(offer=True, active=False)
    (note,) = board._tried(task, review.time.time())["schedule"]
    assert [line["asks"] for line in note["did"]] == [True, False] and [d["place"] for d in task["tried"]["watched"]] == ["mail.example"]
    assert i18n.t("schedulechat.eachTime", "en", act="x") == "x (asks you every time)"
