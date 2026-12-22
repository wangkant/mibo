"""Conversation keys, for routing and memory alike: a group "123456", a DM "private:777", a connector room
"telegram:c1", a connector DM "private:telegram:1". Only this module derives them."""
from __future__ import annotations

import hashlib

#: Prefix the key of a one-to-one conversation.
DM_ROUTING_PREFIX = "private:"

#: The platform a bare (un-namespaced) key belongs to.
NATIVE_PLATFORM = "qq"

#: The platform name in the keys of the app's chats (chat_key). Stored in ids, so keep it.
PAGE_PLATFORM = "browser"

#: How the conversation of a “Temporary chat” of the page starts: a chat that reads no memory and leaves none.
PRIVATE_CHAT = "incognito-"


#: How the conversation of an agent's own chat of the page starts, the agent's id after it (engine/agentchats.py).
AGENT_CHAT = "agent-"


def agent_of(key: str) -> str:
    """The id of the agent whose own chat this conversation, its user id or its key is; "" for any other."""
    last = str(key or "").rsplit(":", 1)[-1]
    return last[len(AGENT_CHAT):] if last.startswith(AGENT_CHAT) else ""


def private_chat(key: str) -> bool:
    """Is this conversation, its user id or its key a “Temporary chat”: never logged, kept on disk or folded."""
    return str(key or "").rsplit(":", 1)[-1].startswith(PRIVATE_CHAT)


#: What the names of a “Temporary chat”'s files on disk hold, by which what one left is found (workspace.forget_private).
PRIVATE_FILES = "private-"


def file_name(conversation: str) -> str:
    """The name a chat's own files on disk go by, whatever characters its conversation holds."""
    hashed = hashlib.sha256(conversation.encode("utf-8")).hexdigest()[:16]
    return PRIVATE_FILES + hashed if private_chat(conversation) else hashed


def is_dm(routing_key: str) -> bool:
    """Is this key a one-to-one conversation rather than a room."""
    return str(routing_key or "").startswith(DM_ROUTING_PREFIX)


def platform_of(key: str) -> str:
    """The platform of a key. `private:` marks a DM, not a platform."""
    value = str(key or "")
    value = value[len(DM_ROUTING_PREFIX):] if is_dm(value) else value
    # A bare `<uid>`, and an empty platform (`private::9`), are native.
    if ":" not in value:
        return NATIVE_PLATFORM
    return value.split(":", 1)[0] or NATIVE_PLATFORM


def dm_routing_key(user_id: str) -> str:
    """The routing/memory key for a one-to-one conversation with `user_id`."""
    return f"{DM_ROUTING_PREFIX}{user_id}"


def chat_key(conversation: str) -> tuple[str, str]:
    """The names a chat of the page goes by inside: its reader and its key."""
    user_id = f"{PAGE_PLATFORM}:{conversation}"
    return user_id, dm_routing_key(user_id)


def dm_user(routing_key: str) -> str:
    """Who a one-to-one key is with; "" for a room."""
    key = str(routing_key or "")
    return key[len(DM_ROUTING_PREFIX):] if is_dm(key) else ""
