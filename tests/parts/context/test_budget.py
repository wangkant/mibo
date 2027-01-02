"""The main chat's request budget (mibo/model/context.py): from the measured window and the thinking level, the answer's
room, the safety margin, the input limit and the shares, as context-design.json's table states them, and a window
from the sources in their order."""
from __future__ import annotations

import pytest

from mibo.model import context

# The design's fixed part: the system prompt, and the tool definitions up front (all of them at 64k and up, the
# loader alone at 8k).
SYSTEM, LOADER, ALL_TOOLS = 2800, 600, 4975


@pytest.mark.parametrize("window, level, fixed, cached, expected", [
    # W, level, system + tools, whether the service caches a prefix: O, S, L, A, C, h, T
    # At 8k the turn context is at its floor (context.TURN_LEAST), which the history gives: 0.15 A would be 527.
    (8192, "", SYSTEM + LOADER, False, (1024, 256, 6912, 3512, 600, 1507, 5875)),
    (8192, "standard", SYSTEM + LOADER, False, (2048, 256, 5888, 2488, 600, 893, 5005)),
    (32768, "", SYSTEM + ALL_TOOLS, False, (4096, 1024, 27648, 19873, 2000, 8943, 23501)),
    (32768, "standard", SYSTEM + ALL_TOOLS, False, (8192, 1024, 23552, 15777, 2000, 7100, 20019)),
    (65536, "", SYSTEM + ALL_TOOLS, False, (8192, 2048, 55296, 47521, 2000, 21384, 47002)),
    (65536, "standard", SYSTEM + ALL_TOOLS, False, (12288, 2048, 51200, 43425, 2000, 19541, 43520)),
    # Without a cache the history stops at context.UNCACHED_HISTORY; with one it is its share of the window.
    (131072, "", SYSTEM + ALL_TOOLS, False, (16384, 4096, 110592, 102817, 2000, 24480, 94003)),
    (131072, "", SYSTEM + ALL_TOOLS, True, (16384, 4096, 110592, 102817, 2000, 46268, 94003)),
    # At WINDOW_MOST the request reaches dsh's pressure line, past the answer's reserve, and T makes room for the history.
    (272_000, "", SYSTEM + ALL_TOOLS, False, (32768, 8500, 239232, 231457, 2000, 24480, 100_000)),
    (272_000, "standard", SYSTEM + ALL_TOOLS, True, (36864, 8500, 239232, 231457, 2000, 104156, 162759)),
    (1_048_576, "", SYSTEM + ALL_TOOLS, False, (32768, 32768, 983040, 975265, 2000, 24480, 100_000)),
    (1_048_576, "standard", SYSTEM + ALL_TOOLS, False, (36864, 32768, 978944, 971169, 2000, 24480, 100_000)),
])
def test_each_window_gets_the_shares_the_design_states(window, level, fixed, cached, expected):
    b = context.budget(window, level, fixed, cached=cached)
    assert (b.answer, b.safety, b.limit, b.available, b.turn, b.history, b.ceiling) == expected


@pytest.mark.parametrize("window", [8192, 16384, 32768, 65536, 131072, 200_000, 272_000, 1_048_576])
@pytest.mark.parametrize("level", ["", "standard", "deep"])
def test_the_largest_request_and_its_fitted_answer_together_fit_the_window(window, level):
    b = context.budget(window, level)
    # The request reaches the answer's reserve, or dsh's pressure line where that is further; its answer is lowered.
    assert b.limit == max(window - b.answer - b.safety, min(round(0.9 * window), window - 32768))
    assert b.limit + b.fitted(b.limit) <= window and b.fitted(b.limit) >= context.LEAST_ANSWER
    # Most of the window stays for the request: the answer takes at most a quarter of it.
    assert 0 < b.answer <= window // 4 < b.limit


def test_an_answer_is_lowered_to_what_the_window_leaves_less_its_margin():
    b = context.budget(272_000, "standard")
    assert b.fitted(10_000) == b.answer
    # A quarter of the room, at most 32,768, stays unused (dsh output-cap.ts).
    assert b.fitted(240_000) == 32_000 - 8_000
    assert b.fitted(271_000) == context.LEAST_ANSWER
    assert context.budget(272_000, output=4096).fitted(240_000) == 4096


def test_the_largest_prompt_of_a_checkpoint_leaves_it_its_room():
    for least, window in ((300, 8192), (4096, 65536), (50_000, 272_000), (120_000, 1_048_576)):
        most = context.input_budget(least, window)
        assert context.fitted_room(2 * least, window, most) >= least > context.fitted_room(2 * least, window, most + 2)


def test_a_reply_cut_off_asks_four_times_the_room_within_what_the_window_leaves():
    b = context.budget(16384)
    assert b.retry(prompt=1000) == 4 * b.answer
    assert b.retry(prompt=12000) == 16384 - 12000


def test_the_answer_and_its_retry_stay_within_the_model_s_output_limit():
    b = context.budget(1_048_576, "standard", output=8192)
    assert b.answer == 8192 and b.retry(prompt=1000) == 8192 and b.capped(16384) == 8192
    # The room the answer does not take is the request's.
    assert b.answer + b.safety + b.limit == 1_048_576
    # A limit above the design's answer leaves the budget as it was.
    wide, none = context.budget(16384, output=65536), context.budget(16384)
    assert (wide.answer, wide.limit, wide.retry(1000)) == (none.answer, none.limit, none.retry(1000))


def test_the_window_comes_from_the_setting_then_the_host_then_an_overflow_then_an_assumption():
    assert context.window({"context": 1_048_576, "context_error": 163_840}, setting=65536) == (65536, "setting")
    assert context.window({"context": 1_048_576}) == (1_048_576, "host")
    assert context.window({"context_error": 16384}) == (16384, "error")
    assert context.window(None) == (context.ASSUMED, "assumed") == (32768, "assumed")
    # A server that refused at a smaller number than its host lists: the refusal is the truth.
    assert context.window({"context": 1_048_576, "context_error": 163_840}) == (163_840, "error")


@pytest.mark.parametrize("said, window", [
    ("This model's maximum context length is 16384 tokens. However, you requested 18432 tokens (10240 in the "
     "messages, 8192 in the completion).", 16384),
    ("This endpoint's maximum context length is 163,840 tokens. However, you requested about 200000 tokens", 163840),
    ("request (9000 tokens) exceeds the available context size (8192 tokens), try increasing it", 8192),
    ("the request exceeds the available context size, try increasing it", 0),
    ("Request too large for model `openai/gpt-oss-120b` in organization `org_1` service tier `on_demand` on tokens per minute "
     "(TPM): Limit 8000, Requested 11200, please reduce your message size and try again.", 8000),
    ("Request too large for gpt-6-luna in organization org-1 on tokens per min (TPM): Limit 30,000, Requested 40193.", 30000),
    ("prompt is too long", 0),
])
def test_the_window_an_overflow_error_states_is_read_from_its_words(said, window):
    assert context.stated_window(said) == window


@pytest.mark.parametrize("said, counted", [
    ("This model's maximum context length is 16384 tokens. However, you requested 18432 tokens (10240 in the "
     "messages, 8192 in the completion).", 10240),
    ("This model's maximum context length is 16385 tokens. However, your messages resulted in 17,210 tokens. Please "
     "reduce the length of the messages.", 17210),
    ("prompt is too long: 208310 tokens > 200000 maximum", 208310),
    ("request (9000 tokens) exceeds the available context size (8192 tokens), try increasing it", 9000),
    ("This endpoint's maximum context length is 163,840 tokens. However, you requested about 200000 tokens", 0),
])
def test_what_a_refused_request_counted_is_read_from_the_errors_words(said, counted):
    assert context.stated_input(said) == counted
