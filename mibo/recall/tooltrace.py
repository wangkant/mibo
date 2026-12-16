"""The developers' record of how the reply model fared with its tools, kept on this computer and never shown.

One JSON line a turn that called a tool, in runtime/desktop/tool-trace.jsonl beside app.log: when, an opaque chat and
turn id, the model, the guardrail set its rounds were under and the review model (guards.py), how the turn ended,
whether they pressed Stop or later took its changes back (`undone`), and its rounds in order, each with the reasoning
the chat showed before it (masked as the page's copy is, secretwords.mask) and every call's built-in tool name, state,
attempt, milliseconds, the number of the helper that made it, and what a guardrail or the reviewer did and how they
answered (guards.mark: ids and fixed words). Never arguments, results, reasons, file contents or credentials. No page
or API reads it; tools/tool_trace.py does.
Bounded as logging.handlers.RotatingFileHandler bounds a log, by that handler itself. A “Temporary chat” leaves none;
deleting a chat takes its records, a forget takes its words from the reasoning, and a reset takes the files
(panels/desk._reset)."""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import threading
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from mibo import guards
from mibo.model.turns import current_turn
from mibo.recall import person
from mibo.store.storage import atomic_write_text
from mibo.text import channels, secretwords

FILE = "tool-trace.jsonl"
# [own choice] Two megabytes a file and two older files: some thousands of turns.
MAX_BYTES = 2_000_000
BACKUPS = 2
# Its files as the handler names them; no backup of the home holds one, as it holds no log (panels/desk.py).
NAMES = (FILE, *(f"{FILE}.{n}" for n in range(1, BACKUPS + 1)))
# [own choice] The calls kept a turn (helpers can make hundreds) and the reasoning kept before one round.
CALLS_MAX = 200
REASONING_MAX = 2000
# A call's state: it returned, or how it did not.
STATES = ("returned", "invalid", "unknown", "error", "blocked", "skipped", "interrupted", "uncertain", "timeout")
# These describe the tool sequence, not whether the person's goal was achieved.
OUTCOMES = ("finished", "detour", "unresolved", "partial")

_lock = threading.Lock()


def path(runtime: Path) -> Path:
    return Path(runtime) / "desktop" / FILE


def files(runtime: Path) -> list[Path]:
    """The record's files, the oldest first."""
    base = path(runtime)
    return [p for p in map(base.with_name, reversed(NAMES)) if p.is_file()]


def chat_id(conversation: str) -> str:
    return hashlib.sha256(conversation.encode()).hexdigest()[:12]


def turn_id(turn: str) -> str:
    """A turn's record id: opaque, and found again from its token when its changes are taken back (`undone`)."""
    return hashlib.sha256(f"turn:{turn}".encode()).hexdigest()[:12]


def open_round(lookups, calls: list[dict]) -> None:
    """A round's entry: the reasoning shown since the round before, and an event for each call (`lookups.events`)."""
    lookups.events = {}
    room = CALLS_MAX - sum(len(entry["calls"]) for entry in lookups.rounds)
    if room <= 0:
        # Shared with all helpers. Do not keep empty rounds or additional reasoning past the limit.
        if lookups.rounds:
            lookups.rounds[-1]["truncated"] = True
        return
    shown = ""
    turn = current_turn.get()
    if lookups.parent is None and turn is not None:
        # A helper's reasoning is never shown (turns.reasoning_shown); the reply's grows by each round's.
        text = (turn.thinking or {}).get("text", "")
        shown, lookups.thought_end = text[lookups.thought_end:].strip(), len(text)
    entry = {"reasoning": shown, "calls": []}
    if len(calls) > room:
        entry["truncated"] = True
    for call in calls[:room]:
        event = {"tool": "?", "state": "skipped", **({"helper": lookups.trace_run} if lookups.parent else {})}
        lookups.events[call["id"]] = event
        entry["calls"].append(event)
    lookups.rounds.append(entry)


def struggled(call: dict) -> bool:
    return call["state"] != "returned" or call.get("attempt", 1) > 1


def outcome(rounds: list[dict], ended: bool) -> str:
    """"unresolved" when the turn did not end on an answer of its own or its last call did not return; "detour" when
    a call failed or was repeated before that; else "finished"."""
    if rounds and rounds[-1].get("truncated"):
        return "partial"
    calls = [call for entry in rounds for call in entry["calls"]]
    own = [call for call in calls if "helper" not in call]
    if not ended or (own and own[-1]["state"] != "returned"):
        return "unresolved"
    return "detour" if any(map(struggled, calls)) else "finished"


def write(runtime: Path, conversation: str, lookups, model: str, ended: bool, *, turn: str = "", sets=(),
          reviewer: str = "", stopped: bool = False) -> None:
    """The turn's record appended; none for a “Temporary chat” or a turn that called no tool. Its reasoning masked
    with the secrets of every message of theirs the turn read, and left out of a turn they asked not to keep. `turn`
    is its token (ChatLookups.turn), `sets` the guardrail sets its rounds were under, `reviewer` the review model."""
    if channels.private_chat(conversation) or not lookups.rounds:
        return
    # As the page masks with every message of theirs (pagechat.PageChat._mask): an earlier one may name a secret.
    values: dict[str, str] = {}
    for text in [lookups.said, *(row["content"] for row in lookups.history or [] if row.get("role") == "user")]:
        values.update(secretwords.secret_values(str(text or "")))

    def masked(text: str) -> str:
        return secretwords.mask(text, values)[0]
    rounds = []
    # A number per helper run. A reused name must not join two separate attempts.
    helpers: dict[object, int] = {}
    for entry in lookups.rounds:
        said = "" if lookups.unsaid else masked(entry["reasoning"])[:REASONING_MAX]
        calls = [{**call, "helper": helpers.setdefault(call["helper"], len(helpers) + 1)} if "helper" in call
                 else dict(call) for call in entry["calls"]]
        rounds.append({**({"reasoning": said} if said else {}), "calls": calls})
    record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "chat": chat_id(conversation),
              "turn": turn_id(turn) if turn else secrets.token_hex(6), "model": model,
              # The full set when any round was under it.
              "set": guards.LEAN if set(sets) == {guards.LEAN} else guards.FULL, "reviewer": reviewer,
              "outcome": outcome(lookups.rounds, ended and not stopped and not lookups.cut_short),
              **({"stopped": True} if stopped else {}), "rounds": rounds}
    where = path(runtime)
    where.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        # Opened for this line alone, so a delete can rewrite the files and a test's home can go.
        handler = RotatingFileHandler(where, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8", delay=True)
        try:
            handler.handle(logging.makeLogRecord({"msg": json.dumps(record, ensure_ascii=False)}))
        finally:
            handler.close()


def _parsed(line: str) -> dict | None:
    try:
        return json.loads(line)
    except ValueError:
        # A line a crash cut short: no chat can be told from it, so a rewrite drops it.
        return None


def _lines(file: Path) -> list[str]:
    # Unicode line separators are legal inside a JSON string. Only a physical newline ends a record.
    with file.open(encoding="utf-8", errors="replace") as stream:
        return [line.rstrip("\n") for line in stream]


def read(file: Path) -> list[dict]:
    """The records of one of the record's files, the oldest first."""
    return [record for record in map(_parsed, _lines(file)) if record is not None]


def _rewrite(runtime: Path, change: Callable[[dict], dict | None]) -> None:
    """Each file of the record with every record passed through `change` (None drops it); one left empty goes."""
    with _lock:
        for file in files(runtime):
            lines = _lines(file)
            kept = [json.dumps(changed, ensure_ascii=False) for record in map(_parsed, lines)
                    if record is not None and (changed := change(record)) is not None]
            if kept == lines:
                continue
            if kept:
                atomic_write_text(file, "\n".join(kept) + "\n")
            else:
                file.unlink()


def undone(runtime: Path, turn: str) -> None:
    """The person took a turn's changes back: its record says so."""
    ident = turn_id(turn)
    _rewrite(runtime, lambda record: {**record, "undone": True} if record.get("turn") == ident else record)


def forget(runtime: Path, conversations: Iterable[str]) -> None:
    """The records of these chats go, as their chat record does."""
    gone = {chat_id(conversation) for conversation in conversations}
    _rewrite(runtime, lambda record: None if record["chat"] in gone else record)


def scrub(runtime: Path, hit: Callable[[str], bool], code: str) -> None:
    """A forget's words leave the reasoning kept, each sentence holding them put as the forgotten mark in `code`'s
    language, as they leave the chats (person.scrub)."""

    def change(record: dict) -> dict:
        for entry in record["rounds"]:
            if hit(entry.get("reasoning", "")):
                entry["reasoning"] = person.scrub(entry["reasoning"], hit, code)
        return record
    _rewrite(runtime, change)
