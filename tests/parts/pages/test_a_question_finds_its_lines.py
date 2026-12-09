"""The lines of a long page a question is looked for in (web/pagetext.terms, find and give): every word of two or
more letters or digits in any spaced script and every pair of characters of a CJK run is a term, none passed over
for being common or for asking; a word is found where a page's word starts with it, a pair anywhere; and a term on
half of the page's lines or more makes no line match while rarer terms are asked for."""
from __future__ import annotations

import re

import pytest

from mibo.web import pagetext

# A report of 60 chapters, the answer in the 50th; its other lines all name a branch.
REPORT = "\n".join(f"## Chapter {n}\n" + "\n".join(f"The west branch extended its weekend hours in quarter {n} for "
                                                   f"{100 + k} readers." for k in range(12))
                   + ("\nThe east branch has offered self-service lending around the clock since 2015." if n == 50 else "")
                   for n in range(1, 61))
REPORT_ZH = "\n".join(f"## 第{n}章\n" + "\n".join(f"西城分馆在第{n}季度延长了周末开放时间，涉及{100 + k}名读者。" for k in range(12))
                      + ("\n东城分馆早在2015年就实现了全天二十四小时自助借还。" if n == 50 else "") for n in range(1, 61))


def matched(text: str, question: str) -> int:
    """How many of the page's lines the question's terms match, as find counts them for the model."""
    return int(re.match(r"\d+", pagetext.find(text, pagetext.terms(question), 4000)[1]).group())


@pytest.mark.parametrize(("question", "terms"), [
    ("What is the opening time?", ["what", "is", "the", "opening", "time"]),
    ("Когда открывается библиотека?", ["когда", "открывается", "библиотека"]),
    ("Wi-Fi v1.2 至 5G", ["wi-fi", "v1.2", "5g"]),
    ("东城分馆几点开门", ["东城", "城分", "分馆", "馆几", "几点", "点开", "开门"]),
    ("这个是什么", ["这个", "个是", "是什", "什么"]),
    ("図書館の開館時間", ["図書", "書館", "館の", "の開", "開館", "館時", "時間"]),
    ("도서관 운영시간", ["도서", "서관", "운영", "영시", "시간"]),
    # Combining marks (vowel signs, viramas, vowel points) stay inside their word, as UAX #29 keeps them; "है" is
    # one letter and its vowel sign.
    ("पुस्तकालय कब खुलता है", ["पुस्तकालय", "कब", "खुलता"]),
    ("مَتَى تَفْتَحُ المَكْتَبَةُ", ["مَتَى", "تَفْتَحُ", "المَكْتَبَةُ"]),
])
def test_every_word_and_every_pair_of_a_cjk_run_is_a_term(question: str, terms: list[str]) -> None:
    assert pagetext.terms(question) == terms


def test_a_word_is_found_where_a_pages_word_starts_with_it() -> None:
    page = "This list is short.\nThe branches open daily.\nIt is open on Sunday."
    assert matched(page, "is") == 2
    assert matched(page, "branch") == 1
    assert matched("第50章\n第5章", "50") == 1
    # After a combining mark a word goes on: "तक" is not a word of "पुस्तकालय".
    assert matched("पुस्तकालय सुबह खुलता है\nपुस्तक", "तक") == 0
    assert matched("पुस्तकालय सुबह खुलता है\nपुस्तक", "पुस्तक") == 2


def test_a_term_on_half_the_lines_matches_none_while_rarer_terms_are_asked_for() -> None:
    found, hits = pagetext.find(REPORT, pagetext.terms("When did the east branch start lending around the clock?"),
                                4000)
    assert hits == "1 lines match" and "self-service lending around the clock since 2015" in found


def test_a_question_of_common_terms_only_still_finds_the_lines_that_hold_them() -> None:
    assert matched(REPORT, "what is the branch") == 721


def test_a_cjk_question_full_of_words_that_ask_finds_its_line_under_its_section() -> None:
    given, note = pagetext.give(REPORT_ZH, "这个页面里东城分馆是哪一年开始的", 3000)
    number = int(re.search(r"§(\d+) 第50章", given).group(1))
    assert "(1 lines match)" in given and "东城分馆早在2015年" in given and f"in §{number} 第50章" in given
    assert "not given whole" in note and len(given) < len(REPORT_ZH) / 3
