"""How well a word the person said names a text, 0 to 1: the score engine/resolve.py and desk/names.py rank with."""
from __future__ import annotations

import difflib
import re
import unicodedata

# A score from here on is a match; two this near, neither named exactly, go back to the model.
FOUND = 0.6
CLOSE = 0.03


def plain(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum() or ch in "+#")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+|[^\W\d_a-z]+", unicodedata.normalize("NFKC", text).casefold()))


def score(asked: str, text: str) -> float:
    """How well the person's word names `text`, 0 to 1: the same name; each word of it (Word for Microsoft
    Word); its beginning (NetEase Cloud for NetEase Cloud Music); the name with its maker's in front (Tencent QQ for QQ); a part of
    it (Explorer for File Explorer); or a slip of the hand."""
    a, t = plain(asked), plain(text)
    if not a or not t:
        return 0.0
    if a == t:
        return 1.0
    part = min(1.0, len(a) / len(t))
    if _words(asked) <= _words(text):
        return 0.8 + 0.15 * part
    if len(a) >= 2 and t.startswith(a):
        return 0.75 + 0.15 * part
    if len(t) >= 2 and a.endswith(t):
        return 0.65 + 0.2 * len(t) / len(a)
    if len(a) >= (3 if a.isascii() else 2) and a in t:
        return 0.6 + 0.15 * part
    return difflib.SequenceMatcher(None, a, t).ratio() - 0.25 if len(a) >= 4 else 0.0
