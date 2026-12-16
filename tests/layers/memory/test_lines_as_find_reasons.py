"""A line of theirs may be the reason a find is kept (foryou.Record.lines) only once the fold, the model, has read it
while their health details are kept, so what of it is their health is filed: the lines passed over unread when memory
is turned on again, and those read while health details were off, are marked as never a reason, a plan the model
files as their health keeps that kind beside its line, and a line the fold lists as speaking of their health, or one
a health detail was read from, stays marked by its number whatever is kept of it."""
from __future__ import annotations

import time
from pathlib import Path

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.recall import memtool

LINES = ["I finally bought a mechanical keyboard", "my insomnia keeps coming back", "seeing the sleep clinic soon"]


def _character(folder: Path, answer: dict | None = None) -> Agent:
    agent = Agent(AgentSettings(api_key="test-key", persona_name="Mibo", lang="en", persona="A friend.",
                                memory_file=str(folder / "memory.json")))

    async def ask(asked):
        return "{}", answer
    agent._ask_fold = ask
    return agent


def _log(agent: Agent, texts: list[str], first: int = 1) -> str:
    user, conv = dm.chat_key("c1")
    agent.chat_log.take(conv, [{"seq": n, "t": time.time() - 60, "text": words, "user_id": user, "name": ""}
                               for n, words in enumerate(texts, first)])
    return conv


def test_lines_passed_over_unread_or_read_while_health_was_off_are_marked(tmp_path):
    agent = _character(tmp_path)
    store = agent.person_store
    conv = _log(agent, LINES[:2])
    store.data["fold"]["upto"] = {conv: 1}
    # Memory off and on again: the second line is passed over unread.
    agent._person_settings(False, None)
    agent._person_settings(True, None)
    assert store.data["fold"]["upto"][conv] == 2 and store.data["fold"]["passed"] == {conv: 2}
    # Read by a fold while health details were off: no health detail was kept of it.
    agent._person_settings(None, False)
    _log(agent, LINES[2:], first=3)
    store.data["fold"]["upto"][conv] = 3
    agent._person_settings(None, True)
    assert store.data["fold"]["passed"] == {conv: 3}
    # A switch turned on that was on already marks nothing more.
    _log(agent, ["the keyboard is lovely"], first=4)
    store.data["fold"]["upto"][conv] = 4
    agent._person_settings(True, True)
    assert store.data["fold"]["passed"] == {conv: 3}


async def test_a_plan_the_model_files_as_their_health_keeps_that_kind(tmp_path):
    words = "seeing the sleep clinic next week"
    day = time.strftime("%Y-%m-%d", time.localtime(time.time() + 5 * 86400))
    for kind in ("health", ""):
        folder = tmp_path / (kind or "other")
        folder.mkdir()
        agent = _character(folder, {"plans": [{"op": "add", "text": "Seeing the sleep clinic", "due": day,
                                               "quote": words, "from": ["L1"], **({"kind": kind} if kind else {})}]})
        assert await agent._person_keep(dm.chat_key("c1")[1], [words], "page") == ("", 1)
        (plan,) = agent.person_store.plans()
        assert plan.get("kind", "") == kind


async def test_a_line_a_health_detail_was_read_from_stays_marked_whatever_becomes_of_the_detail(tmp_path):
    agent = _character(tmp_path)
    store, conv = agent.person_store, dm.chat_key("c1")[1]

    async def add(seq: int, line: str, words: str) -> str:
        lookups = ChatLookups(None, "c1")
        lookups.history = [{"role": "user", "content": line, "name": "them", "t": time.time(), "seq": seq}]
        return await memtool.use(agent, {"action": "add", "kind": "health", "words": words, "quote": line}, lookups)
    # Refused, as not in their words: the line is marked all the same.
    assert (await add(1, LINES[1], "Chronic sleep disorder since childhood")).startswith("(not kept")
    assert store.facts() == [] and store.data["fold"]["health"] == {conv: [1]}
    # Kept, then forgotten with the chats left as they are: the mark outlasts the detail.
    assert (await add(2, LINES[2], "Seeing the sleep clinic soon")).startswith("(kept:")
    (fact,) = store.facts()
    agent._person_forget(conv, fact["id"])
    assert store.facts() == [] and store.data["fold"]["health"] == {conv: [1, 2]}
    # Read by a fold since, with a third line nothing of their health was read from.
    store.data["fold"]["upto"] = {conv: 3}
    may = store.tellable()
    said = enumerate([LINES[1], LINES[2], LINES[0]], 1)
    assert [may(conv, seq, time.time() - 60, text) for seq, text in said] == [False, False, True]


def test_the_lines_a_fold_lists_as_speaking_of_their_health_are_marked_with_nothing_kept_of_them(tmp_path):
    agent = _character(tmp_path)
    store = agent.person_store
    conv = _log(agent, LINES)
    lines = {f"L{row['seq']}": dict(row, conv=conv) for row in agent.chat_log.read(conv)}
    # What is not a line of theirs here is passed over.
    answer = {"facts": [], "plans": [], "health": ["L2", "L9", 3, ["L1"]]}
    _done, changes = agent._apply_person_fold(store, answer, lines, {}, {}, time.time())
    assert (changes, store.facts(), store.data["fold"]["health"]) == ([], [], {conv: [2]})
    store.data["fold"]["upto"] = {conv: 3}
    may = store.tellable()
    assert [may(conv, row["seq"], row["t"], row["text"]) for row in lines.values()] == [True, False, True]
