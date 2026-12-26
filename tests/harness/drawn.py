"""What the app's own code puts before the person in a chat, kept so that the page is drawn with all of it: questions.jsonl, a
line each of the card and the risk a gate handed to safety/cardwait.py in the guardrail set it did so in, and messages.jsonl,
messages as a chat kept them (both in tests/data). The page draws every one (tests/interface/scripts/test_every_question.py),
and whatever any test of the suite asks or keeps is held against them (`watched`, tests/conftest.py): a kind of question, a
detail, an answer, a part of a message or a step's outcome that no line has was never drawn, so the test that made it fails
and says which line to add."""
from __future__ import annotations

import functools
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from mibo import guards
from mibo.engine import pagechat
from mibo.safety import asked, cardwait

DATA = Path(__file__).resolve().parents[1] / "data"
# What of a message is its place in the chat, and no part the page draws by a script of its own.
PLACE = ("seq", "at", "role", "ask")


def _lines(name: str) -> tuple[dict, ...]:
    return tuple(json.loads(line) for line in (DATA / name).read_text(encoding="utf-8").splitlines())


@functools.cache
def questions() -> tuple[dict, ...]:
    return _lines("questions.jsonl")


@functools.cache
def messages() -> tuple[dict, ...]:
    return _lines("messages.jsonl")


def put(row: dict, lang: str) -> dict:
    """The question of a line, as it is asked now."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(guards, "now", lambda workspace=None: row["set"])
        return asked.question(row["card"], row["risk"], lang)


def _forms(value, at: str) -> Iterator[str]:
    """Where in `value` something stands, and of what form: what the page's script can do with it."""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from _forms(inner, f"{at}.{name}")
    elif isinstance(value, (list, tuple)):
        for inner in value:
            yield from _forms(inner, f"{at}[]")
    elif value not in (None, "", False):
        yield f"{at}: {type(value).__name__}"


def question_parts(question: dict) -> set[str]:
    """A question's kind, and with it each of its details and each answer it offers besides yes and no."""
    shown = question["detail"] | {answer: question[answer] for answer in cardwait.OTHERS if answer in question}
    return {question["kind"], *_forms(shown, question["kind"])}


def message_parts(message: dict) -> set[str]:
    """The parts of a message, and of each of its steps with how it ended."""
    steps = {part for step in message.get("trace") or [] for part in (
        f"{step['tool']} {step.get('status', '')}", *_forms(step, step["tool"]))}
    return steps | set(_forms({k: v for k, v in message.items() if k not in (*PLACE, "trace")}, message["role"]))


@functools.cache
def _known() -> tuple[frozenset[str], frozenset[str]]:
    return (frozenset().union(*(question_parts(put(row, "en")) for row in questions())),
            frozenset().union(*map(message_parts, messages())))


def watched(patch) -> list[str]:
    """What is asked or kept from now on that the page was never drawn with, a sentence each."""
    # Read before anything runs: `put` stands in for the set under way.
    (asks, kept), new = _known(), []
    real, append = cardwait.question, pagechat.PageChat.append

    def held(parts: set[str], known: frozenset[str], name: str, line: dict) -> None:
        if never := sorted(parts - known):
            new.append(f"the page was never drawn with {never}: add this line to tests/data/{name}\n"
                       + json.dumps(line, ensure_ascii=False, default=str))

    def question(card: dict, risk: str, lang: str) -> dict:
        now = real(card, risk, lang)
        held(question_parts(now), asks, "questions.jsonl", {"set": guards.now(), "risk": risk, "card": card})
        return now

    def appended(chat, entries: list) -> list:
        for entry in entries:
            held(message_parts(entry), kept, "messages.jsonl", entry)
        return append(chat, entries)
    patch.setattr(cardwait, "question", question)
    patch.setattr(pagechat.PageChat, "append", appended)
    return new
