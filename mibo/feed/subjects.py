"""What a thing is about: the subjects the feed files things under.

A fixed taxonomy, as the IAB Content Taxonomy and Google's content categories are: each subject with the
offered topic it sits under, and its name in each interface language in the locales (lines.subjects). The
fifteen topics offered on the first run are among them; a finer subject names the offered topic it sits under, so
"Science" picked on the first run covers astronomy, physics and biology, and the taste model then learns which of
those the person opens.

Which subjects a thing is about, and which a person's own word stands for, is the model's judgement: one
batched call after each sources round labels both (labels.py). What each catalogue source brings is data
(feed/sources/subjects.json). Nothing here reads a thing's words.
"""
from __future__ import annotations

import re

from mibo.text import i18n
from mibo.text.chatlangs import CODES

# key: (the offered topic it sits under or "",).
SUBJECTS = {
    "tech": ("",), "gadgets": ("tech",), "internet": ("tech",), "security": ("tech",), "ai": ("",),
    "programming": ("",), "science": ("",), "space": ("science",), "physics": ("science",), "biology": ("science",),
    "health": ("",), "fitness": ("sports",), "games": ("",), "anime": ("",), "music": ("",), "film": ("",),
    "books": ("",), "history": ("",), "philosophy": ("",), "design": ("",), "art": ("design",),
    "architecture": ("design",), "photography": ("design",), "fashion": ("",), "food": ("",), "travel": ("",),
    "outdoors": ("travel",), "finance": ("",), "crypto": ("finance",), "economy": ("finance",),
    "business": ("finance",), "career": ("",), "politics": ("",), "military": ("",), "society": ("",),
    "relationships": ("",), "law": ("",), "environment": ("",), "nature": ("",), "pets": ("",), "sports": ("",),
    "cars": ("",), "education": ("",), "parenting": ("",), "humor": ("",), "celebrity": ("",), "diy": ("",),
}

# The fifteen offered on the first run, in the order the page shows them.
OFFERED = ("tech", "ai", "games", "anime", "music", "film", "science", "finance", "design", "food", "sports",
           "history", "programming", "travel", "books")
# At most this many subjects per thing or per word, the main one first.
MOST = 3


def under(key: str) -> list[str]:
    """A subject and the finer ones under it."""
    return [key] + [k for k, row in SUBJECTS.items() if row[0] == key]


def name(key: str, lang: str) -> str:
    return i18n.t(f"lines.subjects.{key}", lang)


def names(key: str) -> tuple[str, ...]:
    """A subject's name in every interface language, each once."""
    return tuple(dict.fromkeys(name(key, code) for code in CODES))


# A subject by its key or any of its names, as a person picks or types it.
_NAMED = {word.casefold(): key for key in SUBJECTS for word in (key, *names(key))}


def listing() -> str:
    """The subjects as a prompt lists them: one line each, its key and English name."""
    return "\n".join(f"- {key}: {name(key, 'en')}" for key in SUBJECTS)


def clean(raw) -> list[str]:
    """The subject keys of a model's answer, each once, MOST at most; anything else left out."""
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(k for k in (str(x).strip().casefold() for x in raw) if k in SUBJECTS))[:MOST]


def plain(word) -> str:
    """A person's word as it is compared: casefolded, spaces made single."""
    return " ".join(str(word or "").casefold().split())


def catalogued(word) -> str:
    """The subject a word is the key or a name of ("science", "Science"), or ""."""
    return _NAMED.get(plain(word), "")


def groups(word, said: dict) -> tuple:
    """The subjects a person's word stands for, one group for each, each group a subject with the finer ones
    under it: a subject's key or name is that one; any other word, those the model said it is about (`said`:
    plain word -> keys, profile.said_subjects); a word it has not read yet stands for none."""
    key = catalogued(word)
    keys = [key] if key else said.get(plain(word), ())
    return tuple(tuple(under(k)) for k in keys if k in SUBJECTS)


def stands_for(word, said: dict) -> tuple:
    """Every subject a person's word stands for."""
    return tuple(dict.fromkeys(k for group in groups(word, said) for k in group))


def says(word, text: str) -> bool:
    """Whether `text` holds the person's word as they wrote it, as muted words are matched: a run of letters
    whole, a run of Han, kana or Hangul anywhere (they are written without spaces)."""
    parts = plain(word).split()
    if not parts:
        return False
    pattern = r"\s*".join(map(re.escape, parts))
    if parts[0][0].isalnum() and parts[0][0].isascii():
        pattern = r"(?<![^\W_])" + pattern
    if parts[-1][-1].isalnum() and parts[-1][-1].isascii():
        pattern += r"(?![^\W_])"
    return re.search(pattern, plain(text)) is not None


def bears(word, on: set, text: str, said: dict) -> bool:
    """Whether a thing on the subjects `on`, whose words are `text`, is on a person's word, taken as one
    interest: a subject's own name when the thing is on that subject; any other word when the thing says it, or
    is on every subject the word stands for ("AI art" needs AI and art)."""
    found = groups(word, said)
    on_all = bool(found) and all(set(group) & on for group in found)
    return on_all if catalogued(word) else on_all or says(word, text)
