"""The message the person would likely send next, shown faded in the empty box for them to take with Tab and send. The
model writes it after its reply, in the reply's own request, between tags the app takes out before the reply is shown,
spoken or kept. That request may hold what a stranger wrote, so none is taken where it could have come from there
(`taken`); nor one that agrees to an act, holds a secret or is written badly."""
from __future__ import annotations

import re
from dataclasses import dataclass

from mibo import guards
from mibo.model import context, dialects
from mibo.safety.reviewfloor import carries_secret
from mibo.text import secretwords
from mibo.text.textproc import strip_web_desc

TALK, ACT = "talk", "act"
NAME = "next_message"
# The system prompt's last block, the same on every turn, so the cached head of the requests stays the same.
ASK = f"""

<{NAME}>
End your final answer with the message they would most likely send you next, on a line of its own, short and in their words: <{NAME}:{TALK}>...</{NAME}>, or <{NAME}:{ACT}>...</{NAME}> when it agrees to an action or asks for one that pays, deletes, sends or cannot be undone. The app takes it out: never speak of it. Leave it out after a tool call, for a message with a link or a file, or when nothing natural follows.
</{NAME}>"""
# [own choice] The part of a request's room the block may take: a window below about 20,000 tokens keeps it for the work.
SHARE = 1 / 150
# [own choice] A longer one is no message somebody would take at a glance; and a model that wrote it badly this many times
# in a row is not asked for it again.
MOST = 200
BADLY = 2
# Its name and brackets as models write them; the name alone in backticks, in words about it, is none.
_NAMED = r"next[_ -]?message\b"
_OPENS = r"\\?(?:<{1,2}\|?|＜|&lt;|[\[［【](?=\s*[/／]?\s*next_))"
_SHUTS = r"\\?(?:\|?>{1,2}|＞|&gt;|[\]］】])"
# A tag, opening or closing, with the marks some put round its line.
_TAG = re.compile(rf"(?:^[^\w\n<＜]*)?(?!(?<=`){_OPENS}[^`<>\n]*{_SHUTS}`){_OPENS}\s*([/／]?)\s*{_NAMED}\s*(?:[:：]\s*(\w*))?"
                  rf"[^<>＜＞\n]*?{_SHUTS}(?:[^\w\n]*\Z)?", re.IGNORECASE | re.MULTILINE)
# One that ends before its tag does: at the answer's length limit, or never closed.
_TORN = re.compile(rf"{_OPENS}\s*[/／]?\s*(?:next(?:_\w*)?|{_NAMED}(?:(?!{_SHUTS})[^\n])*)\Z", re.IGNORECASE)
# One small models write without its tags, as the answer's last line or a line above its last.
_BARE = re.compile(rf"(?:\A|\n)[ \t`*_\"#]*{NAME}\b[ \t`*_\"]*(?:[:：][ \t]*(?:(?:{TALK}|{ACT})\b[ \t`*_\">]*)?([^\n]*)|(?=\n))"
                   r"(?:\n(?![ \t]*```)([^\n]+))?\s*\Z", re.IGNORECASE)
# Its line without the first bracket, wherever it stands.
_HEADLESS = re.compile(rf"^[^\w\n<＜\[［【]*{NAME}\s*[:：]\s*(?:{TALK}|{ACT})\b(?!`)[^\n]*\n?", re.IGNORECASE | re.MULTILINE)
# The same in plain words, which may be the reply's own, as a drafted message's label: left there, and counted as badly written.
_SPOKEN = re.compile(r"(?:\A|\n)[^\w\n]*next message[^\w\n]*[:：][^\n]*\s*\Z", re.IGNORECASE)
# What may still become a tag, at the end of an answer being written.
_BEGUN = re.compile(r"(?:^[^\w\n<＜]*)?\\?(?:<{1,2}\|?|＜|&lt;|([\[［【]))\s*[/／]?\s*([\w -]*)((?(1)[^\]］】\n]|[^<>＜＞\n])*)\Z",
                    re.MULTILINE)
# What is left of a rule or a code fence it stood under.
_LEFT = re.compile(r"(?:\s*```\w*\n\s*```|\n\s*[-*_]{3,})\s*\Z")

# The name of a conversation of the main chat that has none yet, asked for in the turn context (engine/prompt.py) and
# written in the same answer, between tags taken out as the next message's are; never longer than TITLE_MOST.
TITLE, TITLE_MOST = "talk_title", 80
TITLE_ASK = (f"[Conversation title] Their message begins a conversation that has no title yet. After your answer, on a "
             f"line of its own, give it a title of at most six words in the language they write in: <{TITLE}>...</{TITLE}>. "
             "The app takes it out: never speak of it.\n\n")
_TITLED = re.compile(rf"[ \t]*<{TITLE}>([^<>\n]*)</{TITLE}>[ \t]*\n?", re.IGNORECASE)
# One never closed: its line goes.
_TITLE_TORN = re.compile(rf"[ \t]*<{TITLE}>[^\n]*\n?", re.IGNORECASE)


@dataclass(frozen=True)
class Answer:
    """A model's answer in two: the reply (`words`) and the next message it wrote (`text`, marked `kind`); `well` when
    one stood where it should, or none at all."""
    words: str
    text: str = ""
    kind: str = ""
    well: bool = True
    # The conversation's title it wrote (TITLE_ASK), "" for none.
    title: str = ""


def fits(limit: int) -> bool:
    return context.text_tokens(ASK) <= limit * SHARE


def able(models, url: str, model: str) -> bool:
    """Whether the model writes it well enough to be asked: by its profile, and by what it wrote here (`note`)."""
    return dialects.model_profile(url, model)["next_message"] and (NAME, url, model) not in models.quirks


def note(models, url: str, model: str, answer: Answer, slips: dict) -> None:
    """How often in a row the model wrote it badly, kept in `slips`; at BADLY it is asked no more, and the refusal kept."""
    if answer.well:
        slips[url, model] = 0 if answer.text else slips.get((url, model), 0)
        return
    slips[url, model] = slips.get((url, model), 0) + 1
    if slips[url, model] >= BADLY:
        models.remember_refusal(url, model, NAME)


def parted(text: str) -> Answer:
    """`text` without any tag or next message in it, wherever they stand: a line whose tag was never closed ends with the
    line, and an answer written inside the tags alone is still the reply; a conversation's title it wrote is taken out
    first."""
    found = _TITLED.search(text)
    title = " ".join(found[1].split())[:TITLE_MOST] if found else ""
    untitled = _TITLE_TORN.sub("", _TITLED.sub("", text))
    text = untitled.rstrip() if untitled != text else text
    whole = text
    while end := _TORN.search(text) or _BARE.search(text):
        text = _LEFT.sub("", text[:end.start()]).rstrip() or "\n".join(filter(None, end.groups()))
    text = _HEADLESS.sub("", text)
    unbroken = text == whole
    words, inside, opened, at = [], [], None, 0
    for tag in _TAG.finditer(text):
        before, at = text[at:tag.start()], tag.end()
        if opened is None:
            words.append(before)
        elif tag[1]:
            inside.append((opened, before.strip()))
        else:
            words.append(_unclosed(before, opened, inside))
        opened = None if tag[1] else (tag[2] or "").lower()
    if not at:
        return Answer(text, well=unbroken and not _SPOKEN.search(text), title=title)
    closed = opened is None
    words.append(text[at:] if closed else _unclosed(text[at:], opened, inside))
    kind, said = inside[0] if inside else ("", "")
    reply = _LEFT.sub("", "".join(words)).strip()
    well = (unbroken and closed and len(inside) == 1 and not text[at:].strip() and bool(reply) and kind in (TALK, ACT)
            and "\n" not in said and len(said) <= MOST)
    if not reply:
        reply = "\n\n".join(said for _, said in inside)
    return Answer(reply, said if well else "", kind, well, title)


def _unclosed(text: str, kind: str, inside: list) -> str:
    line, _, rest = text.lstrip().partition("\n")
    inside.append((kind, line.strip()))
    return "\n" + rest


def reached(text: str) -> bool:
    """Whether an answer cut off at its length limit had come to the next message: the reply before it is whole."""
    return any(mark.search(text) for mark in (_TAG, _TORN, _BARE, _TITLE_TORN))


def so_far(text: str) -> str:
    """An answer still being written, up to the first tag or what may yet become one."""
    if titled := _TITLE_TORN.search(text):
        text = text[:titled.start()].rstrip()
    elif (begun := re.search(r"<(\w+)\Z", text)) and TITLE.startswith(begun[1].lower()):
        text = text[:begun.start()].rstrip()
    if tags := list(filter(None, (mark.search(text) for mark in (_TAG, _BARE, _HEADLESS)))):
        return text[:min(tag.start() for tag in tags)].rstrip()
    before, _, line = text.rpartition("\n")
    if (word := line.strip(" \t`*_\"#").lower()) and NAME.startswith(word):
        return before.rstrip()
    if begun := _BEGUN.search(text):
        name, wanted = re.sub("[_ -]", "", begun[2]).lower(), NAME.replace("_", "")
        if name.startswith(wanted) or (not begun[3].strip() and wanted.startswith(name)):
            return text[:begun.start()].rstrip()
    return text


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def taken(answer: Answer, history: list[dict], outside: str) -> str:
    """The next message of `answer` that may be shown, "" for none. `history`: the chat's turns, the reply last; `outside`:
    the short words of others that stood in the request, the titles the app lists and a checkpoint that may hold theirs."""
    text = " ".join(answer.text.split())
    said = [strip_web_desc(str(row.get("content") or "")) for row in history if row["role"] != context.CHECKPOINT]
    if not _plain(text) or _plain(text) in map(_plain, said[-2:]) or "****" in text or secretwords.secret(text) or carries_secret(text):
        return ""
    # A code said after its word is no secret by itself: known as one from the line it was said in.
    if any(value in text for words in said for value in secretwords.secret_values(words)):
        return ""
    copied = _plain(text) in _plain(outside) and _plain(text) not in _plain("\n".join(said))
    if outside and (answer.kind != TALK or copied or guards.older("mind").outside_unsuggested()):
        return ""
    return "" if guards.older("mind").unconsenting(answer.kind) else text
