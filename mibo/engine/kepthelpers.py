"""Helpers the person keeps for a kind of task (subagent.py), as Claude Code keeps custom subagents. Kept on their own typed
words, or on their yes in the chat to any other; never kept, launched, renamed, drawn anew or forgotten in a turn outside
material steered, so a page cannot plant or delete one; never kept in a temporary chat. A launch is asked on a card every
time. The same records are the sidebar's agents, which the person's first message in a new agent's chat begins (`begin`)
and what they say there changes (`told`)."""
from __future__ import annotations

import hashlib
import itertools
import json
import re
import secrets
import time
from pathlib import Path

from mibo import guards
from mibo.engine import agentlooks
from mibo.model import turns
from mibo.safety import crossing
from mibo.store.storage import atomic_write_text, read_text_waiting
from mibo.text import channels, chatlangs, i18n
from mibo.text.textproc import clip, one_line, strip_web_desc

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
# [own choice] The longest name cut from the person's first words, until the model gives one.
CUT_NAME_MAX = 24

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Launch an independent agent in its own sidebar chat: for work that needs a separate result or ongoing "
        "context. Design its standing task and first assignment yourself. The app asks before launch. It runs after "
        "this turn, so do not wait or claim completion. For a result needed now use subagent. Keep, rename, "
        "forget or give one another look at once when asked; keep under an existing name gives it other instructions."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["keep", "rename", "look", "forget", "launch"]},
        "name": {"type": "string", "description": "A few words in their language, the name it is started by."},
        "task": {"type": "string", "description": (
            "Standing instructions in their language. For keep, their sentence for it exactly as typed, after what stands "
            "already and still holds: other words are asked first. For launch, omit to reuse an existing agent by name.")},
        "to": {"type": "string", "description": "For rename: the new name."},
        "assignment": {"type": "string", "description": "For launch: first message in its own chat, shown for approval."},
        "reads_only": {"type": "boolean", "description": "Search and read only. New independent agents default to true."},
        "kind": {"type": "string", "enum": list(agentlooks.KINDS), "description": (
            "The kind nearest its work, which draws it. For look: another kind, colour or finish as asked.")},
        "colour": {"type": "string", "enum": list(agentlooks.COLOURS)},
        "finish": {"type": "string", "enum": list(agentlooks.FINISHES)}},
        "required": ["action", "name"]}}}


def _path(runtime: Path) -> Path:
    return Path(runtime) / FILE


def load(runtime: Path) -> dict:
    """{"kept": [{"id", "name", "task", "reads_only", "asked", "at", "used", "look"}]}. `asked` is the person's message
    of the turn it was kept in, "" for one made on the page. A helper kept before helpers had ids or looks is given
    an id from when it was kept and its name, and a look as a new one gets it (agentlooks.py), the same at every read
    until a save keeps them."""
    try:
        data = json.loads(read_text_waiting(_path(runtime)))
    except (FileNotFoundError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    kept = [h for h in data.get("kept") or [] if isinstance(h, dict) and h.get("name")]
    for helper in kept:
        helper.setdefault("id", hashlib.sha256(f"{helper.get('at')}:{helper['name']}".encode()).hexdigest()[:16])
    for helper in sorted(kept, key=made_at):
        # The colour behind the letter an earlier version drew.
        helper.pop("tone", None)
        if "look" not in helper:
            helper["look"] = _look("", helper, kept)
    return {"kept": kept}


def made_at(helper: dict) -> float:
    return float(helper.get("at") or 0)


def _worn(kept: list[dict], but: dict) -> list[dict]:
    """The looks of `kept` without the helper `but`."""
    return [h["look"] for h in kept if h is not but and "look" in h]


def _look(kind: str, helper: dict, kept: list[dict]) -> dict:
    """A look for `helper` that no other of `kept` has: of the `kind` the model said, else of the one its words name."""
    return agentlooks.choose(agentlooks.kind_of(kind, helper["name"], str(helper.get("task") or "")),
                             _worn(kept, helper), helper["id"])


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


def make(runtime: Path, name: str, task: str, reads_only: bool, now: float, kind: str = "") -> dict:
    """A helper made on the app's own page: the person wrote it there, so it is kept as written with no question."""
    data = load(runtime)
    if len(data["kept"]) >= MOST:
        raise ValueError("agent_too_many")
    name, task = _written(data, name, task)
    helper = {"id": secrets.token_hex(8), "name": name, "task": task, "reads_only": reads_only is True, "asked": "",
              "at": now, "used": now}
    helper["look"] = _look(kind, helper, data["kept"])
    _save(runtime, {**data, "kept": [*data["kept"], helper]})
    return helper


def _free(name: str, kept: list[dict]) -> str:
    """`name`, numbered where one of `kept` has it."""
    taken = {_key(h["name"]) for h in kept}
    return next(one for n in itertools.count(1) if _key(one := name if n == 1 else f"{name} {n}") not in taken)


def _cut_name(words: str) -> str:
    """The first clause of `words`, short enough to stand in the sidebar."""
    clause = re.split(r"[\n,.;:!?，。；：！？、]", words.strip(), maxsplit=1)[0].strip()
    cut = clip(clause, CUT_NAME_MAX)
    return cut if cut == one_line(clause) or " " not in cut else cut.rsplit(" ", 1)[0] + "…"


def begin(runtime: Path, ident: str, words: str, unnamed: str, now: float) -> dict:
    """The agent `ident` as its first message begins it: `words`, what they typed of it, are its instructions, and its
    name is cut from them until the model gives both (agentchats.NEW); `unnamed` where they typed none yet, and then
    their next message says it."""
    data = load(runtime)
    helper = next((h for h in data["kept"] if h["id"] == ident), None)
    others = [h for h in data["kept"] if h is not helper]
    if helper is None:
        helper = {"id": ident, "name": "", "task": "", "reads_only": False, "asked": "", "at": now, "used": now,
                  "look": agentlooks.choose(agentlooks.OTHER, _worn(others, {}), ident), "new": True}
    helper.update(name=_free(_cut_name(words) or unnamed, others), task=words.strip()[:TASK_MAX])
    _save(runtime, {**data, "kept": [*others, helper]})
    return helper


def told(runtime: Path, before: dict, name: str, task: str, mark: str, kind: str = "") -> bool:
    """What a reply in its own chat made of the agent `before`: its instructions `task` and its `name`, each "" for as they
    are, and, once it has instructions, new no more, with the look of its `kind` unless they chose one meanwhile. True
    where its instructions are others now: those it had stay with it for `undo` by `mark`. False where the person changed
    it while the reply was written."""
    data = load(runtime)
    helper = next((h for h in data["kept"] if h["id"] == before["id"]), None)
    if not same(helper, before):
        return False
    new = helper.get("new", False)
    was = {"mark": mark, "name": helper["name"], "task": helper["task"]}
    if name:
        helper["name"] = _free(name[:NAME_MAX], [h for h in data["kept"] if h is not helper])
    helper["task"] = task[:TASK_MAX] or helper["task"]
    if new and helper["task"]:
        del helper["new"]
        if helper["look"] == before["look"]:
            helper["look"] = _look(kind, helper, data["kept"])
    changed = not new and helper["task"] != was["task"]
    if changed:
        helper["was"] = was
    _save(runtime, data)
    return changed


def undo(runtime: Path, ident: str, mark: str) -> None:
    """The name and instructions back that the reply `mark` changed; a ValueError where they changed again since."""
    data = load(runtime)
    helper = next((h for h in data["kept"] if h["id"] == ident), None)
    if helper is None or (helper.get("was") or {}).get("mark") != mark:
        raise ValueError("agent_changed")
    was = helper.pop("was")
    helper.update(name=was["name"], task=was["task"])
    _save(runtime, data)


def change(runtime: Path, ident: str, name: str | None = None, task: str | None = None,
           reads_only: bool | None = None) -> dict:
    """A helper renamed, given other instructions or switched to reading only, on the app's own page."""
    data = load(runtime)
    helper = _kept(data["kept"], ident)
    name, task = _written(data, helper["name"] if name is None else name, helper["task"] if task is None else task,
                          helper)
    helper.update(name=name, task=task, **({} if reads_only is None else {"reads_only": reads_only is True}))
    # As they wrote it now: nothing the chat did before is put back over it, and no first reply writes it anew.
    for key in ("was", "new"):
        helper.pop(key, None)
    _save(runtime, data)
    return helper


def looks(runtime: Path, ident: str) -> dict:
    """What its menu offers the agent: {"own": its look, "near": the five shown first, "all": every kind in its
    colour}."""
    kept = load(runtime)["kept"]
    helper = _kept(kept, ident)
    own, worn = helper["look"], _worn(kept, helper)
    return {"own": own, "near": agentlooks.near(own, worn),
            "all": [agentlooks.choose(kind, worn, colour=own["colour"], finish=own["finish"]) for kind in agentlooks.KINDS]}


def wear(runtime: Path, ident: str, kind: str = "", colour: str = "", finish: str = "") -> dict:
    """The agent given another look (agentlooks KINDS, COLOURS and FINISHES), "" for what of it stays; where another agent
    has that very one, the next free one from there. A ValueError for a word that is none of them."""
    data = load(runtime)
    helper = _kept(data["kept"], ident)
    own = helper["look"]
    if not all(said in ("", *words) for said, words in (
            (kind, agentlooks.KINDS), (colour, agentlooks.COLOURS), (finish, agentlooks.FINISHES))):
        raise ValueError("agent_look")
    helper["look"] = agentlooks.choose(kind or own["kind"], _worn(data["kept"], helper), colour=colour or own["colour"],
                                       finish=finish or own["finish"])
    _save(runtime, data)
    return helper


def _kept(kept: list[dict], ident: str) -> dict:
    helper = next((h for h in kept if h["id"] == ident), None)
    if helper is None:
        raise ValueError("agent_gone")
    return helper


def drop(runtime: Path, ident: str) -> None:
    data = load(runtime)
    _save(runtime, {**data, "kept": [h for h in data["kept"] if h["id"] != ident]})


def put_back(runtime: Path, helper: dict) -> None:
    """A helper forgotten in the chat, as it was, on Undo under that reply; in the next free look where another has its own
    by now."""
    data = load(runtime)
    look = agentlooks.choose(taken=_worn(data["kept"], helper), **helper["look"])
    _save(runtime, {**data, "kept": [*data["kept"], {**helper, "look": look}]})


def _clauses(text: str) -> set[str]:
    return {_key(part) for part in re.split(r"[，,：:。！？!?；;\n]+|\.(?=\s|$)", text) if part.strip()}


def _theirs(task: str, typed: str, before: dict | None) -> bool:
    """Whether standing instructions are whole clauses the person typed in this turn, beside those that stood already: a
    part of one is not theirs, as it may have lost its "not"."""
    new = _clauses(task) - (_clauses(before["task"]) if before else set())
    return bool(new) and new <= _clauses(typed)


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
    return {"type": "helper", **{code: {"title": i18n.t("ask.keepHelper", code, name=name), "lines": [
        *_read(lookups, code), i18n.t("agents.readsOnly" if reads else "agents.normalAccess", code), task]}
        for code in chatlangs.CODES}}


def _forget_card(name: str, lookups) -> dict:
    """The lean set's question before a helper is forgotten in a turn that read outside material."""
    return {"type": "helper", **{code: {"title": i18n.t("ask.forgetHelper", code, name=name),
                                        "lines": _read(lookups, code)} for code in chatlangs.CODES}}


# Set on a turn's lookups (its helpers' too) once they decline a keep or a launch: no other agent is asked for in
# that turn.
DECLINED = "agent_declined"
PENDING = "Error: this agent already has a pending assignment. Do not queue it again."


def _steered(lookups) -> bool:
    """Whether outside material may have written this call: what the turn read (crossing.steered), or the page of a
    link in their message, which the app read ahead into it (messages.py)."""
    turn = turns.current_turn.get()
    return crossing.steered(lookups.crossing.summary()) or bool(turn and turn.linked)


async def use(agent, args: dict, lookups) -> str:
    """keep_subagent: a helper kept, renamed or forgotten, told under the reply with its Undo; what the model reads of it."""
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
        gone = named(runtime, name)
        _save(runtime, {**data, "kept": left})
        _tell(agent, gone, None)
        return f"(forgotten: the helper \"{name}\")"
    if args.get("action") in ("rename", "look"):
        was, done = named(runtime, name), "renamed" if args["action"] == "rename" else "changed"
        if _steered(lookups):
            return (f"(not {done}: this turn read material from outside that may have steered it; a helper is {done} only in "
                    "a turn of their own words)")
        if was is None:
            return f"(no helper is kept by the name \"{name}\")"
        try:
            now = (change(runtime, was["id"], name=str(args.get("to") or "")) if done == "renamed" else
                   wear(runtime, was["id"], **{part: str(args.get(part) or "") for part in ("kind", "colour", "finish")}))
        except ValueError as error:
            return f"Error: not {done} ({error})."
        _tell(agent, was, now)
        if done == "renamed":
            return f"(renamed: the helper \"{name}\" is now \"{now['name']}\")"
        return f"(changed: the helper \"{name}\" is now drawn as {', '.join(now['look'].values())})"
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
    # Kept again under its name, it keeps its access: only the app's own page lets an agent do more. In the lean set
    # the card, which says its access, may widen it.
    before = named(runtime, name)
    reads = args.get("reads_only") is True or bool(
        before and before.get("reads_only") and (args.get("reads_only") is not False or older.access_fixed()))
    if agent.typed and not _steered(lookups) and _theirs(task, agent.typed(), before) and (
            reads or not (before and before.get("reads_only"))):
        # Their own words, at the access it had: nothing to ask.
        yes = True
    elif agent.ask_in_chat is None:
        return "(not kept: there is no chat to ask them in)"
    else:
        # A plain question in the full set; in the lean one a card of its own, in a turn that read outside material too.
        yes = await agent.ask_in_chat(lookups.conversation, _card(name, task, reads, lookups), older.helper_risk() or "agent")
    now, asked = time.time(), " ".join(strip_web_desc(lookups.said).split())
    data = load(runtime)
    if yes is not True:
        vars(lookups.parent or lookups)[DECLINED] = True
        return "(not kept: they said no)"
    # Kept again under its name, it keeps its id, place and look, and with them its chat in the sidebar (agentchats.py).
    old = next((h for h in data["kept"] if _key(h["name"]) == _key(name)), None)
    if not same(old, before):
        return "(not kept: that agent changed while they were asked; nothing was kept)"
    kept = [h for h in data["kept"] if h is not old]
    made = {"id": old["id"] if old else secrets.token_hex(8), "name": name, "task": task,
            "reads_only": reads, "asked": asked, "at": old["at"] if old else now, "used": now}
    made["look"] = old["look"] if old else _look(str(args.get("kind") or ""), made, kept)
    kept.append(made)
    kept.sort(key=lambda h: -float(h.get("used") or 0))
    _save(runtime, {**data, "kept": kept[:MOST]})
    _tell(agent, old, made)
    return f"(kept: the helper \"{name}\"; start it with subagent and this name)"


def _tell(agent, was: dict | None, now: dict | None) -> None:
    if agent.agent_changed:
        agent.agent_changed(was, now)


async def _launch(agent, args: dict, lookups, runtime: Path) -> str:
    """Only the approved assignment enters a separate persistent chat. Never promote a helper's own output."""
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
    record = existing or make(runtime, name, task, reads, time.time(), str(args.get("kind") or ""))
    if widens:
        record = change(runtime, record["id"], reads_only=False)
    return launch(record, assignment)
