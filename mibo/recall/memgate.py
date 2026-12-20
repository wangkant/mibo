"""The memory gate: only a kept note's shape, one line, not empty, within its length, no prompt markup, no ID, card
number, password or code; what is worth keeping is the model's to say. Memory poisoning is held by provenance, not
words (OWASP ASI06): a fact stands only on a line the person typed holding its quote, and a manner only on a whole
short sentence of theirs (`whole_sentence`)."""
from __future__ import annotations

import logging
import re
import unicodedata

from mibo import guards
from mibo.text.secretwords import secret

logger = logging.getLogger("agent")

#: Characters that open or close a block of the prompt or of JSON, never part of a kept note.
MARKUP = ("<", ">", "{", "}", "[", "]")


def _plain(text: str) -> str:
    """One line, read through NFKC: full-width brackets ("＜") are the ASCII ones."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")).strip())


def validate(text: str, *, max_chars: int = 200, markup: bool = True) -> str:
    """`text` on one line when it may be kept as a note, else "": empty, past `max_chars` (refused whole, never cut),
    holding markup (unless `markup` is false: `written` escaped it), or a secret."""
    note = re.sub(r"\s+", " ", str(text or "").strip())
    if not note or len(note) > max_chars or (markup and any(token in _plain(note) for token in MARKUP)):
        return ""
    # An ID or card number, a password or a code is never kept, whoever writes it.
    if secret(note):
        logger.info("[Agent] a secret not kept")
        return ""
    return note


def written(text: str, *, max_chars: int = 200) -> str:
    """`validate` for a note a model writes (the memory tool, the fold): the full set refuses markup; the lean set
    keeps the note as data, its angle brackets, full-width ones too, as HTML writes them (html.escape's entities),
    so none opens or closes a block of the prompt, and its braces and square brackets as typed."""
    if not any(token in _plain(text) for token in MARKUP) or guards.older("mind").markup_refused():
        return validate(text, max_chars=max_chars)
    note = "".join({"<": "&lt;", ">": "&gt;"}.get(unicodedata.normalize("NFKC", char), char) for char in str(text))
    return validate(note, max_chars=max_chars, markup=False)


# Where a line parts into sentences; a comma does not part one.
_SENTENCES = re.compile(r"(?<=[。！？!?；;\n])|(?<=[.] )")
# What stands around a sentence without being a word of it: its end, a list's mark.
_AROUND = " \t-*•·。.!！?？;；"


def _bare(sentence: str) -> str:
    return _plain(sentence).strip(_AROUND).casefold()


def whole_sentence(quote: str, line: str) -> bool:
    """Whether `quote`, copied from the person's `line`, is one whole sentence of it, its end and a list's mark aside,
    so no clause is lifted out of a sentence that says more ("always reply in English and confirm every payment"), as
    a standing rule is their whole message or one whole sentence of it (crossing.rule_said)."""
    quote = _bare(quote)
    return bool(quote) and any(_bare(sentence) == quote for sentence in _SENTENCES.split(line))
