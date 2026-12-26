"""A reply's chat completion read as a stream, so a long answer is not cut at the read timeout and the page shows the
reasoning and the words as they come; the chunks are joined into the body an unstreamed call returns, as LiteLLM's
`stream_chunk_builder` joins them. Not the SDK's `ChatCompletionStreamState`: it appends every string a later delta
repeats (a role, a call's id), which some services send in each chunk."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

import httpx2

from mibo.model import abilities
from mibo.model.answer import THINK_OPEN, divided

# What a request asks beside its own fields: `include_usage` has the last chunk carry the usage, which a stream
# otherwise leaves out (developers.openai.com chat reference, `stream_options`).
ASK = {"stream": True, "stream_options": {"include_usage": True}}
# The seconds a stream may go without a piece of the answer while its connection is kept open by comments: DeepSeek closes
# one whose request has waited ten minutes for its turn (api-docs.deepseek.com/zh-cn/quick_start/rate_limit); a relay
# before a service that hangs may keep it open for good.
QUEUED_S = 600.0
# The message's fields that come in pieces, each appended in order.
_PIECES = ("content", "reasoning_content", "reasoning", "refusal", "encrypted_content")
# The fields of one of OpenRouter's `reasoning_details` that come in pieces.
_DETAIL_PIECES = ("text", "summary", "data")


def so_far(message: dict) -> tuple[str, str, bool]:
    """The reasoning an answer holds so far, its words, and whether the model has moved on to its words or its calls.
    Words beside a call are not the reply's: none, once it has made one. A model that writes its reasoning into its
    answer (answer.divided) is reasoning until the block closes; one that does not write the tag that opens it is known by
    the one that closes it, and what was taken for its words goes."""
    content, calls = message.get("content"), message.get("tool_calls")
    if isinstance(content, str) and not message.get("reasoning_content") and not message.get("reasoning"):
        reasoned, rest = divided(content)
        if rest != content:
            return reasoned.strip(), "" if calls else rest, True
        written = content.lstrip()
        if written.startswith(THINK_OPEN):
            return written[len(THINK_OPEN):].strip(), "", bool(calls)
        if THINK_OPEN.startswith(written):
            content = ""
    words = content if isinstance(content, str) else "".join(
        str(p.get("text") or "") for p in content or [] if isinstance(p, dict) and p.get("type") == "text")
    return abilities.reasoning_of(message), "" if calls else words, bool(words.strip() or calls)


def _parts(content) -> list:
    """Content as a list of parts: Mistral's reasoning models send thinking and text parts."""
    if isinstance(content, list):
        return content
    return [{"type": "text", "text": content}] if content else []


def _ended(body: dict) -> bool:
    """Whether the service said the answer is over: a finish reason, or the usage a stream closes with."""
    return bool(body.get("usage")) or any(choice["finish_reason"] or choice.get("error") for choice in body["choices"])


def _add_call(calls: list, piece: dict) -> None:
    """One delta of a tool call: of the call with its `index`, the last one where a service numbers none; another id
    there is the next call (Gemini's compatible endpoint, as LiteLLM reads it)."""
    index, given = piece.get("index"), piece.get("id")
    call = next((c for c in reversed(calls) if index is None or c["index"] == index), None)
    if call is None or (given and call.get("id") and given != call["id"]):
        call = {"index": index, "type": "function", "function": {"arguments": ""}}
        calls.append(call)
    for key, value in piece.items():
        if key == "function":
            for name, part in (value or {}).items():
                if name == "arguments" and isinstance(part, str):
                    call["function"]["arguments"] += part
                elif part is not None and (name == "arguments" or not call["function"].get(name)):
                    # Arguments some hosts send as an object come whole.
                    call["function"][name] = part
        elif key != "index" and value and not call.get(key):
            call[key] = value


def _add_detail(details: list, piece: dict) -> None:
    """One delta of OpenRouter's `reasoning_details`: a tool round's answer goes back with them "unmodified"
    (openrouter.ai/docs/use-cases/reasoning-tokens), so the pieces of one block are made one again."""
    last = details[-1] if details else None
    if last is None or last.get("index") != piece.get("index") or last.get("type") != piece.get("type"):
        details.append(dict(piece))
        return
    for key, value in piece.items():
        if key in _DETAIL_PIECES and isinstance(value, str):
            last[key] = (last.get(key) or "") + value
        elif value is not None:
            last[key] = value


def _add(message: dict, delta: dict) -> None:
    for key, value in delta.items():
        if value is None:
            continue
        if key == "content" and (isinstance(value, list) or isinstance(message.get("content"), list)):
            message["content"] = _parts(message.get("content")) + _parts(value)
        elif key in _PIECES:
            message[key] = (message.get(key) or "") + value
        elif key == "tool_calls":
            for piece in value:
                _add_call(message.setdefault("tool_calls", []), piece)
        elif key == "reasoning_details":
            for piece in value:
                _add_detail(message.setdefault(key, []), piece)
        else:
            message.setdefault(key, value)


def _join(body: dict, chunk: dict) -> None:
    for key in ("id", "model", "created", "system_fingerprint"):
        if chunk.get(key):
            body.setdefault(key, chunk[key])
    if chunk.get("usage"):
        body["usage"] = chunk["usage"]
    for piece in chunk.get("choices") or []:
        if piece.get("index"):
            # One answer is asked for (`n` is never sent).
            continue
        if not body["choices"]:
            body["choices"].append({"index": 0, "finish_reason": None, "message": {"role": "assistant", "content": ""}})
        choice = body["choices"][0]
        _add(choice["message"], piece.get("delta") or {})
        for key in ("finish_reason", "error"):
            if piece.get(key):
                choice[key] = piece[key]


def _whole(body: dict) -> dict:
    """The joined answer as a call without a stream words it: no `index` on a call, and a finish reason where the
    service sent none (LiteLLM's builder: "stop")."""
    for choice in body["choices"]:
        calls = choice["message"].get("tool_calls")
        for call in calls or []:
            del call["index"]
        choice["finish_reason"] = choice["finish_reason"] or ("tool_calls" if calls else "stop")
    return body


def answered_whole(raw: bytes) -> dict:
    """An answer that did not come labelled as a stream: the whole completion as JSON, or, from a gateway that
    passes the service's stream on under another content type, the stream's events joined."""
    try:
        return json.loads(raw)
    except ValueError:
        body: dict = {"object": "chat.completion", "choices": []}
        events = 0
        for line in raw.decode("utf-8", "replace").splitlines():
            data = line[5:].strip() if line.startswith("data:") else ""
            if not data or data == "[DONE]":
                continue
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if isinstance(chunk, dict) and chunk.get("error") and not chunk.get("choices"):
                return {"error": chunk["error"]}
            if isinstance(chunk, dict):
                events += 1
                _join(body, chunk)
        if not events:
            raise
        return _whole(body)


async def completion(completions, args: dict, timeout: float, hear: Callable[[str, str, bool], None], *,
                     silent: float = 0.0, says_end: Callable[[bool], bool] = bool) -> dict:
    """The chat completion of `args` (`ASK` among them) read as it comes, `hear` told what `so_far` makes of it
    after each piece. A service that answers whole all the same is read as it is. A failure part way is raised as the same
    failure of a call without a stream is: the SDK's own connection and timeout errors, and an error the service sent
    in the stream as the body that carries it (llm.ProviderError). `timeout` is for the answer to begin, and between two
    pieces of it, where `silent` may give longer. `says_end`: told whether the service said the answer is over, whether
    it is taken as whole."""
    import openai  # noqa: PLC0415 heavy

    stream = await completions.create(**args, timeout=timeout)
    asked = stream.response.request
    try:
        if "text/event-stream" not in stream.response.headers.get("content-type", ""):
            return answered_whole(await stream.response.aread())
        # httpx reads the time between two pieces from the request, as the body is read.
        asked.extensions["timeout"]["read"] = max(timeout, silent)
        body: dict = {"object": "chat.completion", "choices": []}
        pieces = aiter(stream)
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(anext(pieces), QUEUED_S)
                except StopAsyncIteration:
                    break
                _join(body, chunk.to_dict())
                if body["choices"]:
                    hear(*so_far(body["choices"][0]["message"]))
        except (httpx2.TimeoutException, asyncio.TimeoutError) as e:
            raise openai.APITimeoutError(request=asked) from e
        except httpx2.TransportError as e:
            raise openai.APIConnectionError(request=asked) from e
        except openai.APIError as e:
            if isinstance(e, openai.APIConnectionError) or not isinstance(e.body, dict):
                raise
            return {"error": e.body}
        if body["choices"] and not says_end(_ended(body)):
            raise openai.APIConnectionError(message="the stream ended before the answer did", request=asked)
        return _whole(body)
    finally:
        await stream.close()
