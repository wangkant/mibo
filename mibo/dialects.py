"""What a model family's API needs beyond plain OpenAI chat completions, applied to every request and answer on the
app's one call path (llm.ModelCalls). One family so far: DeepSeek, on its own service or behind any other (a relay, a
router, a gateway).

    family(url, model)                "deepseek", or "" for any other
    thinks(payload, off_honoured)     whether the request runs with thinking on
    prepare(payload, url, off_honoured)
                                      the request as the family needs it, in place
    normalise(body, url, model)       the answer in the spelling the app reads, in place
    cut_short(body)                   the error of an answer the service stopped for want of capacity, else None

`off_honoured` is what the model's ability check found of the off switch at this address (abilities.py: thinking
seen although it was sent off is False), None before a check."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

DEEPSEEK = "deepseek"
# Every model on DeepSeek's own service is DeepSeek's.
_DEEPSEEK_HOSTS = ("deepseek.com",)
# On any other host, a model named as DeepSeek names its models (deepseek-v4-flash, DeepSeek-V4-Flash), after any
# vendor/ prefix a router or relay puts before it (deepseek/…, deepseek-ai/…, Pro/deepseek-ai/…).
_DEEPSEEK_NAME = re.compile(r"deepseek(?:[-_.]|$)", re.IGNORECASE)
# What LiteLLM gives an assistant message that has no reasoning of its own: one space (litellm/llms/deepseek/chat/
# transformation.py, DeepSeekChatConfig._fill_reasoning_content).
PLACEHOLDER = " "
# Finish reasons that mean the service stopped the answer itself: DeepSeek's when its inference system runs short
# (https://api-docs.deepseek.com/api/create-chat-completion). Read as an outage (HTTP 503), so the call is handed on
# as any other transient failure is; its words avoid the account words llm._classify_api_error reads.
_CUT_SHORT = {"insufficient_system_resource": "the service ran out of capacity mid-answer"}


def family(url: str, model: str) -> str:
    host = (urlsplit(url or "").hostname or "").lower()
    if any(host == d or host.endswith("." + d) for d in _DEEPSEEK_HOSTS):
        return DEEPSEEK
    return DEEPSEEK if _DEEPSEEK_NAME.match(str(model or "").rsplit("/", 1)[-1]) else ""


def _asked_off(payload: dict) -> bool:
    """Whether the request carries an off switch in any spelling llm.thinking_off writes."""
    reasoning = payload.get("reasoning")
    return (payload.get("thinking") == {"type": "disabled"} or payload.get("reasoning_effort") == "none"
            or payload.get("enable_thinking") is False
            or (isinstance(reasoning, dict) and (reasoning.get("enabled") is False or reasoning.get("effort") == "none")))


def thinks(payload: dict, off_honoured: bool | None) -> bool:
    """On unless the request asks it off where the off switch was not seen ignored: DeepSeek thinks when nothing
    says otherwise ("If both are omitted, thinking is enabled", create-chat-completion)."""
    return not _asked_off(payload) or off_honoured is False


def prepare(payload: dict, url: str, off_honoured: bool | None) -> None:
    """A request that runs with thinking on, as DeepSeek takes it (https://api-docs.deepseek.com/guides/thinking_mode):
    a forced tool call (`required` or a named function) is asked as `auto`, since thinking mode answers it 400; and
    with tools, every assistant message carries `reasoning_content`, since "the reasoning_content must be fully passed
    back to the API in all subsequent requests" or "the API will return a 400 error". A message without reasoning of
    its own (an earlier turn, a call the app made) gets LiteLLM's placeholder, as its _fill_reasoning_content does for
    every assistant message missing it; LiteLLM fills without tools too, where DeepSeek ignores it, so requests
    without tools are left as they are. The messages are copied, so the turn's own stay as they were."""
    if family(url, str(payload.get("model") or "")) != DEEPSEEK or not thinks(payload, off_honoured):
        return
    choice = payload.get("tool_choice")
    if choice == "required" or isinstance(choice, dict):
        payload["tool_choice"] = "auto"
    if payload.get("tools"):
        payload["messages"] = [{**m, "reasoning_content": PLACEHOLDER}
                               if m.get("role") == "assistant" and not m.get("reasoning_content") else m
                               for m in payload.get("messages") or []]


def normalise(body: dict, url: str, model: str) -> dict:
    """A relay's `reasoning` read as DeepSeek's own `reasoning_content`, the key the round's calls go back with."""
    if family(url, model) != DEEPSEEK:
        return body
    for choice in body.get("choices") or []:
        message = choice.get("message") if isinstance(choice, dict) else None
        if isinstance(message, dict) and not message.get("reasoning_content") and isinstance(
                message.get("reasoning"), str) and message["reasoning"]:
            message["reasoning_content"] = message["reasoning"]
    return body


def cut_short(body: dict) -> dict | None:
    """The error body of an answer whose finish reason says the service stopped it, for llm.ProviderError."""
    choice = (body.get("choices") or [{}])[0]
    reason = choice.get("finish_reason") if isinstance(choice, dict) else None
    if reason in _CUT_SHORT:
        return {"error": {"code": 503, "message": _CUT_SHORT[reason]}}
    return None
