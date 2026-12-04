"""Each vendor family's documented rules for the scripted model (harness/model.py, `dialect`): what its service answers
400, whether a request runs with thinking on, and where the answer carries the reasoning. Only what the vendor's
own API page states, read 2026-12-04 (the page beside each family); the 400 wording is the stand-in's where a page
states the refusal and not its words. DeepSeek's own rules stay in model.py."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

REASONED = "Thought it over."


def _model(body: dict) -> str:
    return str(body.get("model") or "").rsplit("/", 1)[-1].lower()


def _forced(body: dict) -> bool:
    choice = body.get("tool_choice")
    return choice == "required" or isinstance(choice, dict)


def _type(body: dict) -> str:
    thinking = body.get("thinking")
    return str(thinking.get("type") or "") if isinstance(thinking, dict) else ""


@dataclass(frozen=True)
class Family:
    # Whether the request runs with thinking on.
    thinks: Callable[[dict], bool]
    # The 400's message for a request the service refuses, or "".
    refusal: Callable[[dict], str]
    # Puts the reasoning in the answer's message as the service does.
    reasoned: Callable[[dict, dict], None] = lambda message, body: message.update(reasoning_content=REASONED)


def _openai_refusal(body: dict) -> str:
    # developers.openai.com chat reference: `max_tokens` "is not compatible with o-series models".
    return ("Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' "
            "instead.") if "max_tokens" in body else ""


def _anthropic_refusal(body: dict) -> str:
    # platform.claude.com openai-sdk: forced tool use is a 400 on the named models; `adaptive` thinking is a 400.
    if _forced(body) and re.match(r"claude-(?:fable|mythos)-5[-.][12]|claude-(?:opus|sonnet)-5[-.]5", _model(body)):
        return "tool_choice forcing tool use is not supported for this model; use auto."
    return "thinking type adaptive is not supported." if _type(body) == "adaptive" else ""


def _gemini_refusal(body: dict) -> str:
    # ai.google.dev openai: "Reasoning cannot be turned off for Gemini 3 or Gemini 4 models."
    if body.get("reasoning_effort") == "none" and re.match(r"gemini-[3-9]", _model(body)):
        return "Reasoning cannot be turned off for this model."
    return ""


def _qwen_thinks(body: dict) -> bool:
    return body.get("enable_thinking") is True


def _qwen_refusal(body: dict) -> str:
    # alibabacloud.com qwen-api-via-openai-chat-completions: "Qwen series models do not currently support
    # `required`"; "Models in thinking mode do not support forcing a specific tool".
    if body.get("tool_choice") == "required":
        return "tool_choice required is not supported."
    if isinstance(body.get("tool_choice"), dict) and _qwen_thinks(body):
        return "Forcing a specific tool is not supported in thinking mode."
    return ""


def _router_thinks(body: dict) -> bool:
    reasoning = body.get("reasoning")
    return (isinstance(reasoning, dict) and reasoning.get("effort") not in (None, "none")) or (
        isinstance(reasoning, dict) and reasoning.get("enabled") is True)


def _router_reasoned(message: dict, body: dict) -> None:
    # openrouter.ai reasoning-tokens: `reasoning` and `reasoning_details` on the message.
    message["reasoning"] = REASONED
    message["reasoning_details"] = [{"type": "reasoning.text", "text": REASONED, "signature": "sig-1",
                                     "format": "anthropic-claude-v1", "index": 0}]


def _kimi_thinks(body: dict) -> bool:
    # platform.kimi.ai chat: the K3 series always reasons; kimi-k2.6 thinks unless `thinking` is disabled.
    return _model(body).startswith("kimi-k3") or _type(body) != "disabled"


def _kimi_refusal(body: dict) -> str:
    # "`kimi-k3.1-pro` always reasons and does not support the `thinking` parameter"; kimi-k2.6: "Passing
    # "required" returns an error"; `max_tokens` deprecated, not refused.
    if _model(body).startswith("kimi-k3") and "thinking" in body:
        return "thinking is not supported for this model."
    if _model(body).startswith(("kimi-k2.6", "kimi-k2.7-code")) and body.get("tool_choice") == "required":
        return "tool_choice required is not supported for this model."
    return ""


def _on_unless_disabled(body: dict) -> bool:
    return _type(body) != "disabled"


def _glm_refusal(body: dict) -> str:
    # docs.z.ai chat-completion: `tool_choice` "only auto is supported"; GLM-5.3 and 5.4 "can only be enabled".
    if body.get("tool_choice") not in (None, "auto"):
        return "tool_choice only supports auto."
    if _type(body) == "disabled" and re.match(r"glm-5\.[34]", _model(body)):
        return "thinking cannot be disabled for this model."
    return ""


def _minimax_refusal(body: dict) -> str:
    # platform.minimax.io text-openai-api: `thinking` takes `disabled` or `adaptive`; M4 and M3.1-Flash answer
    # `disabled` with a 400.
    if _type(body) not in ("", "disabled", "adaptive"):
        return f"thinking type {_type(body)} is not supported."
    if _type(body) == "disabled" and re.match(r"minimax-(?:m4|m3\.1-flash)", _model(body)):
        return "thinking cannot be disabled for this model."
    return ""


def _minimax_reasoned(message: dict, body: dict) -> None:
    # `reasoning_split` true: the thinking in `reasoning_content`; else inside `content` in <think> tags.
    if body.get("reasoning_split") is True:
        message["reasoning_content"] = REASONED
    else:
        message["content"] = f"<think>{REASONED}</think>" + str(message.get("content") or "")


def _doubao_reasoned(message: dict, body: dict) -> None:
    # docs.volcengine.com 82379/1449737: `reasoning_content`, and the encrypted original to send back unchanged.
    message["reasoning_content"] = REASONED
    message["encrypted_content"] = "enc-1"


def _never(body: dict) -> str:
    return ""


FAMILIES: dict[str, Family] = {
    # The answer carries no reasoning on OpenAI's chat completions and none on Claude's ("The response doesn't
    # include Claude's thinking"); Gemini returns thoughts only when asked to include them.
    "openai": Family(lambda body: False, _openai_refusal),
    "anthropic": Family(lambda body: False, _anthropic_refusal),
    "gemini": Family(lambda body: False, _gemini_refusal),
    "qwen": Family(_qwen_thinks, _qwen_refusal),
    "siliconflow": Family(_qwen_thinks, _never),
    "openrouter": Family(_router_thinks, _never, _router_reasoned),
    "kimi": Family(_kimi_thinks, _kimi_refusal),
    "glm": Family(_on_unless_disabled, _glm_refusal),
    "minimax": Family(_on_unless_disabled, _minimax_refusal, _minimax_reasoned),
    "doubao": Family(_on_unless_disabled, _never, _doubao_reasoned),
}
