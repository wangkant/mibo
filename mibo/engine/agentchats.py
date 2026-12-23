"""The agents of theirs in the app's sidebar: each a kept helper (kepthelpers.py) with a chat of its own. The person
makes, edits and deletes one only on the app's own page; its instructions are only what they wrote or said yes to. A
turn in its chat is an ordinary turn under the same gates, plus the agent's name and instructions fenced as the
person's words after the system prompt, and only reading tools for an agent that only reads."""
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
    """The agents as the sidebar lists them, the first made first: {"id", "name", "task", "readsOnly", "tone", "chat"},
    where `tone` is the colour of its mark and `chat` the id of its chat among `chats` (pagechat.PageChat), "" before
    it is first opened."""
    own = {channels.agent_of(chat.conversation): chat.id for chat in chats if channels.agent_of(chat.conversation)}
    return [{"id": h["id"], "name": h["name"], "task": h["task"], "readsOnly": h.get("reads_only") is True,
             "tone": h["tone"], "chat": own.get(h["id"], "")}
            for h in sorted(kepthelpers.load(runtime)["kept"], key=kepthelpers.made_at)]
