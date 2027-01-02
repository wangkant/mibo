"""The pieces of a compaction (mibo/model/context.py, mibo/engine/compaction.py): where the verbatim tail starts, what a
refused request teaches the counter, a cut that keeps a message's head and tail, and how a checkpoint request too large
for the window is made smaller."""
from __future__ import annotations

from types import SimpleNamespace

from mibo.engine import compaction
from mibo.model import context

URL, MODEL = "http://127.0.0.1:1/v1/chat/completions", "m"


def _turns(*sizes: int) -> list[dict]:
    return [{"role": ("user", "assistant")[n % 2], "content": "字" * size} for n, size in enumerate(sizes)]


def _tokens(rows: list[dict]) -> float:
    return sum(context.message_tokens(r) for r in rows)


def test_the_tail_is_the_newest_whole_turns_within_its_tokens():
    rows = _turns(100, 100, 100, 100, 100, 100)
    start = context.tail_from(rows, _tokens(rows[2:]) - 1)
    # Two whole pairs pass the share by one token: the tail is the newest pair, starting at its question.
    assert start == 4 and rows[start]["role"] == "user"
    assert context.tail_from(rows, _tokens(rows)) == 0


def test_the_newest_question_and_its_answer_stay_whatever_their_size():
    rows = _turns(10, 10, 5000, 5000)
    assert context.tail_from(rows, 1) == 2


def test_the_tail_never_reaches_past_the_checkpoint():
    rows = [{"role": context.CHECKPOINT, "content": "earlier"}, *_turns(10, 10, 10, 10)]
    assert context.tail_from(rows, 10_000) == 1


def test_a_refused_request_counts_at_least_what_the_window_left_from_then_on():
    caller = SimpleNamespace(runtime=None, learned={})
    asked = {"messages": [{"role": "user", "content": "你好" * 100}]}
    context.refused(caller, URL, MODEL, asked, 9000)
    assert context.count(caller, URL, MODEL, asked) == 9000
    shorter = {"messages": [{"role": "user", "content": "你好"}]}
    assert context.count(caller, URL, MODEL, shorter) < 9000


def test_a_cut_keeps_the_head_and_the_tail_within_its_tokens():
    words = "开头" + "中" * 5000 + "结尾"
    cut = context.cut(words, 500, "[{n} left out]")
    assert cut.startswith("开头") and cut.endswith("结尾") and context.text_tokens(cut) < 600


def _worked(n: int, size: int) -> dict:
    """A reply whose round is kept with it: one call and its result of `size` characters."""
    call = {"id": f"c{n}", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}
    return {"role": "assistant", "content": "读完了", "rounds": [{"role": "assistant", "content": "", "tool_calls": [call]},
                                                              {"role": "tool", "tool_call_id": f"c{n}", "content": "行" * size}]}


def test_a_smaller_checkpoint_request_first_cuts_each_long_kept_result_to_its_head_and_tail():
    rows = [{"role": "user", "content": "读一下"}, _worked(0, 20_000), {"role": "user", "content": "再读"}, _worked(1, 100)]
    cut = compaction._trimmed(rows)
    long, short = cut[1]["rounds"][1]["content"], cut[3]["rounds"][1]["content"]
    # dsh compaction-basic's 2,048 characters of ASCII text, in estimated tokens.
    assert context.text_tokens(long) <= compaction._RESULT_TOKENS and long.startswith("行") and long.endswith("行")
    assert short == "行" * 100 and cut[1]["rounds"][0] is rows[1]["rounds"][0]
    # The turns themselves are kept as they were.
    assert rows[1]["rounds"][1]["content"] == "行" * 20_000 and [r["content"] for r in cut] == [r["content"] for r in rows]


def test_then_its_oldest_turns_go_the_checkpoint_before_them_and_the_newest_question_staying():
    rows = [{"role": context.CHECKPOINT, "content": "earlier"}, *_turns(100, 100, 100, 100, 100, 100)]
    each = context.row_tokens(rows[1])
    # Room for two whole turns beside 50 tokens of request and the checkpoint: the newest two stay, from a question.
    start = compaction._kept_from(rows, 1, 50, 50 + context.row_tokens(rows[0]) + 4 * each + 1)
    assert start == 3 and rows[start]["role"] == "user"
    # Nothing goes when all fits, and nothing can be kept when not even the newest turn fits.
    assert compaction._kept_from(rows, 1, 50, 10 ** 6) is None
    assert compaction._kept_from(rows, 1, 50, 60) is None


class _Service:
    """A model service that answers the checkpoint's requests with `answers` in turn, raising an exception as it is."""
    timeout_s, runtime = 10.0, None

    def __init__(self, *answers) -> None:
        self.answers, self.asked, self.learned = list(answers), [], {}

    def endpoint_for(self, model: str) -> tuple[str, str]:
        return URL, "key"

    def thinking_off(self, payload: dict, url: str) -> None:
        pass

    async def post(self, url, key, payload, timeout):
        self.asked.append(payload)
        one = self.answers.pop(0)
        if isinstance(one, BaseException):
            raise one
        return one

    async def recovered(self, call, model):
        return await call(model), model


_TOOLS = [{"type": "function", "function": {"name": "read_file", "parameters": {"type": "object", "properties": {}}}}]


def _summary(service: _Service, span: list[dict]) -> str | None:
    import asyncio
    from datetime import timezone
    return asyncio.run(compaction.Compaction(service, None).summary(
        span, ("system", _TOOLS), context.budget(131_072), MODEL, "zh", timezone.utc))


def test_a_checkpoint_refused_every_time_is_asked_at_most_once_trimmed_and_three_times_shorter_then_given_up():
    from mibo.model.llm import ProviderError
    span = [{"role": context.CHECKPOINT, "content": "earlier"}]
    for n in range(24):
        span += [{"role": "user", "content": f"第{n}问" + "字" * 400}, {**_worked(n, 3_000), "content": f"第{n}答"}]
    service = _Service(*[ProviderError({"error": {"message": "prompt is too long", "code": 400}})] * 9)
    assert _summary(service, span) is None
    sizes = [context.estimate(one) for one in service.asked]
    # The whole span, its long results cut once, then its oldest turns left out three times: never a sixth request.
    assert len(service.asked) == 5 and sizes == sorted(sizes, reverse=True) and len(set(sizes)) == 5
    for one in service.asked:
        said = [str(m.get("content")) for m in one["messages"]]
        # The checkpoint before the span, its newest question and answer, and the request always stay.
        assert "earlier" in said[1] and "第23问" in said[-5] and said[-2] == "第23答"
    assert "第0问" not in str(service.asked[-1]["messages"])


def test_a_failure_that_is_no_answer_of_the_service_is_not_read_as_one():
    span = [{"role": "user", "content": "问" * 400}, {"role": "assistant", "content": "答"}] * 3
    service = _Service(RuntimeError("the context length could not be read"))
    assert _summary(service, span) is None and len(service.asked) == 1
