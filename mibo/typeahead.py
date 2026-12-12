"""What the chat box offers as the rest of what is being typed (typeahead.js), read on this computer alone: the
person's own earlier messages, newest first, and the words of the chat on screen, so a name or a file name that came
up can be finished. Nothing comes from a “Temporary chat”, and nothing from a model: an agent's own chat is left out
of the messages, as the model writes what it is assigned there. A message that holds a secret is left out whole, as
the app's own detection finds one (secretwords.secret for what is kept, review.carries_secret for what goes out), and
so is one whose secret the chat's copy already masked."""
from __future__ import annotations

import re
from datetime import datetime

from . import channels, secretwords

# [own choice] Enough for a person's recurring requests; a message longer than LINE_CHARS is not typed again.
LINES = 200
LINE_CHARS = 500
WORDS = 400
# A word of the chat as the box finishes one: letters or digits at both ends, with dots, hyphens and underscores
# inside (a file name, a name with a hyphen), of WORD_CHARS characters [own choice].
_WORD = re.compile(r"[^\W_](?:[\w.\-]*[^\W_])?")
WORD_CHARS = (4, 40)
# Kana and Han are written without spaces: a run of them is a phrase, not a word.
_SPACELESS = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def _secret(text: str) -> bool:
    from .review import carries_secret
    # The chat's copy keeps a secret as **** (secretwords.mask): the line around it is no suggestion either.
    return "****" in text or secretwords.secret(text) or carries_secret(text)


def said(chats) -> list[tuple]:
    """The person's messages in the kept chats `chats` (pagechat.PageChat), as (when, seq, text), any order: taken in
    the event loop, where the chats change, and read by `offered` in a thread."""
    return [(datetime.fromisoformat(m["at"]), m["seq"], m["text"]) for chat in chats
            if not chat.private and not channels.agent_of(chat.conversation)
            for m in chat.history if m.get("role") == "user" and isinstance(m.get("text"), str)]


def shown(chat) -> list[str]:
    """The text the chat on screen shows, newest first: each message's words, the title of a thing it brought and the
    names of the files and pages that came with it."""
    texts = []
    for m in reversed(chat.history):
        texts += [m.get("text"), (m.get("card") or {}).get("title")]
        texts += [a.get(key) for a in m.get("attachments") or [] for key in ("file", "title")]
    return [t for t in texts if isinstance(t, str) and t]


def offered(lines: list[tuple], texts: list[str]) -> dict:
    """{"lines": earlier messages, newest first, each once; "words": the chat's words, newest first}, none holding a
    secret."""
    kept: dict[str, None] = {}
    for _, _, text in sorted(lines, reverse=True):
        text = text.strip()
        if len(kept) >= LINES:
            break
        if text and len(text) <= LINE_CHARS and text not in kept and not _secret(text):
            kept[text] = None
    words: dict[str, None] = {}
    for text in texts:
        if len(words) >= WORDS:
            break
        if _secret(text):
            continue
        for word in _WORD.findall(text):
            if (WORD_CHARS[0] <= len(word) <= WORD_CHARS[1] and any(c.isalpha() for c in word)
                    and not _SPACELESS.search(word) and word not in words and not _secret(word)):
                words[word] = None
    return {"lines": list(kept), "words": list(words)[:WORDS]}
