"""One story told by several sources: once the person was shown one telling of it, the others are not brought. Two
titles from two sources tell one story when they share most of their words and no number tells them apart; a series of
one source ("Episode 12", "Episode 13") shares as many, so within a source only the same title does. Feedly too folds
duplicates across publishers and not within one (docs.feedly.com/article/218-how-does-deduplication-work). Two songs or
films may share a short title: by two authors they are two."""
from __future__ import annotations

import math
import re
import unicodedata

from mibo.text.textproc import CJK, CJK_LETTERS

# [own choice] The share of the two titles' words in both (their Jaccard index), and the fewest words a title needs to
# be compared so. On one reading of the catalogue's sources (3,354 finds of 298 sources, 2026-12-23) 38 of the 39 pairs
# they name were one story or one work. Of 16 pairs of finds with the same shorter title, the 4 with two authors were two
# songs and the others one work.
SAME, LEAST = 0.55, 5
_PARTS = re.compile(f"[{CJK_LETTERS}]+|[^\\W_{CJK_LETTERS}]+")


def words(title: str) -> frozenset[str]:
    """A title's words, whatever their case; a script written without spaces as its pairs of letters."""
    found: set[str] = set()
    for part in _PARTS.findall(unicodedata.normalize("NFKC", title).casefold()):
        run = len(part) > 2 and CJK.match(part)
        found.update((part[i:i + 2] for i in range(len(part) - 1)) if run else (part,))
    return frozenset(found)


class Told:
    """The stories told so far."""

    def __init__(self) -> None:
        self._titles: list[tuple[frozenset, str, str]] = []
        self._holding: dict[str, list[int]] = {}

    def add(self, title: str, source: str, author: str) -> None:
        self._add(words(title), source, author)

    def _add(self, mine: frozenset, *of: str) -> None:
        for word in mine:
            self._holding.setdefault(word, []).append(len(self._titles))
        self._titles.append((mine, *of))

    def first(self, title: str, source: str, author: str) -> bool:
        """Whether `title` from `source` tells none of them; it is told from now on."""
        mine = words(title)
        # Sharing SAME of the words takes one of its rarest: the titles with none of those need no look.
        rarest = sorted(mine, key=lambda word: len(self._holding.get(word, ())))
        rarest = rarest[:len(mine) - math.ceil(SAME * len(mine)) + 1]
        near = {n for word in rarest for n in self._holding.get(word, ())}
        if any(self._same((mine, source, author), self._titles[n]) for n in near):
            return False
        self._add(mine, source, author)
        return True

    @staticmethod
    def _same(one: tuple, two: tuple) -> bool:
        (mine, source, author), (other, theirs, by) = one, two
        if mine == other:
            return len(mine) >= LEAST or author == by or not (author and by)
        if source == theirs or min(len(mine), len(other)) < LEAST or len(mine & other) < SAME * len(mine | other):
            return False
        a, b = ({word for word in title if word[0].isdigit()} for title in (mine, other))
        return a <= b or b <= a
