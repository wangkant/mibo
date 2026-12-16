"""Helpers the person keeps for a kind of task (subagent.py).

Claude Code keeps custom subagents the same way: a name, a description, and the subagent's own instructions, which it
"proactively delegates tasks" to (code.claude.com/docs/en/sub-agents), and the person makes them (/agents); it offers
none of its own. Here the model keeps one by calling keep_subagent when they ask for it, and it is kept only on their
yes to the app's question in the chat. It is never kept, launched or forgotten in a turn that what it read from
outside has steered (`_steered`), so a page cannot plant or delete one; nor kept in a “Temporary chat”, and kept again
under its name it keeps its access. A launch, which runs its assignment as their request in the agent's own chat, is
asked on a card every time (cardwait.ALONE "agent"). The turn's context lists the kept helpers (`context`). The same
records are the agents in the app's sidebar (agentchats.py), which the person also makes, renames, edits and deletes
there on the app's own page (`make`, `change`, `drop`)."""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from pathlib import Path

from mibo import guards
from mibo.safety import crossing
from mibo.store.storage import atomic_write_text
from mibo.text import i18n
from mibo.text.textproc import strip_web_desc

FILE = "helpers.json"
NAME = "keep_subagent"
# [own choice] Helpers kept at most: kept by the model, the one used longest ago gives way; made on the page, the form
# refuses one more.
MOST = 20
# [own choice] The longest name, and the longest standing instructions (a page or so).
NAME_MAX = 40
TASK_MAX = 2000
# [own choice] The words of a kept helper's task the list shows.
TASK_SHOWN = 160

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Launch an independent agent in its own sidebar chat when the work needs a separate result or ongoing "
        "context. Design its standing task and first assignment yourself. The app asks before launch. It runs after "
        "this turn, so do not wait or claim completion. For a result needed now use subagent. Keep or forget a "
        "helper when asked."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["keep", "forget", "launch"]},
        "name": {"type": "string", "description": "A few words in their language, the name it is started by."},
        "task": {"type": "string", "description": (
            "Standing instructions in their language. For launch, omit to reuse an existing agent by name.")},
        "assignment": {"type": "string", "description": "For launch: first message in its own chat, shown for approval."},
        "reads_only": {"type": "boolean", "description": "Search and read only. New independent agents default to true."}},
        "required": ["action", "name"]}}}


def _path(runtime: Path) -> Path:
    return Path(runtime) / FILE


def load(runtime: Path) -> dict:
    """{"kept": [{"id", "name", "task", "reads_only", "asked", "at", "used"}]}. `asked` is the person's message of the
    turn it was kept in, "" for one made on the page. A helper kept before helpers had ids is given one from when it
    was kept and its name, the same at every read until a save keeps it."""
    try:
        data = json.loads(_path(runtime).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    kept = [h for h in data.get("kept") or [] if isinstance(h, dict) and h.get("name")]
    for helper in kept:
        helper.setdefault("id", hashlib.sha256(f"{helper.get('at')}:{helper['name']}".encode()).hexdigest()[:16])
    return {"kept": kept}


def _save(runtime: Path, data: dict) -> None:
    atomic_write_text(_path(runtime), json.dumps(data, ensure_ascii=False))


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


def named(runtime: Path, name: str) -> dict | None:
    """The kept helper of that name, its case and spacing aside."""
    return next((h for h in load(runtime)["kept"] if _key(h["name"]) == _key(name)), None)


def by_id(runtime: Path, ident: str) -> dict | None:
    return next((h for h in load(runtime)["kept"] if h["id"] == ident), None)


def same(one: dict | None, other: dict | None) -> bool:
    """Whether two looks at an agent find what a yes was given to: no agent either time, or the same id, name,
    instructions and access. When it was last used is not among them."""
    def terms(h: dict | None) -> tuple | None:
        return h and (h["id"], h["name"], h["task"], h.get("reads_only") is True)
    return terms(one) == terms(other)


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


def context(runtime: Path) -> str:
    """The turn's note of the kept helpers."""
    kept = load(runtime)["kept"]
    if not kept:
        return ""
    return ("<kept_helpers>\nHelpers they keep for kinds of task; start one with subagent and its name:\n"
            + "\n".join(f"- {h['name']}: {' '.join(str(h['task']).split())[:TASK_SHOWN]}" for h in kept)
            + "\n</kept_helpers>\n\n")


def _read(lookups, code: str) -> list[str]:
    """The card's line that the turn read outside material (`_steered`), in the lean set, where the card is then
    still asked; none otherwise."""
    return [i18n.t("agents.afterMaterial", code)] if _steered(lookups) else []


def _card(name: str, task: str, reads: bool, lookups) -> dict:
    """The question before a helper is kept (safety/asked.py, kind "helper") in every interface language: its access, then
    its instructions."""
    from mibo.text import chatlangs
    return {"type": "helper", **{code: {"title": i18n.t("ask.keepHelper", code, name=name), "lines": [
        *_read(lookups, code), i18n.t("agents.readsOnly" if reads else "agents.normalAccess", code), task]}
        for code in chatlangs.CODES}}


def _forget_card(name: str, lookups) -> dict:
    """The lean set's question before a helper is forgotten in a turn that read outside material."""
    from mibo.text import chatlangs
    return {"type": "helper", **{code: {"title": i18n.t("ask.forgetHelper", code, name=name),
                                        "lines": _read(lookups, code)} for code in chatlangs.CODES}}


# Set on a turn's lookups (its helpers' too) once they decline a keep or a launch: no other agent is asked for in
# that turn.
DECLINED = "agent_declined"
PENDING = "Error: this agent already has a pending assignment. Do not queue it again."


def _steered(lookups) -> bool:
    """Whether outside material may have written this call: what the turn read (crossing.steered), or the page of a
    link in their message, which the app read ahead into it (messages.py)."""
    from mibo.model.turns import current_turn
    turn = current_turn.get()
    return crossing.steered(lookups.crossing.summary()) or bool(turn and turn.linked)


async def use(agent, args: dict, lookups) -> str:
    """keep_subagent: a helper kept on their yes, or forgotten; what the model reads of it."""
    from mibo.text import channels
    runtime = agent.memory_file.parent
    name = " ".join(str(args.get("name") or "").split())[:NAME_MAX]
    if not name:
        return "Error: give the helper's name."
    if args.get("action") == "launch":
        return await _launch(agent, args, lookups, runtime)
    data = load(runtime)
    older = guards.older("mind")
    if args.get("action") == "forget":
        # What a page asks for deletes none of their agents: refused in the full set, asked on a card in the lean.
        if _steered(lookups) and older.after_material():
            return ("(not forgotten: this turn read material from outside that may have steered it; a helper is "
                    "forgotten only in a turn of their own words)")
        left = [h for h in data["kept"] if h["name"] != (named(runtime, name) or {}).get("name")]
        if len(left) == len(data["kept"]):
            return f"(no helper is kept by the name \"{name}\")"
        if _steered(lookups):
            ask = agent.ask_in_chat
            if ask is None or await ask(lookups.conversation, _forget_card(name, lookups), "agent") is not True:
                return "(not forgotten: they did not say yes)"
            data = load(runtime)
            left = [h for h in data["kept"] if h["name"] != (named(runtime, name) or {}).get("name")]
        _save(runtime, {**data, "kept": left})
        return f"(forgotten: the helper \"{name}\")"
    task = " ".join(str(args.get("task") or "").split())[:TASK_MAX]
    if not task:
        return "Error: give its standing instructions in task."
    if _steered(lookups) and older.after_material():
        return ("(not kept: this turn read material from outside that may have steered it; a helper is kept only "
                "in a turn of their own words)")
    # A “Temporary chat” keeps nothing, their words in it least of all (recall/memtool.py).
    if channels.private_chat(lookups.conversation):
        return "(not kept: this is a temporary chat, which keeps nothing; say so plainly)"
    if vars(lookups.parent or lookups).get(DECLINED) and older.declined():
        return "(not kept: they declined an agent in this turn; do not ask again)"
    ask = agent.ask_in_chat
    if ask is None:
        return "(not kept: there is no chat to ask them in)"
    # Kept again under its name, it keeps its access: only the app's own page lets an agent do more. In the lean set
    # the card, which says its access, may widen it.
    before = named(runtime, name)
    reads = args.get("reads_only") is True or bool(
        before and before.get("reads_only") and (args.get("reads_only") is not False or older.access_fixed()))
    # A plain question in the full set; in the lean one a card of its own, in a turn that read outside material too.
    yes = await ask(lookups.conversation, _card(name, task, reads, lookups), older.helper_risk() or "agent")
    now, asked = time.time(), " ".join(strip_web_desc(lookups.said).split())
    data = load(runtime)
    if yes is not True:
        vars(lookups.parent or lookups)[DECLINED] = True
        return "(not kept: they said no)"
    # Kept again under its name, it keeps its id and its place, and with them its chat in the sidebar (agentchats.py).
    old = next((h for h in data["kept"] if _key(h["name"]) == _key(name)), None)
    if not same(old, before):
        return "(not kept: that agent changed while they were asked; nothing was kept)"
    kept = [h for h in data["kept"] if h is not old]
    kept.append({"id": old["id"] if old else secrets.token_hex(8), "name": name, "task": task,
                 "reads_only": reads, "asked": asked, "at": old["at"] if old else now, "used": now})
    kept.sort(key=lambda h: -float(h.get("used") or 0))
    _save(runtime, {**data, "kept": kept[:MOST]})
    return f"(kept: the helper \"{name}\"; start it with subagent and this name)"


async def _launch(agent, args: dict, lookups, runtime: Path) -> str:
    """Only the approved assignment enters a separate persistent chat. Never promote a helper's own output."""
    from mibo.model import turns
    from mibo.text import channels, chatlangs

    older = guards.older("mind")
    if (lookups.parent is not None or channels.agent_of(lookups.conversation)
            or channels.private_chat(lookups.conversation) or turns.run_of() is not None
            or (_steered(lookups) and older.after_material())):
        return "Error: launch only from an ordinary chat before reading outside material."
    if vars(lookups.parent or lookups).get(DECLINED) and older.declined():
        return "Error: they declined an agent in this turn. Do not ask again."
    launch = agent.launch_agent
    ask = agent.ask_in_chat
    if not launch or not ask:
        return "Error: independent agents need the app and an approval in this chat."
    name = " ".join(str(args.get("name") or "").split())
    assignment = str(args.get("assignment") or "").strip()
    task = str(args.get("task") or "").strip()
    if not assignment or len(assignment) > TASK_MAX or len(name) > NAME_MAX:
        return "Error: give a short agent name and a concrete first assignment."
    existing = named(runtime, name)
    pending = agent.agent_pending
    if existing and pending and pending(existing["id"]):
        return PENDING
    if existing and task and task != existing["task"]:
        return "Error: that name is taken. Omit task to use its existing instructions or choose another name."
    reads = bool(existing.get("reads_only")) if existing else args.get("reads_only") is not False
    if existing and args.get("reads_only") is True and not reads:
        return "Error: that saved agent is not read-only. Choose a new name for a read-only agent."
    # In the lean set the card, which says its access, may widen a saved agent's.
    widens = bool(existing and reads and args.get("reads_only") is False and not older.access_fixed())
    reads = reads and not widens
    if existing:
        task = existing["task"]
    elif not task or len(task) > TASK_MAX or len(load(runtime)["kept"]) >= MOST:
        return "Error: check the instructions and the number of agents before creating one."
    card = {"type": "helper"}
    for code in chatlangs.CODES:
        title = i18n.t("agents.runExisting" if existing else "agents.runNew", code, name=name)
        card[code] = {"title": title, "lines": [
            *_read(lookups, code), i18n.t("agents.readsOnly" if reads else "agents.normalAccess", code),
            i18n.t("agents.instructions", code), task, i18n.t("agents.firstJob", code), assignment]}
    # On a card with its lines in sight: the assignment runs as their request where they are not watching.
    if await ask(lookups.conversation, card, "agent") is not True:
        vars(lookups.parent or lookups)[DECLINED] = True
        return "Error: launch declined. Do not retry."
    if not same(named(runtime, name), existing) or (_steered(lookups) and older.after_material()):
        return "Error: context changed. No agent launched."
    # Check again before changing a saved agent's access. The card may have been open for a while.
    if existing and pending and pending(existing["id"]):
        return PENDING
    record = existing or make(runtime, name, task, reads, time.time())
    if widens:
        record = change(runtime, record["id"], reads_only=False)
    return launch(record, assignment)
