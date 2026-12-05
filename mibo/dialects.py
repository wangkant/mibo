"""What each vendor's API needs beyond plain OpenAI chat completions, applied to every request and answer on the
app's one call path (llm.ModelCalls). Two kinds of rule, each from the vendor's own API page or the LiteLLM file
named beside it, read 2026-12-04:

- A host's spelling (`HOSTS`, by the endpoint's host): its thinking switch on and off, its output-length field, the
  tool choices it takes, and what a tool round's answer carries that must go back to it. An address no row names
  keeps the generic rule, learned from what the service refuses (endpoints.adapt_rejected_payload).
- A model's needs on any host, by its name after any vendor/ prefix (a relay, a router or a gateway serves it as
  its maker does): DeepSeek's reasoning on every assistant message, the models that always think, the models that
  refuse a forced tool call.

    host(url)                         the host's row, or None
    family(url, model)                "deepseek", or "" for any other
    always_thinks(model)              whether the model has no off switch
    thinks(payload, off_honoured)     whether the request runs with thinking on
    prepare(payload, url, off_honoured)
                                      the request as the family needs it, in place
    normalise(body, url, model)       the answer in the spelling the app reads, in place
    cut_short(body)                   the error of an answer the service stopped for want of capacity, else None
    withheld(body)                    the error of an answer the service's content review withheld, else None
    failed_choice(body)               the error a choice of a 200 carries, else None

`off_honoured` is what the model's ability check found of the off switch at this address (abilities.py: thinking
seen although it was sent off is False), None before a check."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

DEEPSEEK = "deepseek"
OPENAI, ANTHROPIC, GEMINI, QWEN, SILICONFLOW = "openai", "anthropic", "gemini", "qwen", "siliconflow"
OPENROUTER, KIMI, GLM, MINIMAX, DOUBAO = "openrouter", "kimi", "glm", "minimax", "doubao"
# OpenRouter's off switch: `"effort": "none"` "Disables reasoning entirely"
# (https://openrouter.ai/docs/use-cases/reasoning-tokens).
ROUTER_OFF = {"effort": "none"}
# The off switch a gateway in front of a router is sent (llm.thinking_off); any reasoning object turning it off.
GATEWAY_OFF = {"enabled": False}


def reasoning_off(value) -> bool:
    """Whether `reasoning` is one of the off switches the app writes."""
    return value in (ROUTER_OFF, GATEWAY_OFF)


def _disabled(payload: dict, model: str) -> None:
    payload["thinking"] = {"type": "disabled"}


def _effort_none(payload: dict, model: str) -> None:
    payload["reasoning_effort"] = "none"


@dataclass(frozen=True)
class Dialect:
    name: str
    hosts: tuple[str, ...]
    # Writes the host's off switch; None keeps the generic rule (llm.thinking_off).
    off: Callable[[dict, str], None] | None = None
    # The spellings of thinking on the ability check tries, the host's own first; () keeps the generic order.
    on: tuple[str, ...] = ()
    # "max_completion_tokens" where the host's page retires `max_tokens`; "" sends `max_tokens`.
    length: str = ""
    # Which tool choices are asked as `auto` instead: "" none; "required" `required`; "thinking" `required` and a
    # named function while thinking; "required+thinking" `required`, and a named function while thinking; "forced"
    # `required` and a named function; "auto" all but `auto`, with `none` asked as a request without tools.
    forced: str = ""
    # Fields of a tool round's answer that go back with it to this host and to no other.
    keeps: tuple[str, ...] = ()
    # Fields every request to this host carries.
    always: dict = field(default_factory=dict)


# By host. Rows only for what each page states; a page silent on a point leaves the generic rule for it.
_ROWS = (
    # https://api-docs.deepseek.com/guides/thinking_mode: `thinking` {"type": "enabled" | "disabled"}.
    Dialect(DEEPSEEK, ("deepseek.com",), off=_disabled, forced="thinking"),
    # https://developers.openai.com/api/reference/resources/chat: `max_tokens` "is now deprecated in favor of
    # `max_completion_tokens`" and not compatible with o-series models; thinking is `reasoning_effort` alone, and
    # off is the model's lowest effort (modelcatalog.lowest_effort, added by llm.thinking_off).
    Dialect(OPENAI, ("api.openai.com",), off=lambda payload, model: None, on=("reasoning_effort",),
            length="max_completion_tokens"),
    # https://platform.claude.com/docs/en/api/openai-sdk: thinking on is `thinking` {"type": "enabled",
    # "budget_tokens"} (abilities.thinking_on); `reasoning_effort` "Ignored"; both length fields "Fully supported".
    # The page names no off switch: the generic rule.
    Dialect(ANTHROPIC, ("anthropic.com",), on=("thinking",)),
    # https://ai.google.dev/gemini-api/docs/openai: `reasoning_effort` "none" turns thinking off on 2.5 models;
    # "Reasoning cannot be turned off for Gemini 3 or Gemini 4 models" (always_thinks).
    Dialect(GEMINI, ("generativelanguage.googleapis.com",), off=_effort_none, on=("reasoning_effort",)),
    # https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions: `enable_thinking`;
    # `max_tokens` "will be deprecated. For new integrations, use `max_completion_tokens`"; "Qwen series models do
    # not currently support `required`" and "Models in thinking mode do not support forcing a specific tool".
    Dialect(QWEN, ("aliyuncs.com",), off=lambda payload, model: payload.update(enable_thinking=False),
            on=("enable_thinking",), length="max_completion_tokens", forced="required+thinking"),
    # https://docs.siliconflow.cn/en/api-reference/chat-completions/chat-completions: `enable_thinking`, "applies to most
    # reasoning models"; `max_tokens`.
    Dialect(SILICONFLOW, ("siliconflow.cn", "siliconflow.com"),
            off=lambda payload, model: payload.update(enable_thinking=False), on=("enable_thinking",)),
    # https://openrouter.ai/docs/use-cases/reasoning-tokens: `reasoning` {"effort"}, "none" disabling it; a tool
    # round goes back "unmodified (including reasoning_details)". Its `provider` object: `prepare`.
    Dialect(OPENROUTER, ("openrouter.ai",), off=lambda payload, model: payload.update(reasoning=dict(ROUTER_OFF)),
            on=("reasoning",), keeps=("reasoning_details",)),
    # https://platform.kimi.ai/docs/api/chat: `thinking` {"type": "enabled" | "disabled"} (kimi-k2.6), the K3 series
    # on `reasoning_effort` instead; `max_tokens` "Deprecated, please refer to max_completion_tokens". K3 asks for
    # every earlier answer back "as-is, including `reasoning_content`" (docs/guide/use-thinking-models.md) but states
    # no refusal without it, so earlier turns go back without theirs (only the round's own) and no placeholder.
    Dialect(KIMI, ("moonshot.cn", "moonshot.ai"), off=_disabled, on=("thinking", "reasoning_effort"),
            length="max_completion_tokens"),
    # https://docs.z.ai/api-reference/llm/chat-completion and https://docs.bigmodel.cn: `thinking` {"type":
    # "enabled" | "disabled"}, default enabled; `tool_choice` "The default value is auto, and only auto is
    # supported"; `max_tokens`.
    Dialect(GLM, ("bigmodel.cn", "z.ai"), off=_disabled, on=("thinking",), forced="auto"),
    # https://platform.minimax.io/docs/api-reference/text-openai-api: `thinking` {"type": "disabled" | "adaptive"},
    # on when omitted; `reasoning_split` true puts the thinking in `reasoning_content` rather than in `content`;
    # `max_tokens` "Legacy", `max_completion_tokens` "use this field for new integrations".
    Dialect(MINIMAX, ("minimax.io", "minimax.cn", "minimaxi.com"), off=_disabled, on=("thinking",),
            length="max_completion_tokens", always={"reasoning_split": True}),
    # https://docs.volcengine.com/docs/82379/1449737: `thinking` {"type": "enabled" | "disabled"}; "in multi-turn tool-calling scenarios
    # (such as agent scenarios), the encrypted original thinking content must be passed back unchanged" (`encrypted_content`).
    Dialect(DOUBAO, ("volces.com",), off=_disabled, on=("thinking", "reasoning_effort"),
            keeps=("encrypted_content",)),
)
# Host suffix -> family name; a test points a family at its stand-in's address here.
HOSTS: dict[str, str] = {h: row.name for row in _ROWS for h in row.hosts}
_BY_NAME = {row.name: row for row in _ROWS}
# Every field some host keeps (`Dialect.keeps`): kept on a tool round's message (loop._round), taken off a request
# to any other host.
KEPT = frozenset(k for row in _ROWS for k in row.keeps)

# Every model on DeepSeek's own service is DeepSeek's (its row); on any other host, a model named as DeepSeek names its
# models (deepseek-v4-flash, DeepSeek-V4-Flash), after any vendor/ prefix a router or relay puts before it
# (deepseek/…, deepseek-ai/…, Pro/deepseek-ai/…).
_DEEPSEEK_NAME = re.compile(r"deepseek(?:[-_.]|$)", re.IGNORECASE)
# Models with no off switch, by name on any host: sent none, which would be refused or spend a call.
_ALWAYS_THINKS = re.compile(
    # "Reasoning cannot be turned off for Gemini 3 or Gemini 4 models" (ai.google.dev/gemini-api/docs/openai).
    r"gemini-[3-9]"
    # "`kimi-k3.1-pro` always reasons and does not support the `thinking` parameter"; kimi-k2.7-code: "Only
    # "enabled" is supported" (platform.kimi.ai/docs/api/models-overview.md).
    r"|kimi-k3|kimi-k2\.7-code"
    # "`GLM-5.4` `GLM-5.3` `GLM-5.3-FLASH` series can only be enabled" (docs.z.ai/api-reference/llm/chat-completion).
    r"|glm-5\.[34]"
    # MiniMax-M4 and MiniMax-M3.1-Flash answer `disabled` with a 400 (platform.minimax.io text-openai-api).
    r"|minimax-m4|minimax-m3\.1-flash", re.IGNORECASE)
# Models that refuse a forced tool call, by name on any host, and what it becomes (`Dialect.forced`).
_FORCED = (
    # "Some models return a 400 error for forced tool use: Claude Fable 5.2, Claude Mythos 5.2, Claude Opus 5.5,
    # Claude Sonnet 5.5, Claude Fable 5.1, and Claude Mythos 5.1. Use "auto"" (platform.claude.com openai-sdk).
    (re.compile(r"claude-(?:fable|mythos)-5[-.][12]|claude-(?:opus|sonnet)-5[-.]5", re.IGNORECASE), "forced"),
    # kimi-k2.6 and kimi-k2.7-code: "Passing "required" returns an error" (platform.kimi.ai models-overview).
    (re.compile(r"kimi-k2\.(?:6|7-code)", re.IGNORECASE), "required"),
    # MiniMax-M3.1-Flash "only supports `auto`" (alibabacloud.com model-studio qwen-function-calling).
    (re.compile(r"minimax-m3\.1-flash", re.IGNORECASE), "auto"),
    # DeepSeek: thinking mode answers a forced call 400 (api-docs.deepseek.com/guides/thinking_mode).
    (_DEEPSEEK_NAME, "thinking"),
)
# What LiteLLM gives an assistant message that has no reasoning of its own: one space (litellm/llms/deepseek/chat/
# transformation.py, DeepSeekChatConfig._fill_reasoning_content).
PLACEHOLDER = " "
# https://ai.google.dev/gemini-api/docs/thought-signatures: Gemini 3 and 4 answer 400 when the first function call of
# a step has no signature; for a call the model did not generate, the page gives this value to send in its place.
UNSIGNED = "skip_thought_signature_validator"
# Finish reasons that mean the service stopped the answer itself: DeepSeek's when its inference system runs short
# (https://api-docs.deepseek.com/api/create-chat-completion). Read as an outage (HTTP 503), so the call is handed on
# as any other transient failure is; its words avoid the account words llm._classify_api_error reads.
_CUT_SHORT = {"insufficient_system_resource": "the service ran out of capacity mid-answer"}


def host(url: str) -> Dialect | None:
    """The row of the endpoint's host, or None for an address no row names."""
    name = (urlsplit(url or "").hostname or "").lower()
    for suffix, family_name in HOSTS.items():
        if name == suffix or name.endswith("." + suffix):
            return _BY_NAME[family_name]
    return None


def _named(model: str) -> str:
    """The model's own name, after any vendor/ prefix."""
    return str(model or "").rsplit("/", 1)[-1]


def family(url: str, model: str) -> str:
    """DeepSeek's family, whose needs (`prepare`) hold on any host: its own host, or its name."""
    row = host(url)
    if row is not None and row.name == DEEPSEEK:
        return DEEPSEEK
    return DEEPSEEK if _DEEPSEEK_NAME.match(_named(model)) else ""


# A model's own effort words where they differ from low / medium / high, by name on any host.
_EFFORTS = (
    # https://platform.kimi.ai/docs/guide/use-reasoning-effort: K3 "supports "low", "high", and "max", with "max" as
    # the default". [own choice] the standard level asks for "high" and the deep one for "max".
    (re.compile(r"kimi-k3"), {"medium": "high", "high": "max"}),
)


def effort(model: str, word: str) -> str:
    """The effort word as this model spells it."""
    for pattern, words in _EFFORTS:
        if pattern.match(_named(model)):
            return words.get(word, word)
    return word


# Alibaba's own deployment of Kimi K3, named with no vendor prefix at its host (the `kimi/` ones are Moonshot's,
# passed through). https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions: "kimi-k3.1-pro
# (Alibaba Cloud Bailian deployment) the default is `true`, and it can be set to `false` to turn thinking off", "kimi-k3 accepts `false` to turn thinking off", and of `thinking_budget`
# "kimi-k3.1-pro and kimi-k3 do not support this parameter".
_ALIBABA_KIMI = re.compile(r"kimi-k3(?:\.1-pro)?$", re.IGNORECASE)


def alibaba_kimi(url: str, model: str) -> bool:
    row = host(url)
    return row is not None and row.name == QWEN and bool(_ALIBABA_KIMI.match(str(model or "")))


def always_thinks(model: str, url: str = "") -> bool:
    """Whether the model has no off switch: by its name on any host, but for Alibaba's own Kimi K3, which has one."""
    return bool(_ALWAYS_THINKS.match(_named(model))) and not alibaba_kimi(url, model)


def _forced(url: str, model: str) -> str:
    """What a forced tool call becomes for this model at this host (`Dialect.forced`); the model's own rule first."""
    for pattern, rule in _FORCED:
        if pattern.match(_named(model)):
            return rule
    row = host(url)
    return row.forced if row is not None else ""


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


def _choose(payload: dict, rule: str, thinking: bool) -> None:
    """The request's tool choice as `rule` (`Dialect.forced`) allows it."""
    choice = payload.get("tool_choice")
    while_thinking = thinking and rule in ("thinking", "required+thinking")
    if rule == "auto" and choice == "none":
        # A request that may call no tool, asked as the same request without tools (as llm._tool_round does when
        # `none` is refused).
        payload.pop("tool_choice")
        payload.pop("tools", None)
    elif ((choice == "required" and (rule in ("required", "required+thinking", "forced", "auto") or while_thinking))
          or (isinstance(choice, dict) and (rule in ("forced", "auto") or while_thinking))):
        payload["tool_choice"] = "auto"


def _router(payload: dict) -> None:
    """OpenRouter's `provider.require_parameters`: "Only use providers that support all parameters in your request"
    (https://openrouter.ai/docs/features/provider-routing), so a request with tools, or with reasoning turned on,
    goes to an upstream that takes them rather than to one that ignores them. An off switch alone does not ask for
    it: a model with no reasoning has no upstream taking `reasoning`, and ignoring the switch is what it should do."""
    reasoning = payload.get("reasoning")
    if payload.get("tools") or (isinstance(reasoning, dict) and not reasoning_off(reasoning)):
        provider = payload.get("provider") if isinstance(payload.get("provider"), dict) else {}
        payload["provider"] = {**provider, "require_parameters": True}


def prepare(payload: dict, url: str, off_honoured: bool | None) -> None:
    """The request as the host's row and the model's own needs have it, in place.

    The host's: its output-length field, its fields for every request, its tool choices, and only its own kept
    fields on the messages (`Dialect.keeps`), copied so the turn's own stay as they were. OpenRouter's `provider`
    (`_router`).

    DeepSeek's, on any host, for a request that runs with thinking on
    (https://api-docs.deepseek.com/guides/thinking_mode): a forced tool call is asked as `auto` (`_FORCED`); and with
    tools, every assistant message carries `reasoning_content`, since "the reasoning_content must be fully passed
    back to the API in all subsequent requests" or "the API will return a 400 error". A message without reasoning of
    its own (an earlier turn, a call the app made) gets LiteLLM's placeholder, as its _fill_reasoning_content does for
    every assistant message missing it; LiteLLM fills without tools too, where DeepSeek ignores it, so requests
    without tools are left as they are.

    Gemini's, at Google's host, for a model that always thinks: the first call of every assistant message carries a
    thought signature (`_signed`)."""
    model = str(payload.get("model") or "")
    row = host(url)
    thinking = thinks(payload, off_honoured)
    if row is not None:
        if row.length and "max_tokens" in payload:
            payload[row.length] = payload.pop("max_tokens")
        payload.update(row.always)
        if row.name == OPENROUTER:
            _router(payload)
    _choose(payload, _forced(url, model), thinking)
    kept = KEPT - set(row.keeps if row is not None else ())
    if any(k in m for m in payload.get("messages") or [] for k in kept):
        payload["messages"] = [{k: v for k, v in m.items() if k not in kept} for m in payload["messages"]]
    if row is not None and row.name == GEMINI and always_thinks(model, url):
        payload["messages"] = [_signed(m) for m in payload.get("messages") or []]
    if family(url, model) != DEEPSEEK or not thinking:
        return
    if payload.get("tools"):
        payload["messages"] = [{**m, "reasoning_content": PLACEHOLDER}
                               if m.get("role") == "assistant" and not m.get("reasoning_content") else m
                               for m in payload.get("messages") or []]


def _signed(message: dict) -> dict:
    """An assistant message whose first call carries a thought signature: its own, or Google's stand-in for a call
    the model did not make (one the app made for it, or another model's before a fallback)."""
    calls = message.get("tool_calls")
    if message.get("role") != "assistant" or not calls:
        return message
    extra = calls[0].get("extra_content") if isinstance(calls[0].get("extra_content"), dict) else {}
    google = extra.get("google") if isinstance(extra.get("google"), dict) else {}
    if google.get("thought_signature"):
        return message
    first = {**calls[0], "extra_content": {**extra, "google": {**google, "thought_signature": UNSIGNED}}}
    return {**message, "tool_calls": [first, *calls[1:]]}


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


def failed_choice(body: dict) -> dict | None:
    """The error body of an answer with a choice that failed while it was written, for llm.ProviderError: a 200
    whose choice carries `error` or `finish_reason` "error", OpenRouter's documented shape for a failure after
    generation began (https://openrouter.ai/docs/api-reference/errors: "errors during generation can still appear
    in the body of a 200 response, at the top level or on the choice"). As LiteLLM reads it
    (litellm/llms/openrouter/chat/transformation.py, `_non_streaming_error`): the first such choice, its error's
    code where that is an HTTP status (400-599) else 502, its message where it has one."""
    choices = body.get("choices")
    for choice in choices if isinstance(choices, list) else ():
        if isinstance(choice, dict) and (choice.get("finish_reason") == "error" or choice.get("error")):
            error = choice.get("error") if isinstance(choice.get("error"), dict) else {}
            code, message = error.get("code"), error.get("message")
            return {"error": {
                "code": code if isinstance(code, int) and 400 <= code < 600 else 502,
                "message": message if isinstance(message, str) and message
                else "the service failed while it wrote the answer"}}
    return None


def withheld(body: dict) -> dict | None:
    """The error body of an answer the service's content review withheld whole (finish reason "content_filter",
    no words and no call), for llm.ProviderError: a request-level refusal, which another model may answer
    (Anthropic's handling of a refusal: "retrying it on another ... model"), so the backup gets its one try."""
    choice = (body.get("choices") or [{}])[0]
    choice = choice if isinstance(choice, dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    if choice.get("finish_reason") == "content_filter" and not message.get("content") and not message.get(
            "tool_calls"):
        return {"error": {"code": 400, "message": "content_filter: the service's content review withheld the answer"}}
    return None


def cut_short(body: dict) -> dict | None:
    """The error body of an answer whose finish reason says the service stopped it, for llm.ProviderError."""
    choice = (body.get("choices") or [{}])[0]
    reason = choice.get("finish_reason") if isinstance(choice, dict) else None
    if reason in _CUT_SHORT:
        return {"error": {"code": 503, "message": _CUT_SHORT[reason]}}
    return None
