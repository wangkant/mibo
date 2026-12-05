"""The character's tools for scheduled tasks (schedule.py), and what a run of one may use.

In the person's chat: schedule_create, schedule_list and schedule_edit, each handed to the page
(panels/schedule.py), which keeps the store. Whether the person asked for a task or a change is the model's reading
of their message, its call in their own turn, and each one can be undone under the reply. A task made after the
turn took in what they did not type (outside material, an attachment, a quote, a skill of theirs, a command's output:
crossing.UNTYPED), and one that may act or runs often, is asked about in the chat first (cardwait.py), in the app's
words from the task's fields, and made on only on their yes to that one task; a change after such material is not
made. Text from a page, file, quote or tool never asks.

In a run (the page's event carries `schedule`, set on the sink by turns.py) nobody is watching: the
run reads (search, pages, files in granted folders, signed-in sites and their new messages where
reading on its own is allowed), uses only the act kinds the task was allowed when it was made, and
writes anything else into propose_action, which the page shows as a button. A run cannot make or
change tasks.

A task made from the person's own words to act each time ("post a good-morning on Weibo every morning") carries its
scope: the site, the act, whom and what, each as their message gave it (`scope_of`). In its
run an act inside that scope goes ahead with no question (`standing`, in the reviewer's place); an
act that sends beyond it is not done and the run tells them; a costly act or a secret still stops
and waits for them every time (acting.decide, the gates).
"""

from __future__ import annotations

import asyncio
import json
import time

from .cardwait import WAIT_S
from .schedule import REQUEST_MAX
from .turns import current_turn

NAMES = ("schedule_create", "schedule_list", "schedule_edit")
PROPOSE = "propose_action"
# What a run may always use: reading only; what it would do beyond that goes to propose_action, not into words.
UNATTENDED = ("web_search", "read_page", "read_with_their_session", "read_messages", "read_file", "list_files",
              "search_files")
# The tools each allowed act kind adds to a run.
ACT_TOOLS = {"browser": ("open", "look", "act")}

_RULE = {"type": "object", "description": (
    "the time: at \"YYYY-MM-DD HH:MM\" or in (minutes from now) for once, days (0 is Monday) for weekly, day (-1 the "
    "last) for monthly, minutes for every; time \"HH:MM\" in their zone"),
    "properties": {"repeat": {"type": "string", "enum": ["once", "daily", "weekdays", "weekly", "monthly", "every", "rrule"]},
                   "time": {"type": "string"}, "at": {"type": "string"}, "in": {"type": "integer"},
                   "days": {"type": "array", "items": {"type": "integer"}}, "day": {"type": "integer"},
                   "minutes": {"type": "integer"}, "rrule": {"type": "string"}}}

TOOLS = [
    {"type": "function", "function": {
        "name": "schedule_create",
        "description": (
            "Make a scheduled task when their own message, this one or one just before it, asks for something at a "
            "set time or on a rhythm (\"明天下午三点提醒我开会\", \"以后每天发一篇\", \"降到三千以下告诉我\"); make "
            "it in this reply. When they gave no time or left it to you, choose a sensible one yourself. kind: remind "
            "(a line said then), task (work done each time), watch (a condition checked on a rhythm, said only when it "
            "holds). The result says what was made, to say back."),
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string", "description": "action and object, at most 20 characters, no time words "
                                                      "(\"提醒开会\")"},
            "kind": {"type": "string", "enum": ["remind", "task", "watch"]},
            "request": {"type": "string", "description": (
                "what to do each time, in their words with every detail; for remind, the line to say then. A run "
                f"has no skills and no chat to look back on, so this is the whole recipe, at most {REQUEST_MAX} "
                "characters")},
            "condition": {"type": "string", "description": "watch only: what must hold for them to be told"},
            "when": {"type": "string", "description": "their time words as they said them (\"每个工作日早上八点\"); "
                                                     "\"\" when the time is your choice"},
            "rule": _RULE,
            "scope": {"type": "object", "description": (
                "only for a task that does something on a site each time (posts, sends, replies), each part from "
                "their own messages; none for one that only looks something up or reads"),
                      "properties": {"site": {"type": "string"},
                                     "act": {"type": "string", "description": "the act, in their words"},
                                     "to": {"type": "string", "description": "recipient"},
                                     "text": {"type": "string", "description": "their exact words"},
                                     "about": {"type": "string", "description": "or what to write about"}},
                      "required": ["site", "act"]}},
            "required": ["title", "kind", "request", "when", "rule"]}}},
    {"type": "function", "function": {
        "name": "schedule_list",
        "description": ("This app's own scheduled tasks, with their ids: when they ask what tasks they have, or "
                        "before changing one. Your side only."),
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "schedule_edit",
        "description": ("Change, pause, resume or delete one scheduled task their message names; its id comes "
                        "from schedule_list. Only the fields they asked to change."),
        "parameters": {"type": "object", "properties": {
            "id": {"type": "string"},
            "action": {"type": "string", "enum": ["update", "pause", "resume", "delete"]},
            "title": {"type": "string"}, "request": {"type": "string"}, "condition": {"type": "string"},
            "rule": {"type": "object", "description": "the whole new rule, as schedule_create's"}},
            "required": ["id", "action"]}}},
]
# What schedule_edit's update needs beyond id and action (catalog.NEEDS): one field to change, else it changes
# nothing and says "changed".
EDIT_NEEDS = {"update": (("title", "request", "condition", "rule"),)}

PROPOSE_TOOL = {"type": "function", "function": {
    "name": PROPOSE,
    "description": (
        "Nobody is watching this run. Anything with an effect outside (send, post, buy, delete, write or move a "
        "file, run a command, work in a program) that this task was not allowed: describe it here instead, and "
        "it is shown under your message as a button they press to have it done. Never say it was done."),
    "parameters": {"type": "object", "properties": {
        "what": {"type": "string", "description": "exactly what would be done, one sentence in their language"}},
        "required": ["what"]}}}

# Their own messages a new task may be asked for in: the turn's and the ones just before it, which hold one exchange
# about it (their ask, the character's proposal, their yes or "you choose"), never an old one a page could lean on.
RECENT_MESSAGES = 4
RECENT_S = 30 * 60


def run_of() -> dict | None:
    """The task this turn runs ({"id", "kind", "acts", "words"}: its request and condition), or None for a turn of
    the person's."""
    turn = current_turn.get()
    return turn.run if turn is not None else None


def _own(said: str) -> str:
    # Only their own words: attached files, pages and quotes are cut out.
    from .textproc import _strip_web_desc
    return _strip_web_desc(str(said or ""))


def recent(messages: list[dict], now: float, used: dict | None = None) -> list[str]:
    """Their own words in `messages` (acting.asked) a new task may be asked for in, attached and quoted text cut out:
    the last RECENT_MESSAGES, none older than RECENT_S, the latest last. With `used`, {conversation: the number of
    their latest message when a task was last made or offered from it}, only the messages after it: an ask is used
    once."""
    used = used or {}
    return [_own(m["text"]) for m in messages[-RECENT_MESSAGES:]
            if now - m["at"] <= RECENT_S and m["seq"] > used.get(m["chat"], 0)]


def offered(tools: list) -> list:
    """The turn's tools: in a run, reading, the allowed acts and propose_action; else all of them."""
    run = run_of()
    if run is None:
        return tools
    allowed = set(UNATTENDED).union(*(ACT_TOOLS.get(a, ()) for a in run.get("acts") or ()))
    return [t for t in tools if t["function"]["name"] in allowed] + [PROPOSE_TOOL]


def scope_of(fields: dict, words: list[str]) -> dict | None:
    """The scope of a standing request as schedule_create gave it, kept only where the person's own messages `words`
    give each part code can check: the site and the recipient named there, and a fixed text said word for word in
    one of them. What the act is stays the reviewer's to judge in each run (`standing`). None when no scope was given
    or a part is not theirs: the task then keeps no scope, and each run's outward act goes to the person."""
    from .crossing import _squeeze, named
    given = fields.get("scope")
    if not isinstance(given, dict):
        return None
    scope = {key: " ".join(str(given.get(key) or "").split())[:200] for key in ("site", "act", "to", "text", "about")}
    if (not scope["act"] or not named(scope["site"], words, site=True)
            or (scope["to"] and not named(scope["to"], words))
            or (scope["text"] and not any(_squeeze(scope["text"]) in _squeeze(w) for w in words))):
        return None
    return {key: value for key, value in scope.items() if value}


async def standing(task: dict, action: dict, lang: str, ask, kept=()):
    """In a run of `task`, the verdict on one act in the app's browser in the reviewer's place (review.Verdict, its
    `checks["scope"]` inside or beyond). Code checks what it can of the scope the person stored: the site and the
    recipient (crossing.within) and their exact text. The reviewer (review.review, by `ask`) then judges the act
    against the words the task was stored with, as the person's own messages, behind code's floor (a secret, a link
    or number they never gave, what the app keeps of them in `kept`, acting.kept): only its "go" goes, so never a
    costly act; any other verdict is not done, as nobody is there to ask. None when the task keeps no scope or the
    act sends nothing out. A costly reading, code's floor and an outage stand as review.review gives them, for the
    person."""
    from . import review
    from .crossing import SENDS, within
    from .i18n import t
    scope = task.get("scope")
    kind = str(action.get("kind") or "")
    if not scope or kind not in SENDS["browser"]:
        return None
    act = {"area": "browser", "kind": kind, "where": action.get("where"), "target": review._targets(action)}
    beyond = review.Verdict("refuse", t("schedulechat.beyondScope", lang), "code", checks={"scope": "beyond"})
    if not (within({"area": "browser", "places": [scope["site"], scope.get("to", "")]}, act)
            and not (scope.get("text") and review.unsaid(str(action.get("text") or ""), [scope["text"]]))):
        return beyond
    words = [task["made"].get("words", ""), task["request"], scope.get("text", ""), scope.get("about", "")]
    verdict = await review.review([w for w in words if w], {**action, "area": "browser"}, ask=ask, lang=lang,
                                  kept=kept)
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
    return name in NAMES or name == PROPOSE


def refused(name: str) -> str:
    """In a run, the refusal of a tool the run may not use; "" when it may."""
    run = run_of()
    if run is None:
        return "(no task is running: propose_action is only for a scheduled run)" if name == PROPOSE else ""
    if name == PROPOSE:
        return ""
    allowed = set(UNATTENDED).union(*(ACT_TOOLS.get(a, ()) for a in run.get("acts") or ()))
    if name in allowed:
        return ""
    return (f"(not done: {name} is not allowed in a scheduled run nobody is watching. Write it into "
            f"propose_action so they can have it done with one press; never say it was done)")


def count(model: str, usage) -> None:
    """A run's model use, kept with its turn for the page's run record (llm._count_usage)."""
    turn = current_turn.get()
    if turn is None or turn.run is None or not isinstance(usage, dict):
        return
    row = turn.run.setdefault("spent", {}).setdefault(model or "?", {})
    row["calls"] = row.get("calls", 0) + 1
    for name in ("prompt_tokens", "completion_tokens"):
        row[name] = row.get(name, 0) + int(usage.get(name) or 0)
    cost = usage.get("cost")
    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0:
        row["cost"] = row.get("cost", 0) + cost
        row["costed"] = row.get("costed", 0) + 1


async def use(agent, called: dict, lookups) -> str:
    """One call of a schedule tool or propose_action; what to tell the model."""
    from . import browsed, today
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
    if run_of() is not None:
        return "(a scheduled run cannot make or change tasks)"
    # The step is written to the turn's record first, with the material read so far, which the page reads.
    lookups.doing("other", name)
    home = today.runtime_of(agent).parent
    # A task asked about waits on the person's answer, which is not the turn's model time.
    lookups.away_since = time.monotonic()
    try:
        answer = await asyncio.to_thread(browsed._ask, home, "POST", "/api/schedule/tool", WAIT_S + 60, json={
            "tool": name, "args": args, "conversation": lookups.conversation})
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None
    if not answer:
        return "(the app window is not open, so tasks cannot be kept now; say so)"
    if browsed.unanswered(answer):
        # Sent with no answer: a task may have been made or changed; the list may be asked again.
        return browsed.unanswered(answer, reads=name == "schedule_list")
    return answer.get("say") or json.dumps(answer, ensure_ascii=False)[:3000]
