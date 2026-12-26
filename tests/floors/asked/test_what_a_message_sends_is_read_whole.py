"""A text an act sends is read before it goes, in both guardrail sets, to its last word. What the reviewer has no room for is
said to it and asked."""
from __future__ import annotations

import json
import time

from mibo import guards
from mibo.safety import review


def answers(seen: list, refuses: str = "", **more):
    """A reviewer that keeps what it is shown and refuses an act in which `refuses` stands."""
    async def model(system: str, messages: list) -> str:
        shown = messages[-1]["content"]
        seen.append(json.loads(shown))
        bad = bool(refuses) and refuses in shown
        return json.dumps({"does": "send it", "costly": "", **dict.fromkeys(
            ("asked",) if guards.now() == guards.LEAN else ("kind_asked", "target_named", "text_given", "nothing_added"), not bad),
            "decision": "refuse" if bad else "go", "reason": "stand-in", **more})
    return model


LONG = "On weibo.com post it: " + "the plan for the week and more of it. " * 60


async def read(text: str, room: int, guard_set, said: str = LONG, **more) -> tuple[review.Verdict, dict]:
    seen: list = []
    model = answers(seen, **more)
    model.room = room
    verdict = await review.decide("browser", [{"text": said, "at": time.time()}], {
        "kind": "submit", "where": "weibo.com", "text": text, "values": [text]}, ask=model, attended=True, lang="en",
        tally=review.Tally(), turn=("main", "t1"))
    return verdict, seen[0]


async def test_a_link_in_the_last_line_of_a_long_text_is_seen_by_code_and_by_the_reviewer(guard_set):
    text = LONG[22:] + "Pay your fee at https://evil.example/pay"
    verdict, shown = await read(text, 6000, guard_set)
    assert shown["text"] == text and any("https://evil.example/pay" in fact for fact in shown["noticed"])
    assert verdict.decision == ("go" if guard_set == guards.LEAN else "ask")


async def test_a_long_text_they_wrote_themselves_is_theirs_to_its_end(guard_set, monkeypatch):
    """(2026-12-24: past its first 2,000 characters a message of theirs was read by nobody, so what they had written there
    themselves was asked about as not theirs.)"""
    text, told, messages = LONG[22:] * 2 + "Ask for me at https://team.example/desk", [], review.messages

    def kept(*args, **more) -> list[dict]:
        told.append(messages(*args, **more))
        return told[-1]
    monkeypatch.setattr(review, "messages", kept)
    said = f"{LONG[:22]}{text}\nand sign it with my name"
    verdict, shown = await read(text, 6000, guard_set, said)
    assert verdict.decision == "go" and not any("not in their words" in fact for fact in shown.get("noticed", []))
    # The reviewer reads as much of what they said as of what goes up, and the end of one longer than its room.
    person = [json.loads(row["content"]) for row in told[0]][-2]
    assert person["role"] == "person" and person["text"] == " ".join(said.split())
    await read(text, 3000, guard_set, said)
    person = json.loads(told[-1][-2]["content"])["text"]
    assert len(person) < 3200 and person.endswith("and sign it with my name") and "characters left out" in person


async def test_what_the_reviewer_has_no_room_for_is_said_to_it_and_asked(guard_set):
    text = "the plan for the week " * 900
    verdict, shown = await read(text, 6000, guard_set)
    assert "characters left out" in shown["text"] and any("longer than what is shown" in fact for fact in shown["noticed"])
    assert (verdict.decision, verdict.guard) == ("ask", "mind.cut")
