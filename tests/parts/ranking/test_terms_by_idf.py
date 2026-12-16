"""A query's terms are weighed by how many rows of the pool carry them (BM25's IDF), never dropped by a list: a
word every row has counts for little, a word one row has decides, in any script."""
from __future__ import annotations

import json

from mibo.feed import recommend
from mibo.text import ranking
from mibo.text.textproc import focus_tokens

FIELDS = (1.0,)


def _order(query: str, lang: str, rows: list[str]) -> list[int]:
    docs = [(row.lower(),) for row in rows]
    ask = ranking.Query(focus_tokens(query, lang), query, docs)
    return sorted(range(len(rows)), key=lambda n: -ask.score(docs[n], FIELDS))


def test_every_term_and_character_is_kept():
    tokens = focus_tokens("我最近在练钢琴", "zh")
    assert ranking.plain_terms(tokens) == set(tokens)
    assert ranking.han_chars("我最近在练钢琴, ok") == set("我最近在练钢琴")


def test_a_word_every_row_has_weighs_less_than_one_only_a_row_has():
    rows = ["我最近在看一本小说", "我最近在练钢琴", "我最近在学做饭", "我最近在跑步"]
    assert _order("最近钢琴", "zh", rows)[0] == 1
    rows = ["lately I read a novel", "lately I practise the piano", "lately I learn to cook", "lately I run"]
    assert _order("lately piano", "en", rows)[0] == 1


def test_a_line_that_names_a_day_is_kept_when_it_carries_the_word_and_nothing_else_of_them():
    row = {"id": "a", "word": "zarnak", "own": "the zarnak explained zarnak"}
    line = "You brought up a zarnak yesterday: here it is explained."  # copy: voice
    answer = json.dumps({"lines": [{"id": "a", "line": line}]})
    assert recommend.checked(answer, [row], "en", []) == {"a": line}


def test_the_sentence_prompt_forbids_their_health_and_a_day():
    assert "their health, a day or a time" in recommend._SAY
