"""What the person writes themselves is kept as they wrote it: whole up to 200 characters and refused with the
reason past that, never cut; a wish about how replies are written is kept as how they want to be treated; and a
rewrite or a restore on the memory page replaces the item everywhere it is copied, its kind read again from the new
words ("喜欢吃辣" rewritten as "不吃辣了" is a dislike, and the finds stop taking it as a like), as ChatGPT's edit and
restore of a memory do (help.openai.com, Memory FAQ)."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

import pytest

from mibo import dm, memory, person, profile
from mibo.agent import Agent
from mibo.settings import AgentSettings

CONV = dm.chat_key("c1")[1]


def _character(folder: Path) -> Agent:
    return Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                               memory_file=str(folder / "memory.json")))


def _kept(agent: Agent) -> list[tuple[str, str]]:
    return [(f["kind"], f["text"]) for f in agent.person_store.facts()]


def test_a_remember_of_80_characters_is_kept_whole_and_one_of_250_is_refused_with_the_reason(tmp_path):
    agent = _character(tmp_path)
    long = ("我在城西的一家小书店做兼职，主要负责整理二手书、给老顾客推荐新到的诗集，"  # copy: voice
            "店里还养着一只叫团子的橘猫，它总是趴在收银台旁边的纸箱里睡觉，客人来了也不起来")  # copy: voice
    assert 60 < len(long) <= 90
    reply = agent._person_command(CONV, "remember", long, "zh")
    assert _kept(agent) == [("other", person.neutral(long))]
    assert reply.endswith(long.replace("我", "你"))
    refused = agent._person_command(CONV, "remember", "这是很长的一段话。" * 28, "zh")  # copy: voice
    assert refused in memory._COMMAND_REPLIES["zh"]["too_long"] and len(_kept(agent)) == 1
    # On the memory page: added or rewritten, the page says why.
    assert agent._person_keep(CONV, "x" * 250, "zh", "page") == ("too_long", [])
    item = agent.person_store.facts()[0]["id"]
    with pytest.raises(ValueError, match="memory_too_long"):
        agent._person_edit(item, "y" * 201)


def test_a_pasted_item_is_parted_at_its_clauses_never_cut_and_one_too_long_is_refused_with_the_reason(tmp_path):
    agent = _character(tmp_path)
    clauses = "，".join(["周末常去城西的咖啡店看书写东西"] * 14)  # copy: voice
    unbroken = "长" * 230  # copy: voice
    lines = agent._person_import_preview(f"- {clauses}\n- {unbroken}")
    assert all(line["text"] in clauses for line in lines[:-1]) and all(len(line["text"]) <= 200 for line in lines[:-1])
    assert lines[-1] == {"text": unbroken, "ok": False, "why": "too_long"}


@pytest.mark.parametrize("words", ["请用中文回复", "Please always reply briefly", "你以后不要用表情包回复我"])
def test_their_own_wish_about_replies_is_kept_as_manner_and_reaches_every_reply(tmp_path, words):
    agent = _character(tmp_path)
    agent._person_command(CONV, "remember", words, "zh")
    assert _kept(agent) == [("manner", person.neutral(words))]
    assert profile.manner_lines(memory.today_runtime(agent)) == [person.neutral(words)]


def test_a_rewrite_replaces_the_item_everywhere_and_reads_its_kind_again_and_a_restore_brings_it_back(tmp_path):
    agent = _character(tmp_path)
    runtime = memory.today_runtime(agent)
    assert agent._person_keep(CONV, "喜欢吃辣", "zh", "page")[0] == ""  # copy: voice
    [(kind, _text)] = _kept(agent)
    assert kind == "like" and "辣" in profile.liked(runtime)
    item = agent.person_store.facts()[0]["id"]
    agent._person_edit(item, "不吃辣了")  # copy: voice
    assert _kept(agent) == [("dislike", "不吃辣了")]  # copy: voice
    assert "辣" not in profile.liked(runtime)
    # 已删除 holds the words before; restored, they and their like come back and the dislike goes.
    before = next(row for row in agent.person_store.data["trash"] if row["item"]["text"] == "喜欢吃辣")  # copy: voice
    agent._person_restore(before["id"])
    assert _kept(agent) == [("like", "喜欢吃辣")]  # copy: voice
    assert "辣" in profile.liked(runtime)


def test_a_rewrite_takes_its_day_from_the_new_words_or_none(tmp_path):
    agent = _character(tmp_path)
    now = time.time()
    store = agent.person_store
    row, _old = store.put_fact("health", "tooth", "11-27拔了智齿", now, day="2026-11-27")  # copy: voice
    # An allergy written over a dated fact does not pass with that day.
    agent._person_edit(row["id"], "对青霉素过敏")  # copy: voice
    assert "day" not in store.get(row["id"])
    store.tidy(now + 30 * 86400)
    assert [f["text"] for f in store.facts()] == ["对青霉素过敏"]  # copy: voice
    agent._person_edit(row["id"], "今天拔了智齿")  # copy: voice
    assert store.get(row["id"])["day"] == datetime.fromtimestamp(now, agent._prompt_tz()).date().isoformat()
    assert "今天" not in store.get(row["id"])["text"]  # copy: voice


def test_a_rewritten_way_of_being_addressed_leaves_the_replies(tmp_path):
    agent = _character(tmp_path)
    runtime = memory.today_runtime(agent)
    agent._person_keep(CONV, "我喜欢你说话简短一点", "zh", "page")  # copy: voice
    item = agent.person_store.facts()[0]["id"]
    assert profile.manner_lines(runtime) == ["喜欢你说话简短一点"]  # copy: voice
    agent._person_edit(item, "我喜欢你说话详细一点")  # copy: voice
    # The rewrite is kept as typed; the line before it no longer reaches a reply.
    assert profile.manner_lines(runtime) == ["我喜欢你说话详细一点"]  # copy: voice
