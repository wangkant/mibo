"""What the person writes themselves on the memory page is kept as they wrote it: whole up to 200 characters and
refused with the reason past that, never cut. The judge files it as a fold files their lines (consolidate._file_items,
as mem0's add infers the memories of what it is given): how they want replies written is kept as how to treat them
and reaches every reply; what it cannot file, or with its model out of reach, is kept as they wrote it (usable
first). A rewrite replaces the item everywhere it is copied and keeps its kind, as ChatGPT's edit of a memory does
(help.openai.com, Memory FAQ)."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from mibo import dm, memory, person, profile
from mibo.agent import Agent
from mibo.settings import AgentSettings

CONV = dm.chat_key("c1")[1]


def _character(folder: Path, answer: dict | None = None) -> Agent:
    """The character with the judge's model saying `answer`, or out of reach when None."""
    agent = Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                                memory_file=str(folder / "memory.json")))

    async def ask(asked):
        if answer is None:
            raise ConnectionError("no model here")
        return "{}", answer
    agent._ask_fold = ask
    return agent


def _kept(agent: Agent) -> list[tuple[str, str]]:
    return [(f["kind"], f["text"]) for f in agent.person_store.facts()]


async def test_an_item_of_80_characters_is_kept_whole_and_one_of_250_is_refused_with_the_reason(tmp_path):
    agent = _character(tmp_path)
    long = ("我在城西的一家小书店做兼职，主要负责整理二手书、给老顾客推荐新到的诗集，"  # copy: voice
            "店里还养着一只叫团子的橘猫，它总是趴在收银台旁边的纸箱里睡觉，客人来了也不起来")  # copy: voice
    assert 60 < len(long) <= 90
    assert await agent._person_keep(CONV, [long], "page") == ("", 1)
    assert _kept(agent) == [("other", person.neutral(long))]
    assert await agent._person_keep(CONV, ["这是很长的一段话。" * 28], "page") == ("too_long", 0)  # copy: voice
    assert len(_kept(agent)) == 1
    item = agent.person_store.facts()[0]["id"]
    with pytest.raises(ValueError, match="memory_too_long"):
        agent._person_edit(item, "y" * 201)


@pytest.mark.parametrize("words", ["请用中文回复", "Please always reply briefly", "你以后不要用表情包回复我"])  # copy: voice
async def test_their_own_wish_about_replies_is_filed_as_manner_and_reaches_every_reply(tmp_path, words):
    agent = _character(tmp_path, {"facts": [{"op": "add", "kind": "manner", "slot": "reply", "text": words,
                                             "quote": words, "from": ["L1"]}]})
    assert await agent._person_keep(CONV, [words], "page") == ("", 1)
    assert _kept(agent) == [("manner", person.neutral(words))]
    assert agent.person_store.facts()[0]["src"] == "page"
    assert profile.manner_lines(memory.today_runtime(agent)) == [person.neutral(words)]


async def test_a_pasted_list_is_filed_by_the_judge_and_what_it_leaves_is_kept_as_written(tmp_path):
    lines = ["我叫林晓，叫我小晓就行", "对芒果过敏", "周末常去爬山"]  # copy: voice
    agent = _character(tmp_path, {"facts": [
        {"op": "add", "kind": "who", "slot": "call_me", "name": "小晓", "text": "叫小晓",  # copy: voice
         "quote": "叫我小晓就行", "from": ["L1"]},  # copy: voice
        {"op": "add", "kind": "health", "slot": "allergy", "text": "对芒果过敏", "quote": "对芒果过敏",  # copy: voice
         "from": ["L2"]}]})
    assert await agent._person_keep(CONV, lines, "import") == ("", 3)
    assert sorted(_kept(agent)) == sorted([("who", "叫小晓"), ("health", "对芒果过敏"), ("other", "周末常去爬山")])  # copy: voice
    # The name is the judge's, given alone.
    assert agent.person_store.data["name"]["call_me"] == "小晓"  # copy: voice


async def test_a_rewrite_replaces_the_item_everywhere_and_keeps_its_kind(tmp_path):
    agent = _character(tmp_path, {"facts": [{"op": "add", "kind": "like", "slot": "food.spicy", "text": "喜欢吃辣",  # copy: voice
                                             "quote": "喜欢吃辣", "from": ["L1"]}]})  # copy: voice
    runtime = memory.today_runtime(agent)
    assert await agent._person_keep(CONV, ["喜欢吃辣"], "page") == ("", 1)  # copy: voice
    assert "辣" in profile.liked(runtime)  # copy: voice
    item = agent.person_store.facts()[0]["id"]
    agent._person_edit(item, "喜欢吃甜")  # copy: voice
    assert _kept(agent) == [("like", "喜欢吃甜")]  # copy: voice
    assert "辣" not in profile.liked(runtime)  # copy: voice


def test_a_rewrite_keeps_its_day_only_while_the_new_words_carry_its_date(tmp_path):
    agent = _character(tmp_path)
    now = time.time()
    store = agent.person_store
    tooth, _old = store.put_fact("life", "tooth", "11-27拔了智齿", now, day="2026-11-27")  # copy: voice
    other, _old = store.put_fact("life", "tooth.other", "11-27补了一颗牙", now, day="2026-11-27")  # copy: voice
    agent._person_edit(tooth["id"], "11-27拔了两颗智齿")  # copy: voice
    assert store.get(tooth["id"])["day"] == "2026-11-27"
    # An allergy written over a dated fact does not pass with that day.
    agent._person_edit(other["id"], "对青霉素过敏")  # copy: voice
    assert "day" not in store.get(other["id"])
    store.tidy(now + 30 * 86400)
    assert [f["text"] for f in store.facts()] == ["对青霉素过敏"]  # copy: voice


async def test_a_rewritten_way_of_being_addressed_leaves_the_replies(tmp_path):
    words = "我喜欢你说话简短一点"  # copy: voice
    # The judge reads their item as the store keeps it, without the first-person word it opens with.
    line = person.neutral(words)
    agent = _character(tmp_path, {"facts": [{"op": "add", "kind": "manner", "slot": "reply.length", "text": line,
                                             "quote": line, "from": ["L1"]}]})
    runtime = memory.today_runtime(agent)
    await agent._person_keep(CONV, [words], "page")
    item = agent.person_store.facts()[0]["id"]
    assert profile.manner_lines(runtime) == ["喜欢你说话简短一点"]  # copy: voice
    agent._person_edit(item, "我喜欢你说话详细一点")  # copy: voice
    # The rewrite is kept as typed; the line before it no longer reaches a reply.
    assert profile.manner_lines(runtime) == ["我喜欢你说话详细一点"]  # copy: voice
