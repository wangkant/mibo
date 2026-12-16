"""The agents of theirs in the app's sidebar: each a kept helper (kepthelpers.py) with a chat of its own.

Claude Code's custom subagents are made with /agents from a name, a description and instructions of their own, and kept
in files (code.claude.com/docs/en/sub-agents); ChatGPT's GPTs are made from Create in the sidebar, each with its own
instructions and chats (help.openai.com/en/articles/8554397-creating-a-gpt); Grok's named Bots each have a job and are
listed by name. Here an agent is one record of helpers.json, the same one the reply model keeps on the person's yes and
starts by its name as a helper (subagent.py); the person makes, renames, edits and deletes one only on the app's own
page (panels/agents.py), and its standing instructions are only what they wrote there or said yes to in the chat.

Its chat is a chat of the page like any (app/workspace.py), whose conversation names the agent (channels.AGENT_CHAT). A
turn there is a turn of the character's like any other (dm.py), under the same tools, reviewer, questions and rules
on outside material, with two things added: the agent's name and standing instructions after the system prompt, as a
kept helper's follow it (subagent.KEPT), fenced as the person's own words; and, for an agent that only reads, a
reading helper's tools (catalog.reads)."""
from __future__ import annotations

from pathlib import Path

from mibo.engine import kepthelpers
from mibo.text import channels
from mibo.text.textproc import fence_user_data

# [own choice: wording] After the system prompt in an agent's chat. Its name and instructions are the person's own
# words, fenced as their messages are (textproc.OWN_CHAT_INPUT_RULES).
INSTRUCTIONS = ("\n\n<agent>\nIn this chat you work as {name}, an agent they set up in the app. Their standing "
                "instructions for it:\n{task}\nFollow them in every reply here, under every rule above.{reads}\n"
                "</agent>")
READS = " It only searches and reads: your tools here change nothing."


def of(runtime: Path, key: str) -> dict | None:
    """The agent whose own chat the conversation, user id or key `key` is; None for any other chat, and for the chat
    of an agent since deleted."""
    ident = channels.agent_of(key)
    return kepthelpers.by_id(runtime, ident) if ident else None


def instructions(agent: dict | None) -> str:
    """What follows the system prompt in the agent's chat; nothing in any other."""
    if agent is None:
        return ""
    return INSTRUCTIONS.format(name=fence_user_data(agent["name"]), task=fence_user_data(agent["task"]),
                               reads=READS if agent.get("reads_only") else "")


def listed(runtime: Path, chats) -> list[dict]:
    """The agents as the sidebar lists them, the first made first: {"id", "name", "task", "readsOnly", "chat"}, where
    `chat` is the id of its chat among `chats` (pagechat.PageChat), "" before it is first opened."""
    own = {channels.agent_of(chat.conversation): chat.id for chat in chats if channels.agent_of(chat.conversation)}
    return [{"id": h["id"], "name": h["name"], "task": h["task"], "readsOnly": h.get("reads_only") is True,
             "chat": own.get(h["id"], "")}
            for h in sorted(kepthelpers.load(runtime)["kept"], key=lambda h: float(h.get("at") or 0))]
