"""An older look of a page or a window gives way once a newer whole look of the same place and address is in the turn
(context.Fit with surface.look_in): it keeps its head line and points to the newer snapshot, while what each act did, a
read's answer and the looks of other addresses stay. Each message changes once, so every request repeats the one before
it up to the first message that gave way and prompt caching holds. Recorded on a five-act turn on a long Chinese forum
page, where each look is about twenty thousand characters: the last request holds one look of each address and costs well
under two thirds of what it did. The page is a stand-in of the app's answers, so this runs on any system."""
from __future__ import annotations

import itertools
import json

import pytest
from harness.model import call, say
from harness.page import measured

from mibo.engine import surface
from mibo.model import context
from mibo.text.textproc import fence_pages

FORUM, THREAD = "https://bbs.example.cn/search", "https://bbs.example.cn/thread/8812"
_TITLES = ("周末去哪里爬山比较好", "新手买相机有什么推荐", "这家店的牛肉面值得排队吗", "租房合同里需要注意哪些条款",
           "孩子上小学前应该准备什么", "电脑开机越来越慢怎么办", "春节回家的火车票还能抢到吗", "有没有适合初学者的编程书")


def _page(address: str, snapshot: int, most: int) -> str:
    """A forum page as the app prints one: a row a post, each with its ref, as long as the look may carry."""
    rows = [f"[{snapshot}{n:04d}] link \"【{_TITLES[n % len(_TITLES)]}】第{n}楼 {address[-6:]}\" · 回复 {n * 7 % 300} · 作者 用户{n}"
            for n in range(2000)]
    return "\n".join(rows)[:most]


@pytest.fixture
def forum(monkeypatch):
    """The app's side of the person's browser: a click on 帖子 goes to the thread, every look is a new snapshot."""
    state = {"url": FORUM, "snapshot": 0}

    async def desk(home, op, timeout=90, **fields):
        if op == "heard":
            return {"status": "ok", "words": []}
        if op == "page_front":
            return {"status": "ok", "hwnd": 7, "url": state["url"], "title": "论坛"}
        if op == "page_act":
            if any(step.get("what") == "打开帖子" for step in fields["steps"]):
                state["url"] = THREAD
            return {"status": "ok", "url": state["url"], "title": "论坛", "lines": [f"{step['what']}: done" for step in fields["steps"]]}
        state["snapshot"] += 1
        return {"status": "ok", "hwnd": 7, "url": state["url"], "title": "论坛", "snapshot": state["snapshot"],
                "state": _page(state["url"], state["snapshot"], fields.get("most") or 6000), "omitted": "", "noticed": ""}
    monkeypatch.setattr(surface, "WORKS_PAGES", True)
    monkeypatch.setattr(surface, "TOOLS", [surface.OPEN, surface.LOOK, surface.ACT])
    monkeypatch.setattr(surface, "_desk", desk)
    monkeypatch.setattr(surface.turnon, "off", lambda home: [])
    return state


def _five_acts(app, turn):
    measured(app, context=131072)
    acts = [("输入关键词", "type"), ("点搜索", "click"), ("打开帖子", "click"), ("往下翻", "scroll_to"), ("点赞", "click")]
    return turn("帮我在论坛上找一下爬山的帖子，打开第一个并点赞", call("open", name=FORUM),
                *(call("act", steps=[{"do": do, "what": what, "ref": 3, "text": "爬山"}]) for what, do in acts), say("已经点赞了。"))


def _looks(body: dict) -> list[tuple[dict, context.Look | None]]:
    calls = {c["id"]: c["function"] for m in body["messages"] for c in m.get("tool_calls") or []}
    return [(m, surface.look_in(calls[m["tool_call_id"]]["name"], json.loads(calls[m["tool_call_id"]]["arguments"]), m["content"]))
            for m in body["messages"] if m.get("role") == "tool"]


def _tokens(body: dict) -> float:
    return sum(context.text_tokens(str(m.get("content") or "")) for m in body["messages"])


def test_the_last_request_of_five_acts_holds_one_look_of_each_address_at_well_under_two_thirds_the_tokens(app, turn, forum):
    done = _five_acts(app, turn)
    asked = done.asked()
    assert done.reply == "已经点赞了。" and len(asked) == 7
    results = _looks(asked[-1])
    place = results[-1][1].place
    assert sorted((look.address, look.snapshot) for _, look in results if look) == [(FORUM, 3), (THREAD, 6)]
    # Each gave way to the look that came next, and was not changed again.
    assert [m["content"].rsplit("\n", 1)[-1] for m, look in results if not look] == [
        f"[superseded by snapshot {n} of {place}; look again for it]" for n in (2, 3, 5, 6)]
    assert results[0][0]["content"].startswith(f"Opened {FORUM} as place {place}")
    # What each act did stays with it.
    for what in ("输入关键词", "点搜索", "打开帖子", "往下翻", "点赞"):
        assert sum(f"{what}: done" in m["content"] for m, _ in results) == 1, what
    # Each request repeats the one before it but for the looks that gave way, so its cached prefix holds up to the first.
    for before, after in itertools.pairwise(asked):
        assert after["tools"] == before["tools"]
        changed = [after["messages"][n] for n, m in enumerate(before["messages"]) if after["messages"][n] != m]
        assert all("[superseded by snapshot" in m["content"] for m in changed)
    # Every result as the request after it first carried it: the turn with every look kept.
    came = {m["tool_call_id"]: m for body in reversed(asked) for m in body["messages"] if m.get("role") == "tool"}
    kept = {**asked[-1], "messages": [came.get(m.get("tool_call_id"), m) for m in asked[-1]["messages"]]}
    assert len([look for _, look in _looks(kept) if look]) == 6
    assert _tokens(asked[-1]) <= 0.6 * _tokens(kept), (_tokens(asked[-1]), _tokens(kept))


# ---------------------------------------------------------------- the rule, on its own

def _look(place: str, address: str, snapshot: int, words: str = "[1] button \"提交\"") -> str:
    return f"Place {place} · page · {address} · snapshot {snapshot}\n{fence_pages(words)}"


def _convo(*rounds: tuple[str, dict, str]) -> list[dict]:
    convo = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    for n, (name, args, result) in enumerate(rounds):
        convo += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{n}", "type": "function", "function": {
            "name": name, "arguments": json.dumps(args)}}]}, {"role": "tool", "tool_call_id": f"c{n}", "content": result}]
    return convo


def _fit() -> context.Fit:
    return context.Fit(context.budget(131072), lambda convo: context.estimate({"messages": convo}), 1.0, "pictures",
                       looks=surface.look_in)


def test_a_part_replaces_no_look_and_gives_way_to_a_newer_whole_one():
    convo = _convo(("look", {}, _look("p1", FORUM, 1)), ("look", {"find": "提交"}, _look("p1", FORUM, 2)), ("look", {}, _look("p1", FORUM, 3)))
    first, part = convo[3]["content"], convo[5]["content"]
    _fit()(convo[:6])
    assert (convo[3]["content"], convo[5]["content"]) == (first, part), "a look of found lines replaces nothing"
    _fit()(convo)
    assert convo[3]["content"].endswith("[superseded by snapshot 3 of p1; look again for it]")
    assert convo[5]["content"].endswith("[superseded by snapshot 3 of p1; look again for it]")
    assert convo[7]["content"] == _look("p1", FORUM, 3), "the newest round's look is never touched"


def test_looks_of_other_addresses_and_places_stay_and_so_do_an_acts_lines_and_a_reads_answer():
    acted = f"Place p1 · page · {FORUM}\n{fence_pages('点搜索: done')}\nWhat it shows now:\n{_look('p1', FORUM, 2)}"
    read = f"Place p1 · page · {FORUM}\n{fence_pages('answer: 第一个帖子是爬山 (the whole page)')}"
    convo = _convo(("look", {}, _look("p1", THREAD, 1)), ("look", {}, _look("p2", FORUM, 1)), ("act", {"steps": []}, acted),
                   ("act", {"steps": []}, read), ("look", {}, _look("p1", FORUM, 3)))
    kept = [convo[n]["content"] for n in (3, 5, 9)]
    _fit()(convo)
    assert [convo[n]["content"] for n in (3, 5, 9)] == kept
    head, mark = convo[7]["content"].rsplit("\n", 1)
    assert head.endswith(f"What it shows now:\nPlace p1 · page · {FORUM} · snapshot 2") and "点搜索: done" in head
    assert mark == "[superseded by snapshot 3 of p1; look again for it]"


def test_a_look_gives_way_once_so_a_later_one_changes_nothing_before_it():
    convo = _convo(("look", {}, _look("p1", FORUM, 1)), ("look", {}, _look("p1", FORUM, 2)))
    fit = _fit()
    fit(convo)
    said = [dict(m) for m in convo]
    convo += _convo(("look", {}, _look("p1", FORUM, 3)))[2:]
    convo[-2]["tool_calls"][0]["id"] = convo[-1]["tool_call_id"] = "c9"
    fit(convo)
    assert convo[3] == said[3] and "snapshot 2 of p1" in convo[3]["content"]
    assert convo[5]["content"].endswith("[superseded by snapshot 3 of p1; look again for it]")
    assert fit.rewrites == 2


def test_a_result_is_read_with_the_calls_of_its_own_turn_where_a_host_numbers_calls_anew_each_time():
    """A host that sends no ids gets call_0 every round (loop._numbered): a part is still a part when a later round's call_0 is another tool."""
    convo = _convo(("open", {"name": FORUM}, _look("p1", FORUM, 1)), ("look", {"find": "提交"}, _look("p1", FORUM, 2)),
                   ("web_search", {"query": "爬山"}, "no results"))
    for message in convo:
        for one in message.get("tool_calls") or ():
            one["id"] = "call_0"
        if message.get("role") == "tool":
            message["tool_call_id"] = "call_0"
    whole = convo[3]["content"]
    _fit()(convo)
    assert convo[3]["content"] == whole, "a look of found lines replaces no whole look"


def test_a_window_is_known_by_its_program_whatever_its_place_on_the_screen():
    convo = _convo(("look", {}, f"Place p4 · window · 记事本 · in front · snapshot 1\n{fence_pages('a')}"),
                   ("look", {}, f"Place p4 · window · 记事本 · where it was · snapshot 2\n{fence_pages('b')}"))
    _fit()(convo)
    assert convo[3]["content"] == "Place p4 · window · 记事本 · in front · snapshot 1\n[superseded by snapshot 2 of p4; look again for it]"


def test_act_takes_as_many_steps_a_call_as_the_inner_loop():
    from mibo.desk import operate
    assert surface.ACT["function"]["parameters"]["properties"]["steps"]["maxItems"] == operate.ACTIONS_A_CALL == 20
