"""Anthropic's Messages API as the scripted model serves it (harness/model.py, a request to `/messages`): what the API reference
states of a request's shape (platform.claude.com/docs/en/api/messages, read 2027-01-01) refused as the service refuses it, the
request said as a chat completion for the scripts and the suite's looks, and a scripted answer streamed as the events of
build-with-claude/streaming."""
from __future__ import annotations

import itertools
import json

_ids = itertools.count(1)


def error(message: str) -> dict:
    return {"type": "error", "error": {"type": "invalid_request_error", "message": message}}


def refusal(body: dict) -> dict | None:
    """The 400 of a request the Messages API refuses for its shape, or None."""
    if not isinstance(body.get("max_tokens"), int):
        return error("max_tokens: Field required")
    if "temperature" in body and (body.get("thinking") or {}).get("type") not in (None, "disabled"):
        return error("temperature may only be set to 1 when thinking is enabled")
    messages = body.get("messages") or []
    for at, message in enumerate(messages):
        if message["role"] not in ("user", "assistant", "system"):
            return error(f"messages.{at}.role: Input should be 'user', 'assistant' or 'system'")
        if message["role"] == "system" and (not at or messages[at - 1]["role"] != "user" or (
                at + 1 < len(messages) and messages[at + 1]["role"] != "assistant")):
            return error(f"messages.{at}: a system message must follow a user message")
        for n, block in enumerate(message["content"]):
            if block["type"] == "text" and not block["text"].strip():
                return error(f"messages.{at}.content.{n}: text content blocks must contain non-whitespace text")
            if block["type"] == "thinking" and not block.get("signature"):
                return error(f"messages.{at}.content.{n}.thinking.signature: Field required")
        # "Each tool_use block must have a corresponding tool_result block in the next message."
        called = {b["id"] for b in message["content"] if b["type"] == "tool_use"}
        given = set() if at + 1 == len(messages) else {
            b["tool_use_id"] for b in messages[at + 1]["content"] if b["type"] == "tool_result"}
        if message["role"] == "assistant" and called and at + 1 < len(messages) and called - given:
            return error(f"messages.{at}: tool_use ids were found without tool_result blocks immediately after: "
                         f"{min(called - given)}")
    return None


def _words(blocks: list[dict]) -> str | list:
    parts = [{"type": "text", "text": b["text"]} if b["type"] == "text" else {
        "type": "image_url", "image_url": {"url": f"data:{b['source']['media_type']};base64,{b['source']['data']}"}}
        for b in blocks if b["type"] in ("text", "image")]
    return parts[0]["text"] if len(parts) == 1 and parts[0]["type"] == "text" else parts


def as_chat(body: dict) -> dict:
    """The same request as a chat completion, as the scripts and the suite's own looks at a request read one; its thinking
    and effort as Messages spells them."""
    chat: dict = {"model": body["model"], "max_tokens": body["max_tokens"], "stream": True,
                  "stream_options": {"include_usage": True}, "messages": []}
    if body.get("system"):
        chat["messages"].append({"role": "system", "content": "".join(b["text"] for b in body["system"])})
    for message in body["messages"]:
        blocks = message["content"]
        if message["role"] == "assistant":
            said = {"role": "assistant", "content": "".join(b["text"] for b in blocks if b["type"] == "text")}
            calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b["input"])}}
                     for b in blocks if b["type"] == "tool_use"]
            chat["messages"].append({**said, **({"tool_calls": calls} if calls else {})})
            continue
        chat["messages"] += [{"role": "tool", "tool_call_id": b["tool_use_id"], "content": _words(b.get("content") or [])}
                             for b in blocks if b["type"] == "tool_result"]
        rest = [b for b in blocks if b["type"] != "tool_result"]
        if rest:
            chat["messages"].append({"role": message["role"], "content": _words(rest)})
    if body.get("tools"):
        chat["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["input_schema"]}} for t in body["tools"]]
        choice = body.get("tool_choice") or {"type": "auto"}
        chat["tool_choice"] = {"any": "required", "tool": {"type": "function", "function": {"name": choice.get("name")}}}.get(
            choice["type"], choice["type"])
    for name in ("thinking", "output_config"):
        if name in body:
            chat[name] = body[name]
    return chat


def events(answer: dict, body: dict, halves):
    """The Messages events of a scripted chat completion `answer` to the Messages request `body`: a thinking block where
    the request runs with thinking on (its words where it asked for them summarized), then the words and the calls."""
    (choice,) = answer["choices"]
    message, usage = choice["message"], answer["usage"]
    yield {"type": "message_start", "message": {
        "id": f"msg_{next(_ids)}", "type": "message", "role": "assistant", "model": body["model"], "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": usage["prompt_tokens"], "output_tokens": 1}}}
    at = 0
    thinking = body.get("thinking") or {}
    if thinking.get("type") not in (None, "disabled"):
        shown = message.get("reasoning_content") or "Thought it over." if thinking.get("display") == "summarized" else ""
        yield {"type": "content_block_start", "index": at, "content_block": {"type": "thinking", "thinking": "", "signature": ""}}
        for piece in halves(shown) or [""]:
            yield {"type": "content_block_delta", "index": at, "delta": {"type": "thinking_delta", "thinking": piece}}
        yield {"type": "content_block_delta", "index": at, "delta": {"type": "signature_delta", "signature": f"sig-{at}"}}
        yield {"type": "content_block_stop", "index": at}
        at += 1
    if message.get("content"):
        yield {"type": "content_block_start", "index": at, "content_block": {"type": "text", "text": ""}}
        for piece in halves(message["content"]):
            yield {"type": "content_block_delta", "index": at, "delta": {"type": "text_delta", "text": piece}}
        yield {"type": "content_block_stop", "index": at}
        at += 1
    for call in message.get("tool_calls") or []:
        given = call["function"]["arguments"]
        given = given if isinstance(given, str) else json.dumps(given)
        yield {"type": "content_block_start", "index": at, "content_block": {
            "type": "tool_use", "id": call["id"], "name": call["function"]["name"], "input": {}}}
        for piece in halves(given):
            yield {"type": "content_block_delta", "index": at, "delta": {"type": "input_json_delta", "partial_json": piece}}
        yield {"type": "content_block_stop", "index": at}
        at += 1
    stop = {"tool_calls": "tool_use", "length": "max_tokens", "content_filter": "refusal"}.get(choice["finish_reason"], "end_turn")
    yield {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
           "usage": {"output_tokens": usage["completion_tokens"]}}
    yield {"type": "message_stop"}
