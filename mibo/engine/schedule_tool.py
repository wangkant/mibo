"""The character's tools for scheduled tasks, handed to the page, and what a run may use. A task made after untyped
material, or one that acts or runs often, is asked in the chat first; a change after such material is not made. A run
reads, acts only within the kinds and scope its task was given (anything else becomes propose_action) and cannot make
or change tasks; a costly act or a secret still waits for the person every time. A check of a condition ends with one
call of report_check, whose answer the next check is given (panels/checks.py)."""

from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import sys
import time

from mibo import guards
from mibo.engine.schedule import REQUEST_MAX
from mibo.feed import today
from mibo.model.turns import alone, run_of
from mibo.safety import given, review, reviewfloor
from mibo.safety.cardwait import WAIT_S
from mibo.safety.crossing import AREAS, SENDS, by_hand, scope_of, within
from mibo.text.i18n import t
from mibo.text.textproc import clean_prompt_source, clip, strip_web_desc
from mibo.web import apppage

NAMES = ("schedule_create", "schedule_list", "schedule_edit")
PROPOSE = "propose_action"
CHECK = "report_check"
HOLDS, UNKNOWN = "holds", "cannot_tell"
# What a run may always use: reading only; what it would do beyond that goes to propose_action, not into words. A page they are
# signed in to is read in their own browser where that can be worked (surface.py holds it to pages). Their skills too, as Claude
# Code's scheduled tasks have the normal skill set (code.claude.com/docs/en/desktop-scheduled-tasks): use_skill grants nothing.
UNATTENDED = ("web_search", "read_page", "read_file", "list_files", "search_files", "use_skill",
              *(("open", "look") if sys.platform == "win32" else ()))
# The tools each allowed act kind adds to a run, and in the lean set each area a scope may act in (`_allowed`).
ACT_TOOLS = {"browser": ("open", "look", "act"),
             "commands": ("use_computer", "run_python", "write_file", "edit_file", "apply_patch", "move_files", "delete_files",
                          "present_files", "update_plan", "read_job", "stop_job"),
             "programs": ("use_program",), "tools": ("find_tools", "use_tool")}

_RULE = {"type": "object", "description": (
    "at \"YYYY-MM-DD HH:MM\" or in (minutes from now) for once, days (0 is Monday) for weekly, day (-1 the last) for "
    "monthly, minutes for every; time \"HH:MM\" in their zone; else rrule (BYHOUR, UNTIL, COUNT, DTSTART)"),
    "properties": {"repeat": {"type": "string", "enum": ["once", "daily", "weekdays", "weekly", "monthly", "every", "rrule"]},
                   "time": {"type": "string"}, "at": {"type": "string"}, "in": {"type": "integer"},
                   "days": {"type": "array", "items": {"type": "integer"}}, "day": {"type": "integer"},
                   "minutes": {"type": "integer"}, "rrule": {"type": "string"}}}

TOOLS = [
    {"type": "function", "function": {
        "name": "schedule_create",
        "description": (
            "Make a scheduled task when their message asks for something at a set time or on a rhythm (\"remind me at "
            "3 pm\", \"post one every day\"), in this reply, at a sensible time when they gave none. kind: remind (a line "
            "said then), task (work done each time), watch (a condition checked; told or acted on once, as it comes to hold)."),
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string", "description": "action and object, at most 20 characters, no time words"},
            "kind": {"type": "string", "enum": ["remind", "task", "watch"]},
            "request": {"type": "string", "description": (
                "what to do each time, in their words with every detail: a run has no earlier chat; "
                f"for remind, the line to say. At most {REQUEST_MAX} characters")},
            "condition": {"type": "string", "description": "watch only: what must hold"},
            "when": {"type": "string", "description": "their time words as said; \"\" for a time of your choice"},
            "rule": _RULE,
            "agent": {"type": "string", "description": "their agent that does it, by name"},
            "phone": {"type": "boolean", "description": "also to their phone, if they say"},
            "scope": {"type": "object", "description": (
                "for a task that acts each time (posts, sends, tidies files), each part from their messages"),
                      "properties": {"area": {"type": "string", "enum": list(AREAS)}, "site": {"type": "string"},
                                     "act": {"type": "string", "description": "in their words"},
                                     "to": {"type": "string"},
                                     "text": {"type": "string", "description": "their exact words"},
                                     "about": {"type": "string", "description": "or what to write about"}},
                      "required": ["area", "site", "act"]}},
            "required": ["title", "kind", "request", "when", "rule"]}}},
    {"type": "function", "function": {
        "name": "schedule_list",
        "description": "This app's own scheduled tasks, with their ids: when they ask for them, or before changing one.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "schedule_edit",
        "description": "Change, pause, resume or delete one task their message names; schedule_list gives its id.",
        "parameters": {"type": "object", "properties": {
            "id": {"type": "string"},
            "action": {"type": "string", "enum": ["update", "pause", "resume", "delete"]},
            "title": {"type": "string"}, "request": {"type": "string"}, "condition": {"type": "string"},
            "agent": {"type": "string", "description": "their agent that does it from now on; \"main\": none"},
            "rule": {"type": "object", "description": "the whole new rule, as schedule_create's"},
            "phone": {"type": "boolean"}},
            "required": ["id", "action"]}}},
]
# What schedule_edit's update needs beyond id and action (catalog.NEEDS): one field to change, else it changes
# nothing and says "changed".
EDIT_NEEDS = {"update": (("title", "request", "condition", "agent", "rule", "phone"),)}

PROPOSE_TOOL = {"type": "function", "function": {
    "name": PROPOSE,
    "description": (
        "Nobody is watching this run. Anything with an effect outside (send, post, buy, delete, write or move a "
        "file, run a command, work in a program) that this task was not allowed: describe it here instead, and "
        "it is shown under your message as a button they press to have it done. Never say it was done."),
    "parameters": {"type": "object", "properties": {
        "what": {"type": "string", "description": "exactly what would be done, one sentence in their language"}},
        "required": ["what"]}}}

# [own choice] What a check saw is kept in at most this many characters, and at most this many pages and folders are looked
# at again ahead of the next one.
SAW_MAX, LOOKS_MOST = 300, 5
CHECK_TOOL = {"type": "function", "function": {
    "name": CHECK,
    "description": "End this check with one call of this, and write nothing besides it.",
    "parameters": {"type": "object", "properties": {
        "result": {"type": "string", "enum": [HOLDS, "does_not_hold", UNKNOWN], "description": (
            "whether the condition holds now; cannot_tell when a page did not open or does not say")},
        "saw": {"type": "string", "description": (
            f"the values found themselves (price, count, date, newest title), at most {SAW_MAX} characters: the next "
            "check compares with them")},
        "by_time": {"type": "boolean", "description": (
            "true when the answer can change while every page and folder stays as it is: a date, a deadline, how long ago "
            "something was")},
        "message": {"type": "string", "description": (
            "what to tell them, in their language, one or two sentences, with the value before and the value now where one "
            "changed; empty when there is nothing new to tell")}},
        "required": ["result", "saw", "by_time"]}}}
# What a check may answer from while code can still tell by itself that nothing changed: looks it can make again, and
# changes to files, whose results say nothing of the condition.
_LOOKS = frozenset({"read_page", "list_files", "read_file"})
_TELLS_NOTHING = frozenset({CHECK, PROPOSE, "write_file", "edit_file", "apply_patch", "move_files", "delete_files",
                            "present_files", "update_plan"})

# Their own messages a new task may be asked for in: the turn's and the ones just before it, which hold one exchange
# about it (their ask, the character's proposal, their yes or "you choose"), never an old one a page could lean on.
RECENT_MESSAGES = 4
RECENT_S = 30 * 60
# The most a task they dictated may act in a day with no question [own choice].
DICTATED_RUNS = 24


def _own(said: str) -> str:
    # Only their own words: attached files, pages and quotes are cut out.
    return strip_web_desc(str(said or ""))


def recent(messages: list[dict], now: float, used: dict | None = None) -> list[str]:
    """Their own words in `messages` (acting.asked) a new task may be asked for in, attached, quoted and pasted text cut out:
    the last RECENT_MESSAGES, none older than RECENT_S, the latest last. With `used`, {conversation: the number of
    their latest message when a task was last made or offered from it}, only the messages after it: an ask is used
    once."""
    used = used or {}
    return [_own(by_hand(m)) for m in messages[-RECENT_MESSAGES:]
            if now - m["at"] <= RECENT_S and m["seq"] > used.get(m["chat"], 0)]


def dictated(fields: dict, words: list[str], runs: int) -> str:
    """For a task that acts by itself exactly as their own `words` say (its site, whom it goes to and a fixed text, at most
    DICTATED_RUNS times a day: `runs`) the message of theirs that gives the text, which its runs are then given in place of
    the model's wording; "" for any other. Each run is held to them to the letter (`standing`)."""
    scope = scope_of(fields, words)
    if fields.get("kind") != "task" or not (scope and scope.get("text")) or runs > DICTATED_RUNS:
        return ""
    return next(said for said in reversed(words) if " ".join(reviewfloor._fold(scope["text"]).split())
                in " ".join(reviewfloor._fold(said).split()))


def _allowed(run: dict) -> set:
    """The tools a run may use. The run the person watches has reading and every tool that acts; one held to what they
    watched, reading and the tools of the areas it used there (safety/watched.py). Any other uses its short list: reading, and the
    acts its task was allowed. In the lean set a run whose task keeps a scope the person said yes to on its card has reading
    and the tools of the scope's area (review M9): each act then meets its own gate, the reviewer told nobody is there and
    what the scope is (review.decide), and what would ask them is held as a proposal (cardwait.Card.ask)."""
    if run.get("trial"):
        areas = list(ACT_TOOLS)
    elif run.get("watched"):
        areas = [area for area in run["watched"] if area != "tools"]
    elif run.get("scope") and not guards.older("mind").run_reads():
        areas = [run.get("area") or "browser"]
    else:
        areas = run.get("acts") or []
    return set(UNATTENDED).union(*(ACT_TOOLS.get(area, ()) for area in areas))


def only_reads() -> bool:
    """Whether this turn is a scheduled run that may do nothing but read."""
    run = run_of()
    return run is not None and "act" not in _allowed(run)


def connects() -> bool:
    """Whether this turn is offered the tools of their connectors: any of theirs, and a run whose task acts through one."""
    run = run_of()
    return run is None or "use_tool" in _allowed(run)


def areas_used(used) -> list[str]:
    """The areas whose tools a run used, for what it read with them."""
    return [area for area, tools in ACT_TOOLS.items() if area != "tools" and not set(tools).isdisjoint(used)]


def called() -> frozenset:
    """The connectors' tools the run they watched called, by name: all of theirs a later run is offered."""
    return frozenset(((run_of() or {}).get("watched") or {}).get("tools", ()))


def checks() -> bool:
    """Whether this turn is a check of a condition."""
    return (run_of() or {}).get("kind") == "watch"


def looks() -> list[tuple[str, dict]]:
    """What a check looks at before its model does, as calls (tool, arguments): what the check before it read (`read`), or
    before any the pages its task names; none in any other turn."""
    run = run_of()
    if not checks():
        return []
    if run.get("read") is not None:
        return [(one["tool"], one["args"]) for one in run["read"]]
    return [("read_page", {"url": url}) for url in dict.fromkeys(given.found(run["words"])) if url.startswith("http")][:LOOKS_MOST]


def offered(tools: list) -> list:
    """The turn's tools: in a run, what it may use (`_allowed`), where nobody watches it propose_action, and in a check
    report_check; else all of them."""
    run = run_of()
    if run is None:
        return tools
    allowed = _allowed(run)
    return ([tool for tool in tools if tool["function"]["name"] in allowed] + ([PROPOSE_TOOL] if alone() else [])
            + ([CHECK_TOOL] if checks() else []))


def _listed(path: str, lookups) -> bool:
    """Whether a listing of the turn shows the file at `path`, by its size and date, wherever the run then put it."""
    folder, name = os.path.split(os.path.normcase(path))
    return any(one["tool"] == "list_files" and os.path.normcase(one["args"]["path"]) == folder
               and fnmatch.fnmatch(name, os.path.normcase(one["args"].get("pattern") or "*")) for one in lookups.seen.values())


def _report(args: dict, lookups) -> str:
    """report_check: what the check found, kept on its run for the next one, and the words the turn ends with: what to
    tell them when the condition holds, or in any case in a check they asked to see (`answer`), else none (PASS)."""
    run, said, holds = run_of(), str(args.get("message") or "").strip(), args["result"] == HOLDS
    asked, saw = bool(run.get("answer")), clip(clean_prompt_source(args["saw"].strip() or said), SAW_MAX)
    if not saw and (asked or args["result"] != UNKNOWN):
        return "(not kept: give in saw what was found, or why it cannot be told)"
    read = [one for one in lookups.seen.values() if one["tool"] != "read_file" or not _listed(one["args"]["path"], lookups)]
    tried = sum(row["calls"] - row["invalid"] for name, row in lookups.counts.items() if name in _LOOKS)
    run["check"] = {
        "result": args["result"], "saw": saw, "read": read if len(read) <= LOOKS_MOST else [],
        # Code can tell by itself that nothing changed while the same looks give the same text, none of them left out
        # (a folder that did not open, a page a browser drew).
        "by_code": (args["result"] != UNKNOWN and not args["by_time"] and 0 < len(read) <= LOOKS_MOST and tried == lookups.looks
                    and set(lookups.counts) <= _LOOKS | _TELLS_NOTHING)}
    # Of a check they asked to see, and of a condition that did not hold before, something is told whatever the model
    # left out.
    message = said or (saw if asked or (holds and not run.get("held")) else "")
    lookups.ended = (message if asked or holds else "") or "PASS"
    return "(kept)"


async def standing(task: dict, action: dict, lang: str, ask, kept=(), limits=()):
    """In a run of `task`, the verdict on one browser act in the reviewer's place: code checks the stored scope, then the
    reviewer judges against the task's words and the person's `limits` (standing.rules); only "go" goes. None when the
    task has no scope or the act sends nothing."""
    scope = task.get("scope")
    kind = str(action.get("kind") or "")
    if not scope or kind not in SENDS["browser"]:
        return None
    act = {"area": "browser", "kind": kind, "where": action.get("where"), "target": reviewfloor._targets(action)}
    beyond = review.beyond(lang)
    sent = action.get("values", [str(action.get("text") or "")])
    if not (within({"area": "browser", "places": [scope["site"], scope.get("to", "")]}, act)
            and not (scope.get("text") and any(reviewfloor.unsaid(value, [scope["text"]]) for value in sent))):
        return beyond
    words = [task["made"].get("words", ""), task["request"], scope.get("text", ""), scope.get("about", "")]
    action = {**action, "area": "browser"}
    # The lean set's reviewer is told nobody is there and what the person stored (guards/mind.py).
    guards.settle(guards.Finding("mind.unattended", {"scope": "; ".join(f"{k}: {v}" for k, v in scope.items())}), action)
    verdict = await review.review([w for w in words if w], action, ask=ask, lang=lang, kept=kept, rules=limits)
    if verdict.decision == "go":
        return review.Verdict("go", t("schedulechat.inScope", lang), "code", checks={"scope": "inside"},
                              does=verdict.does)
    if verdict.by == "review" and not verdict.costly:
        # The reviewer does not read it as the act they stored: beyond the scope.
        return review.Verdict("refuse", verdict.reason or beyond.reason, "review", checks={"scope": "beyond"},
                              does=verdict.does)
    # Code's floor, a costly reading and a reviewer that could not be reached stand as they are: the person's.
    return verdict


def owns(name: str) -> bool:
    return name in NAMES or name in (PROPOSE, CHECK)


def refused(name: str) -> str:
    """In a run, the refusal of a tool the run may not use; "" when it may."""
    run = run_of()
    if run is None:
        return f"(no task is running: {name} is only for a scheduled run)" if name in (PROPOSE, CHECK) else ""
    if name == PROPOSE or (name == CHECK and checks()):
        return ""
    if name in _allowed(run) or name in called():
        return ""
    guards.mark("mind.run_tools", "refused")
    return (f"(not done: {name} is not allowed in a scheduled run nobody is watching. Write it into "
            f"propose_action so they can have it done with one press; never say it was done)")


async def use(agent, called: dict, lookups) -> str:
    """One call of a schedule tool or propose_action; what to tell the model."""
    name = str(called.get("name") or "")
    try:
        args = json.loads(called.get("arguments") or "{}")
    except ValueError:
        args = {}
    args = args if isinstance(args, dict) else {}
    if name == PROPOSE:
        what = " ".join(str(args.get("what") or "").split())[:300]
        if not what:
            return "(say what would be done)"
        lookups.trace.append({"tool": "propose", "what": what})
        return "(kept: it is shown under your message as a button; say in a few words that it waits for them)"
    if name == CHECK:
        return _report(args, lookups)
    if run_of() is not None:
        return "(a scheduled run cannot make or change tasks)"
    # The step is written to the turn's record first, with the material read so far, which the page reads.
    lookups.doing("other", name)
    home = today.runtime_of(agent).parent
    # A task asked about waits on the person's answer, which is not the turn's model time.
    lookups.away_since = time.monotonic()
    try:
        answer = await asyncio.to_thread(apppage._ask, home, "POST", "/api/schedule/tool", WAIT_S + 60, json={
            "tool": name, "args": args, "conversation": lookups.conversation})
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None
    if not answer:
        return "(the app window is not open, so tasks cannot be kept now; say so)"
    if apppage.unanswered(answer):
        # Sent with no answer: a task may have been made or changed; the list may be asked again.
        return apppage.unanswered(answer, reads=name == "schedule_list")
    return answer.get("say") or json.dumps(answer, ensure_ascii=False)[:3000]
