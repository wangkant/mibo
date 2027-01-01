"""The person's standing rules: sentences they typed in the chat so a kind of step need not ask, or limits so it must
ask or not happen, kept as typed, as "said" rows of the rule table (rules.py). A rule is only their whole message, or
one whole sentence of it on their yes, never text from a page, file, tool or the character. Its one effect is on the
reviewer, which may pass a step a rule covers; a limit can only make a step ask or be refused, so one filed wrongly
quietens nothing. Code's floor and costly acts are decided before any rule is read."""
from __future__ import annotations

import threading
from pathlib import Path

from mibo import guards
from mibo.safety import earlier
from mibo.safety.rules import STANDING, Rules

# Where earlier versions kept the rules, read once into the rule table (rules.py).
FILE = STANDING
# [own choice] Rules kept at most, limits counted, and the longest one, in characters.
MOST = 30
LONGEST = 300
# [own choice] The questions kept with a rule, the latest, and the characters of each.
QUESTIONS = 3
QUESTION_MAX = 300
_LOCK = threading.Lock()


def _table(workspace) -> Rules:
    return Rules(Path(workspace.home) / "runtime" / "desktop")


def rules(workspace) -> list[dict]:
    """The rules kept, oldest first: [{"id", "text", "at", "conversation", "about": the questions it followed,
    "restricts": True for a limit}], the "said" rows of the one rule table (rules.py)."""
    return [{"id": row["id"], "text": row["key"], "at": row["at"], "conversation": row.get("conversation", ""),
             **({"about": row["about"]} if row.get("about") else {}),
             **({"restricts": True} if row["decision"] == "ask" else {})} for row in _table(workspace).rows("said")]


def reviewed(workspace) -> list[dict]:
    """The rules the reviewer reads: those kept, and the limits of the chat under way that its window no longer holds
    (earlier.row), as one more limit."""
    return [*rules(workspace), *earlier.row(workspace)]


def add(workspace, text: str, conversation: str, about: list[str] = (), restricts: bool = False) -> list[dict] | None:
    """`text` kept as a rule from `conversation`, or with `restricts` as a limit, with the questions it followed
    (`asked_before`); None when MOST are kept already."""
    with _LOCK:
        if len(rules(workspace)) >= MOST:
            return None
        _table(workspace).put({"kind": "said", "key": text, "decision": "ask" if restricts else "allow", "by": "said",
                               "conversation": conversation, **({"about": list(about)} if about else {})})
        return rules(workspace)


def asked_before(workspace) -> list[str]:
    """The app's own questions in the chat between the person's message before this turn's and this turn's, as the
    chat record holds them (cardwait.Asking.put), the latest last: what a rule said about "this" stands for. A
    message of theirs that answered a question is part of that turn."""
    conversation = guards.doing(workspace).get("conversation")
    room = next((chat for chat in [workspace._main, *workspace._chats.values()]
                 if chat.conversation == conversation), None)
    questions, theirs = [], 0
    for message in reversed(room.history if room is not None else []):
        if message.get("role") == "user" and not message.get("answers"):
            theirs += 1
            if theirs == 2:
                break
        elif theirs and message.get("ask"):
            questions.append(" ".join(str(message.get("text") or "").split())[:QUESTION_MAX])
    return questions[:QUESTIONS][::-1]


def remove(workspace, ident: int) -> list[dict] | None:
    """The rules left with rule `ident` removed; None when there is none by that number."""
    gone = _table(workspace).drop(lambda row: row["kind"] == "said" and row["id"] == ident)
    return rules(workspace) if gone else None
