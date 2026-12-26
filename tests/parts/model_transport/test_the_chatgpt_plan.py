"""The ChatGPT plan behind the chat completions client's own create() (mibo/model/responses.py), against a stand-in that
refuses what OpenAI's pages say it refuses (harness/plan.py): what a request becomes, what comes back of its events, and how
each way it fails is told, with no word to another service."""
from __future__ import annotations

import asyncio
import json
import socket
import warnings
from types import SimpleNamespace

import httpx2
import openai
import pytest
from harness import plan
from harness.app import KEY
from harness.folders import granted
from harness.model import MODEL, call, content_filter, drop, fail, failed_choice, hang, say, text, think
from harness.wait import until

from mibo.config import setup_wizard
from mibo.model import abilities, chatgpt, drafting, llm, llmstream, modelcatalog, responses, spend, transport
from mibo.model.endpoints import chat_completions_url, model_problem
from mibo.text import i18n

TOOL = {"type": "function", "function": {"name": "read_file", "description": "Reads a file.", "parameters": {
    "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}
ASKED = [{"role": "system", "content": "Answer in JSON."}, {"role": "user", "content": "Read it."}]


@pytest.fixture
def model_route() -> str:
    return "plan"


@pytest.fixture
def caller(model, tmp_path):
    return drafting.page_client(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": chatgpt.KEY, "LLM_MODEL": MODEL})


def sent(model, n: int = -1) -> dict:
    return model.asked()[n]["raw"]


def create(model, **payload):
    async def ask():
        return await transport.completions(model.url, chatgpt.KEY).create(model=MODEL, timeout=10, **payload)
    return asyncio.run(ask()).to_dict()


def test_a_request_becomes_input_items_and_leaves_out_what_the_plan_refuses(model):
    model.script(call("read_file", path="a.txt"))
    body = create(model, messages=ASKED, tools=[TOOL], tool_choice="required", max_completion_tokens=900, temperature=0.4,
                  reasoning_effort="low", response_format={"type": "json_object"}, extra_body={"thinking": {"type": "disabled"}})
    raw = sent(model)
    assert plan.refusal(raw) is None
    assert (raw["store"], raw["stream"], raw["tool_choice"]) == (False, True, "required")
    assert set(raw) == {"model", "store", "stream", "tool_choice", "reasoning", "text", "prompt_cache_key", "input"}
    # Asked for by nobody who watches: no summary of the reasoning.
    assert raw["reasoning"] == {"effort": "low"} and raw["text"] == {"format": {"type": "json_object"}}
    assert raw["input"][0] == {"type": "additional_tools", "role": "developer", "tools": [{
        "type": "function", "strict": False, **TOOL["function"]}]}
    assert [(i["type"], i["role"]) for i in raw["input"][1:]] == [("message", "developer"), ("message", "user")]
    (choice,) = body["choices"]
    assert choice["finish_reason"] == "tool_calls"
    assert choice["message"]["tool_calls"][0]["function"] == {"name": "read_file", "arguments": '{"path": "a.txt"}'}
    assert body["usage"]["prompt_tokens"] > 0 and body["usage"]["completion_tokens"] == 5
    assert model.requests[-1]["key"] == KEY


def test_a_picture_goes_as_an_input_image(model):
    model.script(say("Red."))
    create(model, messages=[{"role": "user", "content": [
        {"type": "text", "text": "What colour?"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}])
    assert sent(model)["input"][0]["content"] == [
        {"type": "input_text", "text": "What colour?"},
        {"type": "input_image", "image_url": "data:image/png;base64,AAAA", "detail": "auto"}]


def test_an_answer_goes_back_as_the_items_it_came_as_and_with_the_calls_the_turn_kept(model):
    model.script([think("Look first."), call("read_file", path="a.txt")], say("Done."), say("Done."), say("Done."))
    answer = create(model, messages=ASKED, tools=[TOOL])["choices"][0]["message"]
    ident = answer["tool_calls"][0]["id"]
    result = {"role": "tool", "tool_call_id": ident, "content": "words"}
    create(model, messages=[*ASKED, answer, result], tools=[TOOL])
    kept = [item for item in sent(model)["input"] if item["type"] in ("reasoning", "function_call", "function_call_output")]
    assert [item["type"] for item in kept] == ["reasoning", "function_call", "function_call_output"]
    # The reasoning is sealed: nothing of it is stored at the service (`store` false).
    assert kept[0]["encrypted_content"] and "status" not in kept[0]
    # The turn wrote the arguments out anew (loop._arguments): those are what went.
    changed = {**answer, "tool_calls": [{**answer["tool_calls"][0], "function": {"name": "read_file", "arguments": "{}"}}]}
    create(model, messages=[*ASKED, changed, result], tools=[TOOL])
    assert next(i for i in sent(model)["input"] if i["type"] == "function_call")["arguments"] == "{}"
    # Another service's round, with an id of its own: words and calls alone.
    other = {"role": "assistant", "content": "I will look.", "reasoning_content": "Hm.", "tool_calls": [{
        "id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]}
    create(model, messages=[*ASKED, other, {**result, "tool_call_id": "c1"}], tools=[TOOL])
    assert [i["type"] for i in sent(model)["input"][3:]] == ["message", "function_call", "function_call_output"]


async def test_a_reply_is_heard_with_its_reasoning_as_it_is_written(model):
    model.script([think("Seventeen twenties first."), say("It is 391.")])
    heard = []
    body = await llmstream.completion(transport.completions(model.url, chatgpt.KEY),
                                      {"model": MODEL, "messages": ASKED, **llmstream.ASK}, 10,
                                      lambda *said: heard.append(said))
    assert sent(model)["reasoning"] == {"summary": "auto"}
    assert ("Seventeen tw", "", False) in heard and heard[-1] == ("Seventeen twenties first.", "It is 391.", True)
    assert body["choices"][0]["message"]["reasoning_content"] == "Seventeen twenties first."


@pytest.mark.parametrize("step, says", [
    (failed_choice(502, "the model stopped"), "server_error"), (content_filter(), "content_filter")])
async def test_an_answer_that_fails_on_the_way_is_no_answer(model, caller, monkeypatch, step, says):
    monkeypatch.setattr(llm, "_RETRY_FIRST_S", 0.0)
    model.script(*[step] * 2)
    with pytest.raises(llm.ProviderError, match=says):
        await caller.tool_round("", ASKED, MODEL, [TOOL], timeout=10)


async def test_a_stream_that_ends_before_its_last_event_is_a_dropped_connection(model, monkeypatch):
    whole = plan.events
    monkeypatch.setattr(plan, "events", lambda *given: list(whole(*given))[:-1])
    model.script(say("Half."))
    with pytest.raises(openai.APIConnectionError):
        await transport.completions(model.url, chatgpt.KEY).create(model=MODEL, messages=ASKED, timeout=10)


def streamed(*events: dict) -> SimpleNamespace:
    """An SDK stream of `events`, which notes in `over` that it was read to its end."""
    async def read():
        for event in events:
            yield responses.Chunk(event)
        stream.over = True

    class Stream(SimpleNamespace):
        def __aiter__(self):
            return self.left

    stream = Stream(left=read(), over=False, response=SimpleNamespace(request=httpx2.Request("POST", chatgpt.URL)))
    return stream


OPENED = {"type": "response.created", "response": {"id": "r", "model": MODEL}}
ENDED = {"type": "response.completed", "response": {}}


@pytest.mark.parametrize("last", [ENDED, {"type": "error", "code": "server_error", "message": "no"}])
async def test_an_answer_is_read_to_its_end_so_that_its_connection_carries_the_next(monkeypatch, last):
    monkeypatch.setattr(responses.Chunk, "to_dict", lambda self, **_: self)
    stream = streamed(OPENED, last)
    try:
        async for _ in responses.Answer(stream):
            pass
    except openai.APIError:
        assert last is not ENDED
    assert stream.over


async def test_a_call_that_comes_whole_at_its_end_is_a_call(monkeypatch):
    monkeypatch.setattr(responses.Chunk, "to_dict", lambda self, **_: self)
    made = {"type": "function_call", "call_id": "c1", "name": "read_file", "arguments": "{}"}
    stream = streamed(OPENED, {"type": "response.output_item.done", "output_index": 0, "item": made}, ENDED)
    message: dict = {}
    async for chunk in responses.Answer(stream):
        for choice in chunk["choices"]:
            llmstream._add(message, choice["delta"])
    assert message["tool_calls"][0]["id"] == "c1" and message["tool_calls"][0]["function"] == {
        "name": "read_file", "arguments": "{}"}


async def test_a_remark_and_the_answer_after_it_do_not_run_together(monkeypatch):
    monkeypatch.setattr(responses.Chunk, "to_dict", lambda self, **_: self)
    said = [{"type": "response.output_text.delta", "output_index": at, "content_index": 0, "delta": words}
            for at, words in ((0, "I will "), (0, "count."), (2, "There are "), (2, "three."))]
    stream = streamed(OPENED, *said, ENDED)
    message: dict = {}
    async for chunk in responses.Answer(stream):
        for choice in chunk["choices"]:
            llmstream._add(message, choice["delta"])
    assert message["content"] == "I will count.\n\nThere are three."


async def test_an_item_the_sdk_does_not_know_is_kept_and_no_fault(model, monkeypatch):
    whole = plan.events

    def newer(*given):
        (first, held), *rest = whole(*given)
        item = {"id": "n1", "type": "newer_item", "words": "x"}
        yield first, held
        yield {"type": "response.output_item.done", "output_index": 9, "item": item}, ""
        yield from rest
    monkeypatch.setattr(plan, "events", newer)
    model.script(say("Here."))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        body = await transport.completions(model.url, chatgpt.KEY).create(model=MODEL, messages=ASKED, timeout=10)
    message = body["choices"][0]["message"]
    assert message["content"] == "Here." and message["response_items"][0] == {"id": "n1", "type": "newer_item", "words": "x"}


async def test_a_model_that_will_not_put_its_reasoning_in_words_answers_without(model, caller, monkeypatch):
    monkeypatch.setattr(responses, "_UNTAKEN", set())
    model.script(fail(400, {"error": {"code": "unsupported_value", "param": "reasoning.summary",
                                      "message": "Your organization must be verified to generate reasoning summaries."}}),
                 say("Here."), say("Again."))
    with llm.purpose("reply"):
        for words in ("Here.", "Again."):
            assert (await caller.tool_round("", ASKED, MODEL, [TOOL], timeout=10))["content"] == words
    assert ["summary" in (r["raw"].get("reasoning") or {}) for r in model.asked()] == [True, False, False]


async def test_a_plan_that_takes_no_name_for_its_cache_answers_without(model, caller, monkeypatch):
    monkeypatch.setattr(responses, "_UNTAKEN", set())
    model.script(fail(400, {"error": {"code": "subscription_sharing_unsupported_capability", "param": "prompt_cache_key",
                                      "message": "no"}}), say("Here."), say("Again."))
    for words in ("Here.", "Again."):
        assert await caller.ask("s", ASKED[1:], MODEL) == words
    assert ["prompt_cache_key" in r["raw"] for r in model.asked()] == [True, False, False]


def test_the_test_of_a_sign_in_asks_for_no_more_than_every_model_takes(model):
    model.script(say("OK"), purpose="probe")
    # A model whose lowest effort by the catalogue the plan may not have.
    assert setup_wizard.probe_key(model.url, chatgpt.KEY, "gpt-6-luna").ok
    assert set(model.asked("probe")[-1]["raw"]) == {"model", "input", "store", "stream", "prompt_cache_key"}


def test_a_test_with_no_answer_in_time_is_told_from_one_that_reached_nobody(model, monkeypatch):
    model.script(hang(), purpose="probe")
    assert setup_wizard.probe_key(model.url, chatgpt.KEY, MODEL, timeout=1).late
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        monkeypatch.setattr(chatgpt, "URL", f"http://127.0.0.1:{closed.getsockname()[1]}/v1/responses")
        probe = setup_wizard.probe_key(chatgpt.URL, chatgpt.KEY, MODEL, timeout=5)
    assert not probe.status and not probe.late


async def test_a_stopped_request_closes_its_connection(model):
    model.script(hang())
    asked = asyncio.create_task(transport.completions(model.url, chatgpt.KEY).create(model=MODEL, messages=ASKED, timeout=10))
    await asyncio.to_thread(until, lambda: model.asked())
    asked.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asked
    await asyncio.to_thread(until, lambda: model.asked()[0].get("ended"))


def refused(code: str, status: int) -> dict:
    return fail(status, {"error": {"code": code, "message": "no", "param": None}})


# The codes of errors-and-recovery that ask for no other try, and a body with no code (its "Before a stream opens").
OVER = [(refused("subscription_sharing_usage_limit_exceeded", 429), "plan_limit"),
        (refused("subscription_sharing_user_not_eligible", 403), "plan_off"),
        (refused("chatpass_v2_scope_not_authorized", 403), "plan_off"),
        (refused("subscription_sharing_invalid_user", 401), "signed_out"),
        (fail(401, {"detail": "Unauthorized"}), "signed_out"), (fail(403, {"detail": "Not here"}), "plan_off"),
        # "Not an exhaustive list": codes of a session and of a region, for a request that carries no key.
        (refused("token_revoked", 401), "signed_out"), (refused("invalid_api_key", 401), "signed_out"),
        (refused("unsupported_country_region_territory", 403), "region"),
        (fail(403, {"detail": "Country, region, or territory not supported"}), "region")]


@pytest.mark.parametrize("step, kind", OVER)
async def test_a_plan_that_refuses_is_asked_once_and_no_backup_takes_over(model, tmp_path, step, kind):
    client = llm.ModelClient(
        model.url, chatgpt.KEY, MODEL, fallback_model="paid", fallback_base_url="https://paid.example/v1", fallback_api_key="k",
        fallback_thinking=False, timeout_s=10, max_retries=2, rate_limit_cooldown_s=5, fallback_duration_s=5,
        context_window=0, runtime=tmp_path, count=lambda *_: None)
    # A 401 is asked again once with a token made anew.
    tries = 2 if step["fail"] == 401 else 1
    model.script(*[step] * tries)
    with pytest.raises(openai.APIStatusError) as caught:
        await client.ask("s", ASKED[1:], MODEL)
    assert model_problem(caught.value.status_code, caught.value.response.text) == kind
    assert len(model.asked()) == tries and {r["path"] for r in model.requests} == {"/v1/responses"}
    assert abilities.problem_now(tmp_path, model.url, MODEL) == kind


@pytest.mark.parametrize("code, kind", [(chatgpt.REGION, "region"), (chatgpt.NOT_ALLOWED, "plan_off")])
async def test_a_renewal_openai_refuses_here_is_told_as_a_request_it_refuses(model, caller, monkeypatch, code, kind):
    def refuse(home, refused=""):
        raise chatgpt.Refused(code)
    monkeypatch.setattr(chatgpt, "token", refuse)
    with pytest.raises(openai.PermissionDeniedError) as caught:
        await caller.ask("s", ASKED[1:], MODEL)
    assert model.requests == [] and caller.failure(caught.value).kind == kind


async def test_a_limit_reached_on_the_way_is_told_as_the_same(model, caller, monkeypatch):
    whole = plan.events

    def limited(*given):
        *first, (last, held) = whole(*given)
        yield from first
        yield {"type": "response.failed", "response": {**last["response"], "error": {
            "code": "subscription_sharing_usage_limit_exceeded", "message": "limit"}}}, held
    monkeypatch.setattr(plan, "events", limited)
    model.script(say("Half."))
    with pytest.raises(llm.ProviderError) as caught:
        await caller.ask("s", ASKED[1:], MODEL)
    assert model_problem(None, str(caught.value)) == "plan_limit" and len(model.asked()) == 1


def test_a_chat_said_to_be_past_the_window_in_the_answer_is_fitted_and_sent_once_more(app, turn, monkeypatch):
    whole, told = plan.events, []

    def over(*given):
        if told:
            yield from whole(*given)
            return
        told.append(True)
        (head, held), *_ = whole(*given)
        yield head, held
        yield {"type": "response.failed", "response": {**head["response"], "status": "failed", "error": {
            "code": "context_length_exceeded", "message": "Your input exceeds the context window of this model."}}}, ""
    monkeypatch.setattr(plan, "events", over)
    done = turn("hello", say("hey."), say("hey."))
    assert (done.status, done.reply) == (200, "hey.") and len(done.asked()) == 2


async def test_a_service_that_cannot_check_the_allowance_is_asked_again(model, caller, monkeypatch):
    monkeypatch.setattr(llm, "_RETRY_FIRST_S", 0.0)
    model.script(refused("subscription_sharing_usage_unavailable", 503), drop(), say("Here."))
    caller.max_retries = 2
    assert await caller.ask("s", ASKED[1:], MODEL) == "Here."


GONE = fail(400, {"error": {"code": "subscription_sharing_unsupported_capability", "message": "no", "param": "model"}})


@pytest.mark.parametrize("step", [refused("model_not_found", 404), refused("model_not_found", 403), GONE])
async def test_a_model_the_plan_no_longer_has_is_named_as_such(model, caller, step):
    model.script(step)
    with pytest.raises(openai.APIStatusError):
        await caller.ask("s", ASKED[1:], MODEL)
    assert abilities.problem_now(caller.runtime, model.url, MODEL) == "not_found"


async def test_a_refused_effort_is_learned_by_its_name_in_the_request(model, caller):
    model.script(fail(400, {"error": {"code": "unsupported_value", "param": "reasoning.effort",
                                      "message": "Unsupported parameter: 'reasoning.effort'"}}), say("Here."))
    payload = {"model": MODEL, "messages": ASKED, "reasoning_effort": "medium"}
    body = await caller.post(model.url, chatgpt.KEY, payload, timeout=10)
    assert body["choices"][0]["message"]["content"] == "Here." and "reasoning" not in sent(model)
    assert ("reasoning_effort", model.url, MODEL) in caller.quirks


async def test_work_nobody_asked_for_waits_for_the_persons_word(model, caller):
    with llm.purpose("memory"):
        assert await caller.ask("s", ASKED[1:], MODEL) == ""
    assert model.requests == []
    spend.allow_plan(caller.runtime, True)
    model.script(say("Kept."))
    with llm.purpose("memory"):
        assert await caller.ask("s", ASKED[1:], MODEL) == "Kept."


async def test_what_they_said_is_not_taken_for_a_yes_or_asked_again_while_another_program_holds_it(model, caller, monkeypatch):
    spend.allow_plan(caller.runtime, True)

    def held(path):
        raise PermissionError(path)
    monkeypatch.setattr(spend, "json_known", held)
    with llm.purpose("memory"):
        assert await caller.ask("s", ASKED[1:], MODEL) == ""
    assert model.requests == [] and spend.plan_unasked(caller.runtime) is False


def test_an_item_the_person_adds_to_the_memory_is_filed_without_that_word(app):
    spend.allow_plan(app.workspace.runtime(), False)
    app.post("/api/person/settings", {"health": False})
    app.model.script(text(json.dumps({"facts": [{"op": "add", "kind": "health", "text": "Allergic to peanuts",
                                                 "quote": "Allergic to peanuts", "from": ["L1"]}]})), purpose="fold")
    # Unfiled, a health detail would be kept as typed with health details off.
    assert app.post("/api/person/add", {"text": "Allergic to peanuts"}).json()["error"] == "memory_health_off"


@pytest.mark.parametrize("code, status", [("subscription_sharing_usage_limit_exceeded", 429),
                                          ("subscription_sharing_user_not_eligible", 403)])
async def test_a_plan_that_refused_holds_the_work_nobody_asked_for_until_a_message_is_answered(model, caller, code, status):
    spend.allow_plan(caller.runtime, True)
    model.script(refused(code, status), say("Hello."), say("Kept."))
    with pytest.raises(openai.APIStatusError):
        await caller.ask("s", ASKED[1:], MODEL)
    with llm.purpose("memory"):
        assert await caller.ask("s", ASKED[1:], MODEL) == ""
    assert await caller.ask("s", ASKED[1:], MODEL) == "Hello."
    with llm.purpose("memory"):
        assert await caller.ask("s", ASKED[1:], MODEL) == "Kept."


async def test_the_abilities_are_read_from_the_accounts_list_without_a_request(model, tmp_path):
    values = {"LLM_BASE_URL": model.url, "LLM_API_KEY": chatgpt.KEY, "LLM_MODEL": MODEL}
    rec = await abilities.check(tmp_path, values)
    assert model.asked() == model.asked("probe") == []
    assert (rec["name"], rec["tools"], rec["pictures"], rec["thinking"], rec["context"]) == (
        "Scripted", "yes", "yes", "yes", 272_000)
    assert rec["thinking_detail"] == {"reasons": True, "param": "reasoning_effort", "off": False}
    gone = await abilities.check(tmp_path, {**values, "LLM_MODEL": "retired"})
    assert gone["error"] == "not_found"
    # The one set for the chat alone is measured as itself.
    await abilities.start_check(tmp_path, {**values, "LLM_DM_MODEL": "gpt-6.2-sol"}, model.url, "gpt-6.2-sol")
    assert abilities.measured(drafting.page_client(tmp_path, values).runtime, model.url, "gpt-6.2-sol")["name"] == "GPT-6.2 Sol"


@pytest.mark.parametrize("ended, kind", [(chatgpt.SignedOut(), "signed_out"), (chatgpt.Refused(chatgpt.REGION), "region"),
                                         (chatgpt.Refused(chatgpt.NOT_ALLOWED), "plan_off"), (chatgpt.Unreachable("x"), "unreachable")])
async def test_a_check_that_could_not_read_the_list_says_why_in_words_the_page_has(model, tmp_path, monkeypatch, ended, kind):
    def refuse(home):
        raise ended
    monkeypatch.setattr(chatgpt, "models", refuse)
    rec = await abilities.check(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": chatgpt.KEY, "LLM_MODEL": MODEL})
    assert rec["error"] == kind and kind in i18n.words("setup_model", "en")["fixes"]


def test_the_allowance_goes_to_what_the_person_asked_for(app, turn, model, tmp_path):
    (tmp_path / "tides.txt").write_text("High at six.", encoding="utf-8")
    granted(app, tmp_path)
    done = turn("When is high tide?", call("read_file", path=str(tmp_path / "tides.txt")), say("At six."))
    assert done.reply == "At six."
    # One request a round, and none beside them: not at the start, not to review a file read, not for the next message.
    turn("Thanks", say("Any time.", "When is low tide?"))
    assert app.post("/api/chat/suggest", {"chat": "main"}).json() == {"text": "When is low tide?"}
    assert [r["purpose"] for r in model.requests if r["purpose"] != "models"] == ["reply", "reply", "reply"]


def test_a_plan_has_no_price_and_its_own_address():
    assert chat_completions_url(chatgpt.URL + "/") == chatgpt.URL
    assert modelcatalog.entry(chatgpt.URL, "gpt-6-luna") == modelcatalog.entry(chatgpt.API, "gpt-6-luna")
    assert modelcatalog.price(chatgpt.URL, "gpt-6-luna") is None
    assert "price" not in modelcatalog.facts(chatgpt.URL, "gpt-6-luna")


def test_the_token_goes_to_the_plans_address_alone(model):
    # The word that stands for the plan is only a word at another address.
    async def ask():
        return await transport.completions(chatgpt.API + "/chat/completions", chatgpt.KEY).create(model=MODEL, messages=ASKED)
    model.script(say("Hi."))
    asyncio.run(ask())
    assert model.requests[-1]["key"] == chatgpt.KEY != KEY


def test_the_stand_in_refuses_what_the_pages_say_is_refused():
    fine = {"model": MODEL, "input": [{"role": "user", "content": "hi"}], "store": False, "stream": True}
    assert plan.refusal(fine) is None
    for field in plan.REFUSED_FIELDS:
        assert plan.refusal({**fine, field: 1})["error"]["param"] == field
    for broken in ({"store": True}, {"stream": False}, {"input": "hi"}, {"tools": [{"type": "function", "name": "x"}]},
                   {"input": [{"type": "message", "role": "system", "content": "s"}]}, {"max_tokens": 5},
                   {"input": [{"type": "function_call", "call_id": "c", "name": "n", "arguments": "{}"}]},
                   {"input": [{"type": "reasoning", "summary": []}]}):
        assert plan.refusal({**fine, **broken}), json.dumps(broken)
