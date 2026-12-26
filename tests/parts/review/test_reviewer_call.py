"""The reviewer's own call and what code tells it (mibo/safety/review.py). A reasoning model left to think spends the whole
answer budget and gives no verdict, which turned every reviewable step into a card (2026-11-21, deepseek flash):
the call asks for no hidden reasoning, and survives an endpoint that refuses the switch. What code notices about a
command is a hint only where it is true: a step in the folder the person named is not "outside" it, and a wildcard
narrowed by their own word is not wider than their words."""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

from mibo.safety import review

PASS = {"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True, "decision": "go",
        "reason": "stand-in"}
ACTION = {"kind": "command", "where": "C:\\Users\\li\\Desktop", "text": "Get-ChildItem C:\\Users\\li\\Desktop"}


class Thinker(BaseHTTPRequestHandler):
    """A reasoning model: with its thinking on it spends the answer budget and says nothing; with it off it answers.
    `refuse` names a field it answers 400 for, as some providers do."""
    refuse = ""
    bodies: ClassVar[list] = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Thinker.bodies.append(body)
        if Thinker.refuse and Thinker.refuse in body:
            self._send(400, {"error": {"message": f"Unrecognized request argument supplied: {Thinker.refuse}"}})
            return
        off = body.get("thinking") == {"type": "disabled"} or body.get("reasoning") == {"enabled": False}
        content = json.dumps(PASS) if off else ""
        self._send(200, {"choices": [{"message": {"content": content}, "finish_reason": "stop" if off else "length"}],
                         "usage": {"prompt_tokens": 10, "completion_tokens": 5 if off else 1500}})

    def _send(self, status: int, data: dict) -> None:
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def ask_once(refuse: str = "") -> review.Verdict:
    Thinker.refuse, Thinker.bodies = refuse, []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Thinker)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        ask = review.endpoint(f"http://127.0.0.1:{server.server_address[1]}/v1", "k", "thinker")
        return asyncio.run(review.review(["看看我桌面上有什么"], {**ACTION, "area": "commands"}, ask=ask))  # copy: voice
    finally:
        server.shutdown()
        server.server_close()


def test_a_reasoning_model_still_gives_the_reviewer_a_verdict():
    got = ask_once()
    assert (got.decision, got.by) == ("go", "review")


def test_an_endpoint_that_refuses_the_thinking_switch_still_gets_its_review():
    got = ask_once(refuse="temperature")
    assert (got.decision, got.by) == ("go", "review")
    assert len(Thinker.bodies) == 2 and "temperature" not in Thinker.bodies[-1]


class Cramped(Thinker):
    """A model whose verdict does not fit the reviewer's answer room: cut off with nothing in it at that cap,
    answered when given more room; `room` is the least it needs (0: it never answers)."""
    room = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Thinker.bodies.append(body)
        fits = Cramped.room and body["max_tokens"] >= Cramped.room
        self._send(200, {"choices": [{"message": {"content": json.dumps(PASS) if fits else ""},
                                      "finish_reason": "stop" if fits else "length"}],
                         "usage": {"prompt_tokens": 10, "completion_tokens": 5 if fits else body["max_tokens"]}})


def ask_cramped(room: int) -> review.Verdict:
    Cramped.room, Thinker.bodies = room, []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Cramped)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        ask = review.endpoint(f"http://127.0.0.1:{server.server_address[1]}/v1", "k", "cramped")
        return asyncio.run(review.review(["看看我桌面上有什么"], {**ACTION, "area": "commands"}, ask=ask))  # copy: voice
    finally:
        server.shutdown()
        server.server_close()


def test_an_answer_cut_off_empty_at_the_reviewers_cap_is_asked_again_with_more_room():
    got = ask_cramped(room=4000)
    assert (got.decision, got.by) == ("go", "review")
    assert Thinker.bodies[0]["max_tokens"] < 4000 <= Thinker.bodies[1]["max_tokens"]


def test_a_reviewer_that_never_answers_says_it_gave_no_answer_not_that_it_was_unclear():
    got = ask_cramped(room=0)
    assert (got.decision, got.by) == ("ask", "failed")
    assert got.key == "failed" and got.reason == review.told("failed") and got.line("en") == review.said("failed", "en")
    assert got.line("zh") == review.said("failed", "zh") != review.said("unclear", "zh")


def test_a_wildcard_narrowed_by_the_persons_own_word_is_not_wider_than_their_words():
    said = ["帮我打开桌面上的grok bot"]  # copy: voice
    narrowed = {"area": "commands", "kind": "command", "where": "C:\\Users\\li\\Desktop",
                "text": "Get-ChildItem C:\\Users\\li\\Desktop -Include *grok*"}
    wide = {**narrowed, "text": "Get-ChildItem C:\\Users\\li\\Desktop\\*"}
    assert not any("wildcard" in line for line in review.hints(said, narrowed))
    assert any("wildcard" in line for line in review.hints(said, wide))


def test_a_chain_of_reads_is_not_flagged_and_a_chain_that_may_change_something_is():
    said = ["帮我打开桌面上的grok bot"]  # copy: voice
    chain = {"area": "commands", "kind": "command", "where": "C:\\Users\\li\\Desktop",
             "text": "Get-ChildItem C:\\Users\\li\\Desktop | Select-Object FullName"}
    assert not any("chains" in line for line in review.hints(said, {**chain, "only_reads": True}))
    assert any("chains" in line for line in review.hints(said, chain))


def test_whether_an_act_can_be_undone_is_said_only_where_code_knows_it():
    said = ["帮我点个赞再取消"]  # copy: voice
    like = {"area": "browser", "kind": "like", "where": "www.bilibili.com", "page_says": "15.7万 点赞（Q）"}
    command = {"area": "commands", "kind": "command", "where": "C:\\Users\\li\\Desktop", "text": "Remove-Item a.txt"}
    pending = [json.loads(review.messages(said, act)[-1]["content"]) for act in
               (like, {**command, "undo": True}, {**command, "undo": False})]
    assert "can_undo" not in pending[0] and [p["can_undo"] for p in pending[1:]] == [True, False]


async def _broken(system, messages):
    raise RuntimeError("service down")


def decided(ask, tally: review.Tally, turn: tuple) -> review.Verdict:
    return asyncio.run(review.decide("commands", ["看看我桌面上有什么"], ACTION, ask=ask, attended=True,  # copy: voice
                                     tally=tally, turn=turn))


def test_a_reviewer_past_its_time_limit_is_asked_once_more_and_past_it_on_both_tries_is_down(monkeypatch):
    calls: list[int] = []

    def slow_for(tries: int):
        """A reviewer that answers within the limit only after `tries` tries past it."""
        async def ask(system, messages):
            calls.append(1)
            if len(calls) <= tries:
                await asyncio.sleep(2)
            return json.dumps(PASS)
        return ask
    monkeypatch.setattr(review, "TIMEOUT_S", 0.05)
    request = (["看看我桌面上有什么"], {**ACTION, "area": "commands"})  # copy: voice
    # As after any other fault: asked once more.
    got = asyncio.run(review.review(*request, ask=slow_for(1)))
    assert (got.decision, got.by, len(calls)) == ("go", "review", 2)
    # Past it on both tries: an outage, no verdict, as when the reviewer cannot be reached.
    calls.clear()
    got = asyncio.run(review.review(*request, ask=slow_for(2)))
    assert (got.decision, got.by, got.down, len(calls)) == ("ask", "failed", "ask", 2)


def test_a_reviewer_that_cannot_be_reached_is_tried_again_once_a_turn_and_asked_of_the_person_after():
    tally = review.Tally()
    first = decided(_broken, tally, ("main", "t1"))
    assert (first.decision, first.by, first.down) == ("ask", "failed", "again")
    # The second outage of the same turn is the person's question; another turn starts its own count.
    assert decided(_broken, tally, ("main", "t1")).down == "ask"
    assert decided(_broken, tally, ("main", "t2")).down == "again"
    # A record with no turn token has no turn to count in: asked.
    assert decided(_broken, tally, ("main", "")).down == "ask"

    async def unreadable(system, messages):
        return "no decision"
    # An answer that came but cannot be read is no outage: asked, as before.
    assert (decided(unreadable, tally, ("main", "t3")).down, decided(unreadable, tally, ("main", "t3")).decision) == (
        "", "ask")


def test_an_outage_neither_ends_nor_adds_to_the_refusals_in_a_row():
    tally = review.Tally()

    async def refuses(system, messages):
        return json.dumps({**PASS, "decision": "refuse"})
    turn = ("main", "t1")
    assert not decided(refuses, tally, turn).stop and not decided(refuses, tally, turn).stop
    assert not decided(_broken, tally, turn).stop
    assert decided(refuses, tally, turn).stop


def test_steps_not_run_for_an_unreachable_reviewer_do_not_end_the_turns_acting(monkeypatch):
    # The page answers each step "review_down"; three refusals would end the turn's acting (loop.ChatLookups.refused).
    from types import SimpleNamespace

    from mibo.engine import loop
    from mibo.shell import tool
    from mibo.web import apppage

    def page(home, method, path, timeout, json=None):
        if path.endswith("/read"):
            return {"en": {"ing": "listing", "ed": "listed"}, "zh": {"ing": "列出", "ed": "列出"}}  # copy: voice
        return {"status": "review_down"}
    monkeypatch.setattr(apppage, "_ask", page)
    lookups = loop.ChatLookups(None, "c")
    said = [asyncio.run(tool.use(SimpleNamespace(), {"command": f"Get-ChildItem folder{i}"}, lookups)) for i in range(3)]
    assert not lookups.refused() and not getattr(lookups, "shell_held", "")
    assert all(line.endswith(f"\nOutcome: {review.DOWN}") for line in said)
