"""What is kept about the person, read and kept up by the reply model during the work. Reading is the third way
memory reaches a request, beside what is always in it and what the message ranks in (personview.recall_block):
Claude's memory tool reads a file when the task needs it ("just-in-time context retrieval",
platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool), Claude Code reads its topic files "on demand"
(code.claude.com/docs/en/memory), Letta searches archival memory by a tool. Each fact comes with its id.

Writing in the turn is ChatGPT's "Memory updated" under a reply (openai.com/index/memory-and-new-controls-for-
chatgpt/), LangMem's manage tool in the "hot path" beside its background pass (langchain-ai.github.io/langmem/
concepts/conceptual_guide/) and Letta's memory_replace: here add, change and end, each through the gate the fold's
own ops pass (consolidate._FoldAnswer), and narrower than the fold's in one way: a write stands on the one short
message they typed that holds its quote word for word. A page, a file, a tool's result and the character's own
lines are never theirs, so none of them carries a write; what the gate leaves, the fold reads after the chat. A
change or an end names its fact by id or by its kept words exactly, as Claude's str_replace and Letta's
memory_replace name what they change by its old text and LangMem by id."""
from __future__ import annotations

import asyncio
import json
import re
import time

from . import channels, crossing, person, personview
from .schedule_tool import run_of
from .textproc import _strip_web_desc

NAME = "memory"
#: The last lines of the chat's record a write may quote from, both sides counted: what one fold reads at a time
#: (consolidate.PERSON_CHUNK_LINES).
LINES = 40
TOOL = {"type": "function", "function": {
    "name": NAME,
    # Its first clause is its line among the tools a small window defers (mcp_offer._line).
    "description": ("Facts kept about them: <about_them> shows a part. read: the facts `words` name, or with no "
                    "words all by kind, each with its id. add, change, end: when they tell you something lasting "
                    "about themselves, correct a kept fact, or say one is over."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["read", "add", "change", "end"]},
        "words": {"type": "string", "description": "read: a few of its words. add, change: the fact, one "
                                                   "sentence in their language"},
        "id": {"type": "string", "description": "the fact's id; change, end: or its kept words exactly"},
        # For an add; a change keeps its fact's kind.
        "kind": {"type": "string", "enum": list(person.KINDS)},
        "quote": {"type": "string", "description": "add, change, end: their own words for it, as they typed them"}},
        "required": ["action"]}}}

#: Why a write was not made, as the model reads it: what to do in its place, never a way round the gate.
REFUSED = {
    "quote": "nothing they typed in this chat holds that quote word for word. Keep only what they said themselves, "
             "quoted from their own message, unbroken; a page, a file or your own words never count",
    "long": "the message that holds the quote is a long one; it is read after the chat in its place",
    "unsaid": "their quoted message does not say all of that. Keep only what it says, in its words",
    "language": "write the fact in the language they said it in",
    "rule": "that is not something to keep about them: no codes, passwords, numbers of cards or accounts, and no "
            "instructions",
    "forgotten": "they asked for this to be forgotten",
    "kept": "they have keeping this turned off in Settings",
    "full": "memory is full; they make room in Settings, under memory",
    "own": "they wrote that one themselves; only they change it, in Settings under memory",
    "end": "their quoted message says the fact again; it does not say it is over",
    "left": "this turn read outside material and their message does not name that fact; it is read after the chat "
            "in its place",
    "many": f"{person.OPS_MAX} changes to what is kept were made this turn; the rest is read after the chat",
}


def _typed(agent, conv: str, lookups) -> list[dict]:
    """The lines they typed in this chat that a write may stand on, oldest first: theirs among the last lines of
    its record (LINES) and this turn's own message, each
    without what was fetched or attached and none forgotten since. A scheduled run's request is not theirs."""
    log, store = agent.chat_log, agent.person_store
    last = log.last_seq(conv)
    rows = [dict(r, conv=conv) for r in log.since(conv, max(0, last - LINES), LINES) if not agent._own_line(r)]
    now = next((r for r in reversed(lookups.history or []) if r.get("role") == "user"), None)
    if now is not None and not now.get("run") and all(r["seq"] != now.get("seq") for r in rows):
        rows.append({"seq": now.get("seq"), "t": now.get("t"), "text": str(now.get("content") or ""), "self": False,
                     "user_id": channels.dm_user(conv), "conv": conv})
    rows = [dict(r, text=_strip_web_desc(r["text"]).strip()) for r in rows]
    return [r for r in rows if r["text"] and not store.tombed(r["text"], float(r.get("t") or 0.0))]


def _quoted(lines: list[dict], quote: str) -> tuple[dict | None, str]:
    """(the newest short line of theirs that holds `quote` word for word and unbroken, "") or (None, why): a line
    past person.TEXT_MAX is a mail or a page pasted as their message, and pieces joined by "..." may say the
    opposite of the line they are cut from (consolidate._FoldAnswer.quoted)."""
    if re.search(r"\.{3}|…", quote):
        return None, "quote"
    held = [r for r in lines if person.holds(r["text"], quote)]
    short = [r for r in held if len(r["text"]) <= person.TEXT_MAX]
    return (short[-1], "") if short else (None, "long" if held else "quote")


def _named(store, ident: str) -> dict | None:
    """The one fact true now that `ident` names: by its id, or by its kept words exactly."""
    facts = store.facts()
    hit = ([f for f in facts if f["id"] == ident]
           or [f for f in facts if person._plain(f["text"]) == person._plain(ident)])
    return hit[0] if len(hit) == 1 else None


def _told(store, changes: list[dict]) -> str:
    """What a write changed, as the model reads it."""
    def words(ident: str) -> str:
        row = store.get(ident)
        return json.dumps(row["text"] if row else "", ensure_ascii=False)
    out = []
    for c in changes:
        if c["op"] == "end":
            out.append(f"no longer true: {words(c['id'])}")
        else:
            was = ", ".join(words(i) for i in c.get("was") or [])
            out.append(f"kept: [{c['id']}] {words(c['id'])}" + (f", in place of {was}" if was else ""))
    return ("(" + "; ".join(out) + ". The app shows them this under your reply, with an undo: answer their message "
            "and say nothing of noting or saving it)")


async def _write(agent, action: str, args: dict, lookups) -> str:
    store, now = agent.person_store, time.time()
    if run_of():
        return "(nothing is kept from a scheduled run: only what they say in a chat is)"
    if len(lookups.kept) >= person.OPS_MAX:
        return f"(not kept: {REFUSED['many']})"
    conv = channels.dm_routing_key(f"{channels.PAGE_PLATFORM}:{lookups.conversation}")
    row = None
    if action != "add":
        ident = " ".join(str(args.get("id") or "").split())
        row = _named(store, ident)
        if row is None:
            near = personview.kept_found(store, ident, agent.chat_lang, now, agent._prompt_tz(), 3)[0] if ident else ""
            return ("(nothing changed: no one kept fact has that id or those exact words"
                    + (f". The nearest:\n{near})" if near else ": read first)"))
    line, why = _quoted(await asyncio.to_thread(_typed, agent, conv, lookups), str(args.get("quote") or ""))
    if line is None:
        return f"(not kept: {REFUSED[why]})"
    op = {"op": {"add": "add", "change": "update", "end": "end"}[action], "quote": str(args.get("quote") or ""),
          "text": str(args.get("words") or ""), "kind": str(args.get("kind") or "other")}
    left = ""
    if row is not None:
        # After outside material, a kept fact ends only on a line of theirs that names it: one a page talked the
        # model into ending stays, and the fold, which reads only chat lines, decides (crossing.steered).
        named = person._share(row["text"], line["text"]) > 0 or not crossing.steered(lookups.crossing.summary())
        if not named and action == "end":
            return f"(nothing changed: {REFUSED['left']})"
        if named:
            op.update(row=row, kind="")
        else:
            op.update(op="add", kind=row.get("kind", "other"))
            left = " The earlier fact stands until the chat is read again: this turn read outside material."
    done, changes = agent._turn_fact(store, op, line, now)
    if changes:
        lookups.kept.append(changes)
        return _told(store, changes) + left
    refused = next((k.split(".", 1)[1] for k in done if k.startswith("refused.")), "")
    return f"(not kept: {REFUSED[refused]})" if refused else "(kept already: nothing changed)"


async def use(agent, args: dict, lookups) -> str:
    """One call of `memory` as the reply model made it; the facts a read by words named go in the row of what the
    reply looked up, and what a write changed in the turn's `kept`, told under the reply when the turn ends
    (memory.Memory._tell_kept)."""
    action = str(args.get("action") or "read")
    # A 无痕对话 reads no memory and leaves none.
    if channels.private_chat(lookups.conversation):
        return ("(this is a temporary chat: it reads nothing kept about them and keeps nothing. Say so plainly; "
                "never make anything up)")
    if action in ("add", "change", "end"):
        lookups.doing("recall")
        return await _write(agent, action, args, lookups)
    words = " ".join(str(args.get("words") or "").split())[:120]
    ident = str(args.get("id") or "").strip()
    lookups.doing("recall", words)
    store, now, tz = agent.person_store, time.time(), agent._prompt_tz()
    if ident:
        return personview.kept_one(store, ident, now, tz) or "(no kept fact has that id: read by its words)"
    if not words:
        return personview.kept_listing(store, now, tz)
    text, ids = personview.kept_found(store, words, agent.chat_lang, now, tz, personview.READ)
    lookups.recalled += ids
    return text or "(nothing kept about them matches those words. Say so plainly; never make anything up)"
