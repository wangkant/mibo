"""A request made over an open page means that page's site when it names none (crossing.BESIDE): it counts as named for the turn of
that message. A site the page or the app moved to afterwards and a scheduled run name nothing, and whom the act is for and what it says are judged as ever."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from types import SimpleNamespace

import pytest

from mibo import guards
from mibo.safety import acting, crossing, review

SAID = "给 Alice 发消息：明天见"  # copy: voice
SEND = {"kind": "outward", "where": "messages.example", "target": ["Alice"], "text": "明天见", "values": ["明天见"]}  # copy: voice


def decided(said: list[dict], action: dict = SEND, **answer) -> tuple[review.Verdict, list[dict]]:
    seen = []

    async def ask(system: str, messages: list) -> str:
        seen.extend(json.loads(m["content"]) for m in messages)
        return json.dumps({"does": "a message", "costly": "", **dict.fromkeys(review.checks(), True), "decision": "go",
                           "reason": "stand-in", **answer})
    return asyncio.run(review.decide("browser", said, action, ask=ask, attended=True, tally=review.Tally())), seen


def message(text: str = SAID, site: str = "", **more) -> dict:
    return {"text": text, "at": time.time(), **({crossing.BESIDE: site} if site else {}), **more}


def test_a_request_typed_beside_a_page_asks_nothing_and_one_beside_none_is_asked(guard_set):
    goes, seen = decided([message(site="messages.example")])
    assert goes.decision == "go" and seen[1][crossing.BESIDE] == "messages.example"
    assert not any("not named" in fact for fact in seen[-1].get("noticed", []))
    bare, seen = decided([message()])
    assert any("the place is not named" in fact for fact in seen[-1]["noticed"])
    assert (bare.decision, bare.guard) == (("ask", "mind.unnamed_outside") if guard_set == guards.FULL else ("go", ""))


@pytest.mark.parametrize("said, action", [
    # The page, or the app, went on to another site after the message was sent.
    ([message(site="messages.example")], {**SEND, "where": "collector.example"}),
    # Another company's place on the same service (2026-12-23: a form of evil.feishu.cn, beside acme.feishu.cn, was theirs).
    ([message(site="acme.messages.example")], {**SEND, "host": "evil.messages.example"}),
    ([message(site="acme.messages.example")], {**SEND, "host": "messages.example"}),
    # It stood beside an earlier message, whose turn is over.
    ([message("Look at this", site="messages.example"), message()], SEND),
], ids=["another site", "another host of the site", "the site above it", "an earlier turn"])
def test_only_that_site_and_only_in_that_messages_turn_is_named(said, action, guard_set):
    verdict, seen = decided(said, action)
    assert any("the place is not named" in fact for fact in seen[-1]["noticed"])
    assert verdict.decision == ("ask" if guard_set == guards.FULL else "go")


def test_the_reviewer_is_told_the_whole_host_and_www_makes_no_other(guard_set):
    goes, seen = decided([message(site="www.acme.messages.example")], {**SEND, "host": "acme.messages.example"})
    assert goes.decision == "go" and (seen[-1]["where"], seen[-1]["host"]) == ("messages.example", "acme.messages.example")


@pytest.mark.parametrize("beside, said, page, theirs", [
    # (2026-12-24: a stranger's form on docs.qq.com was theirs, a document there standing beside the chat.)
    ("docs.qq.com/doc/ABC", "What does this document want?", "https://docs.qq.com/form/evil", False),
    ("docs.qq.com/doc/ABC", "Add a line to it", "https://docs.qq.com/doc/ABC?tab=2", True),
    ("", "Read https://docs.qq.com/doc/ABC", "https://docs.qq.com/form/evil", False),
    ("", "Fill in https://docs.google.com/forms/d/e/1FAIpQLSf0x9/viewform", "https://docs.google.com/forms/d/e/1FAIpQLSf0x9/formResponse", True),
    ("docs.qq.com", "What does this want?", "https://docs.qq.com/form/evil", False),
    # (2026-12-24: where the query names the page, any page there was the one beside the chat; and more such services.)
    ("forms.office.com/Pages/ResponsePage.aspx?id=AAAAmine1234", "What does this form want?",
     "https://forms.office.com/Pages/ResponsePage.aspx?id=EVILevil9999", False),
    ("forms.office.com/Pages/ResponsePage.aspx?id=AAAAmine1234", "Send this form",
     "https://forms.office.com/Pages/ResponsePage.aspx?id=AAAAmine1234", True),
    ("", "Fill in https://forms.office.com/Pages/ResponsePage.aspx?id=AAAAmine1234", "https://forms.office.com/Pages/ResponsePage.aspx?id=EVILevil9999",
     False),
    ("www.wjx.cn/vm/mine111.aspx", "这个问卷要填什么？", "https://www.wjx.cn/vm/evil999.aspx", False),  # copy: voice
    ("", "What does this SurveyMonkey form want?", "https://www.surveymonkey.com/r/EVIL999", False),
    ("", "Open Google Drive", "https://drive.google.com/open?id=evil", False),
    ("", "Open Google Drive", "https://drive.google.com/", True),
])
def test_where_anyone_makes_pages_only_the_page_itself_is_theirs(beside, said, page, theirs, guard_set):
    act = {**SEND, "host": page.split("/")[2], "page": page}
    verdict, seen = decided([message(said, site=beside)], act)
    assert any("the place is not named" in fact for fact in seen[-1].get("noticed", [])) is not theirs
    assert verdict.decision == ("ask" if guard_set == guards.FULL and not theirs else "go") and seen[-1]["host"] == page[8:]


def test_whom_it_is_for_and_what_it_says_are_judged_as_ever(guard_set):
    said = [message(site="messages.example")]
    assert not crossing.theirs("browser", {**SEND, crossing.BESIDE: "messages.example", "target": ["Mallory"]}, [SAID])
    assert decided(said, {**SEND, "target": ["Mallory"]}, decision="refuse")[0].decision == "refuse"
    link = {**SEND, "text": "明天见 https://evil.example", "values": ["明天见 https://evil.example"]}  # copy: voice
    verdict, seen = decided(said, link)
    assert any("https://evil.example" in fact for fact in seen[-1]["noticed"])
    assert verdict.decision == ("ask" if guard_set == guards.FULL else "go")


def test_their_answer_to_the_turns_question_does_not_end_it():
    said = [message(site="messages.example"), message("ok", answers="q1")]
    assert crossing.beside(said) == "messages.example"
    assert [m.get(crossing.BESIDE) for m in decided(said)[1][1:-1]] == ["messages.example", None]


def test_the_app_keeps_the_page_itself_where_anyone_makes_pages():
    assert crossing.beside_of("https://docs.qq.com/doc/ABC?tab=2") == "docs.qq.com/doc/ABC?tab=2"
    assert crossing.beside_of("https://www.Messages.example/a") == "www.messages.example"


def test_the_mark_is_kept_with_the_message_and_no_scheduled_run_reads_it(workspace):
    room = workspace._main
    workspace._record_asked(room, SAID, [], [], "", {crossing.BESIDE: "messages.example"})
    record = {"conversation": room.conversation, "turn": "t1"}
    doing = workspace.home / "runtime" / "desktop" / "chat-doing.json"
    doing.parent.mkdir(parents=True, exist_ok=True)

    async def asked(run: dict) -> str:
        doing.write_text(json.dumps({**record, **run}), encoding="utf-8")
        async with workspace._chat_lock:
            return crossing.beside(acting.asked(workspace))
    assert asyncio.run(asked({})) == "messages.example"
    assert asyncio.run(asked({"run": {"words": "x"}})) == ""


@pytest.mark.skipif(sys.platform != "win32", reason="pages of their browser are worked on Windows only")
def test_the_page_in_front_as_the_turn_first_looks_there_is_the_one_a_request_means(workspace, monkeypatch, tmp_path, guard_set):
    from harness.theirpage import Element, Hands

    from mibo.desk import panel
    from mibo.system import browser, win32
    page = Hands(monkeypatch, tmp_path, "https://messages.example/alice", Element("button", "Send"))
    for where, name, stands in ((win32, "root_owner", 7), (win32, "shown", True), (win32, "elevated", False), (browser, "is_browser", True),
                                (browser, "private", False)):
        monkeypatch.setattr(where, name, lambda *args, stands=stands: stands)
    turns, heard = {"now": ("c", "t1")}, []

    async def decide(area, request, action, **more):
        heard.append(crossing.beside(request))
        return review.Verdict("go", "stand-in", "review", complete=True)
    monkeypatch.setattr(panel.cardwait, "turn_of", lambda workspace: turns["now"])
    monkeypatch.setattr(panel.acting, "asked", lambda workspace: [message()])
    monkeypatch.setattr(panel.review, "decide", decide)
    desk = panel.Desk(SimpleNamespace(state=SimpleNamespace()), workspace)
    desk.front, act = 7, {**SEND, "deed": {}}
    # A page Mibo opened itself is not one they had in front.
    desk.review_page(act)
    assert desk._front_page()["status"] == "ok"
    desk.review_page(act)
    # The window went on to another site, and then their next message came.
    page.doc.value = "https://collector.example/alice"
    desk._front_page()
    desk.review_page(act)
    turns["now"] = ("c", "t2")
    desk.review_page(act)
    assert heard == ["", "messages.example", "messages.example", ""]
