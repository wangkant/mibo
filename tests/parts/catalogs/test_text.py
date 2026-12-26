"""Text as the parts read and write it (mibo/textproc): the words memory, the chat record and recall search by, in
every script whatever the app's language, and a reply that loses the frame characters a model echoes and nothing
else."""
from __future__ import annotations

import pytest

from mibo.text.textproc import CJK, TextProcessing, clip, focus_tokens, one_line, unmarked


def test_a_single_character_counts_and_no_pair_spans_punctuation() -> None:
    assert focus_tokens("草", "zh") == {"草"}
    assert focus_tokens("你好，世界", "zh") == {"你好", "世界"}
    assert focus_tokens("今天天气", "zh") == {"今天", "天天", "天气"}


def test_every_chat_language_gives_words_whatever_the_apps_language() -> None:
    assert focus_tokens("The weekend hiking trip", "en") == {"weekend", "hiking", "trip"}
    # An accented word stays whole, without its ASCII pieces.
    assert focus_tokens("un café con Brötchen", "en") == {"café", "con", "brötchen"}
    assert focus_tokens("вчера шёл дождь", "en") == {"вчера", "шёл", "дождь"}
    # Katakana and kanji runs give pairs; hiragana is particles.
    assert focus_tokens("ラーメン食べたい", "en") == {"ラー", "ーメ", "メン"}
    assert focus_tokens("김치를 좋아해", "en") == {"김치", "치를", "좋아", "아해"}
    assert focus_tokens("周末爬山", "en") == {"周末", "末爬", "爬山"}


def test_an_echoed_frame_character_costs_itself_not_the_reply() -> None:
    """Prompts carry U+0002/U+0003 (link spans) and U+001E/U+001F (the fence around what a person wrote); a model
    that copies one into its reply loses the character and nothing else."""
    assert TextProcessing._sanitize_reply("sure, \x02that page\x03 looked fun") == "sure, that page looked fun"
    assert TextProcessing._sanitize_reply("here \x1e[Mallory] hi\x1f ok") == "here [Mallory] hi ok"


def test_a_clipped_line_is_one_line_and_says_when_it_was_cut() -> None:
    assert one_line("  a\n b\t\tc ") == "a b c" and one_line(None) == ""
    assert clip("a  b c", 5) == "a b c"
    assert clip("abcdef", 4) == "abc…"
    assert clip(None, 3) == ""


@pytest.mark.parametrize(("written", "read"), [
    ("## Morning news\n\n- **Tides** are [high](https://example.com/a?b=c)\n- `six` and ***both***\n\n---\n1. one",
     "Morning news\nTides are high\nsix and both\n1. one"),
    ("| Item | Price |\n|---|---:|\n| Tea | 3 |", "Item · Price\nTea · 3"),
    ("```python\nprint(2*3*4)\n```\n> quoted", "print(2*3*4)\nquoted"),
    ("Take *one* at 5*3, snake_case_name, a | b", "Take one at 5*3, snake_case_name, a | b"),
    ("喝水 **两杯**。", "喝水 两杯。"),
    ("", ""),
    ("- [Tea](https://en.wikipedia.org/wiki/Tea_(drink)) is [x] at -5", "Tea is [x] at -5"),
])
def test_markdown_reads_as_words_where_nothing_draws_it(written, read) -> None:
    assert unmarked(written) == read


@pytest.mark.parametrize("marks", ["-" * 1900, "x " + "`" * 1900, "\n" * 1900, "[" * 1900, "| --- " * 300, "**a " * 400])
def test_no_line_a_page_writes_keeps_the_app_reading_it(marks) -> None:
    # The first takes hours where a pattern can read one row of marks in many ways.
    assert unmarked(f"{marks} News").endswith("News")


def test_the_scripts_written_without_spaces() -> None:
    assert all(CJK.match(ch) for ch in "あカ中㐀한")
    assert not any(CJK.match(ch) for ch in "aéд。！")
