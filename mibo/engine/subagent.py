"""subagent: the reply model hands one task to a helper that works on it in a context of its own and reports back.

This is the agents-as-tools form of a sub-agent. In the OpenAI Agents SDK, `Agent.as_tool` keeps the caller in charge
and calls a specialist "without transferring the conversation". In Claude Code each subagent runs "in its own context
window with a custom system prompt, specific tool access, and your permission rules", its final message goes back to
the caller, and "subagents cannot spawn other subagents" (code.claude.com/docs/en/sub-agents). Here the helper is a
tool loop of the turn's own (loop.ToolLoop._reply): the turn's system prompt with HELPER after it, the task as its
one message, the same model, and the turn's tools but this one and the chat's find cards. It meets the same gates: a
question of its own comes to the person in this chat within this turn, a refusal counts toward the turn's ceiling, and
what it read weighs on what the turn does after it (lookups.ChatLookups.helper). Its last answer is this call's result.
Helpers that only read run side by side with the round's other reads (loop.ToolLoop._round); any other runs alone, in
the model's order."""
from __future__ import annotations

import asyncio
import json
import time

from mibo import guards
from mibo.engine import kepthelpers
from mibo.model import turns
from mibo.text.textproc import fence_user_data

NAME = "subagent"
# [own choice] The longest name the chat shows for a helper, and the longest task it is handed (a few pages).
NAME_MAX = 40
TASK_MAX = 4000
# [own choice] Helpers that run at once in one turn: each asks the model round after round, at the person's cost.
AT_ONCE = 3

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Handle straightforward work yourself. When a helper would help, reuse a suitable one by name or create one "
        "with a focused goal, the context it needs and a way to check its result; verify its report before using it. "
        "Read-only helpers run in parallel. The same permissions apply. For independent work in a separate chat, "
        "find keep_subagent and use launch instead."),
    "parameters": {"type": "object", "properties": {
        "task": {"type": "string", "description": (
            "The whole task as the helper reads it: what to find or do, what it needs to know from this chat, and "
            "what to report back.")},
        "name": {"type": "string", "description": "A few words in their language that the chat shows for it."},
        "specialty": {"type": "string", "description": (
            "For a new specialist, define its role and checks. Reuse by name without this field. Defaults to read-only.")},
        "reads_only": {"type": "boolean", "description": (
            "true when it only searches and reads (the web, their files, past chats) and changes nothing.")}},
        "required": ["task", "name"]}}}

# [own choice: wording] Said to the helper after the turn's own system prompt.
HELPER = (
    "\n\n<helper>\nThis run is a helper you started for one task; they do not read it. Do the task with your tools, "
    "then answer with a report for your main run: what you found, with each page's full URL, and what you did or "
    "could not do, only as the results show. No greeting, and no question to them.\n</helper>")
# [own choice: wording] A kept helper's standing instructions, after HELPER (kepthelpers.py), fenced as the person's
# own words as in its chat (agentchats.py): a yes to them gives them no more say than the rules above.
KEPT = "\n<kept_helper>\nYou are the helper kept as \"{name}\"; each time: {task}\n</kept_helper>"
REPORT = "Helper \"{name}\" ended. Its report:\n{report}"
EMPTY = "(it gave no report)"


def reads_only(name: str, arguments: str) -> bool:
    """Whether a call is a helper that only reads, run as a read (loop.ToolLoop._round)."""
    if name != NAME:
        return False
    try:
        args = json.loads(arguments)
    except ValueError:
        return False
    return isinstance(args, dict) and args.get("reads_only") is True


async def use(agent, args: dict, lookups) -> str:
    """One helper's run, waited for; what it reported."""
    task = str(args.get("task") or "").strip()[:TASK_MAX]
    if not task:
        return "Error: say the task: what to find or do, and what to report back."
    name = " ".join(str(args.get("name") or "").split())[:NAME_MAX] or " ".join(task.split())[:NAME_MAX]
    # A helper kept for this kind of task (kepthelpers.py) works to its standing instructions.
    runtime = agent.memory_file.parent
    kept = kepthelpers.named(runtime, name)
    # A named specialist belongs to this turn only. Its model-written brief is task data, never system authority.
    specialty = str(args.get("specialty") or "").strip()
    key = name.casefold()
    profile = lookups.specialists.get(key)
    if specialty:
        if kept is not None:
            return "Error: this name belongs to a saved agent. Use another name or omit specialty."
        if len(specialty) > TASK_MAX:
            return "Error: shorten the specialist brief."
        if profile and profile["specialty"] != specialty:
            return "Error: use another name for a different specialty."
        if not profile:
            profile = {"specialty": specialty, "reads_only": args.get("reads_only") is not False}
            lookups.specialists[key] = profile
    if profile:
        if kept is not None:
            return "Error: this name is now in use by a saved agent. Choose another name."
        if profile["reads_only"] and args.get("reads_only") is False:
            # A specialist lasts the turn and is no more than a helper started with ordinary access, which asks
            # nothing: the full set holds it to how it began; the lean set lets it go on as an ordinary helper.
            if guards.older("mind").access_fixed():
                return "Error: this specialist is read-only. Do not widen its permissions."
            profile["reads_only"] = False
        task = json.dumps({"specialty": profile["specialty"], "task": task}, ensure_ascii=False)
    system = lookups.system + HELPER
    if kept is not None:
        name = kept["name"]
        system += KEPT.format(name=fence_user_data(name), task=fence_user_data(kept["task"]))
        kepthelpers.used(runtime, name, time.time())
    reads = args.get("reads_only") is True or bool(kept and kept.get("reads_only"))
    reads = reads or bool(profile and profile["reads_only"])
    gate = lookups.__dict__.setdefault("helpers_at_once", asyncio.Semaphore(AT_ONCE))
    async with gate:
        helper = lookups.helper(name, reads_only=reads)
        lookups.doing("helper", name)
        # A task of its own, so a context of its own: what the helper's requests set (llm.home_only, the turn's
        # verdict list) stays with it. A stop cancels it with this call.
        async def work() -> str:
            # Its reasoning is not the reply's.
            turns.reasoning_shown.set(False)
            return await agent._reply(system, [{"role": "user", "content": task}], agent.llm_dm_model, helper,
                                      said=lookups.said)
        run = asyncio.ensure_future(work())
        report, status = "", "error"
        try:
            report = (await run).strip()
            status = "done"
        finally:
            lookups.merge(helper, status)
    return REPORT.format(name=name, report=report or EMPTY)
