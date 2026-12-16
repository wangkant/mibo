"""Everything kept about the person goes with forget-all: the talk summary and its topics, the character's notes about
them (profile.owner) and the preferences mentioned only once. The summary keeps only sentences said in their own lines,
so a sentence only the character said, or a page it read out, never reaches every reply (OWASP ASI06; Unit 42's summary
poisoning)."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.feed import profile
from mibo.recall import memory

CHAT = "c1"


def _character(folder: Path) -> Agent:
    return Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                               memory_file=str(folder / "memory.json")))


async def _fold(agent: Agent, lines: list[tuple[bool, str]], answer: dict, now: float) -> None:
    """`lines` (whether the character said it, its words) in the chat's record before `now`; one fold saying `answer`."""
    user, conv = dm.chat_key(CHAT)
    agent.chat_log.take(conv, [{"seq": n, "t": now - 900 + 60 * n, "text": text,
                                **({"user_id": "", "name": "小夏", "self": True} if mine else {"user_id": user, "name": ""})}
                               for n, (mine, text) in enumerate(lines, 1)])

    async def ask(asked):
        return "{}", answer
    agent._ask_fold = ask
    agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))


async def test_the_summary_keeps_only_sentences_said_in_their_own_lines(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    await _fold(agent, [(False, "这周一直在准备期末考试，复习线性代数"), (True, "我刚看到一篇说咖啡因能提高记忆力的文章")],  # copy: voice
                {"facts": [], "plans": [], "topics": ["期末考试"],  # copy: voice
                 "summary": "在准备期末考试，复习线性代数。咖啡因能提高记忆力。"}, time.time())  # copy: voice
    talk = agent.person_store.data["talk"]
    assert "线性代数" in talk["summary"] and "咖啡因" not in talk["summary"]  # copy: voice
    assert [t["words"] for t in talk["topics"]] == ["期末考试"]  # copy: voice


async def test_forget_all_takes_the_summary_the_topics_the_hints_and_the_notes(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    store = agent.person_store
    now = time.time()
    store.data["talk"].update(summary="在准备期末考试。", topics=[{"day": "2026-12-01", "words": "期末考试"}])  # copy: voice
    store.put_fact("like", "", "喜欢爵士乐", now, once=True)  # copy: voice
    runtime = memory.today_runtime(agent)
    profile.edit(runtime, {"owner": "在读研究生，最近在准备考试"})  # copy: voice
    view = agent._person_page()
    assert view["talk"]["summary"] == "在准备期末考试。" and view["talk"]["topics"][0]["words"] == "期末考试"  # copy: voice
    assert [h["text"] for h in view["hints"]] == ["喜欢爵士乐"] and view["notes"] == "在读研究生，最近在准备考试"  # copy: voice
    # Forget all takes the summary, the topics, the hints and the notes, with the lines of them they pinned and their
    # first-run answer (written as profile.answer writes it, which then asks a model for a rewrite).
    profile.edit(runtime, {"owner": "在读研究生", "character_learned": "主人给我看过的爵士乐现场"})  # copy: voice
    state = json.loads((runtime / profile.FILE).read_text(encoding="utf-8"))
    (runtime / profile.FILE).write_text(json.dumps({**state, "free_text": "在读研究生，喜欢爵士乐"}, ensure_ascii=False),  # copy: voice
                                        encoding="utf-8")
    assert {p["field"] for p in profile.load(runtime, False)["pinned"]} == {"owner", "character_learned"}
    store.data["talk"]["topics"] = [{"day": "2026-12-01", "words": "实习"}]  # copy: voice
    agent._person_forget_all()
    view = agent._person_page()
    assert (view["talk"], view["hints"], view["notes"]) == ({"summary": "", "topics": []}, [], "")
    assert profile.load(runtime, False)["character_learned"] == ""
    assert profile.load(runtime, False)["pinned"] == []
    assert "爵士乐" not in (runtime / profile.FILE).read_text(encoding="utf-8")  # copy: voice
