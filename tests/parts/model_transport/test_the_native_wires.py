"""The wires a host is spoken to in beside chat completions (dialects.wire): Anthropic's Messages API (mibo/model/messages.py)
for a Claude key and the Anthropic-compatible endpoints other services publish, and OpenAI's Responses API
(mibo/model/responses.py) for an OpenAI key, against a stand-in that answers with the streams recorded in
tests/data/native_wires.json: what a request becomes, what comes back, and what goes back on the next round."""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from mibo.config import setup_wizard
from mibo.model import chatgpt, context, dialects, llmstream, messages, responses, transport, usage

RECORDED = json.loads((Path(__file__).resolve().parents[2] / "data" / "native_wires.json").read_text(encoding="utf-8"))
KEY = "sk-test-native"
TOOL = {"type": "function", "function": {"name": "read_file", "description": "Reads a file.", "parameters": {
    "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}
ASKED = [{"role": "system", "content": "You read files."}, {"role": "user", "content": "What does a.txt say?"}]


class StandIn:
    """A service on 127.0.0.1 that records each request and answers the next of its queue: a list of events as a stream,
    or (status, body)."""

    def __init__(self) -> None:
        self.asked: list[dict] = []
        self.queue: list = []
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                stand_in.asked.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                                       "body": body})
                answer = stand_in.queue.pop(0)
                if isinstance(answer, tuple):
                    status, said = answer
                    raw = json.dumps(said).encode()
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                else:
                    raw = b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in answer)
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture(scope="module")
def stand_in():
    served = StandIn()
    yield served
    served.server.shutdown()
    served.server.server_close()


@pytest.fixture
def claude(stand_in, monkeypatch):
    """The stand-in as api.anthropic.com: its chat URL, as endpoints gives it."""
    monkeypatch.setitem(dialects.HOSTS, stand_in.address, dialects.ANTHROPIC)
    stand_in.asked.clear()
    return f"http://{stand_in.address}/v1/chat/completions"


@pytest.fixture
def openai_key(stand_in, monkeypatch):
    monkeypatch.setitem(dialects.HOSTS, stand_in.address, "openai")
    stand_in.asked.clear()
    return f"http://{stand_in.address}/v1/chat/completions"


def create(url: str, **payload) -> dict:
    async def ask():
        return await transport.completions(url, KEY).create(timeout=10, **payload)
    return asyncio.run(ask()).to_dict()


def heard_reply(url: str, payload: dict) -> tuple[dict, list]:
    heard: list = []

    async def ask():
        return await llmstream.completion(transport.completions(url, KEY), {**payload, **llmstream.ASK}, 10,
                                          lambda *said: heard.append(said))
    return asyncio.run(ask()), heard


def test_each_address_is_spoken_to_in_the_wire_its_host_takes():
    assert dialects.wire("https://api.anthropic.com/v1/chat/completions") == dialects.MESSAGES
    assert dialects.wire("https://api.deepseek.com/anthropic/v1/chat/completions") == dialects.MESSAGES
    assert dialects.wire("https://api.minimax.io/anthropic/v1/chat/completions") == dialects.MESSAGES
    assert dialects.wire("https://api.openai.com/v1/chat/completions") == dialects.RESPONSES
    assert dialects.wire(chatgpt.URL) == dialects.RESPONSES
    for url in ("https://api.deepseek.com/chat/completions", "https://openrouter.ai/api/v1/chat/completions",
                "https://relay.example/anthropics/v1/chat/completions"):
        assert dialects.wire(url) == "", url


def test_a_claude_request_is_said_in_messages_with_its_cache_marks_and_its_key_as_anthropic_asks(stand_in, claude):
    stand_in.queue.append(RECORDED["messages"]["said"])
    payload = {"model": "claude-opus-5-6", "max_tokens": 2000, "messages": ASKED, "tools": [TOOL],
               "tool_choice": "required", "parallel_tool_calls": False, "temperature": 0.3, "reasoning_effort": "high",
               "thinking": {"type": "adaptive"}, "stop": "END"}
    dialects.prepare(payload, claude, None)
    create(claude, **dialects.cached(payload, claude))
    (asked,) = stand_in.asked
    assert asked["path"] == "/v1/messages"
    assert asked["headers"]["x-api-key"] == KEY and asked["headers"]["anthropic-version"] == messages.VERSION
    assert "authorization" not in asked["headers"]
    sent = asked["body"]
    assert sent["system"] == [{"type": "text", "text": "You read files.", "cache_control": dialects.MARK}]
    assert sent["messages"] == [{"role": "user", "content": [{"type": "text", "text": "What does a.txt say?"}]}]
    assert sent["tools"] == [{"name": "read_file", "description": "Reads a file.",
                              "input_schema": TOOL["function"]["parameters"]}]
    # Forced calls are refused by current Claude models (modelprofiles.json), so a required one is asked as auto.
    assert sent["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    # Asked by nobody who watches: the thinking as it was switched on, with no summary.
    assert sent["thinking"] == {"type": "adaptive"} and sent["output_config"] == {"effort": "high"}
    assert (sent["max_tokens"], sent["stop_sequences"], sent["stream"]) == (2000, ["END"], True)
    assert "temperature" not in sent


def test_a_reply_is_heard_with_its_summarized_thinking_and_its_calls_come_whole(stand_in, claude):
    stand_in.queue.append(RECORDED["messages"]["thought_and_called"])
    body, heard = heard_reply(claude, {"model": "claude-opus-5-6", "max_tokens": 2000, "messages": ASKED, "tools": [TOOL]})
    sent = stand_in.asked[-1]["body"]
    # A model that always thinks is asked for its thinking summarized when the reply is read as it comes.
    assert sent["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert ("The file holds", "", False) in [(r.strip(), w, m) for r, w, m in heard]
    (choice,) = body["choices"]
    message = choice["message"]
    assert choice["finish_reason"] == "tool_calls"
    assert message["reasoning_content"] == "The file holds the answer."
    assert [c["function"] for c in message["tool_calls"]] == [
        {"name": "read_file", "arguments": '{"path": "a.txt"}'}, {"name": "list_files", "arguments": "{}"}]
    assert message[messages.THOUGHT] == [
        {"type": "thinking", "thinking": "The file holds the answer.", "signature": "EqQBCgIYAhIM1gbc"},
        {"type": "redacted_thinking", "data": "EmwKAhgBEgy3va"}]
    # Anthropic's input_tokens leave out the cache's reads and writes: the prompt is all three.
    told = body["usage"]
    assert (told["prompt_tokens"], told["completion_tokens"]) == (4240, 89)
    assert (usage.cached_tokens(told), usage.cache_write_tokens(told)) == (3000, 1200)


def test_the_calls_go_back_with_their_thinking_blocks_unchanged_and_the_last_result_marked(stand_in, claude):
    stand_in.queue += [RECORDED["messages"]["thought_and_called"], RECORDED["messages"]["said"]]
    answer = create(claude, model="claude-opus-5-6", max_tokens=2000, messages=ASKED, tools=[TOOL])["choices"][0]["message"]
    results = [{"role": "tool", "tool_call_id": call["id"], "content": "hello"} for call in answer["tool_calls"]]
    payload = {"model": "claude-opus-5-6", "max_tokens": 2000, "messages": [*ASKED, answer, *results], "tools": [TOOL]}
    dialects.prepare(payload, claude, None)
    body = create(claude, **dialects.cached(payload, claude))
    said, given = stand_in.asked[-1]["body"]["messages"][1:]
    assert said == {"role": "assistant", "content": [
        *answer[messages.THOUGHT], {"type": "text", "text": "I will read it."},
        {"type": "tool_use", "id": "toolu_01", "name": "read_file", "input": {"path": "a.txt"}},
        {"type": "tool_use", "id": "toolu_02", "name": "list_files", "input": {}}]}
    # Both results in one message of the person's side, the last marked as the cache's end.
    assert given == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_01", "content": [{"type": "text", "text": "hello"}]},
        {"type": "tool_result", "tool_use_id": "toolu_02", "content": [{"type": "text", "text": "hello"}],
         "cache_control": dialects.MARK}]}
    assert body["choices"][0]["message"]["content"] == "It says hello."


def test_thinking_blocks_a_changed_conversation_no_longer_holds_are_left_out_once(stand_in, claude):
    stand_in.queue += [(400, RECORDED["messages"]["unbound"]), RECORDED["messages"]["said"]]
    answer = {"role": "assistant", "content": "", messages.THOUGHT: [{"type": "thinking", "thinking": "", "signature": "x"}],
              "tool_calls": [{"id": "toolu_01", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]}
    turn = [*ASKED, answer, {"role": "tool", "tool_call_id": "toolu_01", "content": "hello"}]
    assert create(claude, model="claude-opus-5-6", max_tokens=100, messages=turn)["choices"][0]["message"]["content"]
    first, second = (asked["body"]["messages"][1]["content"] for asked in stand_in.asked)
    assert [b["type"] for b in first] == ["thinking", "tool_use"] and [b["type"] for b in second] == ["tool_use"]


def test_an_error_sent_in_the_stream_is_the_failure_it_stands_for(stand_in, claude):
    stand_in.queue.append(RECORDED["messages"]["overloaded"])
    body, _ = heard_reply(claude, {"model": "claude-opus-5-6", "max_tokens": 100, "messages": ASKED})
    assert body == {"error": {"code": 529, "message": "Overloaded"}}


def test_a_refusal_names_the_field_as_the_request_was_made(stand_in, claude):
    import openai

    stand_in.queue.append((400, {"type": "error", "error": {
        "type": "invalid_request_error", "message": "output_config.effort: Input should be 'low', 'medium' or 'high'"}}))
    with pytest.raises(openai.BadRequestError) as refused:
        create(claude, model="claude-opus-5-6", max_tokens=100, messages=ASKED, reasoning_effort="max")
    assert "reasoning_effort" in refused.value.response.text and refused.value.body["type"] == "invalid_request_error"


def test_pictures_files_and_a_later_system_note_are_said_as_blocks(stand_in, claude):
    note = {"role": "system", "content": "The person is away until noon."}
    shown = {"role": "user", "content": [
        {"type": "text", "text": "Read this."}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        {"type": "file", "file": {"filename": "a.pdf", "file_data": "data:application/pdf;base64,JVBERi0="}}]}
    stand_in.queue += [RECORDED["messages"]["said"]] * 2
    create(claude, model="claude-opus-5-6", max_tokens=100, messages=[*ASKED, shown, note])
    sent = stand_in.asked[-1]["body"]["messages"]
    assert sent[-2]["content"][2:] == [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}},
        {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "JVBERi0="},
         "title": "a.pdf"}]
    # Where the model takes one, a system note stays where it stands; Sonnet 5 takes none, and hears it on the person's side.
    assert sent[-1] == {"role": "system", "content": [{"type": "text", "text": note["content"]}]}
    create(claude, model="claude-sonnet-5", max_tokens=100, messages=[*ASKED, shown, note])
    sent = stand_in.asked[-1]["body"]["messages"]
    assert [m["role"] for m in sent] == ["user"] and sent[0]["content"][-1]["text"] == note["content"]


def test_an_anthropic_compatible_endpoint_keeps_its_thinking_blocks_whatever_its_host(stand_in):
    url = f"http://{stand_in.address}/anthropic/v1/chat/completions"
    stand_in.asked.clear()
    stand_in.queue.append(RECORDED["messages"]["said"])
    payload = {"model": "deepseek-flash", "max_tokens": 100, "messages": [
        *ASKED, {"role": "assistant", "content": "", messages.THOUGHT: [{"type": "thinking", "thinking": "a", "signature": "s"}],
                 responses.KEPT: [{"type": "reasoning"}]}]}
    dialects.prepare(payload, url, None)
    assert messages.THOUGHT in payload["messages"][-1] and responses.KEPT not in payload["messages"][-1]
    create(url, **payload)
    assert stand_in.asked[-1]["path"] == "/anthropic/v1/messages"


def test_an_openai_key_is_spoken_to_in_responses_and_its_sealed_reasoning_goes_back(stand_in, openai_key):
    stand_in.queue += [RECORDED["responses"]["reasoned_and_called"], RECORDED["responses"]["said"]]
    payload = {"model": "gpt-6-luna", "max_tokens": 900, "temperature": 0.4, "messages": ASKED, "tools": [TOOL],
               "reasoning_effort": "low"}
    dialects.prepare(payload, openai_key, None)
    body, heard = heard_reply(openai_key, payload)
    asked = stand_in.asked[-1]
    assert asked["path"] == "/v1/responses" and asked["headers"]["authorization"] == f"Bearer {KEY}"
    sent = asked["body"]
    # What the plan leaves out an API key's request carries, its tools as the API takes them.
    assert (sent["store"], sent["max_output_tokens"], sent["temperature"]) == (False, 900, 0.4)
    assert sent["include"] == ["reasoning.encrypted_content"]
    assert sent["reasoning"] == {"effort": "low", "summary": "auto"}
    assert sent["tools"] == [{"type": "function", "strict": False, **TOOL["function"]}]
    assert all(item["type"] != "additional_tools" for item in sent["input"])
    assert heard[-1][0] == "Read the file first."
    answer = body["choices"][0]["message"]
    assert answer["tool_calls"][0]["function"] == {"name": "read_file", "arguments": '{"path": "a.txt"}'}
    assert usage.cached_tokens(body["usage"]) == 512
    result = {"role": "tool", "tool_call_id": "call_01", "content": "hello"}
    payload = {"model": "gpt-6-luna", "messages": [*ASKED, answer, result], "tools": [TOOL]}
    dialects.prepare(payload, openai_key, None)
    assert create(openai_key, **payload)["choices"][0]["message"]["content"] == "It says hello."
    kept = [item for item in stand_in.asked[-1]["body"]["input"] if item["type"] in ("reasoning", "function_call")]
    assert kept[0]["encrypted_content"] == "gAAAAsealed" and kept[1]["call_id"] == "call_01"


def test_the_plan_is_still_asked_without_what_it_refuses():
    async def made():
        return transport.completions(chatgpt.URL, chatgpt.KEY)
    plan = asyncio.run(made())
    assert isinstance(plan, responses.Completions) and plan._plan
    sent = responses.request({"model": "gpt-6-luna", "messages": ASKED, "tools": [TOOL], "max_completion_tokens": 900,
                              "temperature": 0.4}, shown=False)
    assert not {"max_output_tokens", "temperature", "tools", "include"} & set(sent)
    assert sent["input"][0]["type"] == "additional_tools"


def test_a_key_is_tried_through_the_wire_its_host_takes(stand_in, claude):
    stand_in.queue.append(RECORDED["messages"]["said"])
    tried = setup_wizard.probe_key(f"http://{stand_in.address}/v1", KEY, "claude-haiku-5-5", timeout=10)
    assert tried.ok and stand_in.asked[-1]["path"] == "/v1/messages"


def test_an_openai_key_asked_for_a_token_or_two_is_given_the_least_room_the_api_takes(stand_in, openai_key):
    # The model check at start asks for one token; the Responses API refuses max_output_tokens below 16.
    stand_in.queue.append(RECORDED["responses"]["said"])
    create(openai_key, model="gpt-6-luna", max_tokens=1, messages=ASKED)
    assert stand_in.asked[-1]["body"]["max_output_tokens"] == 16


@pytest.mark.parametrize(("model", "switch"), [
    ("claude-haiku-4-5-20251001", {"type": "enabled", "budget_tokens": 4096}),
    ("claude-opus-4-5", {"type": "enabled", "budget_tokens": 4096}),
    ("claude-opus-4-6", {"type": "adaptive"}),
    ("claude-opus-5-6", {"type": "adaptive"})])
def test_a_claude_model_older_than_adaptive_thinking_thinks_to_a_budget(claude, model, switch):
    payload = {"model": model, "max_tokens": 8000, "messages": ASKED, "temperature": 0.3}
    dialects.switch_on(payload, claude, "high", 4096)
    assert messages.request(payload, claude, shown=False)["thinking"] == switch


def test_a_budget_stays_below_an_answer_lowered_to_fit_the_window(claude):
    # A long request's max_tokens is lowered to what the window leaves (context.Budget.fitted), under the budget asked.
    payload = {"model": "claude-opus-4-5", "max_tokens": 24_576, "messages": ASKED}
    dialects.switch_on(payload, claude, "max", 32_768)
    sent = messages.request(payload, claude, shown=False)
    assert sent["thinking"]["budget_tokens"] == 24_576 - context.LEAST_ANSWER < sent["max_tokens"]
