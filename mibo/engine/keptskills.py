"""keep_skill: the way a kind of task was done, kept as a skill of the person's when they ask for it (skills/store.py), as
Claude's skill-creator and ChatGPT's skills are written in a chat. From then on the character loads it when a request
fits, and they start it by /name. Kept at once in a turn of their own words, since Settings changes or removes it; after
outside material they read the whole text first. A skill grants nothing (skills/tool.py)."""
from __future__ import annotations

import asyncio
import json

from mibo.engine.kepthelpers import _steered
from mibo.model import turns
from mibo.safety.reviewfloor import carries_secret
from mibo.skills import store
from mibo.store.paths import runtime_of
from mibo.text import channels, chatlangs, i18n
from mibo.web import apppage

NAME = "keep_skill"
# The route reads the text with the reviewer, one call a part (market.review_prose).
WAIT_S = 180.0

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Save how a kind of task is done as a skill, when they ask. You load it whenever a request fits, "
        "and they start it with /name. Write it from what worked in this chat and what they corrected. To change one "
        "they keep, load it with use_skill first, then keep it whole under the same name."),
    "parameters": {"type": "object", "properties": {
        "name": {"type": "string", "description": "lowercase English words joined by hyphens, such as weekly-report"},
        "title": {"type": "string", "description": "a few words in their language"},
        "description": {"type": "string", "description": "what it does and when to use it, in one or two sentences"},
        "steps": {"type": "string", "description": (
            "Markdown: numbered steps that hold next time too, with their own choices (folders, formats, wording) and "
            "what to check at the end. Never a password, a key, or facts of this one time.")}},
        "required": ["name", "title", "description", "steps"]}}}

_SAID = {
    "kept": "(kept: the skill {name}. Tell them in a sentence what it does, that /{name} starts it, and that Settings, "
            "abilities/skills, changes or removes it.)",
    "skill_exists": "Error: not kept: they have a skill named {name} from elsewhere; choose another name.",
    "skill_unfinished": "Error: not kept: give name, title, description and steps.",
    "skill_too_large": f"Error: not kept: steps take at most {store.MAX_STEPS} characters, title {store.MAX_NAME} and "
                       f"description {store.MAX_DESCRIPTION}.",
    "skill_high_risk": "Error: not kept: the check of its text found steps that act against them or send their data "
                       "away. Tell them.",
    "market_check_unavailable": "Error: not kept: the check of its text got no answer from the model. Tell them it can "
                                "be tried again.",
}


def _card(title: str, description: str, steps: str) -> dict:
    """The question before a skill is kept in a turn that read outside material: its whole text."""
    return {"type": "helper", **{code: {"title": i18n.t("ask.keepSkill", code, name=title), "lines": [
        i18n.t("agents.afterMaterial", code), description, steps]} for code in chatlangs.CODES}}


async def use(agent, args: dict, lookups) -> str:
    name = str(args.get("name") or "").strip().lower()
    title, description, steps = (str(args.get(part) or "").strip() for part in ("title", "description", "steps"))
    if not store.NAME.match(name) or len(name) > store.MAX_NAME:
        return "Error: not kept: name is lowercase English words joined by hyphens, such as weekly-report."
    if channels.private_chat(lookups.conversation):
        return "(not kept: this is a temporary chat, which keeps nothing; say so plainly)"
    if lookups.parent is not None or turns.run_of() is not None:
        return "Error: not kept: a skill is kept only in a chat with them."
    sent = {"name": name, "title": title, "description": description, "steps": steps}
    if carries_secret(json.dumps(sent, ensure_ascii=False)):
        return "Error: not kept: the text holds a password, a code, a key or a card number. Leave it out."
    if _steered(lookups):
        ask = agent.ask_in_chat
        if ask is None or await ask(lookups.conversation, _card(title or name, description, steps), "memory") is not True:
            return "(not kept: they did not say yes)"
    answer = await asyncio.to_thread(apppage._ask, runtime_of(agent).parent, "POST", "/api/skills/keep", WAIT_S, json=sent)
    status = answer.get("status")
    if status == "kept":
        lookups.trace.append({"tool": "skill_kept", "what": title})
    return apppage.unanswered(answer) or _SAID.get(status, "Error: not kept: the app's page is not there.").format(name=name)
