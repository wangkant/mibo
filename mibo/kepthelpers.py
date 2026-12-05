"""Helpers kept for a kind of task the person asks for again and again (subagent.py).

Claude Code keeps custom subagents the same way: a name, a description, and the subagent's own instructions, which it
"proactively delegates tasks" to (code.claude.com/docs/en/sub-agents). Here a kept helper is kept only on the
person's yes to the app's question in the chat. It is never kept in a turn that what it read from outside has
steered (crossing.steered), so a page cannot plant one. The turn's context lists the kept helpers (`context`) and,
when the person's message is like ones they sent REPEATS - 1 times in the last DAYS days with no helper kept or
declined for it, says so with those messages: the evidence the model may offer one on. The model offers it by
calling keep_subagent, and the app asks them. The same records are the agents in the app's sidebar (agentchats.py),
which the person also makes, renames, edits and deletes there on the app's own page (`make`, `change`, `drop`)."""
from __future__ import annotations

import hashlib
import json
import math
import secrets
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import chatlog, crossing, i18n
from .storage import atomic_write_text
from .textproc import _focus_tokens, _strip_web_desc

FILE = "helpers.json"
NAME = "keep_subagent"
# [own choice] Helpers kept at most: kept by the model, the one used longest ago gives way; made on the page, the form
# refuses one more.
MOST = 20
# [own choice] The longest name, and the longest standing instructions (a page or so).
NAME_MAX = 40
TASK_MAX = 2000
# [own choice] A message and two like it within thirty days are a task they keep asking for; a past message is
# like it at a cosine similarity of NEAR (`_alike`), and a declined offer is not made again for a like message
# within the same days.
REPEATS = 3
DAYS = 30
NEAR = 0.5
# [own choice] The words of a past message the note quotes, and of a kept helper's task the list shows.
QUOTE_MAX = 80
TASK_SHOWN = 160

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Keep a helper for a kind of task they ask for again and again, so a later subagent call by its name works "
        "to the same instructions; or forget one. To keep one the app asks them in this chat itself, so your words "
        "do not ask it too."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["keep", "forget"]},
        "name": {"type": "string", "description": "A few words in their language, the name it is started by."},
        "task": {"type": "string", "description": (
            "To keep: its standing instructions in their language, what it does each time and how it reports; "
            "the question shows them these.")},
        "reads_only": {"type": "boolean", "description": "To keep: true when it only searches and reads."}},
        "required": ["action", "name"]}}}


def _path(runtime: Path) -> Path:
    return Path(runtime) / FILE


def load(runtime: Path) -> dict:
    """{"kept": [{"id", "name", "task", "reads_only", "asked", "at", "used"}], "declined": [{"name", "task", "asked",
    "at"}]}. `asked` is the person's message of the turn it was offered in, "" for one made on the page. A helper kept
    before helpers had ids is given one from when it was kept and its name, the same at every read until a save keeps
    it."""
    try:
        data = json.loads(_path(runtime).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    kept = [h for h in data.get("kept") or [] if isinstance(h, dict) and h.get("name")]
    for helper in kept:
        helper.setdefault("id", hashlib.sha256(f"{helper.get('at')}:{helper['name']}".encode()).hexdigest()[:16])
    return {"kept": kept, "declined": [d for d in data.get("declined") or [] if isinstance(d, dict)]}


def _save(runtime: Path, data: dict) -> None:
    atomic_write_text(_path(runtime), json.dumps(data, ensure_ascii=False))


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


def named(runtime: Path, name: str) -> dict | None:
    """The kept helper of that name, its case and spacing aside."""
    return next((h for h in load(runtime)["kept"] if _key(h["name"]) == _key(name)), None)


def by_id(runtime: Path, ident: str) -> dict | None:
    return next((h for h in load(runtime)["kept"] if h["id"] == ident), None)


def used(runtime: Path, name: str, now: float) -> None:
    data = load(runtime)
    for helper in data["kept"]:
        if helper["name"] == name:
            helper["used"] = now
    _save(runtime, data)


def _written(data: dict, name: str, task: str, own: dict | None = None) -> tuple[str, str]:
    """A name and standing instructions as the page's form gave them, as kept: the name on one line, the instructions
    with their lines. A ValueError with the page's code for an empty or overlong one, or a name another helper has,
    its case and spacing aside."""
    name = " ".join(str(name or "").split())
    task = "\n".join(line.rstrip() for line in str(task or "").strip().splitlines())
    if not name:
        raise ValueError("agent_name_required")
    if len(name) > NAME_MAX:
        raise ValueError("agent_name_long")
    if any(h is not own and _key(h["name"]) == _key(name) for h in data["kept"]):
        raise ValueError("agent_name_taken")
    if not task:
        raise ValueError("agent_task_required")
    if len(task) > TASK_MAX:
        raise ValueError("agent_task_long")
    return name, task


def make(runtime: Path, name: str, task: str, reads_only: bool, now: float) -> dict:
    """A helper made on the app's own page: the person wrote it there, so it is kept as written with no question."""
    data = load(runtime)
    if len(data["kept"]) >= MOST:
        raise ValueError("agent_too_many")
    name, task = _written(data, name, task)
    helper = {"id": secrets.token_hex(8), "name": name, "task": task, "reads_only": reads_only is True, "asked": "",
              "at": now, "used": now}
    _save(runtime, {**data, "kept": [*data["kept"], helper]})
    return helper


def change(runtime: Path, ident: str, name: str | None = None, task: str | None = None,
           reads_only: bool | None = None) -> dict:
    """A helper renamed, given other instructions or switched to reading only, on the app's own page."""
    data = load(runtime)
    helper = next((h for h in data["kept"] if h["id"] == ident), None)
    if helper is None:
        raise ValueError("agent_gone")
    name, task = _written(data, helper["name"] if name is None else name, helper["task"] if task is None else task,
                          helper)
    helper.update(name=name, task=task, **({} if reads_only is None else {"reads_only": reads_only is True}))
    _save(runtime, data)
    return helper


def drop(runtime: Path, ident: str) -> None:
    data = load(runtime)
    _save(runtime, {**data, "kept": [h for h in data["kept"] if h["id"] != ident]})


def _alike(said: str, texts: list[str], lang: str) -> list[int]:
    """The indexes of the texts like `said`: the cosine similarity of their TF-IDF vectors is NEAR or more. The
    terms are the retrieval tokens (textproc._focus_tokens), each counted once; the IDF is taken over `said` and the
    texts and smoothed as scikit-learn's TfidfVectorizer smooths it, ln((1 + n) / (1 + df)) + 1, so a term in
    every message still counts and a few messages give a usable measure."""
    docs = [_focus_tokens(text, lang) for text in [said, *texts]]
    if not docs[0]:
        return []
    df = Counter(token for doc in docs for token in doc)
    weight = {token: (math.log((1 + len(docs)) / (1 + d)) + 1) ** 2 for token, d in df.items()}
    norms = [math.sqrt(sum(weight[t] for t in doc)) for doc in docs]
    return [n for n, doc in enumerate(docs[1:]) if doc
            and sum(weight[t] for t in docs[0] & doc) >= NEAR * norms[0] * norms[n + 1]]


def repeated(log: chatlog.ChatLog, runtime: Path, said: str, now: float, lang: str) -> list[dict]:
    """Their messages of the last DAYS days like `said`, newest first, when there are REPEATS - 1 or more and no helper
    kept or declined in that time is for a like task; else none."""
    since = now - DAYS * 86400
    rows = [{"t": t, "text": text} for t, text in log.db.read(
        "SELECT t, text FROM chatlog WHERE self = 0 AND gone = 0 AND t >= ? ORDER BY t DESC", (since,))
        if str(text).strip() and str(text).strip() != said.strip()]
    data = load(runtime)
    # Each kept or declined helper with the message it was offered on: the person's words, as these are.
    covered = [str(h.get("asked") or "") for h in data["kept"]] + [
        str(d.get("asked") or "") for d in data["declined"] if float(d.get("at") or 0) >= since]
    if _alike(said, covered, lang):
        return []
    like = [rows[n] for n in _alike(said, [r["text"] for r in rows], lang)]
    return like if len(like) >= REPEATS - 1 else []


def context(log: chatlog.ChatLog, runtime: Path, said: str, now: float, lang: str) -> str:
    """The turn's note of the kept helpers, and of earlier messages like this one (`repeated`)."""
    kept = load(runtime)["kept"]
    parts = []
    if kept:
        parts.append("<kept_helpers>\nHelpers kept for tasks they ask for often; start one with subagent and its "
                     "name:\n" + "\n".join(f"- {h['name']}: {' '.join(str(h['task']).split())[:TASK_SHOWN]}"
                                         for h in kept) + "\n</kept_helpers>")
    like = repeated(log, runtime, said, now, lang) if said.strip() else []
    if like:
        quoted = "; ".join(f"{datetime.fromtimestamp(r['t']).strftime('%m-%d')} "
                           f"\"{' '.join(r['text'].split())[:QUOTE_MAX]}\"" for r in like[:REPEATS])
        parts.append(f"<asked_before>\nTheir earlier messages like this one: {quoted}. If it is one task they keep "
                     f"asking for, then once this one is done, call {NAME} in this reply to offer a helper kept for "
                     f"it, with standing instructions for any such request; the app asks them, so do not ask in "
                     f"words.\n</asked_before>")
    return "\n\n".join(parts) + ("\n\n" if parts else "")


def _card(name: str, task: str) -> dict:
    """The question before a helper is kept (asked.py, kind "helper") in every interface language."""
    from . import chatlangs
    return {"type": "helper", **{code: {"title": i18n.t("ask.keepHelper", code, name=name), "lines": [task]}
                                for code in chatlangs.CODES}}


async def use(agent, args: dict, lookups) -> str:
    """keep_subagent: a helper kept on their yes, or forgotten; what the model reads of it."""
    runtime = agent.memory_file.parent
    name = " ".join(str(args.get("name") or "").split())[:NAME_MAX]
    if not name:
        return "Error: give the helper's name."
    data = load(runtime)
    if args.get("action") == "forget":
        left = [h for h in data["kept"] if h["name"] != (named(runtime, name) or {}).get("name")]
        if len(left) == len(data["kept"]):
            return f"(no helper is kept by the name \"{name}\")"
        _save(runtime, {**data, "kept": left})
        return f"(forgotten: the helper \"{name}\")"
    task = " ".join(str(args.get("task") or "").split())[:TASK_MAX]
    if not task:
        return "Error: give its standing instructions in task."
    if crossing.steered(lookups.crossing.summary()):
        return ("(not kept: this turn read material from outside that may have steered it; a helper is kept only "
                "in a turn of their own words)")
    ask = getattr(agent, "ask_in_chat", None)
    if ask is None:
        return "(not kept: there is no chat to ask them in)"
    yes = await ask(lookups.conversation, _card(name, task), "memory")
    now, asked = time.time(), " ".join(_strip_web_desc(lookups.said).split())
    data = load(runtime)
    if yes is not True:
        data["declined"] = [*data["declined"], {"name": name, "task": task, "asked": asked, "at": now}][-MOST:]
        _save(runtime, data)
        return "(not kept: they said no; it is not offered again for a like task this month)"
    # Kept again under its name, it keeps its id and its place, and with them its chat in the sidebar (agentchats.py).
    same = next((h for h in data["kept"] if _key(h["name"]) == _key(name)), None)
    kept = [h for h in data["kept"] if h is not same]
    kept.append({"id": same["id"] if same else secrets.token_hex(8), "name": name, "task": task,
                 "reads_only": args.get("reads_only") is True, "asked": asked, "at": same["at"] if same else now,
                 "used": now})
    kept.sort(key=lambda h: -float(h.get("used") or 0))
    _save(runtime, {**data, "kept": kept[:MOST]})
    return f"(kept: the helper \"{name}\"; start it with subagent and this name)"
