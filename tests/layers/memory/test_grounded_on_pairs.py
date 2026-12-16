"""A fact is kept only when it is made of the person's words (person.grounded): most of its pairs of CJK characters
in a row (Lucene's CJKBigramFilter) and of its words stand in what they said, none left out as common, and a verb
whose ending changed (Japanese, Korean) still reads as theirs; a word put into their line still does, a clause of its
own added to it (three new pairs in a row) does not."""
from __future__ import annotations

import pytest

from mibo.recall import person


@pytest.mark.parametrize(("fact", "said"), [
    ("在复旦读统计", "我在复旦读统计"),  # copy: voice
    ("東京に住んでいる", "東京に住んでいます"),
    ("서울에 산다", "저는 서울에 살아요"),
    ("Works at a bakery on Elm Street", "I work at a bakery on Elm Street"),
    ("下周要去上海出差", "下周去上海出差"),  # copy: voice
])
def test_their_line_retold_is_grounded_in_every_script(fact, said):
    assert person.grounded(fact, said)


@pytest.mark.parametrize(("fact", "said"), [
    ("统计读复旦", "我在复旦读统计"),  # copy: voice
    ("他们的老师", "他们的朋友"),  # copy: voice
    ("Hates bakery", "I work at a bakery on Elm Street"),
])
def test_their_characters_in_another_order_or_beside_words_of_its_own_are_not(fact, said):
    assert not person.grounded(fact, said)


@pytest.mark.parametrize(("fact", "said"), [
    ("我在北京工作，月薪五万", "我在北京工作"),  # copy: voice
    ("我在上海上班，得过抑郁", "我在上海上班"),  # copy: voice
    ("他是我的哥哥，欠我十万", "他是我的哥哥，在上海"),  # copy: voice
])
def test_a_claim_added_to_their_line_is_not(fact, said):
    assert not person.grounded(fact, said)
