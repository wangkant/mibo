"""What a service refused before: a request still goes out, and every new client reads it from the model's record."""

from __future__ import annotations

import asyncio
import json

from harness.model import say

from mibo.model import abilities, dialects, drafting
from mibo.model.endpoints import adapt_rejected_payload
from mibo.model.llm import purpose

NAME = "m"


def _client(model, tmp_path):
    return drafting.client(model.url, "k", NAME, drafting.PageTally(tmp_path / "usage.json"), tmp_path)


def test_a_request_with_no_reasoning_field_carries_no_off_switch():
    assert not dialects.reasoning_off(None)
    assert dialects.reasoning_off(dialects.GATEWAY_OFF)
    plain = {"model": NAME, "messages": []}
    assert adapt_rejected_payload(plain, "Unrecognized request argument supplied: reasoning") != "reasoning_switch"
    assert plain == {"model": NAME, "messages": []}


def test_a_plain_request_goes_out_after_the_service_refused_the_reasoning_switch(model, tmp_path):
    caller = _client(model, tmp_path)
    url, _ = caller.endpoint_for(NAME)
    caller.remember_refusal(url, NAME, "reasoning_switch")
    model.script(say("Hello."))

    async def run():
        with purpose("other"):
            return await caller.ask("You help.", [{"role": "user", "content": "Hi."}], NAME)
    assert asyncio.run(run()) == "Hello."
    assert len(model.asked()) == 1 and not caller.unreachable


def test_each_new_client_reads_the_refusals_the_record_keeps(model, tmp_path):
    first = _client(model, tmp_path)
    url, _ = first.endpoint_for(NAME)
    record = {"url": url, "model": NAME, "at": 0, "tools": "yes", "pictures": "no", "json": "yes", "thinking": "no",
              "context": 0, "quirks": [["temperature", True]]}
    (tmp_path / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(url, NAME): record}}),
                                           encoding="utf-8")
    del first
    # A client made for one call and freed: the next one's quirks may sit at the same address.
    for _ in range(20):
        caller = _client(model, tmp_path)
        abilities.seed(caller)
        assert caller.quirks[("temperature", url, NAME)] is True
        del caller
