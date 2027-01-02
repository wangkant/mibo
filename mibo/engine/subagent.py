"""subagent: the reply model hands one task to a helper with a context of its own, agents-as-tools style; its last answer
is the call's result. The helper has the turn's tools but this one (it cannot spawn another) and meets the same gates;
what it read weighs on the turn after it. Helpers that only read run beside the round's other reads, on the smaller model
their reply model's profile names (model/modelprofile.py), and may run in the background: the turn goes on, and the
report comes to a later round of it as a notice, as Claude Code delivers a background subagent's "as a completion
notification" (code.claude.com/docs/en/sub-agents); a report still on its way when the turn ends is dropped. Others
run alone. A saved agent runs on its own model and keeps to its connectors and skills (kepthelpers.scope)."""
from __future__ import annotations

import asyncio
import json
import time

from mibo import guards
from mibo.engine import kepthelpers
from mibo.model import dialects, modelcatalog, turns
from mibo.text.textproc import fence_user_data

NAME = "subagent"
# [own choice] The longest name the chat shows for a helper, and the longest task it is handed (a few pages).
NAME_MAX = 40
TASK_MAX = 4000
# [own choice] Helpers that run at once in one turn: each asks the model round after round, at the person's cost.
AT_ONCE = 3
# [own choice] The most of a background helper's report its notice carries (a few pages).
NOTICE_MAX = 12000

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Handle straightforward work yourself. When a helper would help, reuse a suitable one by name or create one "
        "with a focused goal, the context it needs and a way to check its result; verify its report before using it. "
        "Read-only helpers run in parallel, or in the background to report later this turn. The same permissions "
        "apply. For a separate chat, use keep_subagent launch."),
    "parameters": {"type": "object", "properties": {
        "task": {"type": "string", "description": (
            "The whole task as the helper reads it: what to find or do, what it needs from this chat, and what to "
            "report.")},
        "name": {"type": "string", "description": "A few words in their language the chat shows for it."},
        "specialty": {"type": "string", "description": (
            "For a new specialist, define its role and checks. Reuse by name without this field. Defaults to read-only.")},
        "reads_only": {"type": "boolean", "description": (
            "true when it only searches and reads (the web, their files, past chats) and changes nothing.")},
        "background": {"type": "boolean"}},
        "required": ["task", "name"]}}}

# [own choice: wording] Said to the helper after the turn's own system prompt.
HELPER = (
    "\n\n<helper>\nThis run is a helper you started for one task; they do not read it. Do the task with your tools, "
    "then answer with a report for your main run: what you found, with each page's full URL, and what you did or "
    "could not do, only as the results show. No greeting, and no question to them.\n</helper>")
# [own choice: wording] A kept helper's standing instructions, after HELPER (kepthelpers.py), fenced as the person's
# own words as in its chat (agentchats.py): a yes to them gives them no more say than the rules above.
KEPT = "\n<kept_helper>\nYou are the helper kept as \"{name}\"; each time: {task}\n</kept_helper>"
# [own choice: wording] What a saved agent keeps to (kepthelpers.scope), after KEPT, so it does not reach for the rest.
SCOPED = "\n<kept_scope>\nOf their connectors it uses only: {connectors}. Of their skills only: {skills}.\n</kept_scope>"
REPORT = "Helper \"{name}\" ended. Its report:\n{report}"
EMPTY = "(it gave no report)"
# [own choice: wording] A background helper's start, and its report as a later round reads it.
STARTED = ("Helper \"{name}\" started in the background. Go on with other work; its report arrives in a later round of "
           "this turn. Do not start it again or claim its result before then.")
NOTICE = "<helper_notice>\nThe background helper you started has ended. {report}\n</helper_notice>"
FAILED = "Helper \"{name}\" ended without a report."


def reads_only(name: str, arguments: str) -> bool:
    """Whether a call is a helper that only reads, run as a read (loop.ToolLoop._round)."""
    if name != NAME:
        return False
    try:
        args = json.loads(arguments)
    except ValueError:
        return False
    return isinstance(args, dict) and args.get("reads_only") is True


def model_for(agent, kept: dict | None, reads: bool) -> str:
    """The model a helper runs on, after Claude Code's order (the definition's model, then the parent's): a saved agent's
    own; for one that only reads, the first of its reply model's helper_models the service lists; else the reply model."""
    if kept and kept.get("model"):
        return kept["model"]
    model = agent.llm_dm_model
    if reads:
        url = agent.models.endpoint_for(model)[0]
        prefix = model.rpartition("/")[0]
        for one in dialects.model_profile(url, model)["helper_models"]:
            named = f"{prefix}/{one}" if prefix else one
            if modelcatalog.entry(url, named) is not None:
                return named
    return model


def _running(lookups) -> list[tuple[str, asyncio.Future]]:
    """The turn's background helpers not yet told: (name, run)."""
    return vars(lookups).setdefault("in_background", [])


def arrived(lookups) -> list[dict]:
    """The reports of the turn's background helpers that ended since the last look, as the next round reads them."""
    running = _running(lookups)
    done = [(name, run) for name, run in running if run.done()]
    running[:] = [one for one in running if one not in done]
    return [{"role": "user", "content": NOTICE.format(report=(
        run.result() if not run.cancelled() and run.exception() is None else FAILED.format(name=name))[:NOTICE_MAX])}
        for name, run in done]


async def awaited(lookups) -> list[dict]:
    """`arrived`, once every background helper still at work has ended: what an answer waits for before it stands."""
    running = [run for _, run in _running(lookups)]
    if running:
        await asyncio.wait(running)
    return arrived(lookups)


def dropped(lookups) -> None:
    """The turn ended: its background helpers still at work stop, and their reports are told nowhere."""
    for _, run in _running(lookups):
        run.cancel()
    _running(lookups).clear()


async def use(agent, args: dict, lookups) -> str:
    """One helper's run: waited for, what it reported; in the background, that it began."""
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
        if (scope := kepthelpers.scope(kept)) is not None:
            system += SCOPED.format(**{kind: "all" if names is None else fence_user_data(", ".join(sorted(names)) or "none")
                                       for kind, names in scope.items()})
        kepthelpers.used(runtime, name, time.time())
    reads = args.get("reads_only") is True or bool(kept and kept.get("reads_only"))
    reads = reads or bool(profile and profile["reads_only"])
    background = args.get("background") is True
    if background and not reads:
        return "Error: only a helper that only reads runs in the background; set reads_only or wait for it."
    model, scope = model_for(agent, kept, reads), kepthelpers.scope(kept, turns.in_scope.get())
    gate = lookups.__dict__.setdefault("helpers_at_once", asyncio.Semaphore(AT_ONCE))

    # A task of its own, so a context of its own: what the helper's requests set (llm.home_only, the turn's verdict
    # list, the scope it keeps to) stays with it. A stop cancels it with this call, or with the turn in the background.
    async def work() -> str:
        async with gate:
            helper = lookups.helper(name, reads_only=reads)
            lookups.doing("helper", name)
            # Its reasoning is not the reply's.
            turns.reasoning_shown.set(False)
            turns.in_scope.set(scope)
            report, status = "", "error"
            try:
                report = (await agent._reply(system, [{"role": "user", "content": task}], model, helper,
                                             said=lookups.said)).strip()
                status = "done"
            finally:
                lookups.merge(helper, status)
        return REPORT.format(name=name, report=report or EMPTY)
    run = asyncio.ensure_future(work())
    if background:
        _running(lookups).append((name, run))
        return STARTED.format(name=name)
    return await run
