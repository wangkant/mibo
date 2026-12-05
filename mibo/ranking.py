"""Retrieval ranking: one score per row from lexical, embedding, recency and importance.

Pure functions over fields computed ahead, so the ranking can be tested on
hand-built rows and the prompt path never waits on anything in here."""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from operator import mul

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
    query's matching terms."""

    def __init__(self, tokens: Iterable[str], docs: Sequence[Sequence[str]]):
        df = dict.fromkeys(tokens, 0)
        n = len(docs)
        totals = [0] * (len(docs[0]) if docs else 0)
        for doc in docs:
            for i, text in enumerate(doc):
                totals[i] += len(text)
            # One substring test per token; NUL never occurs in a token, so
            # no match can straddle two fields.
            blob = doc[0] if len(doc) == 1 else "\x00".join(doc)
            for tok in df:
                if tok in blob:
                    df[tok] += 1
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


#: Han characters too common to say what a message is about.
_HAN_COMMON = frozenset(
    "我你他她它们的了是在吗呢吧啊呀哦嗯么什那这个有没不也就都还要会说去来到上下得过着和与跟很太好"
    "人一些点儿被把给让对从为以而且又再才只能可想看做咋啥呗嘛哪谁怎样多少几次回最近记小老阿大"
    # Places in a list ("the second one"): they say which one, not what it is.
    "第二三四五六七八九十两")
# Pairs that frame a question about the past rather than say what it is about.
_HAN_FILLER = frozenset({"最近", "上次", "上回", "之前", "以前", "记得", "还记", "觉得", "知道", "一直", "其实",
                         "然后", "因为", "所以", "但是", "可是", "就是", "还是", "已经", "现在", "感觉", "来着",
                         # and pairs that ask for more of something ("tell me more", "see what this says for me")
                         "展开", "讲讲", "说说", "细说", "具体", "详细", "介绍", "讲了", "讲的", "帮我", "帮忙",
                         # or ask about a day or a kind of thing, not a topic ("any fun finds today", "that video")
                         "今天", "昨天", "上午", "下午", "早上", "晚上", "视频", "文章", "好玩", "有趣", "发现"})
_PRONOUNS = frozenset("我你他她它咱")
_HAN = re.compile(r"[一-鿿]")
#: A paraphrase in Chinese often keeps one character of the word it replaces (practising piano, practising guitar).
CHAR_WEIGHT = 0.3


def plain_terms(tokens: Iterable[str]) -> set[str]:
    """`tokens` without the Han pairs made of two common characters (what, that one), led by a pronoun
    (I most) or framing a question (recently)."""
    return {t for t in tokens if t not in _HAN_FILLER and not (
        len(t) == 2 and (t[0] in _PRONOUNS or all(c in _HAN_COMMON for c in t)))}


def han_chars(text: str) -> set[str]:
    """The uncommon Han characters of `text`, each a term of its own; none from a filler pair."""
    for pair in _HAN_FILLER:
        text = text.replace(pair, " ")
    return {c for c in _HAN.findall(text) if c not in _HAN_COMMON}


class Query:
    """One message's lexical ask of a pool: its terms, its uncommon Han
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
    """How old a note is, as a prompt tells the model."""
    days = int(max(0.0, age_s) / 86400.0)
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 60:
        return f"{days} days ago"
    return f"{days // 30} months ago"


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
    """How much a remembered item is worth keeping, by ChatGPT's two factors, "how recent a detail is" and how often it
    comes up (help.openai.com, Memory FAQ, as archived 2026-02-25), on MemoryBank's forgetting curve (arXiv
    2305.10250): its importance, plus what is retained of it since it was last said, which fades the slower the more
    `times` it was said. The two parts weigh alike, as Generative Agents weighs its parts ("all alphas are set to 1",
    arXiv 2304.03442); relevance, their third, needs a message and ranks recall (`retrieval_scores`), not what is kept.
    Missing fields are 3 and 0."""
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
