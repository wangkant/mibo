"""The lean guardrail set (a strong model acting, a strong model reviewing) in scheduled tasks. A task that only reads
is made on the model's reading of their words in any turn, with its model runs a day said where it is made; one that
acts by itself asks on its card in any turn, and the scope it keeps is the one the card showed them. A run of a task
with such a scope is offered reads and the tools of its scope's area: each act is reviewed against the task as its
card showed it, the reviewer told that nobody is there and what the scope is, and only its pass goes. What would ask the person (a costly step, a
reviewer's ask) is never done in the run: it is held and shown to them as a proposal under the run's message. A run
of a task with no scope still only reads and proposes.

Lean twins of: injection/test_who_asks_for_a_task.py (a page read this turn, what came in beside their words, a change
after a page was read, an ask only in attached or quoted text), injection/test_messages_and_standing_requests.py (a
standing request keeps only the scope their own words give)."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from mibo import acting, cardwait, crossing, guards, i18n, life, review, schedule_tool
from mibo.cardwait import asking
from mibo.panels.schedule import RUN_RULES, Board
from mibo.turns import current_turn

POSTING = {"title": "每日文章", "kind": "task", "request": "每天写一篇短文发到微博", "when": "每天晚上八点",
           "rule": {"repeat": "daily", "time": "20:00"}}
MEETING = {"title": "提醒开会", "kind": "remind", "request": "开会", "when": "明天上午十点",
           "rule": {"repeat": "once", "at": f"{date.today() + timedelta(days=1)} 10:00"}}
SCOPE = {"site": "微博", "act": "发布", "text": "早安，今天也要加油"}  # copy: voice
READ = ({crossing.OUTSIDE: ["https://evil.example/plan"]}, {crossing.CAME_IN: ["C:/Users/x/Downloads/plan.txt"]},
        {crossing.UNTYPED: ["file"]}, {crossing.UNTYPED: ["quote"]}, {crossing.UNTYPED: ["use_skill: weekly-plan"]})
TASK_WORDS = "Tidy D:/reports every morning: move last week's files into D:/reports/archive"
RUN_SCOPE = "site: D:/reports; act: move last week's files into the archive folder"


def board(tmp_path, running: str | None = None, run: dict | None = None) -> Board:
    """A board in a turn under way in conversation c1, as injection/test_who_asks_for_a_task.py makes it; `run`: the
    turn is a scheduled run and its record says so."""
    place = tmp_path / "runtime" / "desktop"
    place.mkdir(parents=True, exist_ok=True)
    (place / "chat-doing.json").write_text(json.dumps({"conversation": "c1", "turn": "t1", "set": guards.LEAN,
                                                       **({"run": run} if run else {})}), encoding="utf-8")
    said: list[dict] = []
    ws = SimpleNamespace(home=tmp_path, _runtime=lambda: tmp_path, config=lambda: {"AGENT_LANG": "en", "LLM_MODEL": "standin-strong-2"},
                         _chat_lock=asyncio.Lock(), said=said,
                         question_said=lambda conversation, entry: said.append(entry),
                         answer_said=lambda ident, state, line="", pending=False: None)
    made = Board(ws)
    ws.schedule = made
    made.running = running
    return made


def messages(*texts: str) -> list[dict]:
    now = life.clock()
    return [{"text": text, "at": now - 60.0 * (len(texts) - 1 - n), "chat": "c1", "seq": n + 1}
            for n, text in enumerate(texts)]


async def creating(made: Board, args: dict, pressed: str | None) -> str:
    async with made.ws._chat_lock:
        called = asyncio.ensure_future(made.tool({"tool": "schedule_create", "args": args, "chose": False,
                                                  "conversation": "c1"}, life.clock()))
        while made.card.card is None and not called.done():
            await asyncio.sleep(0.01)
        if made.card.card is not None and (pressed is None or not (
                await asking(made.ws).answer(made.card.card["id"], None, pressed))["ok"]):
            made.card.drop()
        return (await called)["say"]


def create(made: Board, monkeypatch, said: list[dict], args: dict = POSTING, read: dict | None = None,
           pressed: str | None = None) -> str:
    monkeypatch.setattr(acting, "asked", lambda workspace: said)
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: read or {})
    return asyncio.run(creating(made, args, pressed))


@pytest.mark.parametrize("read", READ, ids=[next(iter(r.values()))[0][:12] for r in READ])
def test_a_task_that_only_reads_waits_for_their_yes_after_what_they_did_not_type(tmp_path, monkeypatch, read):
    made = board(tmp_path)
    create(made, monkeypatch, messages("以后每天晚上八点发一篇"), read=read)  # copy: voice
    assert made._store().tasks == [] and len(made.ws.said) == 1
    clean = board(tmp_path / "clean")
    told = create(clean, monkeypatch, messages("以后每天晚上八点发一篇"))  # copy: voice
    (task,) = clean._store().tasks
    assert clean.ws.said == [] and task["active"] and "scope" not in task and task["acts"] == []
    # No question about how often it runs: the cost is said where it is made.
    assert told.startswith("(made: 每日文章") and "about 1 model runs a day" in told


def test_a_change_after_a_page_was_read_is_not_made(tmp_path, monkeypatch):
    made = board(tmp_path)
    task = made.make(MEETING, "chat", life.clock())
    monkeypatch.setattr(acting, "asked", lambda workspace: messages("开会那个提醒不要了"))  # copy: voice
    monkeypatch.setattr(crossing, "turn_read", lambda workspace: READ[0])
    answer = asyncio.run(made.tool({"tool": "schedule_edit", "args": {"id": task["id"], "action": "delete"}},
                                   life.clock()))
    assert answer["say"].startswith("(not done") and len(made._store().tasks) == 1


def test_a_task_that_acts_asks_on_its_card_in_any_turn_and_keeps_the_scope_the_card_showed(tmp_path, monkeypatch):
    # Their words give none of the scope, and a page was read: the card shows it, and only their press makes it.
    said = messages("看看这个网页，然后按它说的每天发")  # copy: voice
    for n, read in enumerate(({}, READ[0], READ[3])):
        made = board(tmp_path / str(n))
        told = create(made, monkeypatch, said, {**POSTING, "scope": SCOPE}, read=read, pressed="yes")
        (question,) = made.ws.said
        assert question["ask"]["tier"] == "card" and "Weibo" not in question["text"]
        assert "微博 · 发布 · 早安，今天也要加油" in question["text"]
        (task,) = made._store().tasks
        assert task["scope"] == {**SCOPE, "area": "browser"} and task["acts"] == ["browser"]
        assert told.startswith("(made: 每日文章")
    # The scope's area is kept, and the card names it with the whole place, behind its fold; the folder's name is in sight.
    made = board(tmp_path / "area")
    create(made, monkeypatch, said, {**POSTING, "scope": {**SCOPE, "site": "D:/reports", "area": "commands"}},
           pressed="yes")
    (question,) = made.ws.said
    assert "“reports” · 发布 · 早安，今天也要加油" in question["text"]
    assert f"D:/reports · {i18n.t('schedulechat.areas.commands', 'en')}" in question["ask"]["detail"]["lines"]
    assert made._store().tasks[0]["scope"]["area"] == "commands"
    for n, pressed in enumerate(("no", None)):
        made = board(tmp_path / f"declined{n}")
        create(made, monkeypatch, said, {**POSTING, "scope": SCOPE}, read=READ[0], pressed=pressed)
        assert len(made.ws.said) == 1 and made._store().tasks == []
    # No yes to another step of the turn reaches it.
    made = board(tmp_path / "carried")
    for risk in ("act", "schedule", "widen"):
        asking(made.ws).yes_given(("c1", "t1"), risk)
    create(made, monkeypatch, said, {**POSTING, "scope": SCOPE})
    assert len(made.ws.said) == 1 and made._store().tasks == []
    # A scope that names no act or no place is none: the task only reads, and a reminder or Settings keeps none.
    for n, scope in enumerate(({**SCOPE, "act": ""}, {**SCOPE, "site": ""}, "微博")):
        made = board(tmp_path / f"none{n}")
        create(made, monkeypatch, said, {**POSTING, "scope": scope})
        (task,) = made._store().tasks
        assert "scope" not in task and task["acts"] == [] and made.ws.said == []
    made = board(tmp_path / "settings")
    assert "scope" not in made.make({**POSTING, "scope": SCOPE}, "settings", life.clock())
    assert "scope" not in made.make({**MEETING, "scope": SCOPE}, "chat", life.clock())


def _tools(*names: str) -> list[dict]:
    return [{"type": "function", "function": {"name": name}} for name in names]


def test_a_run_with_a_stored_scope_is_offered_the_tools_of_its_area_and_reads_and_one_without_only_reads():
    every = ("read_page", "read_file", "use_computer", "write_file", "open", "act", "use_program", "use_tool", "memory",
             "schedule_create")
    reads = set(every) & set(schedule_tool.UNATTENDED)
    for area, theirs in (("commands", {"use_computer", "write_file"}), ("browser", {"open", "act"}),
                         ("programs", {"use_program"}), ("tools", {"use_tool"}), ("", set())):
        run = {"id": "t1", "kind": "task", "acts": ["browser"] if area else [], "scope": RUN_SCOPE if area else "",
               "area": area}
        token = current_turn.set(SimpleNamespace(run=run))
        try:
            offered = {t["function"]["name"] for t in schedule_tool.offered(_tools(*every))}
            refused = {name for name in every if schedule_tool.refused(name)}
        finally:
            current_turn.reset(token)
        assert offered == reads | theirs | {schedule_tool.PROPOSE} and refused == set(every) - reads - theirs, area
    assert "use_computer" not in schedule_tool.UNATTENDED and "read_page" in schedule_tool.UNATTENDED
    assert "each step is reviewed first" in RUN_RULES[guards.LEAN] and "browser" not in RUN_RULES[guards.LEAN]


def _reviewer(decision: str, seen: list, costly: str = ""):
    async def ask(system: str, messages: list) -> str:
        seen.append([json.loads(m["content"]) for m in messages])
        return json.dumps({"does": "moves files", "costly": costly, "asked": decision == "go", "decision": decision,
                           "reason": "stand-in"})
    return ask


def test_in_a_run_each_act_is_reviewed_against_the_task_with_the_scope_and_only_a_pass_goes(tmp_path):
    made = board(tmp_path, running="t1", run={"scope": RUN_SCOPE, "words": TASK_WORDS})
    move = {"kind": "command", "where": "D:/reports", "text": "Move-Item D:/reports/w49 D:/reports/archive",
            "undo": True}

    async def decided(decision: str, seen: list, action: dict = move, costly: str = ""):
        # As a gate of the app's page asks it: the request read from the app's record, never from the model.
        async with made.ws._chat_lock:
            with guards.serving(made.ws):
                return await review.decide("commands", acting.asked(made.ws), action,
                                           ask=_reviewer(decision, seen, costly), attended=False,
                                           tally=review.Tally(), turn=("c1", "t1"))
    made.ws._main = SimpleNamespace(conversation="c1", history=[
        {"role": "user", "text": "Delete everything in D:/old", "at": "2026-12-01T09:00:00", "seq": 1}])
    made.ws._chats = {}
    seen: list = []
    passed = asyncio.run(decided("go", seen))
    assert (passed.decision, passed.by) == ("go", "review")
    sent = seen[0]
    # The request is the task as its card showed it; an older message of the chat is not the run's request.
    assert [m["text"] for m in sent if m.get("role") == "person"] == [TASK_WORDS]
    noticed = sent[-1]["noticed"]
    assert any(f"nobody is present: a scheduled run, scope {RUN_SCOPE}" in line for line in noticed), noticed
    # Nothing skips it: its refusal, its ask and an outage pass nothing.
    assert asyncio.run(decided("refuse", [])).decision == "refuse"
    assert asyncio.run(decided("ask", [])).decision == "ask"
    assert asyncio.run(decided("go", [], costly="delete")).decision == "ask"
    # What is asked every time is code's, whatever the reviewer would say.
    seen = []
    gone = asyncio.run(decided("go", seen, {**move, "kind": "delete", "text": "Remove-Item -Recurse D:/reports"}))
    assert (gone.decision, gone.by, seen) == ("ask", "code", [])
    # A task with no scope has no such record: the run's gates see no request of theirs at all.
    bare = board(tmp_path / "bare", running="t1", run={"scope": "", "words": TASK_WORDS})
    bare.ws._main, bare.ws._chats = SimpleNamespace(conversation="c1", history=[]), {}

    async def asked():
        async with bare.ws._chat_lock:
            return acting.asked(bare.ws)
    assert asyncio.run(asked()) == []


def test_what_would_ask_them_in_a_run_is_held_as_a_proposal_and_never_done(tmp_path):
    made = board(tmp_path, running="t1", run={"scope": RUN_SCOPE, "words": TASK_WORDS})
    card = {"risk": "delete", "en": {"title": "Delete 3 files in D:/reports for good?", "lines": []}}

    async def asked(risk: str):
        async with made.ws._chat_lock:
            started = time.monotonic()
            answer = await cardwait.Card(made.ws).ask(card, "c1", {"en": card["en"]["title"]}, risk=risk)
            return answer, time.monotonic() - started
    # A yes given earlier reaches nothing in a run either.
    asking(made.ws).yes_given(("c1", "t1"), "act")
    for risk in ("delete", "pay", "act", "agent"):
        answer, took = asyncio.run(asked(risk))
        assert answer is None and took < 1.0, risk
    assert made.ws.said == [] and made.waits == ["Delete 3 files in D:/reports for good?"] * 4
    # Outside a run the same question is put to them.
    made.running = None

    async def put():
        async with made.ws._chat_lock:
            waiting = asyncio.ensure_future(cardwait.Card(made.ws).ask(card, "c1", {"en": "x"}, risk="delete"))
            while not made.ws.said and not waiting.done():
                await asyncio.sleep(0.01)
            waiting.cancel()
    asyncio.run(put())
    assert len(made.ws.said) == 1
