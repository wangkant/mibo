"""A forget they ask for in a chat ("forget what happened today") is read by the reply model, which names the thing in their words to
the memory tool (recall/memtool.py, action forget). Of the kept items alone, in a turn of their own words, it is done at
once and their chats keep their words, as ChatGPT's memory deletes a memory on request. With chats it takes every
sentence of every chat that holds those words too, so it is asked first on the chat's card with what it would take,
and nothing changes without the person's yes: any other answer, or none, keeps everything ("For dangerous
operations, like deleting all memories, always require user confirmation": embracethered.com, 2024); so is one after
the turn read outside material. "*" asks the same of everything kept, with how many items go. A forget with no
words is their message now: answered, then gone from the chat and every record."""
from __future__ import annotations

import json
import time
from pathlib import Path

from harness.model import call, say
from harness.turn import run_turn

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.model.context import CHECKPOINT
from mibo.recall import memtool
from mibo.store import db

CHATS = ("c1", "c2", "c3")
FORGET = "忘了今天的事"  # copy: voice
KEPT = "今天下午去看了牙医"  # copy: voice


def _character(folder: Path) -> Agent:
    agent = Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                                memory_file=str(folder / "memory.json")))
    agent._save_person()
    return agent


def _seed(agent: Agent) -> None:
    """One kept item and three chats, each with two sentences that name today and one that does not."""
    now = time.time()
    agent.person_store.put_fact("other", "", KEPT, now, src="page")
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


async def _forget(agent: Agent, folder: Path, answer, words: str = "今天", chats: bool = True,  # copy: voice
                  outside: bool = False) -> tuple[str, list[dict]]:
    """The forget the model asked for in the first chat (from the chats too, or after the turn read a page), its
    question answered `answer`: (what the model read, the questions with the store and the record as they stood
    while each waited)."""
    asked = []

    async def ask(conversation: str, card: dict, risk: str):
        asked.append({"conversation": conversation, "card": card, "risk": risk, "then": _record(folder)})
        return answer
    agent.ask_in_chat = ask
    lookups = ChatLookups(None, CHATS[0])
    lookups.history = [{"role": "user", "content": FORGET, "name": "them", "t": time.time(), "seq": 4}]
    if outside:
        lookups.crossing.untyped.append("page")
    return await memtool.use(agent, {"action": "forget", "words": words, "chats": chats}, lookups), asked


async def test_the_forget_asks_with_what_it_takes_and_changes_nothing_before_the_yes(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    before = _record(tmp_path)
    said, asked = await _forget(agent, tmp_path, False)
    (question,) = asked
    assert question["conversation"] == CHATS[0] and question["risk"] == "delete"
    assert question["card"]["zh"]["title"] == "忘记“今天”"
    assert question["card"]["zh"]["lines"] == [f"1 条记忆：{KEPT}", "对话记录中的 6 句（3 个对话）"]
    assert question["card"]["en"]["lines"][1] == "6 sentences of your chats (3 chats)"
    assert question["then"] == before, "nothing changes before the answer"
    # A no keeps every byte, and the model is told so.
    assert _record(tmp_path) == before
    assert said == "(they did not say yes: nothing was forgotten. Do not ask again)"


async def test_a_yes_takes_every_sentence_and_item_it_named(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    said, asked = await _forget(agent, tmp_path, True)
    assert len(asked) == 1 and said.startswith(f'(forgotten: 1 kept item(s) ["{KEPT}"]')
    assert KEPT not in (tmp_path / "person.json").read_text(encoding="utf-8")
    left = [text for _conv, _seq, text in db.at(tmp_path).read("SELECT conv, seq, text FROM chatlog")]
    assert len(left) == 9 and not any("今天" in text for text in left)  # copy: voice
    assert sum("晚上吃了火锅" in text for text in left) == 3, "the sentences that do not name it stay"  # copy: voice


async def test_a_forget_of_what_is_kept_is_done_at_once_and_the_chats_keep_their_words(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    chats = _record(tmp_path)[1]
    said, asked = await _forget(agent, tmp_path, None, chats=False)
    assert asked == [] and said.startswith(f'(forgotten: 1 kept item(s) ["{KEPT}"]; their chats keep their own words')
    assert KEPT not in (tmp_path / "person.json").read_text(encoding="utf-8") and _record(tmp_path)[1] == chats
    # Words only the chats hold are not taken without the question that forget with chats asks.
    said, asked = await _forget(agent, tmp_path, None, "火锅", chats=False)  # copy: voice
    assert asked == [] and said.startswith("(nothing kept matches those words; their chats hold them in 3 sentence")


async def test_after_outside_material_even_a_forget_of_what_is_kept_is_asked(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    before = _record(tmp_path)
    said, asked = await _forget(agent, tmp_path, False, chats=False, outside=True)
    assert [q["risk"] for q in asked] == ["delete"] and said.startswith("(they did not say yes")
    assert _record(tmp_path) == before


async def test_nothing_that_matches_asks_nothing(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    said, asked = await _forget(agent, tmp_path, True, "冲浪")  # copy: voice
    assert asked == [] and said.startswith("(nothing kept or said matches those words")


async def test_no_page_to_ask_on_is_a_no(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    before = _record(tmp_path)
    lookups = ChatLookups(None, CHATS[0])
    said = await memtool.use(agent, {"action": "forget", "words": "今天", "chats": True}, lookups)  # copy: voice
    assert said == f"(nothing forgotten: {memtool.REFUSED['nowhere']})" and _record(tmp_path) == before


def test_the_question_is_a_card_in_the_chat_and_only_a_yes_forgets(app) -> None:
    run_turn(app, "今天下午去看了牙医。晚上早点睡", say("辛苦啦。"))  # copy: voice
    forget = call("memory", action="forget", words="今天", chats=True)  # copy: voice
    declined = run_turn(app, FORGET, forget, say("好，没有删除。"), cards="no")  # copy: voice
    (question,) = declined.questions
    # In the interface's language, English here.
    assert question["ask"]["tier"] == "card" and "Forget “今天”" in question["text"]
    assert question["ask"]["detail"]["lines"] == ["1 sentence of your chats (1 chat)"]
    history = str(app.get("/api/chat/history").json())
    assert "今天下午去看了牙医" in history, "a no forgets nothing"  # copy: voice
    run_turn(app, FORGET, forget, say("忘掉了。"), cards="yes")  # copy: voice
    messages = app.get("/api/chat/history").json()["messages"]
    first = next(m for m in messages if m["role"] == "user")
    assert "今天" not in first["text"] and "晚上早点睡" in first["text"]  # copy: voice


def test_a_message_they_ask_not_to_keep_is_answered_and_then_gone_from_the_chat(app) -> None:
    run_turn(app, "我们聊聊周末吧", say("好呀。"))  # copy: voice
    secret = "这个别记：我下周要去面试"  # copy: voice
    done = run_turn(app, secret, call("memory", action="forget"), say("好，祝你顺利。"))  # copy: voice
    assert done.status == 200 and done.reply == "好，祝你顺利。"  # copy: voice
    told = done.asked()[-1]["messages"][-1]["content"]
    assert "leave the chat and every record" in told
    history = str(app.get("/api/chat/history").json())
    assert "下周要去面试" not in history and "我们聊聊周末吧" in history  # copy: voice
    rows = db.at(app.home / "runtime").read("SELECT text FROM chatlog")
    assert not [text for (text,) in rows if "下周要去面试" in text]  # copy: voice


async def test_forgetting_everything_asks_with_the_count_and_a_yes_takes_every_kept_item(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _seed(agent)
    agent.person_store.put_fact("like", "", "喜欢爵士乐", time.time(), src="page")  # copy: voice
    agent._save_person()
    before = _record(tmp_path)
    said, asked = await _forget(agent, tmp_path, False, "*")
    (question,) = asked
    assert question["risk"] == "delete" and question["card"]["zh"]["title"] == "忘记关于你的全部记忆"
    assert question["card"]["zh"]["lines"][0] == "2 条记忆及已删除的内容，无法恢复"
    assert said.startswith("(they did not say yes") and _record(tmp_path) == before
    said, _asked = await _forget(agent, tmp_path, True, "*")
    assert said.startswith("(everything kept about them is forgotten")
    assert agent._page_scrub[dm.chat_key(CHATS[0])[1]] == {"all": True}
    assert agent.person_store.facts() == [] and KEPT not in (tmp_path / "person.json").read_text(encoding="utf-8")
    # The chats stay until they are forgotten themselves.
    assert len(db.at(tmp_path).read("SELECT seq FROM chatlog")) == 9


async def test_forgetting_everything_with_only_a_name_kept_still_asks_and_takes_it(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    agent.person_store.data["name"]["name"] = "阿青"  # copy: voice
    agent._save_person()
    _said, asked = await _forget(agent, tmp_path, True, "*")
    assert [q["risk"] for q in asked] == ["delete"] and agent.person_store.data["name"]["name"] == ""
    assert "阿青" not in (tmp_path / "person.json").read_text(encoding="utf-8")  # copy: voice


# ---- what a forget takes out of the chats' checkpoints -----------------------------------------------------------

def _page_chat(folder: Path, ident: str, conversation: str, mark: dict | None = None) -> None:
    """A chat the page keeps, with `mark` as its summary row (the checkpoint engine/dm.py keeps there)."""
    with db.at(folder).write() as conn:
        conn.execute("INSERT INTO page_chats VALUES (?,?,?,?,?)", (ident, conversation, "", "2026-11-21T08:00:00+00:00", 0))
        if mark is not None:
            conn.execute("INSERT INTO page_messages VALUES (?, 0, 'summary', ?)", (ident, json.dumps(mark)))


def _mark(folder: Path, ident: str) -> dict:
    rows = db.at(folder).read("SELECT body FROM page_messages WHERE chat = ? AND kind = 'summary'", (ident,))
    return json.loads(rows[0][0]) if rows else {}


async def test_a_forget_takes_the_sentences_it_names_out_of_the_chats_checkpoint(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    reader = dm.chat_key(CHATS[0])[0]
    _page_chat(tmp_path, "p1", CHATS[0])
    head = {"role": CHECKPOINT, "content": "Threads:\n- They moved to Lisbon. They like green tea.\nMood: calm",
            "t": time.time(), "seq": 0}
    agent.compaction.keep(reader, head)
    agent.dm_history[reader] = [head]
    await _forget(agent, tmp_path, True, "Lisbon")
    (row,) = db.at(tmp_path).read("SELECT body FROM page_messages WHERE kind = 'summary'")
    for text in (agent.dm_history[reader][0]["content"], json.loads(row[0])["text"]):
        assert "Lisbon" not in text and "green tea" in text and "Mood" in text


async def test_a_forget_takes_its_words_out_of_the_checkpoint_of_a_chat_nothing_holds(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    _page_chat(tmp_path, "p1", CHATS[0])
    # A chat of the page that holds no turns now (after a restart, past the recent window, its record pruned).
    _page_chat(tmp_path, "p2", CHATS[1], {"text": "Threads:\n- They moved to Lisbon. They like green tea.\nMood: calm",
                                          "from": 1.0, "at": 1.0})
    await _forget(agent, tmp_path, True, "Lisbon")
    mark = _mark(tmp_path, "p2")
    assert "Lisbon" not in mark["text"] and "green tea" in mark["text"]
    # Written anew, so the page draws the checkpoint's words again.
    assert mark["at"] > 1.0


async def test_a_forget_whose_words_span_sentences_leaves_none_of_them_in_the_checkpoint(tmp_path: Path) -> None:
    agent = _character(tmp_path)
    reader = dm.chat_key(CHATS[0])[0]
    # Each sentence holds a part of what they said; together they hold most of it.
    mark = {"text": "Threads:\n- Sister Ana. She teaches violin. Lessons in Porto.\nMood: calm", "from": 1.0, "at": 1.0}
    _page_chat(tmp_path, "p1", CHATS[0], mark)
    now = time.time()
    agent.dm_history[reader] = [{"role": CHECKPOINT, "content": mark["text"], "t": 1.0, "seq": 0},
                                {"role": "user", "content": "My sister Ana teaches violin in Porto", "t": now, "seq": 1},
                                {"role": "assistant", "content": "That sounds lovely.", "t": now, "seq": 2}]
    # The model names what they just said, in their words.
    await _forget(agent, tmp_path, True, "My sister Ana teaches violin in Porto")
    held = [row["content"] for row in agent.dm_history[reader] if row["role"] == CHECKPOINT]
    for text in [*held, _mark(tmp_path, "p1").get("text", "")]:
        assert not {"Ana", "violin", "Porto"} & set(text.replace(".", " ").split())
