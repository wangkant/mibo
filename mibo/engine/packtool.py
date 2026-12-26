"""add_character: another character besides Mibo, added when the person asks for one in the chat (panels/packs.py): one of the
app's own packs at once, a pack at an address they typed after they saw it whole and said yes. Its row under the reply puts
it on or takes it away (packchat.js). To change to one is the `settings` tool's (appmap.py character/characters), which adds
one of the app's own by itself."""
from __future__ import annotations

import asyncio
import json

from mibo.model import turns
from mibo.store.paths import runtime_of
from mibo.web import apppage

NAME = "add_character"
# A download, the reviewer's reading and the person's answer.
WAIT_S = 900.0

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Add another character for them when they ask: a character pack, its figure, name and manner, by its name or by the address of "
        "a repository, folder or zip that they typed. To become one, settings change character/characters instead. Without `pack` it lists what there is."),
    "parameters": {"type": "object", "properties": {
        "pack": {"type": "string", "description": "the name, or the address exactly as they typed it"}}}}}

_ROW = ("Its row under your reply shows it, with a button that puts it on and one that takes it away. Say so in a "
        "sentence; where they asked you to become it, settings change character/characters too.")
_SAID = {
    "added": f"(added: the character {{pack}}. {_ROW})",
    "there": f"({{pack}} was added before. {_ROW})",
    "none": "Error: not added: no CHARACTER.md is at that address, so it holds no character pack. Tell them.",
    "not_typed": "Error: not added: a pack is added only from an address they typed in this chat. Ask them to send it.",
    "skill_bad_address": "Error: not added: give the page of a repository or a folder on GitHub, GitLab, Codeberg or Gitee, "
                         "or the address of a zip.",
    "market_fetch_failed": "Error: not added: the pack could not be downloaded. Tell them it can be tried again.",
    "character_no_archive": "Error: not added: what is at that address is no zip that opens. Tell them.",
    "character_too_large": "Error: not added: the pack is larger than 80 MB. Tell them.",
    "character_exists": "Error: not added: a character of that name from elsewhere is there; they can remove it in Settings, "
                        "character/characters, first.",
    "market_hash_mismatch": "Error: not added: what arrived is not the pack this version of Mibo knows. Tell them.",
    "disk_full": "Error: not added: the drive that holds the app's data is full. Tell them to free some space.",
    "skill_high_risk": "Error: not added: the check of its text found steps that act against them or send their data away. "
                       "Tell them.",
    "market_check_unavailable": "Error: not added: the check of its text got no answer from the model. Tell them it can be "
                                "tried again.",
    "declined": "(not added: they said no)",
    "unanswered": "(not added: the question got no answer)",
}


def _listed(answer: dict) -> str:
    return ("(Character packs to add, each by its name: " + json.dumps(answer["packs"], ensure_ascii=False)
            + (f"; added already: {', '.join(answer['added'])}" if answer["added"] else "")
            + ". A pack of someone else's is added by the address they type. Settings, character/characters, lists them too.)")


async def use(agent, args: dict, lookups) -> str:
    if lookups.parent is not None or turns.run_of() is not None:
        return "Error: not added: a character is added only in a chat with them."
    lookups.doing("character", "")
    answer = await asyncio.to_thread(
        apppage._ask, runtime_of(agent).parent, "POST", "/api/packs/ask", WAIT_S,
        json={"pack": str(args.get("pack") or "").strip(), "conversation": lookups.conversation})
    if said := apppage.unanswered(answer):
        return said
    status = answer.get("status")
    if status in ("added", "there"):
        lookups.trace.append({"tool": "character", "what": answer["name"], "told": answer["key"], "id": answer["key"],
                              **({"status": "there"} if status == "there" else {})})
    if status == "list":
        return _listed(answer)
    if status == "several":
        return (f"Error: not added: the address holds several packs ({', '.join(answer['packs'])}). Ask which one they want, "
                "then call this again with /<name> after the address of a GitHub repository; elsewhere they give the address "
                "of its folder.")
    if status == "unfit":
        return "Error: not added: the pack does not fit. Tell them plainly: " + " ".join(answer["problems"])
    return _SAID.get(status, "Error: not added: the app's page is not there.").format(pack=answer.get("key"))
