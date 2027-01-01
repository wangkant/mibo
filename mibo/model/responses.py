"""OpenAI's Responses API behind the chat completions client's own `create()`, for an OpenAI API key (as Codex speaks to
OpenAI: learn.chatgpt.com/docs/config-file/config-reference, `wire_api`) and for the ChatGPT plan's one endpoint: a
request's messages, pictures and tools are said as input items, and the events that come back as the chunks of a chat
completion, so llmstream.py and everything after it reads one shape. What the plan refuses is left out of the plan's
requests alone (developers.openai.com/siwc/token-sharing-open-source/preview-limitations and /errors-and-recovery, read
2026-12-24)."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING

import httpx2

from mibo.model import chatgpt, llmstream, modelcatalog
from mibo.model.endpoints import PLAN_PROBLEMS, model_problem

if TYPE_CHECKING:
    import openai

logger = logging.getLogger("agent")

#: The items an answer was made of, kept on its message: with nothing stored at the service, the next request carries them
#: as they came, encrypted reasoning included (developers.openai.com/api/docs/guides/reasoning, stateless mode).
KEPT = "response_items"
#: A refusal without a code of its own (errors-and-recovery, "Before a stream opens": 401 the identity or permission, 403 a
#: policy or the region).
_REFUSED = {401: chatgpt.SIGNED_OUT, 403: chatgpt.NOT_ALLOWED}
#: The fields a refusal names as the Responses API spells them -> as the request was made (endpoints.adapt_rejected_payload).
_SPELLED = {"reasoning.effort": "reasoning_effort", "text.format": "response_format"}
#: What a request does as well without, by the names a refusal gives it: the reasoning in words, the name of the cache,
#: and the sealed reasoning a model that reasons none has not.
_SPARED = ("reasoning.summary", "prompt_cache_key", "reasoning.encrypted_content")
#: What an API key's request asks back with `store` false: each round's reasoning, sealed, to send with its calls
#: (developers.openai.com/api/docs/guides/reasoning, "Encrypted reasoning items"; Codex's client.rs asks the same).
_SEALED = ["reasoning.encrypted_content"]
#: The least `max_output_tokens` the API takes ("minimum: 16", developers.openai.com/api/reference/resources/responses/
#: methods/create, read 2027-01-01); below it the request is refused (integer_below_min_value).
_LEAST_ROOM = 16
#: {(model, one of those)} the plan refused, left out for as long as the app runs.
_UNTAKEN: set[tuple[str, str]] = set()
#: How long the end of an answer's body is waited for, which the SDK allows a chat completion's too (_streaming_cleanup).
_END_S = 0.1


class Chunk(dict):
    """One chunk, or a whole body, as the SDK's own objects give theirs."""

    def to_dict(self) -> dict:
        return self


def _content(content) -> str | list:
    if not isinstance(content, list):
        return str(content or "")
    return [{"type": "input_image", "image_url": part["image_url"]["url"], "detail": part["image_url"].get("detail", "auto")}
            if part.get("type") == "image_url" else {"type": "input_text", "text": str(part.get("text") or "")}
            for part in content]


def _said(message: dict) -> list[dict]:
    """An earlier answer: the items it came as, its calls as the turn has them, or, where the turn made another set of
    calls of it or it came from another service, its words and calls alone."""
    calls = {call["id"]: call["function"] for call in message.get("tool_calls") or []}
    kept = message.get(KEPT) or []
    if kept and {item["call_id"] for item in kept if item["type"] == "function_call"} == set(calls):
        return [{**item, **({key: calls[item["call_id"]][key] for key in ("name", "arguments")}
                            if item["type"] == "function_call" else {})} for item in kept]
    words = [{"type": "message", "role": "assistant", "content": message["content"]}] if message.get("content") else []
    return words + [{"type": "function_call", "call_id": ident, "name": made["name"], "arguments": made["arguments"]}
                    for ident, made in calls.items()]


def _items(messages: list[dict]) -> list[dict]:
    items: list[dict] = []
    for message in messages:
        role = message["role"]
        if role == "assistant":
            items += _said(message)
        elif role == "tool":
            items.append({"type": "function_call_output", "call_id": message["tool_call_id"],
                          "output": _content(message["content"])})
        else:
            # "explicit {type: "message", role: "system"} items are rejected"
            items.append({"type": "message", "role": "developer" if role == "system" else role,
                          "content": _content(message["content"])})
    return items


def _format(asked: dict) -> dict:
    return {**{k: v for k, v in asked.items() if k != "json_schema"}, **(asked.get("json_schema") or {})}


def request(payload: dict, shown: bool, plan: bool = True) -> dict:
    """The Responses request of a chat completion's `payload`: only the fields named here have a place in it. `shown`
    asks for the reasoning in words, for a reply that is read as it comes. An API key's request (`plan` false) also
    carries the answer's room, the temperature and the tools as the API takes them, and asks its reasoning back sealed."""
    messages = payload["messages"]
    items = _items(messages)
    sent = {"model": payload["model"], "store": False, "stream": True}
    if payload.get("tools"):
        tools = [{"strict": False, **tool["function"], "type": "function"} for tool in payload["tools"]]
        if plan:
            # "Group function/custom tools in namespaces or supply them through `additional_tools` input items": the
            # second keeps each tool's name as the prompts say it.
            items.insert(0, {"type": "additional_tools", "role": "developer", "tools": tools})
        else:
            sent["tools"] = tools
        # "auto" is what a request with no choice means.
        if (choice := payload.get("tool_choice") or "auto") != "auto":
            sent["tool_choice"] = {"type": "function", "name": choice["function"]["name"]} if isinstance(choice, dict) else choice
    reasoning = {**({"effort": payload["reasoning_effort"]} if payload.get("reasoning_effort") else {}),
                 **({"summary": "auto"} if shown else {})}
    if reasoning:
        sent["reasoning"] = reasoning
    if payload.get("response_format"):
        sent["text"] = {"format": _format(payload["response_format"])}
    if not plan:
        room = payload.get("max_completion_tokens") or payload.get("max_tokens")
        sent.update({**({"max_output_tokens": max(room, _LEAST_ROOM)} if room else {}),
                     **({"temperature": payload["temperature"]} if "temperature" in payload else {}),
                     **({"parallel_tool_calls": payload["parallel_tool_calls"]} if "parallel_tool_calls" in payload else {}),
                     # Asked of a model that reasons: one that does not has nothing sealed to give.
                     **({"include": _SEALED} if "reasoning" in sent or (modelcatalog.named(sent["model"]) or {}).get(
                         "reasoning") else {})})
    # Requests with one beginning meet the same cache; a name made of that beginning says nothing new of the person.
    sent["prompt_cache_key"] = hashlib.sha256(json.dumps(messages[0], sort_keys=True).encode()).hexdigest()
    return {**sent, "input": items}


def _usage(told: dict | None) -> dict:
    told = told or {}
    asked, answered = int(told.get("input_tokens") or 0), int(told.get("output_tokens") or 0)
    return {"prompt_tokens": asked, "completion_tokens": answered, "total_tokens": asked + answered,
            "prompt_tokens_details": {"cached_tokens": (told.get("input_tokens_details") or {}).get("cached_tokens") or 0},
            "completion_tokens_details": {
                "reasoning_tokens": (told.get("output_tokens_details") or {}).get("reasoning_tokens") or 0}}


def _replayed(item: dict) -> dict:
    return {key: value for key, value in item.items() if value is not None}


class Answer:
    """The events of one answer as the chunks of a chat completion, closed as the SDK's stream is."""

    def __init__(self, stream) -> None:
        self._stream = stream
        # The plan's route may leave the content type out of a stream that is one.
        self.response = httpx2.Response(200, headers={"content-type": "text/event-stream"},
                                        request=stream.response.request)

    async def close(self) -> None:
        await self._stream.close()

    async def _rest(self) -> None:
        """What follows the last event: read to its end, the connection carries the next request as well."""
        async def read() -> None:
            async for _ in self._stream:
                pass
        with contextlib.suppress(asyncio.TimeoutError, httpx2.TransportError):
            await asyncio.wait_for(read(), _END_S)

    def _failed(self, error: dict) -> openai.APIError:
        import openai  # noqa: PLC0415 heavy

        code, said = str(error.get("code") or "unknown_error"), str(error.get("message") or "")
        logger.warning("[Agent] the Responses answer failed: %s", code)
        return openai.APIError(said or code, self.response.request, body={"code": code, "message": said})

    async def __aiter__(self) -> AsyncIterator[Chunk]:
        import openai  # noqa: PLC0415 heavy

        head: dict = {"object": "chat.completion.chunk"}
        items: list[dict] = []
        # The calls by their place in the output: each one's number, and whether its arguments came in pieces.
        calls: dict[int, int] = {}
        pieced: set[int] = set()
        # The message whose words came last: an answer may hold a remark and then the answer proper (its `phase`).
        speaking = None

        def delta(finish: str | None = None, **said) -> Chunk:
            return Chunk({**head, "choices": [{"index": 0, "delta": said, "finish_reason": finish}]})

        async for event in self._stream:
            # A kind of item newer than the SDK is no fault to warn of.
            told = event.to_dict(warnings=False)
            kind, at = told.get("type"), told.get("output_index")
            if kind == "response.created":
                head.update({key: told["response"].get(key) for key in ("id", "model")})
                yield delta(role="assistant", content="")
            elif kind == "response.output_text.delta":
                yield delta(content=told["delta"] if speaking in (None, at) else "\n\n" + told["delta"])
                speaking = at
            elif kind == "response.refusal.delta":
                yield delta(refusal=told["delta"])
            elif kind == "response.reasoning_summary_text.delta":
                yield delta(reasoning_content=told["delta"])
            elif kind == "response.reasoning_summary_part.added" and told.get("summary_index"):
                yield delta(reasoning_content="\n\n")
            elif kind == "response.output_item.added" and told["item"]["type"] == "function_call":
                calls[at] = len(calls)
                yield delta(tool_calls=[{"index": calls[at], "id": told["item"]["call_id"], "type": "function",
                                         "function": {"name": told["item"]["name"], "arguments": ""}}])
            elif kind == "response.function_call_arguments.delta":
                pieced.add(at)
                yield delta(tool_calls=[{"index": calls[at], "function": {"arguments": told["delta"]}}])
            elif kind == "response.output_item.done":
                item = told["item"]
                items.append(_replayed(item))
                if item["type"] == "function_call" and at not in pieced:
                    yield delta(tool_calls=[{"index": calls.setdefault(at, len(calls)), "id": item["call_id"], "type": "function",
                                             "function": {"name": item["name"], "arguments": item["arguments"]}}])
            elif kind in ("response.failed", "error"):
                await self._rest()
                raise self._failed((told.get("response") or {}).get("error") or told)
            elif kind in ("response.completed", "response.incomplete"):
                await self._rest()
                whole = told["response"]
                why = (whole.get("incomplete_details") or {}).get("reason")
                finish = ("content_filter" if why == "content_filter" else "length") if kind == "response.incomplete" \
                    else "tool_calls" if calls else "stop"
                yield delta(finish, **{KEPT: items})
                yield Chunk({**head, "choices": [], "usage": _usage(whole.get("usage"))})
                return
        # "Treat inference as successful only after receiving `response.completed`."
        raise openai.APIConnectionError(message="the answer ended before it was complete", request=self.response.request)


def _refusal(status: int, code: str, asked: httpx2.Request) -> dict:
    """What an SDK error is made of, for a request that was not sent."""
    body = {"code": code}
    return {"message": code, "response": httpx2.Response(status, json={"error": body}, request=asked), "body": body}


class Completions:
    """`client.chat.completions` for the Responses API, by the plan's sign-in (`plan`) or by the client's own key: the same
    `create()`."""

    def __init__(self, client: openai.AsyncOpenAI, home: Path, plan: bool = True) -> None:
        self._client, self._home, self._plan = client, home, plan

    async def create(self, *, timeout: float, stream: bool = False, extra_body: dict | None = None, **payload):
        import openai  # noqa: PLC0415 heavy

        if not stream:
            whole = {**payload, "extra_body": extra_body, "stream": True}
            return Chunk(await llmstream.completion(self, whole, timeout, lambda *_: None))
        model = payload["model"]
        # A reply read as it comes asks for its usage at the end (llmstream.ASK); a whole answer is read by nobody meanwhile.
        shown = "stream_options" in payload and (model, "reasoning.summary") not in _UNTAKEN
        sent = request({**(extra_body or {}), **payload}, shown, self._plan)
        if (model, "prompt_cache_key") in _UNTAKEN:
            del sent["prompt_cache_key"]
        if (model, "reasoning.encrypted_content") in _UNTAKEN:
            sent.pop("include", None)
        try:
            return Answer(await self._sent(sent, timeout))
        except openai.BadRequestError as error:
            named = {name for name in _SPARED if name in error.response.text}
            if isinstance(error.body, dict) and error.body.get("param") == "include":
                named.add("reasoning.encrypted_content")
            refused = {(model, name) for name in named} - _UNTAKEN
            if not refused:
                raise
            _UNTAKEN.update(refused)
            return await self.create(stream=True, timeout=timeout, extra_body=extra_body, **payload)

    async def _sent(self, sent: dict, timeout: float):
        import openai  # noqa: PLC0415 heavy

        # Loaded at its first use: on the loop, the page's server would stand still for as long.
        endpoint = await asyncio.to_thread(lambda: self._client.responses)
        if not self._plan:
            try:
                return await endpoint.create(**sent, timeout=timeout)
            except openai.APIStatusError as error:
                if not isinstance(error.body, dict):
                    raise
                raise _respelled(error, error.body) from None

        async def send(token: str):
            return await endpoint.create(**sent, timeout=timeout, extra_headers={"Authorization": f"Bearer {token}"})

        token = await self._token("")
        try:
            try:
                return await send(token)
            except openai.AuthenticationError:
                # Renewed once: a session that was ended elsewhere shows as it is.
                return await send(await self._token(token))
        except openai.APIStatusError as error:
            raise self._coded(error) from None

    async def _token(self, refused: str) -> str:
        import openai  # noqa: PLC0415 heavy

        asked = httpx2.Request("POST", chatgpt.URL)
        try:
            return await asyncio.to_thread(chatgpt.token, self._home, refused)
        except chatgpt.SignedOut:
            raise openai.AuthenticationError(**_refusal(401, chatgpt.SIGNED_OUT, asked)) from None
        except chatgpt.Refused as error:
            raise openai.PermissionDeniedError(**_refusal(403, str(error), asked)) from None
        except chatgpt.Unreachable as error:
            raise openai.APIConnectionError(message=f"the sign-in could not be renewed: {error}", request=asked) from None

    def _coded(self, error: openai.APIStatusError) -> openai.APIStatusError:
        """`error` in the words the rest of the app reads: a session or an account refused in a sentence alone, or by a code the
        pages do not list, as one; a model the plan has no more as one; its fields by the names the request was made with."""
        try:
            given = error.response.json()
        except ValueError:
            given = {}
        code = chatgpt.error_code(given)
        body = given["error"] if code and isinstance(given["error"], dict) else {}
        # The request id is what OpenAI asks for with a question about a failure.
        logger.warning("[Agent] the ChatGPT plan refused a request: HTTP %s %s %s (request %s)", error.status_code, code,
                       body.get("param") or "", error.request_id)
        # No key was sent, so a code about one is about the session (`invalid_token`, `token_revoked`).
        if error.status_code in _REFUSED and model_problem(error.status_code, error.response.text) not in (
                PLAN_PROBLEMS | {"region", "not_found"}):
            body = {**body, "code": _REFUSED[error.status_code]}
        elif not code:
            # Any other sentence stays as it came: it may only repeat the request.
            return error
        elif code == "subscription_sharing_unsupported_capability" and body.get("param") == "model":
            body = {**body, "code": "model_not_found"}
        return _respelled(error, body)


def _respelled(error: openai.APIStatusError, body: dict) -> openai.APIStatusError:
    """`error` with `body` as its error object, the fields it names by the names the request was made with."""
    said = json.dumps({"error": body})
    for theirs, ours in _SPELLED.items():
        said = said.replace(theirs, ours)
    kept = {name: value for name, value in error.response.headers.items() if name in ("retry-after", "x-request-id")}
    return type(error)(error.message, body=json.loads(said)["error"], response=httpx2.Response(
        error.status_code, content=said, headers=kept, request=error.request))
