"""The agents of theirs in the app's sidebar: each a kept helper (kepthelpers.py) with a chat of its own. The person
begins one with the first message of a new chat, and edits and deletes it on the app's own page. Its instructions are
what they wrote, said yes to, or typed in its chat: there the model puts them into words (`heard`), but only in a turn
that has read nothing else; after that their typed words are kept as they stand. A turn in its chat is an ordinary turn
under the same gates, plus the agent's name and instructions fenced as the person's words after the system prompt, and
only reading tools for an agent that only reads."""
from __future__ import annotations

import re
from pathlib import Path

from mibo.engine import agentlooks, kepthelpers
from mibo.text import channels
from mibo.text.textproc import fence_user_data, one_line, without_end

# [own choice: wording] After the system prompt in an agent's chat. Its name and instructions are the person's own
# words, fenced as their messages are (textproc.OWN_CHAT_INPUT_RULES).
INSTRUCTIONS = ("\n\n<agent>\nIn this chat you work as {name}, an agent they set up in the app. Their standing "
                "instructions for it:\n{task}\nFollow them in every reply here, under every rule above.{reads}\n{setup}\n"
                "</agent>")
READS = " It only searches and reads: your tools here change nothing."
# How the model gives an agent its name and instructions without a request of its own: ahead of its words, before any
# call has read anything, and in words, which a model that calls no tools writes too.
MARK, MARK_ENDS = "<agent_setup", "</agent_setup>"
NEW = (f"You are new: your name and instructions so far are only their first words. Begin your first message, before any "
       f"call, with {MARK} name=\"two to four words\" kind=\"one word\">what you do each time and how you report{MARK_ENDS}, "
       "in their language, from what they typed alone and without what holds for this one task. The kind chooses your "
       f"picture and is the nearest to your work of these: {', '.join(agentlooks.KINDS)}. The app keeps what stands in "
       "the mark and shows them the message without it. Then say in one short line what you understood, and begin; ask one "
       "question only where nothing can be begun without its answer. Where their words do not say what you are for, "
       "leave the mark out and ask that in one line.")
KEEPS = (f"When they tell you here what you are for or how to work from now on, not only in the task at hand, begin that "
         f"reply, before any call, with {MARK}>your whole instructions as they now stand{MARK_ENDS}, in their language and "
         "from what they typed alone, and say in a few words what you will do from now on. The app keeps what stands in "
         "it and shows them the reply without it.")
_SAID = r"\s+(\w+)\s*=\s*[\"“']([^\"”'<>]*)[\"”']"
_SETUP = re.compile(rf"{MARK}((?:{_SAID})*)\s*>(.*?)(?:{MARK_ENDS}|\Z)", re.DOTALL)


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
                               reads=READS if agent.get("reads_only") else "", setup=NEW if agent.get("new") else KEEPS)


def heard(text: str, lookups) -> str:
    """`text`, words the model wrote in an agent's chat, without its mark (MARK); the turn's first is kept with it as
    `agent_told`: {"name", "kind", "task", "theirs": whether nothing but what they typed can have written it}."""
    found = _SETUP.search(text)
    if found is None:
        return text
    said = dict(re.findall(_SAID, found[1]))
    lookups.agent_told = lookups.agent_told or {"name": one_line(said.get("name")), "kind": said.get("kind", "").strip().lower(),
                                                "task": found[4].strip(), "theirs": not kepthelpers._steered(lookups)}
    return _SETUP.sub("", text).strip()


def shown(words: str) -> str:
    """`words` still being written, without the mark or a start of one."""
    before, opened, rest = words.partition(MARK)
    return before + rest.partition(MARK_ENDS)[2] if opened else without_end(words, (MARK,))


def listed(runtime: Path, chats) -> list[dict]:
    """The agents as the sidebar lists them, the first made first: {"id", "name", "task", "readsOnly", "model",
    "connectors", "skills", "look", "chat"}, where the connectors and skills are None for all, `look` is what it looks
    like (agentlooks.py) and `chat` the id of its chat among `chats` (pagechat.PageChat), "" before it is first opened."""
    own = {channels.agent_of(chat.conversation): chat.id for chat in chats if channels.agent_of(chat.conversation)}
    return [{"id": h["id"], "name": h["name"], "task": h["task"], "readsOnly": h.get("reads_only") is True,
             "model": h.get("model") or "", "connectors": h.get("connectors"), "skills": h.get("skills"),
             "look": h["look"], "chat": own.get(h["id"], "")}
            for h in sorted(kepthelpers.load(runtime)["kept"], key=kepthelpers.made_at)]
