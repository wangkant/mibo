"""A forget typed in a chat ("忘了今天的事") takes every kept item and every sentence of every chat that names its
words, so it is asked first on the chat's card with what it would take, and nothing changes without the person's yes:
any other answer, or none, keeps everything ("For dangerous operations, like deleting all memories, always require
user confirmation": embracethered.com, 2024). "忘掉全部" asks the same of everything kept, with how many items go."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from harness.model import say
from harness.turn import run_turn

from mibo import db, dm
from mibo.agent import Agent
from mibo.settings import AgentSettings

CHATS = ("c1", "c2", "c3")
FORGET = "忘了今天的事"  # copy: voice
KEPT = "今天下午去看了牙医"  # copy: voice


def _character(folder: Path) -> Agent:
    return Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                               memory_file=str(folder / "memory.json")))


def _seed(agent: Agent) -> None:
    """One kept item and three chats, each with two sentences that name 今天 and one that does not."""
    now = time.time()
    agent.person_store.put_fact("other", "", KEPT, now, src="command")
    agent._save_person()
    for n, chat in enumerate(CHATS):
        theirs, conv = dm.chat_key(chat)
        agent.chat_log.take(conv, [
            {"seq": 1, "t": now - 300, "user_id": theirs, "name": "", "text": f"今天第{n}次面试。晚上吃了火锅。"},  # copy: voice
            {"seq": 2, "t": now - 290, "user_id": "", "name": "小夏", "text": "今天辛苦了！", "self": True},  # copy: voice
            {"seq": 3, "t": now - 280, "user_id": theirs, "name": "", "text": "明天休息"}])  # copy: voice


def _record(folder: Path) -> tuple:
    return ((folder / "person.json").read_bytes(),
            db.at(folder).read("SELECT conv, seq, text FROM chatlog ORDER BY conv, seq"))


async def _forget(agent: Agent, folder: Path, answer) -> tuple[list[dict], list[dict]]:
    """The forget typed in the first chat, its question answered `answer`: (what the character said, the questions
    with the store and the record as they stood while each waited)."""
    asked = []

    async def ask(conversation: str, card: dict, risk: str):
        asked.append({"conversation": conversation, "card": card, "risk": risk, "then": _record(folder)})
        return answer
    agent.ask_in_chat = ask
    return await agent.answer(CHATS[0], [{"type": "text", "text": FORGET}]), asked


async def test_the_forget_asks_with_what_it_takes_and_changes_nothing_before_the_yes(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    before = _record(tmp_path)
    said, asked = await _forget(agent, tmp_path, False)
    (question,) = asked
    assert question["conversation"] == CHATS[0] and question["risk"] == "delete"
    assert question["card"]["zh"]["title"] == "忘记「今天」"
    assert question["card"]["zh"]["lines"] == [f"1 条记忆：{KEPT}", "对话记录中的 6 句（3 个对话）"]
    assert question["card"]["en"]["lines"][1] == "6 sentences of your chats (3 chats)"
    assert question["then"] == before, "nothing changes before the answer"
    # A no keeps every byte, and says so.
    assert _record(tmp_path) == before
    assert said[0]["text"] in ("好，没有删除", "那就先留着")


async def test_a_yes_takes_every_sentence_and_item_it_named(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    said, asked = await _forget(agent, tmp_path, True)
    assert len(asked) == 1
    assert said[0]["text"].startswith(("忘掉了", "删了", "没了"))
    assert KEPT not in (tmp_path / "person.json").read_text(encoding="utf-8")
    left = [text for _conv, _seq, text in db.at(tmp_path).read("SELECT conv, seq, text FROM chatlog")]
    assert len(left) == 9 and not any("今天" in text for text in left)
    assert sum("晚上吃了火锅" in text for text in left) == 3, "the sentences that do not name it stay"


async def test_the_stop_button_while_it_asks_is_a_no(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    before = _record(tmp_path)
    waiting = asyncio.Event()

    async def ask(conversation: str, card: dict, risk: str):
        waiting.set()
        await asyncio.sleep(3600)
    agent.ask_in_chat = ask
    answered = asyncio.create_task(agent.answer(CHATS[0], [{"type": "text", "text": FORGET}]))
    await waiting.wait()
    assert agent.stop_turn(CHATS[0])
    said = await answered
    assert said[0]["text"] in ("好，没有删除", "那就先留着") and _record(tmp_path) == before


async def test_no_page_to_ask_on_is_a_no(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    before = _record(tmp_path)
    await agent.answer(CHATS[0], [{"type": "text", "text": FORGET}])
    assert _record(tmp_path) == before


def test_the_question_is_a_card_in_the_chat_and_only_a_yes_forgets(app) -> None:
    run_turn(app, "今天下午去看了牙医。晚上早点睡", say("辛苦啦。"))  # copy: voice
    declined = run_turn(app, FORGET, cards="no")
    (question,) = declined.questions
    # In the interface's language, English here.
    assert question["ask"]["tier"] == "card" and "Forget “今天”" in question["text"]
    assert question["ask"]["detail"]["lines"] == ["1 sentence of your chats (1 chat)"]
    history = str(app.get("/api/chat/history").json())
    assert "今天下午去看了牙医" in history, "a no forgets nothing"
    run_turn(app, FORGET, cards="yes")
    messages = app.get("/api/chat/history").json()["messages"]
    first = next(m for m in messages if m["role"] == "user")
    assert "今天" not in first["text"] and "晚上早点睡" in first["text"]


async def test_forgetting_everything_asks_with_the_count_and_a_yes_takes_every_kept_item(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    agent.person_store.put_fact("like", "", "喜欢爵士乐", time.time(), src="command")  # copy: voice
    agent._save_person()
    before = _record(tmp_path)
    asked = []

    async def ask(conversation: str, card: dict, risk: str):
        asked.append({"card": card, "risk": risk})
        return len(asked) > 1
    agent.ask_in_chat = ask
    said = await agent.answer(CHATS[0], [{"type": "text", "text": "忘掉全部"}])  # copy: voice
    question = asked[0]
    assert question["risk"] == "delete" and question["card"]["zh"]["title"] == "忘记关于你的全部记忆"
    assert question["card"]["zh"]["lines"][0] == "2 条记忆及已删除的内容，无法恢复"
    assert said[0]["text"] in ("好，没有删除", "那就先留着") and _record(tmp_path) == before
    said = await agent.answer(CHATS[0], [{"type": "text", "text": "忘掉所有记忆"}])  # copy: voice
    assert said[0]["text"].startswith(("忘掉了", "删了", "没了")) and said[-1]["scrub"] == {"all": True}
    assert agent.person_store.facts() == [] and KEPT not in (tmp_path / "person.json").read_text(encoding="utf-8")
    # The chats stay until they are forgotten themselves.
    assert len(db.at(tmp_path).read("SELECT seq FROM chatlog")) == 9


async def test_forgetting_everything_with_only_a_name_kept_still_asks_and_takes_it(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    agent.person_store.data["name"]["name"] = "阿青"  # copy: voice
    agent._save_person()
    asked = []

    async def ask(conversation: str, card: dict, risk: str):
        asked.append(risk)
        return True
    agent.ask_in_chat = ask
    await agent.answer(CHATS[0], [{"type": "text", "text": "忘掉全部"}])  # copy: voice
    assert asked == ["delete"] and agent.person_store.data["name"]["name"] == ""
    assert "阿青" not in (tmp_path / "person.json").read_text(encoding="utf-8")  # copy: voice
