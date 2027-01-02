"""Anthropic's Messages API behind the chat completions client's own `create()`, as responses.py puts the Responses API
there: a request's messages, pictures, documents and tools said as content blocks, and the events that come back as the
chunks of a chat completion, so llmstream.py and everything after it reads one shape. Used where dialects.wire says
MESSAGES: api.anthropic.com, and the Anthropic-compatible endpoints other services publish. The protocol as dsh's
llm-pi-ai speaks it (anthropic-messages, MIT) and as platform.claude.com/docs/en/api/messages and /build-with-claude/
streaming state it, read 2027-01-01."""
from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import httpx2

from mibo.model import context, dialects, llmstream, modelcatalog

if TYPE_CHECKING:
    import openai

logger = logging.getLogger("agent")

#: The API version every request names (platform.claude.com/docs/en/api/versioning).
VERSION = "2023-06-01"
#: The least thinking budget the API takes (build-with-claude/extended-thinking).
_LEAST_BUDGET = 1024
#: An answer's thinking blocks, kept on its message as they came: a tool round sends them back unchanged
#: (platform.claude.com/docs/en/build-with-claude/preserved-thinking). LiteLLM's name for them.
THOUGHT = "thinking_blocks"
#: The answer's room where the request names none and the catalogue lists no output for the model: the claude-api
#: skill's default for a streamed request ("default to ~64000"), which every request here is.
_ROOM = 64000
#: How a stop reason reads as a chat completion's finish reason (platform.claude.com/docs/en/api/handling-stop-reasons).
_FINISH = {"end_turn": "stop", "stop_sequence": "stop", "pause_turn": "stop", "tool_use": "tool_calls",
           "max_tokens": "length", "model_context_window_exceeded": "length", "refusal": "content_filter"}
#: The HTTP status each error type stands for, for one sent inside the stream (platform.claude.com/docs/en/api/errors).
_STATUS = {"invalid_request_error": 400, "authentication_error": 401, "billing_error": 402, "permission_error": 403,
           "not_found_error": 404, "request_too_large": 413, "rate_limit_error": 429, "api_error": 500,
           "timeout_error": 504, "overloaded_error": 529}
#: The fields a refusal names as Messages spells them -> as the request was made (endpoints.adapt_rejected_payload).
_SPELLED = {"output_config.effort": "reasoning_effort", "output_config.format": "response_format",
            "stop_sequences": "stop"}
#: A 400 whose thinking blocks were made before something earlier in the conversation changed: "leave out the oldest, the
#: newest, or all of them" (platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks).
_UNBOUND = "bound to a different conversation"


class Chunk(dict):
    """One chunk, or a whole body, as the SDK's own objects give theirs."""

    def to_dict(self) -> dict:
        return self


def _source(url: str) -> dict:
    if not url.startswith("data:"):
        return {"type": "url", "url": url}
    head, _, data = url.partition(",")
    return {"type": "base64", "media_type": head[5:].split(";")[0], "data": data}


def _blocks(content) -> list[dict]:
    """Content as Messages blocks, each with its cache mark: words, pictures, and files (a PDF as a document). Words that are
    only white space are left out ("text content blocks must contain non-whitespace text")."""
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])
    blocks = []
    for part in parts:
        if part.get("type") == "image_url":
            block = {"type": "image", "source": _source(part["image_url"]["url"])}
        elif part.get("type") == "file":
            given = part["file"]
            block = {"type": "document", "source": _source(given["file_data"]),
                     **({"title": given["filename"]} if given.get("filename") else {})}
        elif str(part.get("text") or "").strip():
            block = {"type": "text", "text": part["text"]}
        else:
            continue
        blocks.append({**block, **({"cache_control": part["cache_control"]} if part.get("cache_control") else {})})
    return blocks


def _said(message: dict) -> list[dict]:
    """An earlier answer: its thinking blocks as they came, then its words and its calls as the turn has them."""
    calls = [{"type": "tool_use", "id": call["id"], "name": call["function"]["name"],
              "input": json.loads(call["function"]["arguments"] or "{}")
              if isinstance(call["function"]["arguments"], str) else call["function"]["arguments"]}
             for call in message.get("tool_calls") or []]
    return [*(message.get(THOUGHT) or []), *_blocks(message.get("content")), *calls]


def _result(message: dict) -> dict:
    """A tool's result, its cache mark on the result itself."""
    blocks = _blocks(message.get("content"))
    marks = [block.pop("cache_control") for block in blocks if "cache_control" in block]
    return {"type": "tool_result", "tool_use_id": message["tool_call_id"], **({"content": blocks} if blocks else {}),
            **({"cache_control": marks[-1]} if marks else {})}


def _turns(messages: list[dict], inline: bool) -> tuple[list[dict], list[dict]]:
    """(the system prompt's blocks, the conversation): the leading system messages make the system prompt; a later one stays
    where it stands where the model takes it ("must follow a user message, and must be either the last entry in messages
    or be followed by an assistant turn"), else joins the person's side; messages of one side in a row are one."""
    lead = next((n for n, m in enumerate(messages) if m["role"] != "system"), len(messages))
    system = [block for m in messages[:lead] for block in _blocks(m["content"])]
    rest = messages[lead:]
    out: list[dict] = []

    def add(role: str, blocks: list[dict]) -> None:
        if not blocks:
            return
        if out and out[-1]["role"] == role != "system":
            out[-1]["content"] += blocks
        else:
            out.append({"role": role, "content": blocks})

    for n, message in enumerate(rest):
        role = message["role"]
        after = rest[n + 1]["role"] if n + 1 < len(rest) else None
        if role == "assistant":
            add("assistant", _said(message))
        elif role == "tool":
            add("user", [_result(message)])
        elif role == "system" and inline and out and out[-1]["role"] == "user" and after in (None, "assistant"):
            add("system", _blocks(message["content"]))
        else:
            add("user", _blocks(message["content"]))
    return system, out


def _choice(choice) -> dict:
    if isinstance(choice, dict):
        return {"type": "tool", "name": choice["function"]["name"]}
    return {"type": {"required": "any"}.get(choice, choice)}


def request(payload: dict, url: str, shown: bool) -> dict:
    """The Messages request of a chat completion's `payload`: only the fields named here have a place in it. Sampling
    fields are left out: current models refuse them (thinking/reference/configuration, "Removed - 400"). `shown` asks
    for the thinking summarized, for a reply that is read as it comes."""
    model = payload["model"]
    line = modelcatalog.entry(url, model) or modelcatalog.named(model) or {}
    system, messages = _turns(payload["messages"], dialects.inline_system(url, model))
    sent = {"model": model, "max_tokens": payload.get("max_tokens") or payload.get("max_completion_tokens")
            or int(line.get("output") or _ROOM), "stream": True, "messages": messages}
    if system:
        sent["system"] = system
    if payload.get("stop"):
        sent["stop_sequences"] = [payload["stop"]] if isinstance(payload["stop"], str) else list(payload["stop"])
    if payload.get("tools"):
        sent["tools"] = [{"name": tool["function"]["name"], "description": tool["function"].get("description") or "",
                          "input_schema": tool["function"].get("parameters") or {"type": "object", "properties": {}}}
                         for tool in payload["tools"]]
        sent["tool_choice"] = _choice(payload.get("tool_choice") or "auto")
        if payload.get("parallel_tool_calls") is False:
            sent["tool_choice"]["disable_parallel_tool_use"] = True
    thinking = dict(payload["thinking"]) if isinstance(payload.get("thinking"), dict) else (
        # A model that always thinks runs adaptive with the field left out, with its thinking shown only when asked.
        {"type": "adaptive"} if shown and dialects.always_thinks(model, url) else None)
    if thinking is not None:
        row = dialects.host(url)
        # The display Anthropic's own API takes; "omitted" is its default on current models.
        if shown and thinking.get("type") != "disabled" and row is not None and row.name == dialects.ANTHROPIC:
            thinking["display"] = "summarized"
        # A budget "must be at least 1,024 tokens and less than max_tokens, so that the answer has room"
        # (build-with-claude/extended-thinking, read 2027-01-02): a max_tokens lowered to fit the window lowers it.
        if "budget_tokens" in thinking:
            thinking["budget_tokens"] = max(_LEAST_BUDGET, min(thinking["budget_tokens"],
                                                               sent["max_tokens"] - context.LEAST_ANSWER))
        sent["thinking"] = thinking
    config = {}
    if payload.get("reasoning_effort"):
        config["effort"] = payload["reasoning_effort"]
    asked = payload.get("response_format") or {}
    if asked.get("type") == "json_schema":
        config["format"] = {"type": "json_schema", "schema": asked["json_schema"]["schema"]}
    if config:
        sent["output_config"] = config
    return sent


def _unthought(sent: dict) -> dict:
    return {**sent, "messages": [
        {**m, "content": [b for b in m["content"] if b["type"] not in ("thinking", "redacted_thinking")]}
        if m["role"] == "assistant" else m for m in sent["messages"]]}


def _usage(told: dict) -> dict:
    """Anthropic's counts as a chat completion's: its input_tokens leave out what was read from the cache and written to it
    (build-with-claude/prompt-caching, "Tracking cache performance")."""
    fresh, read, written, out = (int(told.get(k) or 0) for k in (
        "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
    asked = fresh + read + written
    return {"prompt_tokens": asked, "completion_tokens": out, "total_tokens": asked + out,
            "prompt_tokens_details": {"cached_tokens": read, "cache_write_tokens": written}}


class Answer:
    """The events of one answer as the chunks of a chat completion, closed as the SDK's stream is."""

    def __init__(self, stream) -> None:
        self._stream = stream
        # An Anthropic-compatible endpoint may leave the content type out of a stream that is one.
        self.response = httpx2.Response(200, headers={"content-type": "text/event-stream"},
                                        request=stream.response.request)

    async def close(self) -> None:
        await self._stream.close()

    async def __aiter__(self) -> AsyncIterator[Chunk]:
        import openai  # noqa: PLC0415 heavy

        head: dict = {"object": "chat.completion.chunk"}
        told: dict = {}
        # Blocks by their index: the calls' numbers, the arguments that came in pieces, the thinking blocks as they grow.
        calls: dict[int, int] = {}
        started: dict[int, dict] = {}
        pieced: set[int] = set()
        thought: list[dict] = []
        reasoned = False
        stop = None

        def delta(finish: str | None = None, **said) -> Chunk:
            return Chunk({**head, "choices": [{"index": 0, "delta": said, "finish_reason": finish}]})

        try:
            async for event in self._stream:
                kind, at = event.get("type"), event.get("index")
                if kind == "message_start":
                    head.update({key: event["message"].get(key) for key in ("id", "model")})
                    told.update(event["message"].get("usage") or {})
                    yield delta(role="assistant", content="")
                elif kind == "content_block_start":
                    block = started[at] = dict(event["content_block"])
                    if block["type"] == "tool_use":
                        calls[at] = len(calls)
                        yield delta(tool_calls=[{"index": calls[at], "id": block["id"], "type": "function",
                                                 "function": {"name": block["name"], "arguments": ""}}])
                    elif block["type"] in ("thinking", "redacted_thinking"):
                        thought.append(block)
                    elif block["type"] == "text" and block.get("text"):
                        yield delta(content=block["text"])
                elif kind == "content_block_delta":
                    piece, block = event["delta"], started[at]
                    if piece["type"] == "text_delta":
                        yield delta(content=piece["text"])
                    elif piece["type"] == "thinking_delta":
                        block["thinking"] = block.get("thinking", "") + piece["thinking"]
                        if piece["thinking"]:
                            # Two blocks' summaries read as two paragraphs.
                            yield delta(reasoning_content=("\n\n" if reasoned and block["thinking"] == piece["thinking"]
                                                           else "") + piece["thinking"])
                            reasoned = True
                    elif piece["type"] == "signature_delta":
                        block["signature"] = block.get("signature", "") + piece["signature"]
                    elif piece["type"] == "input_json_delta" and piece["partial_json"]:
                        pieced.add(at)
                        yield delta(tool_calls=[{"index": calls[at], "function": {"arguments": piece["partial_json"]}}])
                elif kind == "content_block_stop" and at in calls and at not in pieced:
                    # A call with no arguments, or one an endpoint sent whole with its start.
                    yield delta(tool_calls=[{"index": calls[at], "function": {
                        "arguments": json.dumps(started[at].get("input") or {})}}])
                elif kind == "message_delta":
                    stop = (event.get("delta") or {}).get("stop_reason") or stop
                    # "The token counts shown in the usage field of the message_delta event are cumulative."
                    told.update({key: value for key, value in (event.get("usage") or {}).items() if value is not None})
                elif kind == "message_stop":
                    yield delta(_FINISH.get(stop, "tool_calls" if calls else "stop"), **({THOUGHT: thought} if thought else {}))
                    yield Chunk({**head, "choices": [], "usage": _usage(told)})
                    return
        except openai.APIError as error:
            # An error event ("overloaded_error", which "would normally correspond to an HTTP 529") as the failure a
            # chat completion's stream sends.
            if isinstance(error, openai.APIConnectionError) or not isinstance(error.body, dict):
                raise
            logger.warning("[Agent] the Messages answer failed: %s", error.body.get("type"))
            raise openai.APIError(error.message, self.response.request, body={
                "code": _STATUS.get(str(error.body.get("type")), 502), "message": error.message}) from None
        raise openai.APIConnectionError(message="the answer ended before it was complete", request=self.response.request)


def _respelled(error: openai.APIStatusError) -> openai.APIStatusError:
    """`error` with the fields it names by the names the request was made with."""
    said = error.response.text
    for theirs, ours in _SPELLED.items():
        said = said.replace(theirs, ours)
    if said == error.response.text:
        return error
    try:
        body = json.loads(said)
    except ValueError:
        body = said
    kept = {name: value for name, value in error.response.headers.items() if name in ("retry-after", "request-id")}
    return type(error)(error.message, body=body.get("error", body) if isinstance(body, dict) else body,
                       response=httpx2.Response(error.status_code, content=said, headers=kept, request=error.request))


class Completions:
    """`client.chat.completions` for an endpoint spoken to in Messages: the same `create()`."""

    def __init__(self, client: openai.AsyncOpenAI, url: str) -> None:
        self._client, self._url = client, url

    async def create(self, *, timeout: float, stream: bool = False, extra_body: dict | None = None, **payload):
        import openai  # noqa: PLC0415 heavy

        if not stream:
            whole = {**payload, "extra_body": extra_body, "stream": True}
            return Chunk(await llmstream.completion(self, whole, timeout, lambda *_: None))
        # A reply read as it comes asks for its usage at the end (llmstream.ASK); a whole answer is read by nobody meanwhile.
        sent = request({**(extra_body or {}), **payload}, self._url, "stream_options" in payload)
        try:
            return Answer(await self._sent(sent, timeout))
        except openai.BadRequestError as error:
            if _UNBOUND not in error.response.text:
                raise
            logger.info("[Agent] thinking blocks of an earlier round no longer fit the conversation; asked without them")
            return Answer(await self._sent(_unthought(sent), timeout))

    async def _sent(self, sent: dict, timeout: float):
        import openai  # noqa: PLC0415 heavy

        try:
            return await self._client.post("/messages", cast_to=object, body=sent, stream=True,
                                           stream_cls=openai.AsyncStream[object], options={"timeout": timeout})
        except openai.APIStatusError as error:
            raise _respelled(error) from None
