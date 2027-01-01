"""Retrieval ranking: one score per row from lexical, embedding, recency and importance.

Pure functions over fields computed ahead, so the ranking can be tested on
hand-built rows and the prompt path never waits on anything in here."""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from operator import mul

from mibo.text.textproc import CJK, focus_tokens

BM25_K1 = 1.2
BM25_B = 0.75

# math.sumprod is 3.12+.
_dot = getattr(math, "sumprod", None) or (lambda a, b: sum(map(mul, a, b)))


@dataclass(frozen=True)
class Weights:
    lexical: float
    #: Multiplies cosine similarity, which is clamped at 0.
    embedding: float
    #: The bonus of a row written just now; it halves every half_life_days.
    recency: float
    half_life_days: float
    #: Per field of a row, in the order its fields are given.
    fields: tuple[float, ...] = (1.0,)
    #: Times (imp - 1) / 4 for an importance of 1 to 5.
    importance: float = 0.0


#: Relevance, recency and importance weighed alike, as Generative Agents retrieves memories: "all alphas are set to 1"
#: (arXiv 2304.03442), each part scaled to [0, 1] over the pool (`retrieval_scores`). The 14-day half-life is
#: [own choice]: their 0.995 per game hour and LangChain's decay_rate 0.01 per hour are hour-scale.
MEMORY_WEIGHTS = Weights(lexical=1.0, embedding=1.0, recency=1.0, half_life_days=14.0, importance=1.0)

#: Days for the recency part of `retention` to halve for a thing said once ([own choice]); said n times, n times as
#: long, as MemoryBank's forgetting curve R = e^(-t/S) grows the strength S by 1 at each recall (arXiv 2305.10250).
RETENTION_HALF_LIFE_DAYS = 30.0

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
           "Oct", "Nov", "Dec")


class Lexicon:
    """BM25 over one pool for one query. Terms match as substrings (CJK
    bigrams need no segmenter); IDF is rescaled to average 1.0 over the
    query's matching terms. `pool`: (how many docs, their length per field) of the whole pool `docs` were taken from,
    when they are only those an index found to hold a term."""

    def __init__(self, tokens: Iterable[str], docs: Sequence[Sequence[str]],
                 pool: tuple[int, Sequence[int]] | None = None):
        df = dict.fromkeys(tokens, 0)
        n = len(docs)
        totals = [0] * (len(docs[0]) if docs else 0)
        #: The numbers of the docs that hold a term: the others score nothing.
        self.held: list[int] = []
        for at, doc in enumerate(docs):
            for i, text in enumerate(doc):
                totals[i] += len(text)
            # One substring test per token; NUL never occurs in a token, so
            # no match can straddle two fields.
            blob = doc[0] if len(doc) == 1 else "\x00".join(doc)
            there = [tok for tok in df if tok in blob]
            for tok in there:
                df[tok] += 1
            if there:
                self.held.append(at)
        if pool is not None:
            n, totals = max(n, pool[0]), list(pool[1])
        self.avg_len = [max(1.0, total / n) for total in totals]
        idf = {tok: math.log(1.0 + (n - d + 0.5) / (d + 0.5))
               for tok, d in df.items() if d}
        mean = sum(idf.values()) / len(idf) if idf else 1.0
        self.idf = {tok: value / mean for tok, value in idf.items()}

    def score(self, doc: Sequence[str], field_weights: Sequence[float]) -> float:
        s = 0.0
        for tok, idf in self.idf.items():
            for text, avg, weight in zip(doc, self.avg_len, field_weights):
                tf = text.count(tok)
                if tf:
                    norm = 1.0 - BM25_B + BM25_B * len(text) / avg
                    s += weight * idf * tf * (BM25_K1 + 1.0) / (tf + BM25_K1 * norm)
        return s


# What focus_tokens leaves out as too common for a message's focus, and a search is for: a word of two letters or digits
# ("AI", "5G", "Bo"), a lone character of a script written without spaces ("猫", "책") and a run of hiragana.
_SMALL = re.compile(rf"(?<![^\W_])(?:(?!{CJK.pattern})[^\W_]){{2}}(?![^\W_])")
_ALONE = re.compile(rf"(?<!{CJK.pattern}){CJK.pattern}(?!{CJK.pattern})|[ぁ-ゖ]{{2,}}")
#: Beside longer words, such a term counts only when it is not written in lower case ("AI", "Bo" and "5G" are names, the
#: "at" of "dog at home" is not) and at most this share of the lines, or SMALL_FEW of them, hold it ([own choice]): how
#: common one is comes from the lines, never from a list of any language's.
SMALL_SHARE, SMALL_FEW = 0.1, 2


def search_terms(words: str, lang: str, texts: Sequence[str],
                 asked: bool = True, pool: int | None = None) -> tuple[set[str], list[tuple[str]]]:
    """(the terms of a search for `words` in `texts`, `texts` as Lexicon reads them): the focus tokens, and the small
    ones (_SMALL, matched as whole words; _ALONE) that the lines do not all hold. Not `asked`: `words` is a message, not
    a search, and its small words ("ok", "is it on?") name nothing. `pool`: how many lines there are, when `texts` are
    only those that hold some term."""
    terms, texts = focus_tokens(words, lang), [text.lower() for text in texts]
    if not asked:
        return terms, [(t,) for t in texts]
    small = {f" {w.lower()} " for w in _SMALL.findall(words) if not (terms and w.islower())}
    if small:
        # After a line that may hold one, its own small words, spaced: "ai" is not found in "said".
        texts = [f"{text}\n {'  '.join(_SMALL.findall(text))} " if any(w.strip() in text for w in small) else text
                 for text in texts]
    small |= set(_ALONE.findall(words)) - terms
    few = max(SMALL_FEW, SMALL_SHARE * (len(texts) if pool is None else pool))
    return terms | {w for w in small if not terms or sum(w in text for text in texts) <= few}, [(t,) for t in texts]


def excerpt(text: str, terms: Iterable[str], most: int) -> str:
    """`text` in at most `most` characters, and where that is less than all of it, the part that holds the most of
    `terms`, each cut end marked."""
    if len(text) <= most:
        return text
    low, room = text.lower(), most - 2
    at = sorted((m.start(), term) for term in {t.strip() for t in terms} for m in re.finditer(re.escape(term), low))
    # A quarter of the room stands before the first of them, for what they are about.
    start, best, first, held = 0, 0, 0, Counter()
    for place, term in at:
        held[term] += 1
        while place - at[first][0] >= room * 3 // 4:
            held[at[first][1]] -= 1
            first += 1
        if (found := sum(n > 0 for n in held.values())) > best:
            start, best = at[first][0], found
    start = min(max(0, start - room // 4), len(text) - room)
    return "…" * (start > 0) + text[start:start + room].strip() + "…" * (start + room < len(text))


_HAN = re.compile(r"[一-鿿]")
#: A paraphrase in Chinese often keeps one character of the word it replaces (practising piano, practising guitar).
CHAR_WEIGHT = 0.3


def plain_terms(tokens: Iterable[str]) -> set[str]:
    """`tokens` as a set: how common a term is comes from the pool (`Lexicon`'s IDF), never from a list."""
    return set(tokens)


def han_chars(text: str) -> set[str]:
    """The Han characters of `text`, each a term of its own."""
    return set(_HAN.findall(text))


class Query:
    """One message's lexical ask of a pool: its terms, its Han
    characters at CHAR_WEIGHT, and the turn before at `before_weight` for a
    message that leans on it ("what about that one", "the second one"). Each part is BM25 of its own."""

    def __init__(self, tokens: Iterable[str], text: str, docs: Sequence[Sequence[str]], *,
                 before_tokens: Iterable[str] = (), before: str = "", before_weight: float = 0.0):
        parts = [(plain_terms(tokens), 1.0), (han_chars(text.lower()), CHAR_WEIGHT)]
        if before_weight:
            parts += [(plain_terms(before_tokens), before_weight),
                      (han_chars(before.lower()), before_weight * CHAR_WEIGHT)]
        # Every other part is made of words, the rest of single characters.
        self.parts = [(Lexicon(terms, docs), weight, n % 2 == 0)
                      for n, (terms, weight) in enumerate(parts) if terms]

    def score(self, doc: Sequence[str], field_weights: Sequence[float]) -> float:
        return sum(weight * lexicon.score(doc, field_weights) for lexicon, weight, _ in self.parts)

    def word_score(self, doc: Sequence[str], field_weights: Sequence[float]) -> float:
        """`score` from shared words alone: single characters add up on a long page."""
        return sum(weight * lexicon.score(doc, field_weights) for lexicon, weight, words in self.parts if words)


def cosine(a, b) -> float | None:
    """Cosine similarity of two unit vectors; None when either is missing,
    so such a row is ranked on the other signals alone."""
    if a is None or b is None:
        return None
    return _dot(a, b)


def recency(age_s: float, half_life_days: float) -> float:
    """1.0 now, halving every half-life; a future timestamp counts as now."""
    return 0.5 ** (max(0.0, age_s) / 86400.0 / half_life_days)


def age_phrase(age_s: float) -> str:
    """How old a note or a find is, as a prompt tells the model."""
    days = int(max(0.0, age_s) / 86400.0)
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 60:
        return f"{days} days ago"
    return f"{days // 30} months ago" if days < 730 else f"{days // 365} years ago"


def score(weights: Weights, *, lexical: float = 0.0,
          similarity: float | None = None, age_s: float | None = None,
          importance: float | None = None) -> float:
    s = weights.lexical * lexical
    if similarity is not None:
        s += weights.embedding * max(0.0, similarity)
    if age_s is not None:
        s += weights.recency * recency(age_s, weights.half_life_days)
    if importance is not None:
        s += weights.importance * importance_part(importance)
    return s


def scaled(values: Sequence[float]) -> list[float]:
    """`values` min-max scaled to [0, 1]; all 0 when they are all alike (the part tells no row apart)."""
    low, high = min(values, default=0.0), max(values, default=0.0)
    return [(v - low) / (high - low) if high > low else 0.0 for v in values]


def retrieval_scores(relevance: Sequence[float], recent: Sequence[float], important: Sequence[float]) -> list[float]:
    """Each row's score in a pool: its relevance, recency and importance, each scaled to [0, 1] over the pool and
    weighted alike (MEMORY_WEIGHTS, Generative Agents)."""
    return [sum(parts) for parts in zip(scaled(relevance), scaled(recent), scaled(important))]


def importance_part(imp) -> float:
    try:
        value = float(imp)
    except (TypeError, ValueError):
        value = 3.0
    return (min(5.0, max(1.0, value)) - 1.0) / 4.0


def retention(imp, last_s, now: float, times: int = 1) -> float:
    """How much a remembered item is worth keeping: importance plus MemoryBank's forgetting curve (arXiv 2305.10250),
    slower the more `times` it was said, weighed alike as in Generative Agents (arXiv 2304.03442). Missing: 3 and 0."""
    try:
        last = float(last_s or 0.0)
    except (TypeError, ValueError):
        last = 0.0
    days = max(0.0, now - last) / 86400.0
    return importance_part(3 if imp is None else imp) + 0.5 ** (days / (RETENTION_HALF_LIFE_DAYS * max(1, times)))


def memory_age(born, time_s, now: float) -> str:
    """"first noted X", and ", confirmed Y" when it was written again more
    than a day after it was first noted."""
    try:
        written = float(time_s or 0.0)
    except (TypeError, ValueError):
        written = 0.0
    try:
        first = float(born or 0.0) or written
    except (TypeError, ValueError):
        first = written
    phrase = f"first noted {age_phrase(now - first)}"
    if written - first > 86400.0:
        phrase += f", confirmed {age_phrase(now - written)}"
    return phrase


def gap_phrase(seconds: float) -> str:
    """A pause between two chat lines, as the prompt marks it."""
    seconds = max(0.0, seconds)
    if seconds < 3600:
        n, unit = max(1, int(seconds // 60)), "minute"
    elif seconds < 86400:
        n, unit = int(seconds // 3600), "hour"
    else:
        n, unit = int(seconds // 86400), "day"
    return f"{n} {unit}{'' if n == 1 else 's'} later"


def _local(t: float, tz=None) -> datetime:
    return datetime.fromtimestamp(t, tz)


def day_label(t: float, tz=None) -> str:
    """"Mon 10 Nov", in English whatever the system locale; local time
    unless `tz` is given."""
    d = _local(t, tz)
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


# A message of this many terms or fewer says too little to rank on alone.
_FEW_TERMS = 3
# How much the turn before counts beside the message: when it says little, and when it says more.
_LEANS, _FOLLOWS = 0.8, 0.25


def turn_before(turns: list, text: str, lang: str) -> tuple[str, float]:
    """What the last exchange before `text` adds to its ranking, and its weight: much for a message that says little
    by itself ("what about the second one", "why"), a little otherwise, as a retriever condenses a follow-up with the turn before it
    (LangChain's history-aware retriever) [own choice: by how much the message says, not by which words]."""
    said = [(str(m.get("role") or ""), str(m.get("content") or "")) for m in turns[-2:]
            if isinstance(m, dict)]
    if not any(t.strip() for _, t in said):
        return "", 0.0
    leans = len(plain_terms(focus_tokens(text, lang))) <= _FEW_TERMS
    return "\n".join(t for _, t in said), _LEANS if leans else _FOLLOWS
