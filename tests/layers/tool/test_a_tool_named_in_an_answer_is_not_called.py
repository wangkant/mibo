"""A call a model writes into its text (lookup_need.written_calls) is taken only where it closes the message or
opens it on a line of its own: an answer that names a tool in call form mid-sentence, or shows call JSON and goes
on, is the answer, whole and with no second round; a message that is its call, bare, fenced or tagged, with an end
mark or a line of words after it, still runs. The model is scripted."""
from __future__ import annotations

import json

import pytest
from harness.model import say

from mibo.engine import lookup_need

OFFERED = {"web_search", "read_page", "read_file"}
SEARCH = '{"name": "web_search", "arguments": {"query": "tide times"}}'


def _made(content: str) -> list:
    return [(one["function"]["name"], json.loads(one["function"]["arguments"]))
            for one in lookup_need.written_calls(content, OFFERED)]


def test_an_answer_that_names_a_tool_in_call_form_is_given_whole_at_once(turn):
    answer = 'Use read_file("notes.txt") for that.'
    done = turn("How do I read a file here?", say(answer))
    assert done.reply == answer and len(done.asked()) == 1 and done.calls() == []


def test_an_answer_that_shows_call_json_and_goes_on_is_given_whole_at_once(turn):
    answer = f"A search is written like this: {SEARCH} and the app runs it."
    done = turn("What does a search call look like?", say(answer))
    assert done.reply == answer and len(done.asked()) == 1


def test_a_message_that_is_its_written_call_still_runs_the_tool(turn, site):
    page = f"{site.url}/og"
    done = turn(f"What does {page} say?", say(f'read_page("{page}")'), say("It is about tide pools."))
    assert done.reply == "It is about tide pools."
    assert [s["url"] for s in done.sources] == [page] and [s["tool"] for s in done.trace] == ["read"]


@pytest.mark.parametrize("content", [
    'Use web_search("tide times") for that.',
    'web_search("tide times") finds it, and I can run it if you like.',
    f"{SEARCH} is how a search is written.",
    f"```json\n{SEARCH}\n```\nThat is the form.",
])
def test_a_call_form_with_words_after_it_is_no_call(content):
    assert _made(content) == []


@pytest.mark.parametrize("content", [
    'web_search("tide times")',
    'Let me look that up.\nweb_search(query="tide times")\n',
    SEARCH,
    f"I will search first.\n```json\n{SEARCH}\n```\n",
    f"<tool_call>\n{SEARCH}\n</tool_call>",
    f"{SEARCH}<|im_end|>",
    f'{{"function": {SEARCH}}}',
])
def test_a_call_form_that_closes_the_message_is_the_call(content):
    assert _made(content) == [("web_search", {"query": "tide times"})]


@pytest.mark.parametrize("content", [
    f"{SEARCH}\n\nI'll search for that now.",
    f"<tool_call>\n{SEARCH}\n</tool_call>\nSearching.",
    f"<|im_start|>{SEARCH}\nOne moment.",
    'web_search("tide times")\nI will read what it finds.',
    'web_search("tide times").',
    'I will look that up: web_search("tide times")!',
    f"{SEARCH}<end_of_turn>",
    f"{SEARCH}</s>",
    f"{SEARCH}<\uff5cend\u2581of\u2581sentence\uff5c>",
    f"{SEARCH}.\n<|eot_id|>",
])
def test_a_call_that_opens_the_message_or_ends_in_a_full_stop_or_an_end_mark_is_the_call(content):
    assert _made(content) == [("web_search", {"query": "tide times"})]


def test_a_message_that_is_its_call_and_a_line_about_it_runs_the_tool_and_keeps_the_line(turn, site):
    page = f"{site.url}/og"
    wrote = f'{{"name": "read_page", "arguments": {{"url": "{page}"}}}}'
    done = turn(f"What does {page} say?", say(f"{wrote}\n\nI'll read that now."), say("It is about tide pools."))
    assert done.reply.endswith("It is about tide pools.") and wrote not in done.reply
    assert [s["url"] for s in done.sources] == [page] and [s["tool"] for s in done.trace] == ["read"]


def test_calls_that_open_a_message_and_calls_that_close_it_are_all_taken_and_cut():
    page = '{"name": "read_page", "arguments": {"url": "https://example.com/tides"}}'
    content = f"{SEARCH}\nThen the page.\n{page}"
    assert _made(content) == [("web_search", {"query": "tide times"}),
                              ("read_page", {"url": "https://example.com/tides"})]
    assert lookup_need.without_written(content, OFFERED).strip() == "Then the page."
    assert lookup_need.without_written(f"{SEARCH}\n\nI'll search for that now.", OFFERED).strip() == (
        "I'll search for that now.")
    # Words in the opening call's own line, and a call after them in the middle of the answer: neither is a call.
    mentioned = f"{SEARCH} is the form.\n{page}\nis another."
    assert _made(mentioned) == [] and lookup_need.without_written(mentioned, OFFERED) == mentioned


def test_calls_written_one_after_another_at_the_end_are_all_taken_and_one_named_before_them_is_not():
    page = '{"name": "read_page", "arguments": {"url": "https://example.com/tides"}}'
    assert _made(f"[{SEARCH}, {page}]") == [("web_search", {"query": "tide times"}),
                                            ("read_page", {"url": "https://example.com/tides"})]
    assert _made(f"Not {page} but this:\n{SEARCH}\n{SEARCH}") == [("web_search", {"query": "tide times"})] * 2
    assert _made('read_file("a.txt") is one way; I will search.\nweb_search("tide times")') == [
        ("web_search", {"query": "tide times"})]
    # A tool that was not offered is no call, wherever it stands.
    assert _made('print("hi")') == []


def test_only_the_calls_taken_are_cut_from_the_words_around_them():
    content = 'In Python print("hi") prints. I will check.\nweb_search("tide times")'
    assert lookup_need.without_written(content, OFFERED).strip() == 'In Python print("hi") prints. I will check.'
    kept = 'Use read_file("notes.txt") for that.'
    assert lookup_need.without_written(kept, OFFERED) == kept
