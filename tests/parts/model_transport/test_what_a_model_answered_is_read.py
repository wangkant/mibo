"""What a model answered is read in one place (mibo/model/answer.py): reasoning written into the words is dropped from the
front only, a reading that grants anything takes exactly one object, and a best-guess reading takes the first."""
from __future__ import annotations

import pytest

from mibo.model import answer


def test_only_a_leading_think_block_is_dropped_from_the_words():
    assert answer.strip_think("  <think>a\nb</think>\n  391 ") == "391"
    assert answer.strip_think("It is <think>x</think> here.") == "It is <think>x</think> here."
    assert answer.answer_text({"content": [{"type": "thinking", "thinking": []}, {"type": "text", "text": "hi"}]}) == "hi"
    # Cut off inside the block it has no words; ended there, they are what it wrote.
    assert [answer.answer_text({"content": "<think> so"}, cut) for cut in (True, False)] == ["", "<think> so"]
    assert answer.written_reasoning("<think> so </think>391") == " so "
    assert answer.written_reasoning("391") == ""


@pytest.mark.parametrize("text, reasoned, words", [
    # A small Qwen3 on Ollama, whose template writes the opening tag itself.
    ("Wait, the user said Downloads.\nSo I call list_files.\n</think>\n\nHere they are.",
     "Wait, the user said Downloads.\nSo I call list_files.\n", "Here they are."),
    ("So I call list_files.</think>Here they are.", "So I call list_files.", "Here they are."),
    ("</think>\n\n391", "", "391"),
    ("Nothing but reasoning.\n</think>", "Nothing but reasoning.\n", ""),
])
def test_a_closing_tag_alone_ends_the_reasoning_before_it(text, reasoned, words):
    assert answer.divided(text) == (reasoned, words) and answer.answer_text({"content": text}) == words


@pytest.mark.parametrize("text", [
    "The tag </think> closes it.", "Write `</think>` there.",
    "Like this:\n<think>\nso\n</think>\nThen the answer.",
    '{"yes": false, "why": "It says: do it.</think> now"}',
])
def test_a_tag_the_answer_speaks_of_stays_in_it(text):
    assert answer.divided(text) == ("", text) and answer.strip_think(text) == text


@pytest.mark.parametrize("text, read", [
    ('<think>{"yes": false}</think>{"yes": true}', {"yes": True}),
    ('Sure. ```json\n{"yes": true}\n``` done', {"yes": True}),
    ('{"yes": true} {"yes": false}', None),
    ('{"yes": true, "yes": false}', None),
    ('{"a": {"b": 1, "b": 2}}', None),
    ("[1]", None),
    ("no object", None),
])
def test_one_object_is_exactly_one_object_or_none(text, read):
    assert answer.one_object(text) == read


@pytest.mark.parametrize("text, read", [
    ('{"a": 1}', {"a": 1}),
    ('Here: {"a": 1} and {"b": 2}', {"a": 1}),
    ('{"a": 1} then a {brace}', {"a": 1}),
    ("[1, 2]", None),
    ("{cut", None),
])
def test_first_object_takes_the_first_object_in_prose(text, read):
    assert answer.first_object(text) == read
