"""The person's standing rules: sentences they typed in the chat for steps that need not ask them from then on
("from now on, in D:\\work run scripts without asking me"), or limits, for steps that must ask them or not happen
("from now on always ask me before posting"), each kept as they typed it with the time and the chat it came from. (A
scheduled task's standing request is another thing: its scope is crossing.within's.)

A rule is the person's own words and nothing else. It is added only through the settings tool (appmap.py, the item
privacy/standing), only when its text is the person's whole message of the turn under way as they typed it
(crossing.said_in), or one whole sentence of a longer message on their yes in the chat, and after the turn read
outside material only on their yes (crossing.widening): text from a page, a file, a tool's result or the character's
own words never becomes one, and neither does a part of their sentence. A rule said about a step the app had just
asked them ("from now on, this kind need not ask me") keeps with it the app's own questions of the turn before
(`asked_before`), the record of what "this" stands for, as Claude Code's "don't ask again" keeps the command its
question was about. Removing a quietening rule only narrows what passes, so it needs no question, from Settings ›
Privacy & security or from the chat; lifting a limit widens it, so from the chat it is asked every time (appmap.py).

Which kind a rule is, the model files on the settings tool ("limit" or "add"); code never reads the sentence. A limit
can only make a step ask or be refused (review.LIMITS), so one filed wrongly quietens nothing: it is kept with no
question, after outside material too, from their message of the turn whole or one whole sentence of it, as Claude
Code's auto mode treats a boundary the person states as a block signal that needs no trust
(code.claude.com/docs/en/permission-modes). A quietening rule keeps every check above.

A rule is a "said" row of the one rule table (rules.py), whose decision is Always allow, or Ask every time for a
limit. Its one effect is on the reviewer (review.py): the rules are given to it beside the person's messages, dated
and marked as standing words, and it may pass a step one covers; the limits apart, as reasons to ask or refuse only.
Nothing else reads them: costly acts, sensitive sites, secrets, the refusals and the questions code keeps are decided before any reviewer, as they were. Claude Code's auto
mode, whose classifier reads the person's prose allow rules beside the transcript, is what this follows.
"""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.rules import STANDING, Rules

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
    from mibo.cardwait import doing
    conversation = doing(workspace).get("conversation")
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


def mount(app, workspace, body) -> None:
    from mibo.cardwait import doing
    from mibo.crossing import said_in

    @app.get("/api/standing")
    async def standing_list():
        """Settings › Privacy & security's list, and the settings tool's reading of it."""
        return {"rules": await asyncio.to_thread(rules, workspace)}

    @app.post("/api/standing")
    async def standing_change(request: Request):
        """{"remove": id} from Settings or the settings tool; {"add": text, "restricts": True for a limit} from the
        settings tool alone, past its gate (appmap.py), kept with the chat of the turn under way. The text is checked
        here again to be the person's whole message of that turn or one whole sentence of it, so no caller of this route keeps a part of
        one or words of anyone else. -> {"rules"}."""
        payload = await body(request)
        if isinstance(payload.get("remove"), int):
            left = await asyncio.to_thread(remove, workspace, payload["remove"])
            if left is None:
                return JSONResponse({"error": "no rule by that number"}, status_code=404)
            return {"rules": left}
        text = payload.get("add")
        if not isinstance(text, str) or not 0 < len(text) <= LONGEST:
            return JSONResponse({"error": "generic"}, status_code=400)
        if not said_in(workspace, text):
            return JSONResponse({"error": "not their words in this turn"}, status_code=403)
        kept = await asyncio.to_thread(add, workspace, text, str(doing(workspace).get("conversation") or ""),
                                       asked_before(workspace), payload.get("restricts") is True)
        if kept is None:
            return JSONResponse({"error": f"full: {MOST} rules are kept; one must be removed first"}, status_code=409)
        return {"rules": kept}
