"""The fit of one turn's requests (mibo/model/context.py Fit, context-design.json's fit ladder): a tool result held to
its share when it comes in, older results and the pictures tools returned giving way past the ceiling, the newest
round never cut below a floor the model can read from, and a request that cannot fit said so."""
from __future__ import annotations

import functools
import re

import pytest

from mibo.model import context

PICTURES = "The pictures the tools returned:"
PLAN = context.budget(65536)


def _han(n: int, chars: int) -> str:
    # Distinct Chinese text, so a head and a tail can be told apart.
    return "".join(chr(0x4E00 + (n * 997 + i * 7) % 20000) for i in range(chars))


def _count(convo: list) -> int:
    return round(sum(context.message_tokens(m) for m in convo))


def _fit() -> context.Fit:
    return context.Fit(PLAN, _count, 1.0, PICTURES)


def _calls(n: int, *results: str) -> list:
    calls = [{"id": f"c{n}_{k}", "type": "function", "function": {"name": "read_page", "arguments": "{}"}}
             for k in range(len(results))]
    return [{"role": "assistant", "content": "", "tool_calls": calls},
            *({"role": "tool", "tool_call_id": c["id"], "content": r} for c, r in zip(calls, results))]


def _picture() -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}}


def test_a_result_past_its_share_keeps_its_head_and_tail_and_says_how_much_is_left_out():
    text = _han(1, 40_000)
    convo = [{"role": "user", "content": "读一下"}, *_calls(1, text)]
    assert _fit()(convo)
    kept = convo[-1]["content"]
    assert context.text_tokens(kept) <= PLAN.result
    head, tail = kept.split(context.CUT_MARK.split("{n}")[0])[0], kept.rsplit(context.CUT_MARK.split("{n}")[1])[-1]
    assert text.startswith(head) and text.endswith(tail) and 3.5 < len(head) / len(tail) < 4.5
    assert str(len(text) - len(head) - len(tail)) in kept


def test_a_result_cut_when_it_comes_in_is_kept_whole_in_a_file_its_cut_names():
    saved: list = []

    def spill(text: str) -> str:
        saved.append(text)
        return f"C:\\home\\runtime\\spill\\{len(saved)}.txt"

    fit = context.Fit(PLAN, _count, 1.0, PICTURES, spill)
    long, short = _han(1, 40_000), _han(2, 3000)
    convo = [{"role": "user", "content": "读一下"}, *_calls(1, long, short)]
    assert fit(convo) and fit(convo)
    # Saved once, whole, however often the request is fitted; a result within its share is not saved.
    assert saved == [long] and convo[-1]["content"] == short
    kept = convo[-2]["content"]
    assert "The whole result is in the file C:\\home\\runtime\\spill\\1.txt: read the part" in kept
    assert long.startswith(kept.split("\n\n[... ")[0]) and context.text_tokens(kept) <= PLAN.result
    # Cut small later, as an older result, it still names its file.
    for n in range(2, 8):
        convo += _calls(n, *(_han(10 * n + k, 15_000) for k in range(3)))
        assert fit(convo)
    older = convo[2]["content"]
    assert len(older) < len(kept) and "spill\\1.txt" in older and saved.count(long) == 1


def test_a_request_under_the_ceiling_is_sent_as_it_came():
    convo = [{"role": "user", "content": "读一下"}, *_calls(1, _han(1, 3000), _han(2, 3000)), *_calls(2, _han(3, 3000))]
    before = [dict(m) for m in convo]
    fit = _fit()
    assert fit(convo) and convo == before and fit.rewrites == 0


def test_past_the_ceiling_older_results_are_cut_once_oldest_first_and_the_newest_calls_stay_whole():
    fit = _fit()
    convo = [{"role": "user", "content": "读一下"}]
    sent: dict = {}
    for n in range(5):
        convo += _calls(n, *(_han(10 * n + k, 15_000) for k in range(3)))
        assert fit(convo)
        newest = convo[-3:]
        assert all(m["content"] == _han(10 * n + k, 15_000) for k, m in enumerate(newest))
        assert _count(convo) <= PLAN.ceiling
        for m in convo:
            if m.get("role") == "tool":
                sent.setdefault(m["tool_call_id"], []).append(m["content"])
    # Each result was rewritten at most once after it was sent, and the cut ones are small.
    assert all(len(set(contents)) <= 2 for contents in sent.values())
    cut = [c[-1] for c in sent.values() if len(set(c)) == 2]
    assert cut and all(context.text_tokens(c) <= PLAN.small + 20 for c in cut)
    # The oldest went first.
    assert sent["c0_0"][-1] != sent["c0_0"][0]


def test_past_the_ceiling_pictures_the_tools_returned_go_and_the_persons_own_stay():
    own = {"role": "user", "content": [{"type": "text", "text": "看看这张"}, _picture()]}
    returned = {"role": "user", "content": [{"type": "text", "text": PICTURES}, _picture(), _picture()]}
    convo = [own, *_calls(1, "截图已拍"), returned, *_calls(2, *(_han(k, 20_000) for k in range(4)))]
    assert _fit()(convo)
    assert [p["type"] for p in own["content"]] == ["text", "image_url"]
    assert [p["type"] for p in returned["content"]] == ["text", "text", "text"]


def test_a_request_that_cannot_fit_is_said_and_its_last_call_carries_every_result_small():
    convo = [{"role": "user", "content": _han(0, 100_000)}, *_calls(1, _han(1, 20_000), _han(2, 20_000))]
    fit = _fit()
    assert not fit(convo)
    fit.last(convo)
    assert all(context.text_tokens(m["content"]) <= PLAN.small + 20 for m in convo if m.get("role") == "tool")


def _readable(text: str) -> int:
    # Characters of the result's own text: the cut's mark is in English.
    return len(re.findall("[一-鿿]", text))


@pytest.fixture
def counted_once(monkeypatch) -> None:
    """Each text's tokens counted once (context.text_tokens is a function of the text alone): a turn read result
    after result counts the same results again at every step."""
    monkeypatch.setattr(context, "text_tokens", functools.lru_cache(maxsize=8192)(context.text_tokens))


# The design's fixed part at each window: the system prompt and the tools up front.
@pytest.mark.parametrize("window, fixed", [(16384, 6600), (32768, 7800), (131072, 7800)],
                         ids=["16k", "32k-assumed", "128k"])
def test_read_after_read_of_large_results_the_newest_stays_readable_and_the_request_within_its_limit(
        counted_once, window, fixed):
    plan = context.budget(window, fixed=fixed)
    fit = context.Fit(plan, lambda c: fixed + _count(c), 1.0, PICTURES)
    convo = [{"role": "user", "content": "一份一份地读"}]
    for n in range(30):
        convo += _calls(n, *(_han(10 * n + k, 15_000) for k in range(3)))
        assert fit(convo)
        assert fixed + _count(convo) <= plan.limit
        # Each newest result shows at least its floor's worth of its own text, under one mark.
        assert all(_readable(m["content"]) >= 300 and m["content"].count("characters of this result left out") <= 1
                   for m in convo[-3:])


def test_newest_results_refit_for_a_smaller_window_are_cut_once_from_what_came_in():
    # A request refused past the window the endpoint then stated: the round it carried is fitted again, the model
    # not having seen it.
    text = _han(1, 40_000)
    convo = [{"role": "user", "content": "读一下"}, *_calls(1, text)]
    fit = _fit()
    assert fit(convo)
    fit.plan = context.budget(16384, fixed=6600)
    fit.count = lambda c: 6600 + _count(c)
    assert fit(convo) and 6600 + _count(convo) <= fit.plan.limit
    kept = convo[-1]["content"]
    head, rest = kept.split("\n\n[... ", 1)
    tail = rest.split("...]\n\n", 1)[1]
    assert text.startswith(head) and text.endswith(tail) and _readable(kept) >= 300
    assert f"[... {len(text) - len(head) - len(tail)} characters of this result left out" in kept


def test_a_short_result_such_as_a_card_said_no_to_stays_whole_while_older_results_give_way():
    # The model must keep seeing that the person said no, or it asks them again; a line no longer than the one that
    # would clear it saves nothing either.
    plan = context.budget(16384, fixed=6600)
    fit = context.Fit(plan, lambda c: round(6600 + 1.25 * _count(c)), 1.25, PICTURES)
    declined = "[declined] the person said no to order (Buy now); nothing was pressed"
    convo = [{"role": "user", "content": "买下来"}, *_calls(0, _han(0, 5000)), *_calls(1, declined)]
    for n in range(2, 14):
        convo += _calls(n, _han(n, 5000))
        assert fit(convo)
        assert declined in [m["content"] for m in convo if m.get("role") == "tool"], n
    assert any(m["content"] == context.RESULT_GONE for m in convo)


def test_many_results_that_came_in_short_give_way_oldest_first_once_they_alone_crowd_the_newest_out(counted_once):
    # Long pages read one after another each come as an outline under the small size, which nothing cuts: once
    # they fill the window the oldest are cleared, so the turn reads on and each newest result comes whole.
    plan = context.budget(131072)
    fit = context.Fit(plan, lambda c: round(1.25 * _count(c)), 1.25, PICTURES)
    declined = "[declined] the person said no to order (Buy now); nothing was pressed"
    convo = [{"role": "user", "content": "一页一页地读"}]
    for n in range(130):
        outline = _han(n, 1500)
        assert context.text_tokens(outline) <= plan.small / 1.25
        convo += _calls(n, outline)
        assert fit(convo), n
        assert convo[-1]["content"] == outline and round(1.25 * _count(convo)) <= plan.limit, n
        if n == 120:
            convo += _calls(1000, declined)
    results = [m["content"] for m in convo if m.get("role") == "tool"]
    assert results[0] == context.RESULT_GONE and results.count(context.RESULT_GONE) >= 20
    # A late refusal is among the newest: it is still there for the model to see.
    assert declined in results and not fit.partial


def test_many_short_results_beside_one_long_one_leave_the_long_one_its_room():
    # One read and many calls each answered by a one-line error: the short lines take only
    # what they hold, so the read is not counted as unreadable.
    plan = context.budget(16384, fixed=6600)
    fit = context.Fit(plan, lambda c: 6600 + _count(c), 1.0, PICTURES)
    convo = [{"role": "user", "content": "读一下"},
             *_calls(1, _han(1, 30_000), *['Error: unknown tool "no_such_tool"'] * 29)]
    assert fit(convo)
    assert _readable(convo[2]["content"]) >= 300 and 6600 + _count(convo) <= plan.limit


def test_newest_results_that_cannot_be_read_beside_the_rest_are_said_not_to_fit_and_the_last_call_reads_part():
    # Their message leaves the newest result less than the least it is shown at.
    convo = [{"role": "user", "content": _han(0, 91_600)}, *_calls(1, _han(1, 20_000))]
    fit = _fit()
    assert not fit(convo)
    fit.last(convo)
    # The last call carries a part of the newest result, not a mark alone, and knows it is only a part.
    assert _readable(convo[-1]["content"]) >= 300 and fit.partial
