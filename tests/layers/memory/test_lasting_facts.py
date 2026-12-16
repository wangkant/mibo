"""A kept fact stays until a line of theirs changes or ends it: whether it is no longer true is the fold model's to
say with their quote (mem0's DELETE, arXiv 2504.19413), never a "not" in another sentence of the line; a fact with
no day never lapses by time, and one of a dated day passes three days after it. A forget blocks only what was said
before it. Memory is never full and refuses nothing: past 1,000 front facts the least worth keeping moves to the
background, and past 5,000 held it leaves for the trash, as ChatGPT manages its saved memories with "no more 'memory
full'"; a correction takes the place of what it corrects; the fold is shown every fact true now while they fit, and
past that, for each line of theirs, the ten kept facts most like it (mem0's s = 10)."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.recall import consolidate, person, personview

CHAT = "c1"
TZ = timezone(timedelta(hours=8))


def _character(folder: Path) -> Agent:
    return Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                               memory_file=str(folder / "memory.json")))


def _log(agent: Agent, texts: list[str], at: float) -> str:
    """`texts` said by them in the chat, a minute apart up to `at`."""
    user, conv = dm.chat_key(CHAT)
    start = at - 60 * (len(texts) - 1)
    seq = agent.chat_log.last_seq(conv)
    agent.chat_log.take(conv, [{"seq": seq + n, "t": start + 60 * (n - 1), "text": text, "user_id": user, "name": ""}
                               for n, text in enumerate(texts, 1)])
    return conv


class Judge:
    """The fold's model: each request's payload kept; `answer(payload)` is what it says."""

    def __init__(self, agent: Agent, answer) -> None:
        self.payloads: list[dict] = []
        payload = agent._person_payload

        def recorded(store, rows, now):
            out = payload(store, rows, now)
            self.payloads.append(out[0])
            return out
        agent._person_payload = recorded

        async def ask(asked):
            return "{}", answer(self.payloads[-1])
        agent._ask_fold = ask


def fid(payload: dict, text: str) -> str:
    """The id the fold was shown a kept fact under."""
    return next(f["id"] for f in payload["facts"] if f["text"] == text)


async def _fold(agent: Agent, now: float) -> str | None:
    due = agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    return due


def _active(agent: Agent) -> list[str]:
    return [f["text"] for f in agent.person_store.facts()]


async def test_a_not_in_another_sentence_of_the_line_never_ends_a_lasting_fact(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    now = time.time()
    agent.person_store.put_fact("life", "habit.gym", "每周去健身房", now - 3 * 86400, conv="c0")
    _log(agent, ["今天没去健身房，因为感冒了"], now - 600)
    Judge(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "health", "text": "感冒了", "quote": "因为感冒了", "from": ["L1"]}]})
    assert await _fold(agent, now) == "quiet"
    assert sorted(_active(agent)) == ["感冒了", "每周去健身房"]


async def test_an_end_said_with_their_quote_still_ends_it(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    now = time.time()
    agent.person_store.put_fact("life", "habit.gym", "每周去健身房", now - 3 * 86400, conv="c0")
    _log(agent, ["健身房的卡退了，以后不去了"], now - 600)
    Judge(agent, lambda payload: {"facts": [{"op": "end", "id": fid(payload, "每周去健身房"), "from": ["L1"]}]})
    await _fold(agent, now)
    assert _active(agent) == []


def test_a_fact_with_no_day_never_lapses_and_a_dated_one_passes_three_days_after_it(tmp_path: Path) -> None:
    store = person.Person(tmp_path / person.FILE)
    said = datetime(2026, 11, 27, 10, tzinfo=TZ).timestamp()
    store.put_fact("life", "home.city", "住在杭州", said)
    store.put_fact("life", "tooth", "11-27拔了智齿", said, day="2026-11-27")
    # Read by a reply before the day's tidy, and kept by the tidy, alike.
    on = datetime(2026, 12, 1, 9, tzinfo=TZ).timestamp()
    facts, past = personview._known(store, on, TZ)
    assert [f["text"] for f in facts] == ["住在杭州"] and [f["text"] for f in past] == ["11-27拔了智齿"]
    store.tidy(on, TZ)
    assert [f["text"] for f in store.facts()] == ["住在杭州"]
    later = said + 90 * 86400
    store.tidy(later, TZ)
    assert [f["text"] for f in store.facts()] == ["住在杭州"]
    assert [f["text"] for f in personview._known(store, later, TZ)[0]] == ["住在杭州"]


def test_a_dated_health_detail_stays_among_the_lines_every_reply_keeps_to(tmp_path: Path) -> None:
    # An allergy said with its day ten days ago: a reply still keeps to it, by the tidy and before it.
    store = person.Person(tmp_path / person.FILE)
    said = datetime(2026, 11, 20, 10, tzinfo=TZ).timestamp()
    store.put_fact("health", "allergy.penicillin", "11-20对青霉素过敏住院", said, day="2026-11-20")  # copy: voice
    on = said + 10 * 86400
    store.tidy(on, TZ)
    block = personview.recall_block(store, "晚饭吃什么", on, TZ, "zh", 2000)[0]  # copy: voice
    always = next(part for part in block.split("\n\n") if part.startswith("Always keep to these"))
    assert "对青霉素过敏" in always  # copy: voice


async def test_a_forget_blocks_only_what_was_said_before_it(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    now = time.time()
    store = agent.person_store
    kept, _old = store.put_fact("life", "job", "在上海一家银行做柜员", now - 86400, src="page")
    conv = _log(agent, ["我在上海一家银行做柜员"], now - 60)
    agent._person_forget(conv, kept["id"])
    assert store.tombed("我在上海一家银行做柜员", now - 60) and not store.tombed("我在上海一家银行做柜员", now + 86400)
    # Said again the next day: read and kept; the line from a minute before the forget is not read.
    tomorrow = now + 86400
    _log(agent, ["我在上海一家银行做柜员"], tomorrow)
    judge = Judge(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "life", "slot": "job", "text": "在上海一家银行做柜员", "quote": "我在上海一家银行做柜员",
         "from": [payload["lines"][-1]["id"]]}]})
    await _fold(agent, tomorrow + 600)
    assert [line["text"] for line in judge.payloads[0]["lines"]] == ["我在上海一家银行做柜员"]
    assert _active(agent) == ["在上海一家银行做柜员"]


def _words(n: int) -> str:
    """A fact that shares no word with another."""
    return f"code{n:04d}a word{n:04d}b"


def test_nothing_is_deleted_by_count(tmp_path: Path) -> None:
    store = person.Person(tmp_path / person.FILE)
    for n in range(250):
        store.put_fact("other", "", _words(n), 1_764_000_000.0 + n)
    assert len(store.facts()) == 250 and len(store.data["facts"]) == 250


async def test_past_1000_front_facts_the_least_worth_keeping_moves_to_the_background_and_past_5000_it_leaves_memory(
        tmp_path: Path) -> None:
    agent = _character(tmp_path)
    store = agent.person_store
    # Each said a little later than the one before: f00000 is the one said longest ago.
    store.data["facts"] = [{"id": f"f{n:05d}", "kind": "other", "slot": "", "text": _words(n),
                            "at": 1_764_000_000.0 + n, "born": 1_764_000_000.0, "src": "fold", "imp": 3,
                            "status": "active", "conv": "", "refs": []} for n in range(person.FRONT_MAX)]
    store.data["facts"][0]["slot"] = "home"
    now = time.time()
    put, _old = store.put_fact("other", "", _words(5000), now)
    # Nothing is refused and nothing deleted: the fact said longest ago still holds, out of every reply's reach.
    assert put["status"] == "active" and len(store.facts()) == person.FRONT_MAX
    assert [f["id"] for f in store.background()] == ["f00000"] and len(store.held()) == person.FRONT_MAX + 1
    # The same words again are no new fact, and a new value in a kept one's slot takes its place, a background one's too.
    store.put_fact("other", "", _words(7), now)
    store.put_fact("other", "home", "住在闵行", now)
    assert len(store.facts()) == person.FRONT_MAX and "住在闵行" in [f["text"] for f in store.facts()]
    assert store.get("f00000")["status"] == "past"
    view = personview.page_view(store)
    assert "full" not in view and [r["id"] for r in view["background"]] == ["f00001"]
    # Front and background together hold KEPT_MAX: a new fact is kept all the same, a “remember” on the page too, and each
    # time the one least worth keeping leaves memory for the trash, to be put back; nothing says memory is full.
    store.data["facts"] += [{"id": f"b{n:05d}", "kind": "other", "slot": "", "text": _words(10_000 + n),
                             "at": 1_764_000_000.0, "born": 1_764_000_000.0, "src": "fold", "imp": 3,
                             "status": person.BACKGROUND, "conv": "", "refs": []}
                            for n in range(person.KEPT_MAX - len(store.held()))]
    put, _old = store.put_fact("other", "", _words(6000), now)
    assert put["status"] == "active" and len(store.held()) == person.KEPT_MAX
    # The judge that files a page's items out of reach: kept as they wrote it.
    async def out_of_reach(*args):
        return None
    agent._file_items = out_of_reach
    refused, kept = await agent._person_keep(dm.chat_key(CHAT)[1], ["我对芒果过敏"], "page")  # copy: voice
    assert refused == "" and kept and len(store.held()) == person.KEPT_MAX
    assert [t["item"]["id"] for t in store.data["trash"] if t["why"] == person.FADED] == ["b00000", "b00001"]


def test_at_1000_facts_a_correction_of_another_kind_takes_the_place_of_the_fact_it_revises(tmp_path: Path) -> None:
    store = person.Person(tmp_path / person.FILE)
    store.data["facts"] = [{"id": f"f{n:05d}", "kind": "other", "slot": "", "text": _words(n), "at": 1_764_000_000.0,
                            "born": 1_764_000_000.0, "src": "fold", "imp": 3, "status": "active", "conv": "", "refs": []}
                           for n in range(person.FRONT_MAX)]
    like = store.data["facts"][0]
    like.update(kind="like", slot="food.spicy", text="喜欢吃辣")  # copy: voice
    put, _old = store.put_fact("dislike", "food.spicy", "不吃辣了", time.time(), revises=like)  # copy: voice
    assert put["text"] == "不吃辣了" and put["kind"] == "dislike"  # copy: voice


async def test_the_fold_is_shown_every_fact_while_they_fit_and_past_that_the_ten_most_like_each_line(
        tmp_path: Path, monkeypatch) -> None:
    agent = _character(tmp_path)
    now = time.time()
    store = agent.person_store
    store.put_fact("life", "", "住在杭州", now - 5 * 86400)  # copy: voice
    for n in range(30):
        store.put_fact("other", "", _words(n), now - 86400 + n)
    store.put_fact("people", "cat", "养了一只叫年糕的橘猫", now - 2 * 86400)
    _log(agent, ["我搬到上海了"], now - 600)  # copy: voice
    judge = Judge(agent, lambda payload: {"facts": []})
    await _fold(agent, now)
    # A line that shares no word with the fact it changes still has it in front of the model.
    assert len(judge.payloads[0]["facts"]) == 32 and "住在杭州" in [f["text"] for f in judge.payloads[0]["facts"]]
    monkeypatch.setattr(consolidate, "PERSON_ALL_FACTS", 50)
    _log(agent, ["年糕今天又把杯子推下桌了"], now + 3000)  # copy: voice
    await _fold(agent, now + 3600)
    shown = [f["text"] for f in judge.payloads[1]["facts"]]
    assert len(shown) == consolidate.PERSON_SIMILAR and "养了一只叫年糕的橘猫" in shown
