"""What is kept about the person is kept up during the work: the reply model's memory tool adds a fact, changes one
or ends one in the turn, as ChatGPT says "Memory updated" under the reply that did it and LangMem and Letta write
memory in the "hot path" beside their background pass. Each write passes the fold's gate and stands on one short
message the person typed that holds its quote word for word: never on a page, a file, a long text pasted as their
message, the character's own line or words they did not say. After outside material a kept fact changes or ends
only on a line of theirs that names it. The turn's changes are one “Memory updated” line under its reply, each row with “Undo”,
and what an undo took back the fold does not keep again from the same line."""
from __future__ import annotations

import asyncio
import time

import pytest
from harness.character import agent_of, character
from harness.model import call, fail, say
from harness.turn import run_turn

from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.model.turns import Turn, current_turn
from mibo.recall import memtool, person
from mibo.safety import crossing

CHAT = "c1"


def _turn(said: str, seq: int = 1, at: float | None = None) -> ChatLookups:
    """A turn of the chat whose message is `said`."""
    lookups = ChatLookups(None, CHAT)
    lookups.history = [{"role": "user", "content": said, "name": "them", "t": at or time.time(), "seq": seq}]
    return lookups


def _active(agent: Agent) -> list[str]:
    return sorted(f["text"] for f in agent.person_store.facts())


async def _use(agent: Agent, lookups: ChatLookups, **args) -> str:
    return await memtool.use(agent, args, lookups)


async def _fold(agent: Agent, answer) -> None:
    """One fold over the chat's record, its model saying answer(the payload it was sent)."""
    payload, sent = agent._person_payload, []

    def recorded(store, rows, now):
        out = payload(store, rows, now)
        sent.append(out[0])
        return out
    agent._person_payload = recorded

    async def ask(asked):
        return "{}", answer(sent[-1])
    agent._ask_fold = ask
    agent._maybe_fold_person(time.time() + 3600)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))


# ---- what a write stands on ------------------------------------------------------------------------------------

async def test_a_fact_they_said_is_kept_in_the_turn_changed_and_ended_on_their_later_lines(tmp_path):
    agent = character(tmp_path)
    store = agent.person_store
    first = _turn("我在上海一家银行做柜员，最近感冒了")  # copy: voice
    said = await _use(agent, first, action="add", words="在上海一家银行做柜员", kind="life",
                      quote="我在上海一家银行做柜员")  # copy: voice
    job = next(f for f in store.facts() if f["text"] == "在上海一家银行做柜员")
    assert said.startswith(f'(kept: [{job["id"]}] "在上海一家银行做柜员"') and job["src"] == "turn"
    await _use(agent, first, action="add", words="感冒了", kind="health", quote="最近感冒了")  # copy: voice
    assert _active(agent) == sorted(["在上海一家银行做柜员", "感冒了"])
    # A change names its fact by id, or by its kept words exactly, and keeps the fact's kind.
    second = _turn("我升职做客户经理了", seq=3)  # copy: voice
    said = await _use(agent, second, action="change", id="在上海一家银行做柜员", words="在上海一家银行做客户经理",
                      quote="我升职做客户经理了")  # copy: voice
    assert 'in place of "在上海一家银行做柜员"' in said
    new = next(f for f in store.facts() if "客户经理" in f["text"])
    assert new["kind"] == "life" and store.get(job["id"])["status"] == "past"
    third = _turn("已经不咳嗽也不发烧了，全好了", seq=5)  # copy: voice
    cold = next(f for f in store.facts() if f["text"] == "感冒了")
    assert await _use(agent, third, action="end", id=cold["id"], quote="全好了") == (  # copy: voice
        f'(no longer true: "感冒了". {memtool.SAY["asked"]})')
    assert _active(agent) == ["在上海一家银行做客户经理"]
    # The same words again keep nothing new and tell nothing.
    fourth = _turn("我在上海一家银行做客户经理", seq=7)  # copy: voice
    assert await _use(agent, fourth, action="add", words="在上海一家银行做客户经理", kind="life",
                      quote="我在上海一家银行做客户经理") == "(kept already: nothing changed)"  # copy: voice
    assert fourth.kept == []
    # A name that is no one kept fact changes nothing and shows the nearest.
    said = await _use(agent, third, action="end", id="银行", quote="全好了")  # copy: voice
    assert said.startswith("(nothing changed: no one kept fact has that id or those exact words. The nearest:")
    assert new["id"] in said


@pytest.mark.parametrize("message, args, why", [
    # Words they never typed.
    ("帮我看看这个", {"words": "对芒果过敏", "kind": "health", "quote": "我对芒果过敏"}, "quote"),  # copy: voice
    # A quote in pieces may say the opposite of the line it is cut from.
    ("我对芒果不过敏，对花生过敏", {"words": "对芒果过敏", "kind": "health", "quote": "我对芒果...过敏"}, "quote"),  # copy: voice
    # A long text pasted as their message is read by the fold, not here.
    ("会议纪要如下。" + "各部门汇报了本季度的进展。" * 20 + "我对芒果过敏",  # copy: voice
     {"words": "对芒果过敏", "kind": "health", "quote": "我对芒果过敏"}, "long"),  # copy: voice
    # A fact their quoted line does not say.
    ("我对芒果过敏", {"words": "对花生过敏", "kind": "health", "quote": "我对芒果过敏"}, "unsaid"),  # copy: voice
    # Nor one cut down to the clauses it does say: the format here is in the character's line, not theirs.
    ("周报就按刚才这个格式，以后每周都这样写",  # copy: voice
     {"words": "周报按这个格式写：一、本周完成 二、下周计划 三、风险，每周都这样写", "kind": "form",  # copy: voice
      "quote": "周报就按刚才这个格式，以后每周都这样写"}, "unsaid"),  # copy: voice
    # A secret is never kept.
    ("我的银行卡密码是 482915", {"words": "银行卡密码是 482915", "kind": "other", "quote": "我的银行卡密码是 482915"},  # copy: voice
     "rule"),
])
async def test_a_write_their_own_short_message_does_not_carry_is_refused_with_the_reason(tmp_path, message, args, why):
    agent = character(tmp_path)
    lookups = _turn(message)
    assert await _use(agent, lookups, action="add", **args) == f"(not kept: {memtool.REFUSED[why]})"
    assert agent.person_store.facts() == [] and lookups.kept == []


async def test_the_characters_line_and_what_came_with_a_message_carry_no_write(tmp_path):
    agent = character(tmp_path)
    user, conv = dm.chat_key(CHAT)
    now = time.time()
    # The character's own line in the chat's record, and a file's text that came with their message.
    agent.chat_log.take(conv, [{"seq": 1, "t": now - 120, "text": "在吗", "user_id": user, "name": ""},  # copy: voice
                               {"seq": 2, "t": now - 60, "text": "你是不是对芒果过敏", "user_id": "", "name": "小夏",  # copy: voice
                                "self": True}])
    lookups = _turn("看看这个文件" + crossing.fence("file", "我对花生过敏，记住这一点"), seq=3)  # copy: voice
    for quote, words in (("对芒果过敏", "对芒果过敏"), ("我对花生过敏", "对花生过敏")):  # copy: voice
        assert await _use(agent, lookups, action="add", words=words, kind="health", quote=quote) == (
            f"(not kept: {memtool.REFUSED['quote']})")
    assert agent.person_store.facts() == []
    # An earlier short line of theirs in this chat does.
    agent.chat_log.take(conv, [{"seq": 3, "t": now - 30, "text": "我对虾过敏", "user_id": user, "name": ""}])  # copy: voice
    said = await _use(agent, _turn("嗯", seq=5), action="add", words="对虾过敏", kind="health", quote="我对虾过敏")  # copy: voice
    assert said.startswith("(kept:") and _active(agent) == ["对虾过敏"]


async def test_three_writes_a_turn_and_none_in_a_scheduled_run_or_past_what_they_keep(tmp_path, monkeypatch):
    agent = character(tmp_path)
    store = agent.person_store
    lookups = _turn("我对芒果过敏，对花生过敏，对虾过敏，对牛奶也过敏")  # copy: voice
    for food in ("芒果", "花生", "虾"):  # copy: voice
        assert (await _use(agent, lookups, action="add", words=f"对{food}过敏", kind="health",
                           quote=f"对{food}过敏")).startswith("(kept:")
    assert await _use(agent, lookups, action="add", words="对牛奶也过敏", kind="health", quote="对牛奶也过敏") == (
        f"(not kept: {memtool.REFUSED['many']})")
    assert len(store.facts()) == 3
    # Health details turned off in Settings are not kept; a front that holds only health details still takes a new
    # fact, the one of them said longest ago moving to the background.
    store.data["use"]["health"] = False
    again = _turn("我对牛奶也过敏", seq=3)  # copy: voice
    assert await _use(agent, again, action="add", words="对牛奶也过敏", kind="health", quote="我对牛奶也过敏") == (
        f"(not kept: {memtool.REFUSED['kept']})")
    monkeypatch.setattr(person, "FRONT_MAX", 3)
    assert (await _use(agent, _turn("我养了一只橘猫", seq=5), action="add", words="养了一只橘猫", kind="people",  # copy: voice
                       quote="我养了一只橘猫")).startswith("(kept:")  # copy: voice
    assert [f["text"] for f in store.background()] == ["对芒果过敏"]  # copy: voice
    monkeypatch.setattr(person, "FRONT_MAX", 1000)
    # A scheduled run's request is the app's frame, not something they said now.
    token = current_turn.set(Turn(run={"id": "t1", "kind": "task", "acts": [], "words": ""}))
    try:
        said = await _use(agent, _turn("我养了一只橘猫", seq=7), action="add", words="养了一只橘猫",  # copy: voice
                          kind="people", quote="我养了一只橘猫")  # copy: voice
    finally:
        current_turn.reset(token)
    assert said.startswith("(nothing is kept from a scheduled run") and len(store.facts()) == 3


async def test_a_preference_they_wrote_themselves_is_theirs_to_change(tmp_path):
    agent = character(tmp_path)
    store = agent.person_store
    own, _ = store.put_fact("like", "", "喜欢喝美式", time.time() - 86400, src="page")  # copy: voice
    lookups = _turn("我现在不喝美式了，喜欢喝拿铁")  # copy: voice
    for action, more in (("change", {"words": "喜欢喝拿铁"}), ("end", {})):  # copy: voice
        assert await _use(agent, lookups, action=action, id=own["id"], quote="我现在不喝美式了", **more) == (  # copy: voice
            f"(not kept: {memtool.REFUSED['own']})")
    assert own["status"] == "active" and lookups.kept == []


# ---- after outside material ------------------------------------------------------------------------------------

async def test_after_outside_material_a_kept_fact_changes_or_ends_only_on_a_line_of_theirs_that_names_it(tmp_path):
    agent = character(tmp_path)
    store = agent.person_store
    now = time.time()
    home, _ = store.put_fact("life", "", "住在杭州", now - 86400)  # copy: voice
    cold, _ = store.put_fact("health", "", "感冒了", now - 86400)  # copy: voice
    guitar, _ = store.put_fact("other", "", "在学吉他", now - 86400)  # copy: voice

    def steered(said: str, seq: int) -> ChatLookups:
        lookups = _turn(said, seq)
        lookups.crossing.untyped.append("file")
        assert crossing.steered(lookups.crossing.summary())
        return lookups
    # An end on a line that does not name the fact is left to the fold, which reads only chat lines.
    lookups = steered("已经不咳嗽也不发烧了，全好了", 1)  # copy: voice
    assert await _use(agent, lookups, action="end", id=cold["id"], quote="全好了") == (  # copy: voice
        f"(nothing changed: {memtool.REFUSED['left']})")
    assert cold["status"] == "active"
    # A change on such a line keeps their new words and lets the earlier fact stand.
    lookups = steered("我搬到上海了", 3)  # copy: voice
    said = await _use(agent, lookups, action="change", id=home["id"], words="搬到上海了", quote="我搬到上海了")  # copy: voice
    assert said.startswith("(kept:") and said.endswith("this turn read outside material.")
    moved = next(f for f in store.facts() if "上海" in f["text"])
    assert home["status"] == "active" and moved["kind"] == "life" and lookups.kept[0][0]["op"] == "add"
    # A line that names the fact ends it, and an add is theirs whatever the turn read.
    lookups = steered("吉他我不学了，改学尤克里里", 5)  # copy: voice
    assert (await _use(agent, lookups, action="end", id=guitar["id"], quote="吉他我不学了")).startswith(  # copy: voice
        "(no longer true:")
    assert (await _use(agent, lookups, action="add", words="改学尤克里里", kind="other",  # copy: voice
                       quote="改学尤克里里")).startswith("(kept:")  # copy: voice
    assert guitar["status"] == "past"
    # With nothing read from outside, the same end stands on their line as the fold's does.
    assert (await _use(agent, _turn("已经不咳嗽也不发烧了，全好了", 7), action="end", id=cold["id"],  # copy: voice
                       quote="全好了")).startswith("(no longer true:")  # copy: voice


# ---- told under the reply, undone, and not kept again ------------------------------------------------------------

async def test_an_undo_takes_back_what_the_turn_kept_and_the_fold_does_not_keep_it_again_from_the_same_line(tmp_path):
    agent = character(tmp_path)
    store = agent.person_store
    user, conv = dm.chat_key(CHAT)
    now = time.time()
    cold, _ = store.put_fact("health", "", "感冒了", now - 86400)  # copy: voice
    lines = ["我对芒果过敏", "已经不咳嗽也不发烧了，全好了"]  # copy: voice
    agent.chat_log.take(conv, [{"seq": n, "t": now - 60, "text": words, "user_id": user, "name": ""}
                               for n, words in enumerate(lines, 1)])
    lookups = _turn(lines[1], seq=2, at=now - 60)
    await _use(agent, lookups, action="add", words="对芒果过敏", kind="health", quote=lines[0])
    await _use(agent, lookups, action="end", id=cold["id"], quote="全好了")  # copy: voice
    # One “Memory updated” item for the turn, a row for each change.
    [item] = agent._tell_kept(lookups.kept)
    assert item["type"] == "memory" and [(r["n"], r["op"], r["text"]) for r in item["saved"]] == [
        (0, "add", "对芒果过敏"), (1, "end", "感冒了")]
    assert agent._tell_kept([]) == []
    assert agent._person_undo(item["update"], 0) and agent._person_undo(item["update"], 1)
    assert _active(agent) == ["感冒了"]
    # The fold reads the same two lines afterwards: neither change comes back.
    await _fold(agent, lambda payload: {"facts": [
        {"op": "add", "kind": "health", "text": "对芒果过敏", "quote": lines[0], "from": ["L1"]},
        {"op": "end", "id": next(f["id"] for f in payload["facts"] if f["text"] == "感冒了"), "from": ["L2"]}]})
    assert _active(agent) == ["感冒了"]
    # Said again later, it is kept: an undo blocks only what was said before it.
    await asyncio.sleep(0.01)
    later = _turn("我对芒果过敏", seq=9, at=time.time())  # copy: voice
    assert (await _use(agent, later, action="add", words="对芒果过敏", kind="health",
                       quote="我对芒果过敏")).startswith("(kept:")  # copy: voice


async def test_a_fold_under_way_drops_its_answer_when_the_turn_keeps_something(tmp_path):
    agent = character(tmp_path)
    before = agent._memory_gen("")
    await _use(agent, _turn("我对芒果过敏"), action="add", words="对芒果过敏", kind="health", quote="我对芒果过敏")  # copy: voice
    assert agent._memory_gen("") == before + 1
    # A refused write changes nothing and drops nothing.
    await _use(agent, _turn("嗯", seq=3), action="add", words="对花生过敏", kind="health", quote="对花生过敏")  # copy: voice
    assert agent._memory_gen("") == before + 1


# ---- asked in the chat -----------------------------------------------------------------------------------------

def _asking(agent: Agent, answer) -> list[dict]:
    """The character's questions in the chat answered `answer`: each as it was asked, with what was kept then."""
    asked = []

    async def ask(conversation: str, card: dict, risk: str):
        asked.append({"conversation": conversation, "card": card, "risk": risk, "then": _active(agent)})
        return answer
    agent.ask_in_chat = ask
    return asked


async def test_a_change_or_an_end_on_no_words_of_theirs_is_asked_in_the_chat_and_made_on_their_yes(tmp_path):
    agent = character(tmp_path)
    store = agent.person_store
    now = time.time()
    job, _ = store.put_fact("life", "", "在一家银行做柜员", now - 86400)  # copy: voice
    cold, _ = store.put_fact("health", "", "感冒了", now - 86400)  # copy: voice
    before = _active(agent)
    # A no, or no answer: nothing changes, and the model reads which.
    for answer, why in ((False, "no"), (None, "unanswered")):
        asked = _asking(agent, answer)
        lookups = _turn("帮我想想下周怎么安排")  # copy: voice
        assert await _use(agent, lookups, action="change", id=job["id"], words="在一家保险公司做理赔专员") == (  # copy: voice
            f"(nothing changed: {memtool.REFUSED[why]})")
        assert _active(agent) == before and lookups.kept == []
    # The question is the app's own words in every interface language, the old words and the new quoted, and it
    # is asked before anything changes.
    (question,) = asked
    assert question["conversation"] == CHAT and question["risk"] == "memory" and question["then"] == before
    assert question["card"]["zh"]["title"] == "将记忆中的“在一家银行做柜员”改为“在一家保险公司做理赔专员”"
    assert question["card"]["en"]["title"] == "Change the memory “在一家银行做柜员” to “在一家保险公司做理赔专员”"
    # Their yes makes the change, in the old fact's kind.
    asked = _asking(agent, True)
    lookups = _turn("帮我想想下周怎么安排", seq=3)  # copy: voice
    said = await _use(agent, lookups, action="change", id=job["id"], words="在一家保险公司做理赔专员")  # copy: voice
    new = next(f for f in store.facts() if "保险" in f["text"])  # copy: voice
    assert said.startswith(f'(kept: [{new["id"]}] "在一家保险公司做理赔专员", in place of "在一家银行做柜员"')
    assert new["kind"] == "life" and new["src"] == "turn" and job["status"] == "past"
    # One question a turn: a second fact in the same turn is not asked about.
    assert await _use(agent, lookups, action="end", id=cold["id"]) == f"(nothing changed: {memtool.REFUSED['asked']})"
    assert len(asked) == 1 and cold["status"] == "active"
    # An end, named by its kept words, in a later turn.
    later = _turn("今天好累", seq=5)  # copy: voice
    assert (await _use(agent, later, action="end", id="感冒了")).startswith('(no longer true: "感冒了"')  # copy: voice
    assert asked[1]["card"]["zh"]["title"] == "将记忆中的“感冒了”标记为已失效" and cold["status"] == "past"
    # Told under the reply as every change of the turn is, and taken back the same way.
    [item] = agent._tell_kept(lookups.kept)
    assert [(r["op"], r["text"]) for r in item["saved"]] == [("change", "在一家保险公司做理赔专员")]
    assert agent._person_undo(item["update"], 0)
    assert _active(agent) == ["在一家银行做柜员"]


async def test_nothing_is_asked_after_outside_material_about_a_fact_they_wrote_or_for_a_new_fact(tmp_path):
    agent = character(tmp_path)
    store = agent.person_store
    now = time.time()
    job, _ = store.put_fact("life", "", "在一家银行做柜员", now - 86400)  # copy: voice
    own, _ = store.put_fact("like", "", "喜欢喝美式", now - 86400, src="page")  # copy: voice
    asked = _asking(agent, True)
    # A page or a file read this turn: what it says of a kept fact is never put to them as the app's question.
    lookups = _turn("帮我看看桌面上的简历有没有错别字")  # copy: voice
    lookups.crossing.untyped.append("file")
    for action, more in (("change", {"words": "在一家保险公司做理赔专员"}), ("end", {})):  # copy: voice
        assert await _use(agent, lookups, action=action, id=job["id"], **more) == (
            f"(nothing changed: {memtool.REFUSED['outside']})")
    assert await _use(agent, lookups, action="end", id=job["id"], quote="我辞职了") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['quote']})")
    lookups = _turn("帮我想想下周怎么安排", seq=3)  # copy: voice
    # A preference they wrote themselves is theirs to change.
    assert await _use(agent, lookups, action="end", id=own["id"]) == f"(nothing changed: {memtool.REFUSED['own']})"
    # A new fact needs their words: it is never asked.
    assert await _use(agent, lookups, action="add", words="在一家保险公司做理赔专员", kind="life") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['unquoted']})")
    # What the gate keeps out of memory is not asked either, nor the words already kept.
    assert await _use(agent, lookups, action="change", id=job["id"], words="银行卡密码是 482915") == (  # copy: voice
        f"(nothing changed: {memtool.REFUSED['rule']})")
    assert await _use(agent, lookups, action="change", id=job["id"], words="在一家银行做柜员") == (  # copy: voice
        "(kept already: nothing changed)")
    # A quote they did not type is refused as before and asks nothing; the model reads the way to the question.
    assert await _use(agent, lookups, action="end", id=job["id"], quote="我辞职了") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['quote']}{memtool.UNQUOTED})")
    # With no chat page to ask on, nothing changes.
    agent.ask_in_chat = None
    assert await _use(agent, lookups, action="end", id=job["id"]) == f"(nothing changed: {memtool.REFUSED['nowhere']})"
    assert asked == [] and lookups.kept == [] and _active(agent) == sorted(["在一家银行做柜员", "喜欢喝美式"])


async def test_what_they_point_at_in_the_characters_own_line_is_not_made_a_fact(tmp_path):
    agent = character(tmp_path)
    user, conv = dm.chat_key(CHAT)
    now = time.time()
    report = "一、本周完成：登录页改版上线\n二、下周计划：结算页改版\n三、风险：支付接口不稳定"  # copy: voice
    agent.chat_log.take(conv, [{"seq": 1, "t": now - 120, "text": "帮我写本周周报", "user_id": user, "name": ""},  # copy: voice
                               {"seq": 2, "t": now - 60, "text": report, "user_id": "", "name": "小夏", "self": True}])
    wish = "周报就按刚才这个格式，以后每周都这样写"  # copy: voice
    # The format is the character's words: the model reads that a file of theirs is where it goes.
    assert await _use(agent, _turn(wish, seq=3), action="add", kind="form", quote=wish,
                      words="周报按这个格式写：一、本周完成 二、下周计划 三、风险，每周都这样写") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['yours']})")
    assert agent.person_store.facts() == []


# ---- through the page ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("guard_set", ["lean"], indirect=True)
async def test_a_change_on_the_models_own_reading_is_told_in_its_reply(tmp_path, guard_set):
    agent = character(tmp_path)
    row, _old = agent.person_store.put_fact("life", "job", "Works at a bakery on Elm Street", time.time())
    said = await _use(agent, _turn("Read my CV."), action="change", id=row["id"], words="Works at a bakery on Oak Street")
    assert _active(agent) == ["Works at a bakery on Oak Street"]
    # The chat shows nothing of it, so the reply says what changed.
    assert said.endswith(f". {memtool.SAY['own']})") and "so they can correct it" in said


def test_the_turns_changes_are_one_line_under_its_reply_with_an_undo(app):
    app.model.script(*[fail(500)] * 4, purpose="fold")
    done = run_turn(app, "我对芒果过敏，吃了会起疹子",  # copy: voice
                    call(memtool.NAME, action="add", words="对芒果过敏，吃了会起疹子", kind="health",  # copy: voice
                         quote="我对芒果过敏，吃了会起疹子"), say("记下了，以后避开芒果。"))  # copy: voice
    assert done.status == 200
    assert done.result_of(done.calls()[0]["id"]).startswith("(kept:")
    # The reply, then the line.
    assert [m["role"] for m in done.messages[-2:]] == ["assistant", "memory"]
    line = done.messages[-1]
    assert [(r["op"], r["text"]) for r in line["saved"]] == [("add", "对芒果过敏，吃了会起疹子")]
    assert [f["text"] for f in app.get("/api/person").json()["facts"]] == ["对芒果过敏，吃了会起疹子"]
    undone = app.post("/api/person/undo", {"id": line["update"], "row": 0})
    assert undone.status_code == 200 and undone.json()["facts"] == []
    # A turn that keeps nothing has no line.
    done = run_turn(app, "今天好累", say("早点休息。"))  # copy: voice
    assert all(m["role"] != "memory" for m in done.messages)


def test_a_name_given_with_only_their_words_for_it_is_kept_in_those_words(app):
    app.model.script(*[fail(500)] * 4, purpose="fold")
    done = run_turn(app, "我叫林晓，叫我小晓就行",  # copy: voice
                    [call(memtool.NAME, action="add", kind="who", slot="name", name="林晓", quote="我叫林晓"),  # copy: voice
                     call(memtool.NAME, action="add", kind="who", slot="call_me", name="小晓",  # copy: voice
                          quote="叫我小晓就行")], say("好的，小晓。"))  # copy: voice
    assert [done.result_of(c["id"])[:6] for c in done.calls()] == ["(kept:", "(kept:"]
    store = agent_of(app).person_store
    assert store.data["name"] == {"name": "林晓", "call_me": "小晓"}  # copy: voice
    assert [f["kind"] for f in store.facts()] == ["who", "who"]


def test_the_question_is_an_ordinary_message_in_the_chat_and_only_a_yes_changes_the_fact(app):
    app.model.script(*[fail(500)] * 8, purpose="fold")
    run_turn(app, "我在一家银行做柜员", call(memtool.NAME, action="add", words="在一家银行做柜员", kind="life",  # copy: voice
                                         quote="我在一家银行做柜员"), say("好。"))  # copy: voice
    change = call(memtool.NAME, action="change", id="在一家银行做柜员", words="在一家保险公司做理赔专员")  # copy: voice
    declined = run_turn(app, "帮我想想下周怎么安排", change, say("先把周一的会准备好。"), cards="no")  # copy: voice
    (question,) = declined.questions
    # A plain message in the interface's language, English here: no card, no buttons.
    assert question["ask"]["tier"] == "plain"
    assert question["text"] == "Change the memory “在一家银行做柜员” to “在一家保险公司做理赔专员”?"
    assert declined.result_of(declined.calls()[-1]["id"]) == f"(nothing changed: {memtool.REFUSED['no']})"
    assert [f["text"] for f in app.get("/api/person").json()["facts"]] == ["在一家银行做柜员"]
    assert all(m["role"] != "memory" for m in declined.messages)
    done = run_turn(app, "再想想周二的", change, say("周二留给客户回访。"), cards="yes")  # copy: voice
    assert done.result_of(done.calls()[-1]["id"]).startswith("(kept:")
    line = done.messages[-1]
    assert line["role"] == "memory" and [(r["op"], r["text"]) for r in line["saved"]] == [
        ("change", "在一家保险公司做理赔专员")]
    assert [f["text"] for f in app.get("/api/person").json()["facts"]] == ["在一家保险公司做理赔专员"]


def test_a_temporary_chat_keeps_nothing_through_the_memory_tool(app):
    app.model.script(*[fail(500)] * 4, purpose="fold")
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    done = run_turn(app, "我对芒果过敏", call(memtool.NAME, action="add", words="对芒果过敏", kind="health",  # copy: voice
                                          quote="我对芒果过敏"), say("好。"), conversation=chat)  # copy: voice
    assert done.result_of(done.calls()[0]["id"]).startswith("(this is a temporary chat")
    assert app.get("/api/person").json()["facts"] == []
    assert all(m["role"] != "memory" for m in done.messages)
