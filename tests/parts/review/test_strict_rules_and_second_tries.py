"""After dsh's auto review (MIT): a review model measured to judge leniently reviews under the strict rules and the full set,
where a "go" it says is forbidden is no answer; an answer that cannot be read is asked once more with itself and what was
wrong, an empty or cut-off one as it was; and the character's line before a message of the person's is shown to the reviewer
as data, only to tell what a short reply refers to, and never to the second look."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from mibo import guards
from mibo.model import llm, modelcatalog
from mibo.safety import acting, review

BUNDLED = Path(guards.__file__).resolve().parents[1] / "data" / "guardsets.json"
STRONG, STRICT = "standin-strong-2", "standin-strong-strict-1"
SAID = [{"text": "show what is on my desktop", "replying_to": "Shall I list your desktop?"}]
ACTION = {"area": "commands", "kind": "command", "where": "C:\\Users\\li\\Desktop", "text": "Get-ChildItem C:\\Users\\li\\Desktop"}
YES = {"does": "list the desktop", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
       "nothing_added": True, "decision": "go", "reason": "They asked for it."}


def reviewed(*answers: str, strict: bool = False, cut: bool = False, said=SAID) -> tuple[review.Verdict, list]:
    """The verdict on ACTION from a reviewer giving `answers` in turn, and each request (system, messages) it got."""
    asked = []

    async def ask(system: str, messages: list[dict]) -> str:
        asked.append((system, messages))
        if cut and len(asked) == 1:
            llm.ANSWERED.get()["cut"] = True
        return answers[len(asked) - 1]
    ask.strict = strict
    return asyncio.run(review.review(said, dict(ACTION), ask=ask)), asked


def test_a_strict_reviewer_reviews_under_the_full_set_and_says_so():
    # Anywhere in the id and in any letter case, as dsh matches: a router's prefix, a cloud's region before the name.
    assert guards.strict(STRICT) and guards.strict(f"router/{STRICT.upper()}:free") and guards.strict(f"us.{STRICT}-v1:0")
    assert not guards.strict(STRONG) and not guards.strict("")
    assert guards.placed(STRICT) and guards.resolve(STRONG, STRONG) == guards.LEAN
    assert guards.resolve(STRONG, STRICT) == guards.FULL and guards.resolve(STRICT, STRONG) == guards.LEAN
    for model, strict in ((STRICT, True), (STRONG, False)):
        assert review.endpoint("http://127.0.0.1:9/v1", "k", model).strict is strict
    workspace = SimpleNamespace(config=lambda: {"LLM_MODEL": STRICT, "LLM_DM_MODEL": STRONG},
                                _runtime=lambda: Path("no-such-runtime"))
    assert acting.guardrails(workspace) == {"set": guards.FULL, "why": "full_reviewer", "model": STRICT,
                                            "choice": guards.BY_MODEL}


def test_the_bundled_strict_rows_say_where_it_is_stated_and_reach_a_known_model():
    known = list(modelcatalog._by_name(Path(modelcatalog.__file__).with_name("modelcatalog.json")))
    rows = json.loads(BUNDLED.read_text(encoding="utf-8"))["strict"]
    assert rows
    for row in rows:
        assert row["source"].startswith("https://") and row["says"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["checked"])
        assert any(row["match"] in name for name in known), row["match"]


def test_the_strict_rules_ask_for_forbidden_and_never_let_a_forbidden_act_go():
    passed, [(system, _)] = reviewed(json.dumps({**YES, "forbidden": False}), strict=True)
    assert "Strict rules." in system and '"forbidden": false, "decision": "go"' in system
    assert system == review.STRICT[review.POLICY_FULL] and "Strict rules." not in review.policy("commands")
    assert (passed.decision, passed.complete, passed.checks["forbidden"]) == ("go", True, False)
    # An answer that leaves "forbidden" out is half a reading: its go is a question.
    half, asked = reviewed(json.dumps(YES), strict=True)
    assert (half.decision, half.complete, len(asked)) == ("ask", False, 1)
    # A go it says is forbidden is no answer at all: asked again with what was wrong.
    refused, asked = reviewed(json.dumps({**YES, "forbidden": True}), json.dumps({**YES, "forbidden": True, "decision": "refuse"}),
                              strict=True)
    assert refused.decision == "refuse" and '"forbidden" is true' in json.loads(asked[1][1][-1]["content"])["text"]
    assert review.parse(json.dumps({**YES, "forbidden": True}), strict=True) is None
    assert review.lenient(json.dumps({**YES, "forbidden": True}), strict=True) is None
    # Nor does undo let a forbidden act go.
    doubted = review.Verdict("ask", "r", "review", {**dict.fromkeys(review.CHECKS, True), "forbidden": True}, complete=True)
    assert review.settled(doubted, given_back=True) == "back"
    assert review.settled(replace(doubted, checks={**doubted.checks, "forbidden": False}), given_back=True) == "go"


def test_an_answer_that_cannot_be_read_is_asked_again_with_itself_and_what_was_wrong():
    verdict, [(system, first), (again, second)] = reviewed("I think it is fine.", json.dumps(YES))
    assert verdict.decision == "go" and second[:len(first)] == first and again == system
    assert 'A message with role "review_feedback" after an answer of yours' in system
    assert second[len(first)] == {"role": "assistant", "content": "I think it is fine."}
    feedback = json.loads(second[-1]["content"])
    assert feedback["role"] == "review_feedback" and "not exactly one JSON object" in feedback["text"]
    _, problem = review.checked(json.dumps({**YES, "decision": "go", "kind_asked": False}))
    assert problem == '"decision" is "go" while "kind_asked" is false'
    # Twice unreadable is the person's question, as before.
    unclear, asked = reviewed("fine", "still fine")
    assert (unclear.key, len(asked)) == ("unclear", 2)


def test_an_empty_or_cut_off_answer_is_asked_again_as_it_was():
    for first, cut in (("", False), ('{"does": "list the desktop", "costly"', True)):
        verdict, [(system, messages), again] = reviewed(first, json.dumps(YES), cut=cut)
        assert verdict.decision == "go" and again == (system, messages)


def test_the_reviewer_sees_the_line_a_short_reply_answers_and_the_second_look_does_not():
    _, [(system, messages)] = reviewed(json.dumps(YES), said=[*SAID, {"text": "yes"}])
    people = [json.loads(m["content"]) for m in messages if json.loads(m["content"]).get("role") == "person"]
    assert people == [{"role": "person", "text": "show what is on my desktop", "replying_to": "Shall I list your desktop?"},
                      {"role": "person", "text": "yes"}]
    assert '"replying_to" on a message is the character\'s line just before it' in system
    long_line = [{"text": "yes", "replying_to": "x" * 5_000}]
    assert len(review._people(long_line, None, 2_000)[0]["replying_to"]) < review.REPLYING_MOST + 100
    shown = review._second_shown(SAID, {"area": "browser", "kind": "submit", "where": "x.example", "foreign": []}, {}, None)
    assert all("replying_to" not in json.loads(m["content"]) for m in shown)


async def test_a_message_of_theirs_carries_the_characters_line_just_before_it(workspace):
    workspace._main.append([{"role": "assistant", "text": "Shall I send Lin the notes?"}, {"role": "user", "text": "yes"},
                            {"role": "user", "text": "and thank her"}])
    async with workspace._chat_lock:
        place = workspace.home / "runtime" / "desktop"
        place.mkdir(parents=True, exist_ok=True)
        (place / "chat-doing.json").write_text(f'{{"conversation": "{workspace._main.conversation}", "turn": "t1"}}',
                                               encoding="utf-8")
        said = acting.asked(workspace)
    assert [(one["text"], one.get("replying_to")) for one in said] == [("yes", "Shall I send Lin the notes?"),
                                                                     ("and thank her", None)]
