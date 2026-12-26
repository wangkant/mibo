"""A refusal is read for what it is about, and what it says is learned no wider than that: a model that writes less than
was asked for is asked for what it writes from then on, an account that pays for less gets this one answer shorter, a
picture the service cannot take leaves the model its eyes, and an error sent inside a 200 teaches nothing. The refusals
are worded as the services word them (OpenAI, Anthropic, DeepSeek, Alibaba DashScope, Groq, OpenRouter), from their
documentation and the reports of their users."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
from pathlib import Path

import pytest
from harness.app import KEY, App, quiet_start
from harness.folders import Profile
from harness.model import MODEL, call, error_in_200, fail, say
from harness.page import measured
from harness.turn import run_turn
from PIL import Image

from mibo.model import context, drafting
from mibo.model.endpoints import chat_completions_url

# What a request asks of the answer with the window set below.
ASKED = context.budget(131_072).answer


@pytest.fixture
def wide(model, monkeypatch):
    """The app with the window its person set, of a model nobody lists."""
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", CONTEXT_WINDOW="131072").open()
    yield served
    served.close()


def _refused(message: str, status: int = 400) -> dict:
    return fail(status, {"error": {"message": message, "type": "invalid_request_error"}})


def _room(done) -> list[int]:
    return [body["max_tokens"] for body in done.asked()]


@pytest.mark.parametrize("message", [
    f"max_tokens is too large: {ASKED}. This model supports at most 8192 completion tokens, whereas you provided {ASKED}.",
    f"max_tokens: {ASKED} > 8192, which is the maximum allowed number of output tokens for claude-3-5-sonnet-20241022",
    "Invalid max_tokens value, the valid range of max_tokens is [1, 8192]",
    "<400> InternalError.Algo.InvalidParameter: Range of max_tokens should be [1, 8192]",
    "`max_tokens` must be less than or equal to `8192`, the maximum value for `max_tokens` is less than the "
    "`context_window` for this model",
], ids=["OpenAI", "Anthropic", "DeepSeek", "DashScope", "Groq"])
def test_a_model_that_writes_less_than_was_asked_for_is_asked_for_what_it_writes_from_then_on(wide, message):
    first = run_turn(wide, "hello", _refused(message), say("Hi."))
    assert (first.status, first.reply, _room(first)) == (200, "Hi.", [ASKED, 8192])
    assert _room(run_turn(wide, "and now?", say("Still here."))) == [8192]


def test_a_refusal_that_names_no_length_changes_nothing_of_what_is_asked_for(wide):
    run_turn(wide, "hi", say("Hi."))
    unnamed = fail(400, {"error": {"code": 1210, "message": "max_tokens: invalid parameter (400)"}})
    refused = run_turn(wide, "hello", unnamed, unnamed)
    assert refused.status == 502 and _room(refused) == [ASKED, ASKED]
    assert _room(run_turn(wide, "and now?", say("Still here."))) == [ASKED]


def test_a_limit_on_answers_sent_whole_is_not_taken_for_the_models(model, tmp_path):
    # Fireworks, of a request that does not stream; the chat's replies do.
    caller = drafting.page_client(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL})
    url = chat_completions_url(model.url)
    model.script(_refused("Requests with max_tokens > 4096 must have stream=true"), say("Hi."))
    payload = {"model": MODEL, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 9000}
    asyncio.run(caller.post(url, KEY, payload, timeout=10))
    assert [r["body"]["max_tokens"] for r in model.asked()] == [9000, 4096] and context.known_output(caller, url, MODEL) == 0


def test_an_account_that_pays_for_a_shorter_answer_gets_one(wide):
    spent = _refused(f"This request requires more credits, or fewer max_tokens. You requested up to {ASKED} tokens, but "
                     "can only afford 5210. To increase, visit https://openrouter.ai/settings/credits", 402)
    done = run_turn(wide, "hello", spent, say("Hi."))
    assert (done.reply, _room(done)) == ("Hi.", [ASKED, 5210])
    # What is left says nothing of the model.
    assert _room(run_turn(wide, "and now?", say("Still here."))) == [ASKED]
    # Too little for an answer is no balance.
    out = run_turn(wide, "again", fail(402, {"error": {"message": "You requested up to 16384 tokens, but can only afford 12."}}))
    assert out.status == 400 and len(out.asked()) == 1


def _picture(shade: int) -> list[dict]:
    out = io.BytesIO()
    Image.linear_gradient("L").point(lambda v: (v + shade) % 256).save(out, "PNG")
    return [{"kind": "picture", "data": base64.b64encode(out.getvalue()).decode()}]


def _shown(body: dict) -> int:
    return sum(isinstance(m["content"], list) and any(p["type"] == "image_url" for p in m["content"])
               for m in body["messages"])


@pytest.mark.parametrize("message", [
    "messages.1.content.1.image.source.base64: image exceeds 5 MB maximum: 6821340 bytes > 5242880 bytes",
    "messages.1.content.1.image.source.base64.data: At least one of the image dimensions exceed max allowed size: 8000 pixels",
    "Could not process image",
    "You uploaded an unsupported image. Please make sure your image is valid.",
    "<400> InternalError.Algo.InvalidParameter: The image length and width do not meet the model restrictions.",
], ids=["too heavy", "too large", "unreadable", "not valid", "too small"])
def test_a_picture_the_service_cannot_take_leaves_the_model_its_eyes(app, message):
    done = run_turn(app, "What is this?", _refused(message), say("I could not open that one."), attachments=_picture(1))
    first, again = done.asked()
    assert done.reply == "I could not open that one." and (_shown(first), _shown(again)) == (1, 0)
    # The model is told of this picture, not that it takes none, and is shown the next one.
    said = str(again["messages"][-1]["content"])
    assert "refused it" in said and "takes no pictures" not in said
    (body,) = run_turn(app, "And this?", say("A grey slope."), attachments=_picture(2)).asked()
    assert _shown(body) == 1


def _addresses(body: dict) -> list[str]:
    return [p["image_url"]["url"] for m in body["messages"] if isinstance(m["content"], list) for p in m["content"]
            if p["type"] == "image_url"]


@pytest.fixture
def read(app, tmp_path, monkeypatch):
    """read(name): the call that reads one of three pictures on the person's Desktop, for a model that takes pictures."""
    measured(app, pictures="yes")
    Profile(tmp_path / "profile", monkeypatch)
    folder = tmp_path / "profile" / "Desktop"
    for name, shade in (("one", 30), ("two", 60), ("three", 90)):
        (folder / f"{name}.png").write_bytes(base64.b64decode(_picture(shade)[0]["data"]))
    return lambda name: call("read_file", path=f"{name}.png", folder=str(folder))


def test_a_picture_refused_in_the_middle_of_a_task_costs_the_task_no_other(app, read):
    too_heavy = _refused("messages.5.content.1.image.source.base64: image exceeds 5 MB maximum: 6821340 bytes > 5242880 bytes")
    done = run_turn(app, "Compare them", read("one"), read("two"), too_heavy, read("three"), say("Compared."))
    before, one, both, again, last = done.asked()
    first, second = _addresses(both)
    assert _addresses(before) == [] and _addresses(one) == _addresses(again) == [first]
    # The ones before it stay, and the next one is shown.
    assert _addresses(last)[0] == first and len(_addresses(last)) == 2 and second not in _addresses(last)
    assert str(again["messages"]).count("refused it") == str(last["messages"]).count("refused it") == 1


def test_where_a_service_takes_only_so_many_pictures_the_newest_are_kept(app, read):
    too_many = _refused("At most 1 image(s) may be provided in one request.")
    done = run_turn(app, "Compare them", read("one"), read("two"), too_many, say("Compared."))
    _, _, both, again = done.asked()
    assert _addresses(again) == _addresses(both)[1:] and "no longer shown to you" in str(again["messages"])


def test_a_model_that_takes_no_pictures_is_sent_none_from_then_on(app):
    done = run_turn(app, "What is this?", _refused("unknown variant `image_url`, expected `text`"),
                    say("I take no pictures."), attachments=_picture(3))
    assert "takes no pictures" in str(done.asked()[1]["messages"][-1]["content"])
    (body,) = run_turn(app, "And this?", say("Nor this one."), attachments=_picture(4)).asked()
    assert _shown(body) == 0


def test_an_error_sent_inside_a_200_teaches_nothing_and_ends_no_problem(model, tmp_path):
    caller = drafting.page_client(tmp_path, {"LLM_BASE_URL": model.url, "LLM_API_KEY": KEY, "LLM_MODEL": MODEL})
    url = chat_completions_url(model.url)
    caller.unreachable = True
    model.script(error_in_200())
    payload = {"model": MODEL, "messages": [{"role": "user", "content": "hi"}], "thinking": {"type": "disabled"}}
    asyncio.run(caller.post(url, KEY, payload, timeout=10))
    assert ("thinking", url, MODEL) not in caller.quirks and caller.unreachable


def test_a_call_whose_arguments_are_no_json_goes_back_as_one_a_service_can_read(app):
    # LiteLLM reads every past call's arguments for Anthropic (parse_tool_call_arguments_object) and refuses the request
    # it cannot; other hosts fill a template with them.
    broken = {"calls": [{"name": "update_plan", "arguments": '{"steps": [{"step": "pick a "beach"", "status"'}]}
    whole = call("update_plan", steps=[{"step": "pick a beach", "status": "in_progress"}])
    done = run_turn(app, "Plan the weekend", broken, {"calls": [{"name": "update_plan", "arguments": '"steps"'}]}, whole,
                    say("Planned."))
    assert done.reply == "Planned."
    sent = [json.loads(one["arguments"]) for one in done.calls()]
    assert all(isinstance(args, dict) for args in sent)
    # What it wrote is in it, for the model to mend, and the error says what was wrong with it.
    assert 'pick a "beach"' in str(sent[0]) and "steps" in str(sent[1])
    assert [done.result_of(one["id"]).startswith("Error: invalid arguments") for one in done.calls()] == [True, True, False]


def test_a_task_goes_on_in_writing_after_a_call_that_was_no_json(app):
    broken = {"calls": [{"name": "update_plan", "arguments": '{"steps": ['}]}
    no_tools = _refused("this model does not support tools")
    plan = say('<tool_call>{"name": "update_plan", "arguments": {"steps": [{"step": "pick a beach", '
               '"status": "in_progress"}]}}</tool_call>')
    done = run_turn(app, "Plan the weekend", broken, no_tools, no_tools, plan, say("Planned."))
    assert done.reply == "Planned." and [step["tool"] for step in done.trace] == ["plan"]
