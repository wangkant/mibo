"""The chat's context in the model's window (context design, stage S5): the turn context, filled memory first, then
the day, the finds and the steps of the latest replies (a step not done read back as not done), never takes more
than its share C, at a small window or a
large one; a model whose window cannot hold the chat's system prompt and tools even at their smallest
(tests/layers/chat/test_setup_fits.py) is refused before any request, with its own error; the chat's gauge is the last request's prompt tokens over the input limit; “Summarize now” makes the older
turns one checkpoint now, and “Clear context” leaves the model none of the earlier turns while the page and the memory keep
them, after a restart too. What the block leaves out of the kept facts it counts, and the memory tool reads them:
by their words, ten at most, each with its id; by that id; and all of them by kind with no words."""
from __future__ import annotations

import json
import os
import random
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.app import App
from harness.character import agent_of
from harness.clock import Clock
from harness.folders import granted
from harness.model import call, fail, say, text, tokens
from harness.page import measured
from harness.turn import run_turn

from mibo.config import prompts
from mibo.engine import catalog
from mibo.engine.prompt import _CHECKPOINT_OPEN, _LAST_SAID_HEAD, _TURN_CONTEXT_OPEN
from mibo.feed import today
from mibo.model import context, turnctx
from mibo.recall import memtool, pastchats, person, personview
from mibo.skills import store
from mibo.store import paths
from mibo.store.library import Item, Library
from mibo.text.channels import chat_key
from mibo.text.textproc import USER_DATA_CLOSE, USER_DATA_OPEN

# Things the person told it, each a line of the memory block.
FACTS = ["在一家做芯片设计的公司做验证工程师，每天要跑很多仿真", "室友小雅是学医的，经常上夜班", "喜欢吃重庆小面，尤其是豌杂面",
         "对花生过敏，吃到会起疹子", "不喜欢太吵的电子音乐", "妈妈在成都开一家小茶馆", "养了一只叫年糕的橘猫，三岁",
         "周末在学日语，准备明年七月考N2", "最好的朋友阿杰在深圳做游戏策划", "最喜欢的电影是《海上钢琴师》，看过五遍",
         "住在杭州西湖区，离公司骑车二十分钟", "每周三晚上去打羽毛球", "爸爸退休了，在老家种橘子", "没有车，出门靠地铁和共享单车",
         "不吃香菜", "早上一定要喝一杯燕麦拿铁", "存钱想明年秋天去冰岛看极光", "领导姓陈，人不错但开会很长",
         "最近在读刘慈欣的短篇集", "经常一点以后才睡，想改掉", "玩塞尔达玩了两百小时", "表妹今年高考，想学建筑",
         "老家在四川眉山", "阳台上养了三盆多肉和一棵柠檬树"]
SUMMARY = say("Threads:\n- 公园散步与银杏\nTheir words:\n- (none)\nMood: 轻松")
ZH = "今天下午我们去公园散步，路上看到很多银杏叶已经黄了，风一吹就落下来，像下了一场金色的雨，真好看。"


def _setup(app, window: int) -> None:
    """The stand-in's window, measured as the start's check keeps it; the memory fold fails once and waits, and
    any checkpoint the chat writes on its own is one summary."""
    app.model.window = window
    measured(app, context=window)
    app.model.script(fail(500), purpose="fold")
    app.model.script(*[SUMMARY] * 10, purpose="compact")


def _half_past(monkeypatch) -> Clock:
    """The harness clock half a second past a whole second, so the page's times, kept to the second, fall before
    a mark made at the same now."""
    return Clock(monkeypatch, int(time.time()) + 0.5)


def _pkey(app) -> str:
    return chat_key(app.workspace._main.conversation)[1]


def _turn_context(body: dict) -> str:
    """The turn context, which comes before the person's words in their last turn."""
    content = body["messages"][-1]["content"]
    return content[content.index(_TURN_CONTEXT_OPEN):content.index(USER_DATA_OPEN)].removesuffix("\n\n")


def _looked_up(n: int) -> list[dict]:
    """A reply that searched the past chats six times first: six long steps behind it."""
    return [[call(pastchats.NAME, query=f"第{n}次：{ZH}{k}") for k in range(6)], say(f"找到了，第{n}次。")]


@pytest.mark.parametrize("window", [16384, 65536, 1048576])
def test_the_turn_context_stays_within_its_share_memory_first_at_any_window(app, turn, window, monkeypatch):
    _setup(app, window)
    store.write(app.home, "Tide notes", "Notes on the tides. Use when they ask about the tides.", "Read the table.")
    # The room each turn's context was given and what the set-up had given up, as the turn itself counted them.
    built, build = [], type(agent_of(app))._build_dm_prompt
    monkeypatch.setattr(type(agent_of(app)), "_build_dm_prompt",
                        lambda self, history, **given: built.append(given) or build(self, history, **given))
    app.model.script(*[fail(500)] * len(FACTS), purpose="fold")
    for fact in FACTS:
        assert app.post("/api/person/add", {"text": fact}).status_code == 200
    for n in range(6):
        assert turn(f"帮我找找第{n}次聊公园的记录", *_looked_up(n)).status == 200
    done = turn("周末去公园看银杏吧，顺便吃碗小面", say("好呀。"))
    (body,) = done.asked()
    held, given = _turn_context(body), built[-1]
    # The lists modules add (the skills that can be loaded, the open places) keep their own room; after them comes only
    # the end of its last reply, which the share holds.
    added = "".join(f"\n\n{line}" for line in turnctx.lines("", _pkey(app), given["window"], given["cut"]))
    held, said = held.rsplit("\n\n", 1)
    assert added and held.endswith(added) and said == f"{_LAST_SAID_HEAD}找到了，第5次。"
    assert context.text_tokens(held.removesuffix(added) + said) <= given["room"]
    # The memory block is filled first: at the smallest window it still holds what they told it.
    assert "<about_them>" in held and sum(fact in held for fact in FACTS) >= 3
    # With room left, the newest reply's calls reach the model: kept in the history, or as its step line where its
    # rounds were cut.
    if window == 1048576:
        assert ("第5次" in held.partition("[Steps behind")[2]
                or "第5次" in json.dumps(body["messages"][:-1], ensure_ascii=False))


def test_a_model_whose_window_cannot_hold_the_setup_is_refused_before_any_request(app, turn):
    # At 6K even the smallest set-up passes its share for refusal on every system (test_setup_fits.py).
    _setup(app, 6144)
    done = run_turn(app, "你好")
    assert done.status == 400 and done.asked() == []
    (said,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert said["failed"] == "model_window_small"


@pytest.mark.parametrize("earlier", [0, 3])
def test_at_an_8k_window_the_turn_context_carries_what_they_asked_it_to_keep_to(app, turn, earlier):
    _setup(app, 8192)
    store, now = agent_of(app).person_store, time.time()
    store.put_fact("health", "", "对花生过敏，吃到会起疹子", now)  # copy: voice
    store.put_fact("like", "", "喜欢吃重庆小面", now)  # copy: voice
    agent_of(app)._save_person()
    for said, answer in [("早", "早。"), ("在干嘛", "看书。"), ("什么书", "一本小说。")][:earlier]:  # copy: voice
        turn(said, say(answer))
    (body,) = turn("推荐个晚饭", say("小面吧。")).asked()
    held = _turn_context(body)
    always = held.partition("Always keep to these")[2].partition("\n\n")[0]
    assert '"对花生过敏，吃到会起疹子" (health' in always
    assert body["messages"][-1]["content"].endswith(f"{USER_DATA_OPEN}推荐个晚饭{USER_DATA_CLOSE}")


def test_the_turn_contexts_floor_leaves_the_budget_as_it_was_from_16k_up(app):
    for window in (16384, 32768, 131072):
        _setup(app, window)
        agent = agent_of(app)
        plan = agent._history_plan((agent._dm_system(), agent._offered_tools()))[0]
        share = round(0.15 * plan.available)
        assert share > context.TURN_LEAST and plan.turn == min(share, 2000)
        # The stand-in's service reads no prefix from a cache.
        assert plan.history == min(round(0.45 * plan.available), context.UNCACHED_HISTORY)


def test_the_gauge_is_the_last_requests_prompt_tokens_over_the_input_limit(app, turn):
    _setup(app, 65536)
    assert app.get("/api/chat/context").json()["known"] is False
    turn("你好", say("你好呀。"))
    (body,) = turn(f"讲讲{ZH}", say("好的。")).asked()
    gauge = app.get("/api/chat/context").json()
    agent = agent_of(app)
    limit = agent._history_plan((agent._dm_system(), agent._offered_tools()))[0].limit
    assert gauge["tokens"] == tokens(body) and gauge["limit"] == limit and not gauge["estimated"]
    assert gauge["percent"] == round(100 * tokens(body) / limit)
    assert set(gauge["parts"]) == {"system", "tools", "memory", "summary", "recent"}
    assert abs(sum(gauge["parts"].values()) - gauge["tokens"]) <= len(gauge["parts"])


def test_compact_now_makes_the_older_turns_one_checkpoint_that_the_next_request_holds(app, turn):
    _setup(app, 65536)
    turn("第一句话", say("第一句回答"))
    assert app.post("/api/chat/compact").json()["compacted"] is False
    for n in range(4):
        turn(f"第{n}句：{ZH}", say(f"回答{n}"))
    before = app.get("/api/chat/context").json()
    assert app.post("/api/chat/compact").json() == {"compacted": True}
    summary = app.get("/api/chat/history").json()["summary"]
    assert "公园散步" in summary["text"]
    after = app.get("/api/chat/context").json()
    assert after["estimated"] and after["tokens"] < before["tokens"] and after["parts"]["summary"] > 0
    (body,) = turn("还记得吗", say("记得。")).asked()
    sent = json.dumps(body["messages"], ensure_ascii=False)
    assert body["messages"][1]["content"].startswith(_CHECKPOINT_OPEN) and "公园散步" in sent
    assert "第一句话" not in sent and f"第0句：{ZH}" not in sent and f"第3句：{ZH}" in sent


def test_clearing_the_context_leaves_the_model_no_earlier_turns_and_the_page_and_memory_keep_them(app, turn, model,
                                                                                                 monkeypatch):
    clock = _half_past(monkeypatch)
    _setup(app, 65536)
    app.model.script(fail(500), purpose="fold")
    app.post("/api/person/add", {"text": "养了一只叫年糕的橘猫"})
    for n in range(3):
        turn(f"第{n}句：{ZH}", say(f"回答{n}"))
    cleared = app.post("/api/chat/clear").json()
    assert cleared["ok"] and cleared["summary"]["cleared"] and not cleared["summary"]["text"]
    assert app.get("/api/chat/context").json()["held"] is False
    # The page keeps its messages' times to the second: the next one comes a second after the mark.
    clock.move(1)
    (body,) = turn("我们刚才聊了什么", say("从这里开始。")).asked()
    sent = json.dumps(body["messages"][1:], ensure_ascii=False).partition(_TURN_CONTEXT_OPEN)[0]
    assert len(body["messages"]) == 2 and "第0句" not in sent and _CHECKPOINT_OPEN not in sent
    shown = [m["text"] for m in app.get("/api/chat/history").json()["messages"]]
    assert f"第0句：{ZH}" in shown and "年糕" in _turn_context(body)
    # The mark holds when the chat comes back from the page's copy.
    app.close()
    for found in app.home.rglob("recent.json"):
        found.unlink()
    again = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0").open()
    try:
        (body,) = run_turn(again, "继续", say("好。")).asked()
        sent = json.dumps(body["messages"], ensure_ascii=False)
        assert "第0句" not in sent and "我们刚才聊了什么" in sent
    finally:
        again.close()


def _kept(n: int, t: float) -> dict:
    """A kept fact of words no other shares, as the store keeps one."""
    words = "".join(random.Random(n).sample(HAN, 8))
    return {"id": f"f{n}", "kind": "other", "slot": "", "text": f"记得{words}", "at": t, "born": t, "src": "fold",
            "imp": 3, "status": "active", "conv": "", "refs": []}


HAN = "山水风云花草鸟鱼虫石竹梅兰菊松柏桃李杏枫雪霜雨雷电星月日光影声色香味书画琴棋诗酒茶歌舞剑灯船桥塔楼亭台阁"


def test_a_kept_fact_outside_the_block_is_found_by_the_search_the_frame_sends_the_model_to(app, turn):
    _setup(app, 16384)
    turn("你好", say("你好呀。"))
    store, now = agent_of(app).person_store, time.time()
    # Three hundred kept facts; the one asked about is the oldest, so the block at this window leaves it out.
    store.data["facts"] = [{**_kept(0, now - 200 * 86400), "kind": "life", "text": "养了一只叫豆豆的柯基"},
                           *(_kept(n, now - n) for n in range(1, 300))]
    agent_of(app)._save_person()
    done = turn("周末去哪儿玩", call(pastchats.NAME, query="豆豆 柯基"), say("带豆豆去公园吧。"))
    held = _turn_context(done.asked()[0])
    assert "豆豆" not in held and "more is kept" in held and "search_past_chats" in held
    assert "everything you know" not in held
    found = done.result_of(done.calls()[0]["id"])
    assert found.startswith("Kept about them") and '- [f0] "养了一只叫豆豆的柯基" (life, kept ' in found
    # Under the reply: what the turn looked up, and nothing else.
    assert done.entries[-1]["memory"]["used"] == [{"id": "f0", "text": "养了一只叫豆豆的柯基"}]


def test_a_reply_that_shares_words_with_a_kept_fact_lists_nothing_it_did_not_look_up(app, turn):
    _setup(app, 65536)
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "每周三晚上去打羽毛球"}).status_code == 200
    done = turn("有点累", say("今天晚上早点睡吧，明天周三还要上班呢。"))
    assert "羽毛球" in _turn_context(done.asked()[0]) and "memory" not in done.entries[-1]


def test_a_search_with_no_words_lists_everything_kept_by_kind_with_its_day(app, turn):
    kept = (("health", "对花生过敏"), ("like", "喜欢吃重庆小面"), ("life", "养了一只叫年糕的橘猫"))
    # The judge files each as a fold files their lines, before the chat's own fold is set to fail.
    app.model.script(*[text(json.dumps({"facts": [{"op": "add", "kind": kind, "text": fact, "quote": fact,
                                                   "from": ["L1"]}]}, ensure_ascii=False)) for kind, fact in kept],
                     purpose="fold")
    # The day they were kept on, and the next where midnight comes between.
    days = [time.strftime("%Y-%m-%d")]
    for _kind, fact in kept:
        assert app.post("/api/person/add", {"text": fact}).status_code == 200
    days.append(time.strftime("%Y-%m-%d"))
    _setup(app, 65536)
    done = turn("你都记得我哪些事？", call(pastchats.NAME, query=""), say("记得不少呢。"))
    found = done.result_of(done.calls()[0]["id"])
    assert found.startswith("Everything kept about them, by kind")
    assert [re.sub(r"\[f[0-9a-f]{10}\] ", "", line).split(" (")[0] for line in found.splitlines()[1:]] == [
        '- "对花生过敏"', '- "喜欢吃重庆小面"', '- "养了一只叫年糕的橘猫"']
    assert all(any(f"kept {day}, still true)" in line for day in days) for line in found.splitlines()[1:])
    assert "memory" not in done.entries[-1]


def test_the_block_counts_the_kept_facts_it_leaves_out_and_the_memory_tool_reads_them_with_their_ids(app, turn):
    _setup(app, 65536)
    turn("你好", say("你好呀。"))
    store, now = agent_of(app).person_store, time.time()
    # Three hundred kept facts, more than the turn's share holds; the one asked about is the oldest.
    store.data["facts"] = [{**_kept(0, now - 200 * 86400), "kind": "life", "text": "养了一只叫豆豆的柯基"},
                           *(_kept(n, now - n) for n in range(1, 300))]
    # Said again a month after it was kept.
    store.data["facts"][1].update(born=now - 40 * 86400, at=now - 5 * 86400)
    agent_of(app)._save_person()
    done = turn("周末去哪儿玩", call(memtool.NAME, action="read", words="豆豆 柯基"),
                call(memtool.NAME, action="read", id="f1"), call(memtool.NAME, action="read", id="f999"),
                say("带豆豆去公园吧。"))
    (first, *_) = done.asked()
    assert memtool.NAME in [t["function"]["name"] for t in first["tools"]]
    held = _turn_context(first)
    (left_out,) = re.findall(r"\((\d+) more kept facts are not shown here: the memory tool reads them\)", held)
    shown = sum(f'"{f["text"]}"' in held for f in store.facts())
    assert "豆豆" not in held and 0 < shown < 300 and int(left_out) == 300 - shown
    by_words, by_id, no_such = (done.result_of(c["id"]) for c in done.calls())
    day = time.strftime("%Y-%m-%d", time.localtime(now - 200 * 86400))
    assert by_words.splitlines() == [personview._KEPT_HEAD,
                                     f'- [f0] "养了一只叫豆豆的柯基" (life, kept {day}, still true)']
    kept, said = (time.strftime("%Y-%m-%d", time.localtime(now - n * 86400)) for n in (40, 5))
    assert by_id.splitlines()[1] == f'- [f1] "{store.get("f1")["text"]}" (other, kept {kept}, last said {said}, still true)'
    assert no_such == "(no kept fact has that id: read by its words)"
    # Under the reply: the facts the read by words named.
    assert done.entries[-1]["memory"]["used"] == [{"id": "f0", "text": "养了一只叫豆豆的柯基"}]


def test_a_read_by_words_hands_over_ten_facts_at_most_and_one_with_no_words_lists_them_by_kind(app, turn):
    _setup(app, 65536)
    turn("你好", say("你好呀。"))
    store, now = agent_of(app).person_store, time.time()
    store.data["facts"] = [{**_kept(n, now - n), "text": f"第{n}次去看了银杏"} for n in range(30)]
    store.data["facts"].append({**_kept(30, now - 90 * 86400), "text": "以前住在银杏路", "status": "past",
                                "until": now - 30 * 86400})
    agent_of(app)._save_person()
    done = turn("银杏", call(memtool.NAME, action="read", words="银杏"), call(memtool.NAME, action="read"),
                say("嗯。"))
    by_words, listing = (done.result_of(c["id"]) for c in done.calls())
    assert len(by_words.splitlines()) == 1 + personview.READ == 11
    assert listing.startswith("Everything kept about them, by kind") and len(listing.splitlines()) == 31
    assert "no longer true since" not in listing and all(line.startswith("- [f") for line in listing.splitlines()[1:])
    # A fact no longer true is found by its words, and said to be so.
    done = turn("以前", call(memtool.NAME, action="read", words="银杏路"), say("嗯。"))
    assert '- [f30] "以前住在银杏路" (other, kept ' in (found := done.result_of(done.calls()[0]["id"]))
    assert "no longer true since" in found.splitlines()[1]


def test_with_every_kept_fact_in_the_block_it_counts_none_left_out(app, turn):
    _setup(app, 65536)
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "每周三晚上去打羽毛球"}).status_code == 200
    held = _turn_context(turn("有点累", say("早点睡。")).asked()[0])
    assert "羽毛球" in held and "more kept facts" not in held


def test_the_memory_tool_goes_up_front_with_settings_at_the_window_assumed_when_none_is_stated():
    names = [t["function"]["name"] for t in catalog.offered(context.budget(context.ASSUMED)).tools]
    assert names.index(memtool.NAME) == names.index("settings") + 1


@pytest.mark.parametrize("window, behind", [(16384, True), (context.ASSUMED, False)])
def test_the_guide_says_the_way_to_bring_find_only_where_the_window_leaves_it_behind_the_tool_search(app, turn,
                                                                                                    window, behind):
    _setup(app, window)
    (body, *_) = turn("你好", say("你好呀。")).asked()
    system = body["messages"][0]["content"]
    assert ("bring_find" not in [t["function"]["name"] for t in body["tools"]]) is behind
    # In the list, the guide is as written, to the character; behind find_tools, its one sentence says so.
    assert (prompts.OWNER_TOOL_GUIDE in system) is not behind
    assert (prompts.OWNER_TOOL_GUIDE.replace(prompts.RECOMMEND, prompts.RECOMMEND_FOUND) in system) is behind


def test_the_guide_asks_for_calls_that_do_not_depend_on_each_other_together(turn):
    system = turn("hello", say("Hello.")).asked()[0]["messages"][0]["content"]
    assert "Make independent calls in one round." in system


def test_a_model_that_does_not_call_tools_is_brought_the_kept_facts_its_question_names(app, turn):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "养了一只叫豆豆的柯基"}).status_code == 200
    done = turn("你还记得我家柯基叫什么吗", say("豆豆。"))
    held = _turn_context(done.asked()[0])
    past = held[held.index("<past_chats>"):held.index("</past_chats>")]
    assert "Kept about them" in past and "养了一只叫豆豆的柯基" in past and "search_past_chats" not in held
    assert [m["text"] for m in done.entries[-1]["memory"]["used"]] == ["养了一只叫豆豆的柯基"]


@pytest.mark.parametrize("budget", [40, 300, 600])
def test_the_memory_block_takes_no_more_than_the_tokens_it_is_given(tmp_path, budget):
    store = person.Person(tmp_path / "person.json")
    now = time.time()
    for n, fact in enumerate(FACTS):
        store.put_fact("life", f"slot{n}", fact, now - n * 3600, src="page")
    block, placed = personview.recall_block(store, "周末去哪儿玩", now, None, "zh", budget)
    assert context.text_tokens(block) <= budget
    # Too little for even the block's frame: none at all; else what is placed is what the block says.
    kept = {row["id"]: row["text"] for row in store.facts()}
    assert bool(placed) == (budget >= 300) and all(kept[ident] in block for ident in placed)


def _restart(app, model) -> App:
    """The app opened again on the same home, without its recent window."""
    app.close()
    for found in app.home.rglob("recent.json"):
        found.unlink()
    return App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0").open()


def test_a_chat_with_no_question_after_its_checkpoint_has_nothing_to_condense(app, turn):
    _setup(app, 65536)
    turn("你好", say("你好呀。"))
    agent = agent_of(app)
    # A plan's follow-up after a clear leaves a reply with no question before it (engine/followup.py).
    agent.dm_history[chat_key(app.workspace._main.conversation)[0]] = [
        {"role": "assistant", "content": "周末去公园的计划还算数吗？", "t": time.time(), "seq": 9}]
    assert app.get("/api/chat/context").json()["compactable"] is False
    pressed = app.post("/api/chat/compact")
    assert (pressed.status_code, pressed.json()) == (200, {"compacted": False})


def test_a_compaction_after_a_clear_keeps_the_turns_before_the_clear_out_after_a_restart(app, turn, model, monkeypatch):
    clock = _half_past(monkeypatch)
    _setup(app, 65536)
    for n in range(3):
        turn(f"清空前{n}：{ZH}", say(f"回答{n}"))
    app.post("/api/chat/clear")
    clock.move(1)
    for n in range(2):
        turn(f"清空后{n}：{ZH}", say(f"后来{n}"))
    assert app.post("/api/chat/compact").json()["compacted"]
    again = _restart(app, model)
    try:
        (body,) = run_turn(again, "继续", say("好。")).asked()
        assert "清空前" not in json.dumps(body["messages"], ensure_ascii=False)
    finally:
        again.close()


def test_a_second_compact_now_after_a_failed_one_says_it_cut_the_turns_without_a_summary(app, turn):
    app.model.window = 65536
    measured(app, context=65536)
    app.model.script(fail(500), purpose="fold")
    app.model.script(fail(500), fail(500), purpose="compact")
    for n in range(4):
        turn(f"第{n}句：{ZH}", say(f"回答{n}"))
    assert app.post("/api/chat/compact").json() == {"compacted": False, "failed": True}
    assert app.post("/api/chat/compact").json() == {"compacted": True, "cut": True}
    assert pastchats.NAME in app.get("/api/chat/history").json()["summary"]["text"]


def test_the_day_block_takes_no_more_than_the_tokens_it_is_given_when_its_titles_carry_markup():
    # Titles, addresses and excerpts with &, < and >, which the block escapes where it places them.
    library = Library(paths.runtime_dir())
    now = time.time()
    for n in range(30):
        library.add(Item(url=f"https://lab.example/notes?a=1&b=2&n={n}", site="lab.example", kind="article",
                         title=f"R&D <b>&</b> Q&A & <notes> {n}", description="A & B <i>&</i> " * 20,
                         picture="cover.jpg", seen_at=int(now - 3600 - n)))
    day = today.Day(SimpleNamespace(agent_lang="en", dm_history={},
                                    vectors=SimpleNamespace(query=lambda text: None)), "R&D Q&A notes", now)
    assert day.found
    for budget in range(int(day.least) + 20, 3000, 37):
        assert context.text_tokens(day.fill(budget)) <= budget


def test_a_step_that_was_not_done_is_read_back_by_later_turns_as_not_done(app, turn, tmp_path):
    # A delete of a whole granted folder is asked every time, and they say no.
    place = tmp_path / "files"
    place.mkdir()
    (place / "notes.txt").write_text("mine\n", encoding="utf-8")
    granted(app, place)
    delete = call("delete_files", paths=[str(place)], folder=str(tmp_path))
    asked = turn("Delete my files folder", delete, say("I left it."), cards="no")
    assert asked.status == 200 and (place / "notes.txt").exists()
    (called,) = asked.calls()
    done = turn("Is it gone?", say("No."))
    # The call and what it came to are kept with the reply, as the model read them then.
    kept = [m["content"] for m in done.asked()[0]["messages"] if m.get("tool_call_id") == called["id"]]
    assert kept == [asked.result_of(called["id"])]
