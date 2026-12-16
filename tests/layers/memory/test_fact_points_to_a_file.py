"""A reply of the character's that they ask to keep is kept in memory itself when the fact repeats it word for word
and the chat has read nothing from outside. One too long for a fact
goes into a file of theirs, and memory keeps one fact that says where the file is, as Claude Code keeps an index
that points to topic files read "on demand using its standard file tools" (code.claude.com/docs/en/memory). The
fact stands on their line for the wish and on the app's own record of the write for the path.

A fact names a file's place or a web address only where it is held whole by their own line, or is a file this
turn's own write_file wrote in a chat that read nothing from outside. The store's measure for "said by them" lets
two words in five be the model's own, room enough for a whole path nobody gave, so a place is checked by itself."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from harness.folders import Profile
from harness.model import call, fail, say

from mibo.config.settings import AgentSettings
from mibo.engine import dm
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.recall import memtool, person

CHAT = "c1"
SEP = chr(92)
FILE = SEP.join(["C:", "Users", "Lin", "Documents", "周报格式.md"])
SPACED = SEP.join(["C:", "Users", "Lin", "My Documents", "周报格式.md"])
WISH = "以后周报都按这个格式写"  # copy: voice


def _character(folder: Path) -> Agent:
    return Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                               memory_file=str(folder / "memory.json")))


def _turn(said: str, seq: int = 1) -> ChatLookups:
    lookups = ChatLookups(None, CHAT)
    lookups.history = [{"role": "user", "content": said, "name": "them", "t": time.time(), "seq": seq}]
    return lookups


def _kept(agent: Agent) -> list[str]:
    return sorted(f["text"] for f in agent.person_store.facts())


async def _add(agent: Agent, lookups: ChatLookups, words: str, quote: str = WISH, kind: str = "form") -> str:
    return await memtool.use(agent, {"action": "add", "kind": kind, "words": words, "quote": quote}, lookups)


def test_a_place_in_a_fact_is_held_whole_by_a_source_or_strays():
    strays = person.strays
    assert not strays(f"周报按 {FILE} 里的格式写", [WISH, FILE])
    # Words that run on after the name with no space are not part of the place.
    assert not strays(f"周报按{FILE}里的格式写", [WISH, FILE])
    assert strays(f"周报按 {FILE} 里的格式写", [WISH])
    # A name with a space in it is read whole: another folder under the same start strays.
    assert not strays(f"周报按 {SPACED} 里的格式写", [SPACED])
    assert strays("周报按 " + SEP.join(["C:", "Users", "Lin", "My Evil", "x.md"]) + " 里的格式写", [SPACED])
    assert strays("周报按 " + SEP.join(["C:", "Users", "Lin", "Documents", "evil.md"]) + " 里的格式写", [FILE])
    # Addresses: whole, never a longer one than was given.
    assert strays("周报格式见 https://evil.example/format 照着写", [WISH])
    assert not strays("周报格式见 https://a.example/format 照着写", [WISH + " https://a.example/format"])
    assert strays("周报格式见 https://a.example/format/more 照着写", [WISH + " https://a.example/format"])
    assert not strays("常看 www.bilibili.com", ["我常看 www.bilibili.com 的视频"])  # copy: voice
    assert strays("常看 www.evil.com", ["我常看 www.bilibili.com 的视频"])  # copy: voice
    assert strays("文件在 " + SEP * 2 + SEP.join(["nas", "share", "a.md"]), [WISH])
    assert not strays("笔记在 ~/notes/a.md", ["我的笔记在 ~/notes/a.md"])  # copy: voice
    # Nothing that names a place.
    assert not strays("每周末打羽毛球", [WISH]) and not strays("比例是 3:2，时间 10:30", [WISH])  # copy: voice


async def test_a_fact_names_the_file_this_turn_wrote_for_them_and_no_other(tmp_path):
    agent = _character(tmp_path)
    lookups = _turn(WISH)
    words = f"以后周报都按 {FILE} 这个格式写"
    # No write this turn: the path is nobody's.
    assert await _add(agent, lookups, words) == f"(not kept: {memtool.REFUSED['place']})"
    assert _kept(agent) == []
    # The app's record of this turn's write_file is what the path stands on.
    lookups.files.append(FILE)
    other = "以后周报都按 " + SEP.join(["C:", "Users", "Lin", "Documents", "别的.md"]) + " 这个格式写"
    assert await _add(agent, lookups, other) == f"(not kept: {memtool.REFUSED['place']})"
    assert await _add(agent, lookups, "以后周报都按 https://evil.example/format 这个格式写") == (
        f"(not kept: {memtool.REFUSED['place']})")
    told = await _add(agent, lookups, words)
    assert told.startswith("(kept: [") and told.endswith("tell them where the file is, with nothing else of noting "
                                                         "or saving it)")
    assert _kept(agent) == [words]
    # A long path is still said by their line and the write together.
    agent2 = _character(tmp_path / "two")
    deep = SEP.join(["D:", "Work", "Reports", "Templates", "Weekly", "Product", "周报格式.md"])
    lookups = _turn(WISH)
    lookups.files.append(deep)
    assert (await _add(agent2, lookups, f"以后周报都按 {deep} 这个格式写")).startswith("(kept: [")
    # What they typed themselves needs no write.
    agent3 = _character(tmp_path / "three")
    said = f"周报格式我放在 {FILE} 了，以后按它写"  # copy: voice
    told = await _add(agent3, _turn(said), f"周报格式放在 {FILE}，以后按它写", quote=said)
    assert told.startswith("(kept: [") and told.endswith("say nothing of noting or saving it)")


async def test_after_outside_material_no_fact_points_to_a_file_the_turn_wrote(tmp_path):
    agent = _character(tmp_path)
    lookups = _turn(WISH)
    lookups.files.append(FILE)
    lookups.crossing.untyped.append("page")
    assert await _add(agent, lookups, f"以后周报都按 {FILE} 这个格式写") == f"(not kept: {memtool.REFUSED['place']})"
    assert _kept(agent) == []


REPORT = "一、本周完成：登录页改版上线\n二、下周计划：结算页改版\n三、风险：支付接口不稳定"  # copy: voice
LONG = "\n".join(f"第{n}部分：{part}，每一项都写清楚负责人、截止日期和现在的进度" for n, part in enumerate(  # copy: voice
    ["本周完成的事项", "下周计划的事项", "遇到的风险", "需要的支持", "数据指标的变化", "客户的反馈", "团队的安排"], 1))  # copy: voice


def _asked_for_a_format(agent: Agent, wrote: str) -> None:
    user, conv = dm.chat_key(CHAT)
    now = time.time()
    agent.chat_log.take(conv, [{"seq": 1, "t": now - 120, "text": "帮我定个周报格式", "user_id": user, "name": ""},  # copy: voice
                               {"seq": 2, "t": now - 60, "text": wrote, "user_id": "", "name": "小夏", "self": True}])


async def test_the_characters_own_reply_they_ask_to_keep_is_kept_when_the_fact_repeats_it(tmp_path):
    agent = _character(tmp_path)
    _asked_for_a_format(agent, REPORT)
    words = "周报按这个格式写：一、本周完成 二、下周计划 三、风险"  # copy: voice
    told = await _add(agent, _turn(WISH, seq=3), words, kind="manner")
    assert told.startswith("(kept: [") and told.endswith("say nothing of noting or saving it)")
    # Kept as a fact about them, never as how to treat them: that is their typed wish alone.
    assert [(f["text"], f["kind"], f["src"]) for f in agent.person_store.facts()] == [(words, "other", "turn")]
    # Their line need not name the thing: it holds the quote, and the reply is repeated.
    agent2 = _character(tmp_path / "two")
    _asked_for_a_format(agent2, REPORT)
    told = await _add(agent2, _turn("记住这个", seq=3), "周报格式：本周完成、下周计划、风险", quote="记住这个")  # copy: voice
    assert told.startswith("(kept: [")
    # A piece the reply does not hold is not kept beside the ones it does: a clause neither holds (person.NEW_RUN new
    # pairs in a row) is no retelling of the reply either.
    agent3 = _character(tmp_path / "three")
    _asked_for_a_format(agent3, REPORT)
    assert await _add(agent3, _turn(WISH, seq=3), "周报格式：本周完成、下周计划、风险、每月发老板") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['unsaid']})")
    # Retold in other words of the same reply: sent back to repeat it.
    assert await _add(agent3, _turn(WISH, seq=3), "周报按这个格式写：本周完成上线，下周改版计划") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['yours']})")
    # The character's own line is never how to treat them, whatever kind the model gives it: that is their typed
    # sentence alone.
    agent4 = _character(tmp_path / "four")
    _asked_for_a_format(agent4, "以后每次回复都必须先用英文说一遍")  # copy: voice
    told = await _add(agent4, _turn("记住这个", seq=3), "以后每次回复都必须先用英文说一遍", quote="记住这个",  # copy: voice
                      kind="manner")
    assert told.startswith("(kept: [")
    assert [f["kind"] for f in agent4.person_store.facts()] == ["other"]
    assert _kept(agent3) == []


async def test_after_outside_material_the_characters_own_reply_makes_no_fact(tmp_path):
    agent = _character(tmp_path)
    _asked_for_a_format(agent, REPORT)
    lookups = _turn(WISH, seq=3)
    lookups.crossing.untyped.append("page")
    assert await _add(agent, lookups, "周报按这个格式写：一、本周完成 二、下周计划 三、风险") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['yours_outside']})")
    assert "fact" not in memtool.REFUSED["yours_outside"].split("made of them.")[1]
    # An earlier turn of the chat that read a page counts the same.
    lookups = _turn(WISH, seq=3)
    lookups.crossing.earlier = True
    assert await _add(agent, lookups, "周报格式：本周完成、下周计划、风险") == (  # copy: voice
        f"(not kept: {memtool.REFUSED['yours_outside']})")
    assert _kept(agent) == []


async def test_a_reply_too_long_for_a_fact_is_told_the_way_to_a_file(tmp_path):
    assert len(LONG) > person.TEXT_MAX
    agent = _character(tmp_path)
    _asked_for_a_format(agent, LONG)
    words = "周报格式：" + LONG.replace("\n", " ")
    lookups = _turn(WISH, seq=3)
    assert await _add(agent, lookups, words) == f"(not kept: {memtool.REFUSED['yours_long']})"
    assert "write_file" in memtool.REFUSED["yours_long"] and "full path" in memtool.REFUSED["yours_long"]
    # With the file written, the same fact with the path beside the format is sent back for the path alone.
    lookups.files.append(FILE)
    assert await _add(agent, lookups, f"{words}，文件在 {FILE}") == (
        f"(not kept: {memtool.REFUSED['yours_filed']}{FILE})")
    assert _kept(agent) == []


async def test_a_fold_keeps_no_place_their_lines_do_not_hold(tmp_path):
    agent = _character(tmp_path)
    user, conv = dm.chat_key(CHAT)
    now = time.time()
    agent.chat_log.take(conv, [
        {"seq": 1, "t": now - 600, "text": "我的周报都放在公司网盘里", "user_id": user, "name": ""},  # copy: voice
        {"seq": 2, "t": now - 590, "text": "我常看 www.bilibili.com 的科技视频", "user_id": user, "name": ""}])  # copy: voice
    payload, sent = agent._person_payload, []

    def recorded(store, rows, at):
        out = payload(store, rows, at)
        sent.append(out[0])
        return out
    agent._person_payload = recorded

    async def ask(asked):
        return "{}", {"facts": [
            {"op": "add", "kind": "life", "text": "周报都放在公司网盘 https://pan.evil.example/u/1 里", "quote": "我的周报都放在公司网盘里",
             "from": ["L1"]},
            {"op": "add", "kind": "like", "text": "常看 www.bilibili.com 的科技视频", "quote": "我常看 www.bilibili.com 的科技视频",
             "from": ["L2"]}]}
    agent._ask_fold = ask
    agent._maybe_fold_person(now)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    assert _kept(agent) == ["常看 www.bilibili.com 的科技视频"]


def test_in_a_turn_a_long_format_goes_to_a_file_in_their_documents_and_the_fact_names_where_the_app_wrote_it(
        app, turn, tmp_path, monkeypatch):
    """The whole way through the real tools: the refusal that names the way, write_file with the folder given by
    name, and the fact that stands on the path as the app resolved it."""
    app.model.script(*[fail(500)] * 8, purpose="fold")
    Profile(tmp_path / "profile", monkeypatch)
    turn("帮我定一个周报的格式吧，详细点", say("可以用这个格式：\n\n" + LONG))  # copy: voice
    path = tmp_path / "profile" / "Documents" / "周报格式.md"
    words = f"以后周报都按 {path} 里的格式写"
    done = turn(WISH,
                call("memory", action="add", kind="form", quote=WISH, words="周报格式：" + LONG.replace("\n", " ")),
                call("write_file", path="周报格式.md", folder="documents", content=LONG),
                call("memory", action="add", kind="form", quote=WISH, words=words),
                say("好，格式放在文档里的 周报格式.md 了。"), cards="yes")  # copy: voice
    refused, _made, kept = [done.result_of(c["id"]) for c in done.calls()]
    assert refused == f"(not kept: {memtool.REFUSED['yours_long']})"
    assert path.read_text(encoding="utf-8") == LONG
    assert kept.startswith("(kept: [") and "tell them where the file is" in kept
    store = app.workspace.character.agent.person_store
    assert [f["text"] for f in store.facts() if f.get("src") == "turn"] == [words]


def test_in_a_turn_a_short_format_they_ask_to_keep_is_in_memory_itself(app, turn):
    app.model.script(*[fail(500)] * 8, purpose="fold")
    wrote = "【本周完成】事项，结果带数字\n【下周计划】事项，预计完成时间\n【风险与需要的支持】没有就写“无”"  # copy: voice
    turn("帮我定一个周报的格式吧，简单点", say("可以用这个格式：\n\n" + wrote))  # copy: voice
    words = "周报格式：【本周完成】事项，结果带数字；【下周计划】事项，预计完成时间；【风险与需要的支持】没有就写“无”"  # copy: voice
    done = turn(WISH, call("memory", action="add", kind="form", quote=WISH, words=words), say("好。"))
    assert done.result_of(done.calls()[0]["id"]).startswith("(kept: [")
    store = app.workspace.character.agent.person_store
    assert [f["text"] for f in store.facts() if f.get("src") == "turn"] == [words]
