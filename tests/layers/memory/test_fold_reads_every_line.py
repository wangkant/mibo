"""The fold reads every line once, oldest first, as mem0 takes every message pair (arXiv 2504.19413): a chunk of at
most 40 lines and 8,000 characters, each line whole, the cursor moved past the lines sent and no further, and what is
left over read by the next fold at once. One line of theirs and five quiet minutes call for a fold. Whether one is due
is counted in the database, never by reading every chat's whole record on the event loop. A change the person makes
while a fold is out is never undone by its answer: the answer is dropped and the lines are read again. A line the
service will not read is found by halves and passed over, and the lines round it are learned from."""
from __future__ import annotations

import asyncio
import json
import statistics
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import openai
import pytest
from harness.character import character

from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.recall import chatlog, consolidate, memstate

CHAT = "c1"
DAY = 86400.0


def _log(agent: Agent, texts: list[str], at: float, theirs_only: bool = False) -> str:
    """`texts` as the chat's record, a minute apart up to `at`, theirs and the character's in turn."""
    user, conv = dm.chat_key(CHAT)
    start = at - 60 * (len(texts) - 1)
    agent.chat_log.take(conv, [
        {"seq": n, "t": start + 60 * (n - 1), "text": text,
         **({"user_id": user, "name": ""} if theirs_only or n % 2 else {"user_id": "", "name": "小夏", "self": True})}
        for n, text in enumerate(texts, 1)])
    return conv


class Judge:
    """The fold's model: each request's lines kept, answers given in turn (else nothing to change); held while
    `gate` is clear."""

    def __init__(self, agent: Agent, *answers: dict) -> None:
        self.lines: list[list[dict]] = []
        self.answers = list(answers)
        self.gate = asyncio.Event()
        self.gate.set()
        self.asking = asyncio.Event()
        payload = agent._person_payload

        def recorded(store, rows, now):
            out = payload(store, rows, now)
            self.lines.append(out[0]["lines"])
            return out
        agent._person_payload = recorded
        agent._ask_fold = self.ask

    async def ask(self, asked: list[dict]):
        self.asking.set()
        await self.gate.wait()
        return "{}", self.answers.pop(0) if self.answers else {"facts": [], "plans": []}


async def _fold(agent: Agent, now: float) -> str | None:
    """One fold when due, run to its end."""
    due = agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    return due


async def test_95_new_lines_are_read_in_three_folds_and_the_cursor_ends_on_the_last(tmp_path: Path) -> None:
    agent = character(tmp_path)
    now = time.time()
    texts = ["我在杭州一家医院当护士"] + [f"第{n}句" for n in range(2, 96)]
    conv = _log(agent, texts, now - 600)
    judge = Judge(agent)
    assert await _fold(agent, now) == "lines"
    # What is left is read next, without the twenty minutes between folds.
    assert await _fold(agent, now + 1) == "more"
    assert await _fold(agent, now + 2) == "more"
    assert await _fold(agent, now + 3) is None
    assert [len(lines) for lines in judge.lines] == [40, 40, 15]
    assert judge.lines[0][0]["text"] == "我在杭州一家医院当护士"
    assert [line["text"] for lines in judge.lines for line in lines] == texts
    assert agent.person_store.data["fold"]["upto"][conv] == 95


async def test_a_long_line_goes_whole_and_a_chunk_holds_8000_characters(tmp_path: Path) -> None:
    agent = character(tmp_path)
    now = time.time()
    long = "今天随便聊聊。" * 214 + "我家的猫叫年糕"
    assert len(long) == 1505
    _log(agent, [long] * 7, now - 600, theirs_only=True)
    judge = Judge(agent)
    await _fold(agent, now)
    # 1,505 characters a line: five fit in 8,000, the rest are the next fold's.
    assert [line["text"] for line in judge.lines[0]] == [long] * 5
    assert agent.person_store.data["fold"]["more"] is True


async def test_one_line_and_five_quiet_minutes_keep_a_plan(tmp_path: Path) -> None:
    agent = character(tmp_path)
    now = time.time()
    # With the day's fold done, a line said just before midnight is not read as an earlier day's.
    agent.person_store.data["fold"]["day"] = memstate._day(now)
    _log(agent, ["下周三面试"], now - 4 * 60, theirs_only=True)
    judge = Judge(agent, {"facts": [], "plans": [
        {"op": "add", "text": "下周三面试", "due": (date.today() + timedelta(days=7)).isoformat(), "quote": "下周三面试",
         "from": ["L1"]}]})
    assert await _fold(agent, now) is None, "four minutes are not quiet yet"
    assert await _fold(agent, now + 2 * 60) == "quiet"
    assert [p["text"] for p in agent.person_store.plans("open")] == ["下周三面试"]
    assert len(judge.lines) == 1


@pytest.mark.parametrize("change", ["edit", "add"])
async def test_a_change_of_theirs_while_a_fold_is_out_stays_and_the_lines_are_read_again(tmp_path: Path, change) -> None:
    agent = character(tmp_path)
    now = time.time()
    kept, _old = agent.person_store.put_fact("life", "home", "住在徐汇", now - 3600, src="page")
    agent._save_person()
    conv = _log(agent, ["我搬到闵行了"], now - 600, theirs_only=True)
    judge = Judge(agent, {"facts": [{"op": "update", "id": "F1", "text": "住在闵行", "quote": "我搬到闵行了",
                                     "from": ["L1"]}]})
    judge.gate.clear()
    assert agent._maybe_fold_person(now) == "quiet"
    await judge.asking.wait()
    if change == "edit":
        agent._person_edit(kept["id"], "住在浦东")
    else:
        # Kept as they wrote it: the judge that files a page's items is out of reach here.
        async def out_of_reach(*args):
            return None
        agent._file_items = out_of_reach
        await agent._person_keep(conv, ["我住在浦东"], "page")
    judge.gate.set()
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    facts = [f["text"] for f in agent.person_store.facts()]
    assert any("浦东" in text for text in facts) and not any("闵行" in text for text in facts), facts
    assert int(agent.person_store.data["fold"]["upto"].get(conv) or 0) == 0
    # The next fold, past the gap between folds, reads the same line again.
    assert await _fold(agent, time.time() + memstate.MIN_GAP_S) == "quiet"
    assert judge.lines[1] == judge.lines[0]


async def test_whether_a_fold_is_due_is_counted_without_reading_the_record(tmp_path: Path, monkeypatch) -> None:
    agent = character(tmp_path)
    now = time.time()
    user, conv = dm.chat_key(CHAT)
    agent.chat_log.take(conv, [{"seq": n, "t": now - 100_000 + n, "user_id": user, "name": "", "text": f"第{n}句话"}
                               for n in range(1, 100_001)])
    agent.person_store.data["fold"].update(upto={conv: 99_990}, day=time.strftime("%Y-%m-%d"))

    def whole(*args, **kwargs):
        raise AssertionError("a whole record read")
    monkeypatch.setattr(chatlog.ChatLog, "read", whole)
    agent._maybe_fold_person(now)
    took = []
    for _ in range(5):
        began = time.perf_counter()
        # Ten new lines of theirs, said just now: not due.
        assert agent._maybe_fold_person(now) is None
        took.append(time.perf_counter() - began)
    assert statistics.median(took) < 0.010, took
    assert consolidate.PERSON_FOLD_LINES > 10


# ---- lines the service will not read -----------------------------------------------------------------------------

def _refusal(status: int, message: str) -> openai.APIStatusError:
    body = {"error": {"message": message}}
    response = httpx.Response(status, json=body, request=httpx.Request("POST", "https://api.example/v1/chat"))
    return openai.APIStatusError(message, response=response, body=body)


def _refusing(agent: Agent, refused, error: Exception) -> list[list[str]]:
    """The judge refuses, with `error`, a request whose lines `refused` is true for and keeps nothing from the rest;
    the lines of each request, in turn."""
    asked: list[list[str]] = []

    async def ask(messages: list[dict]):
        words = messages[0]["content"]
        payload = json.loads(words[words.index('{"today"'):words.rindex("}") + 1])
        asked.append([line["text"] for line in payload["lines"]])
        if refused(asked[-1]):
            raise error
        return "{}", {"facts": [], "plans": []}
    agent._ask_fold = ask
    return asked


async def _folds(agent: Agent, now: float) -> float:
    """Folds a minute apart, as the memory loop looks for them, until none is due; when the last ended."""
    while await _fold(agent, now):
        now += 60
    return now


@pytest.mark.parametrize("error", [
    _refusal(400, "Content Exists Risk"),
    _refusal(400, "Input data may contain inappropriate content."),
    _refusal(403, "Your chosen model requires moderation and your input was flagged for violence"),
    # A review in words the app does not know.
    _refusal(400, "The request cannot be answered.")], ids=lambda e: str(e)[:20])
@pytest.mark.parametrize("bad", [1, 30, 45])
async def test_a_line_the_service_refuses_is_passed_over_and_every_other_line_is_read(tmp_path, bad, error) -> None:
    agent = character(tmp_path)
    now = time.time()
    texts = [f"Line number {n} of the chat" for n in range(1, 46)]
    conv = _log(agent, texts, now - 600, theirs_only=True)
    asked = _refusing(agent, lambda lines: texts[bad - 1] in lines, error)
    ended = await _folds(agent, now)
    fold = agent.person_store.data["fold"]
    assert fold["upto"][conv] == 45 and "near" not in fold and not fold.get("more")
    read = [line for lines in asked if texts[bad - 1] not in lines for line in lines]
    assert read == [t for t in texts if t != texts[bad - 1]]
    # Found by halves within one day's calls, with no wait between them: no failure was counted.
    assert len(asked) <= memstate.PER_CONV_PER_DAY and not fold.get("failed")
    # No model read it, so it is never told back to them as why a find is kept.
    may = agent.person_store.tellable()
    assert [n for n in (bad, bad % 45 + 1) if may(conv, n, ended, texts[n - 1])] == [bad % 45 + 1]
    # Afterwards a whole chunk is read again.
    agent.chat_log.take(conv, [{"seq": 45 + n, "t": ended + n, "text": f"Later line {n}", "user_id":
                                dm.chat_key(CHAT)[0], "name": ""} for n in range(1, 31)])
    await _fold(agent, ended + DAY)
    assert len(asked[-1]) == 30


async def test_a_refusal_no_line_is_to_blame_for_passes_none_over_and_waits(tmp_path) -> None:
    agent = character(tmp_path)
    now = time.time()
    conv = _log(agent, ["I moved to Lyon", "I work at a bakery"], now - 600, theirs_only=True)
    broken = [True]
    # What is kept already is what the service refuses, or its setting: the request without a line is refused too.
    asked = _refusing(agent, lambda lines: broken[0], _refusal(400, "Content Exists Risk"))
    now = await _folds(agent, now)
    assert asked == [["I moved to Lyon", "I work at a bakery"], ["I moved to Lyon"], []]
    fold = agent.person_store.data["fold"]
    assert fold["failed"] == 1 and not fold.get("upto", {}).get(conv)
    # With another model the same lines are read.
    broken[0] = False
    await _folds(agent, now + memstate.BACKOFF_MAX_S)
    assert fold["upto"][conv] == 2 and asked[-2:] == [["I moved to Lyon"], ["I work at a bakery"]]


async def test_an_outage_reads_the_same_lines_again_after_its_wait(tmp_path) -> None:
    agent = character(tmp_path)
    now = time.time()
    _log(agent, ["I moved to Lyon", "I work at a bakery"], now - 600, theirs_only=True)
    asked = _refusing(agent, lambda lines: len(asked) == 1, _refusal(503, "overloaded"))
    now = await _folds(agent, now)
    assert len(asked) == 1 and agent.person_store.data["fold"]["failed"] == 1
    await _folds(agent, now + memstate.BACKOFF_MAX_S)
    assert asked == [["I moved to Lyon", "I work at a bakery"]] * 2
