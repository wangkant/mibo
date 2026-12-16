"""What each vendor's API needs beyond plain OpenAI chat completions, applied to every request and answer on the
app's one call path (llm.ModelClient). Two kinds of rule, both data with the vendor page each comes from; the
mechanics stay here:

- A host's spelling (mibo/data/dialects.json, by the endpoint's host): its thinking switch on and off, its
  output-length field, the tool choices it takes, and what a tool round's answer carries that must go back to it.
  An address no row names keeps the generic rule, learned from what the service refuses
  (endpoints.adapt_rejected_payload).
- A model's needs on any host (a relay, a router or a gateway serves it as its maker does), which models have
  which need being data (mibo/data/modelprofiles.json, read by modelprofile.py): reasoning on every assistant
  message, no off switch, a forced tool call refused, its own effort words, signed calls.

    host(url)                         the host's row, or None
    switch_off(payload, row)          the row's off switch, in place
    switch_on(payload, url, word, budget)
                                      thinking on in the `thinking` spelling, in place
    model_profile(url, model)         the model's profile with the rows of the endpoint's host
    family(url, model)                "deepseek", or "" for any other
    effort(model, word)               the effort word as the model spells it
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

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from mibo.home import PACKAGE_DIR
from mibo.model import modelprofile

# The families code names: DeepSeek's needs hold on any host, OpenRouter's `provider` rule, Gemini's signatures and
# Anthropic's unshown reasoning (abilities.py).
DEEPSEEK, OPENROUTER, GEMINI, ANTHROPIC = "deepseek", "openrouter", "gemini", "anthropic"
PATH = PACKAGE_DIR / "data" / "dialects.json"
# What a row says of where its facts are stated: not part of the rule.
_ABOUT = frozenset({"source", "says", "checked"})
# [own choice] The off switch a gateway in front of a router is sent (llm.thinking_off): any reasoning object
# turning it off.
GATEWAY_OFF = {"enabled": False}


@dataclass(frozen=True)
class Dialect:
    """One row of data/dialects.json (its "about" says what each field means)."""
    name: str
    hosts: tuple[str, ...]
    off: dict | None
    on: tuple[str, ...]
    switch: dict
    switch_effort: bool
    switch_budget: bool
    length: str
    forced: str
    keeps: tuple[str, ...]
    always: dict


def _rows(path: Path) -> tuple[Dialect, tuple[Dialect, ...]]:
    """(the generic rule as a row, the hosts' rows)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    def one(row: dict) -> Dialect:
        # A misspelt field must not pass for the default: Dialect refuses a name it does not have.
        merged = {**data["default"], **{k: v for k, v in row.items() if k not in _ABOUT}}
        return Dialect(**{**merged, "hosts": tuple(merged["hosts"]), "on": tuple(merged["on"]),
                          "keeps": tuple(merged["keeps"])})
    return one({"name": "", "hosts": []}), tuple(one(row) for row in data["rows"])


_GENERIC, _ROWS = _rows(PATH)
# Host suffix -> family name; a test points a family at its stand-in's address here.
HOSTS: dict[str, str] = {h: row.name for row in _ROWS for h in row.hosts}
_BY_NAME = {row.name: row for row in _ROWS}
# Every field some host keeps (`Dialect.keeps`): kept on a tool round's message (loop._round), taken off a request
# to any other host.
KEPT = frozenset(k for row in _ROWS for k in row.keeps)


def reasoning_off(value) -> bool:
    """Whether `reasoning` is one of the off switches the app writes."""
    # A request with no `reasoning` at all carries no switch: a row whose off form has no such field is not a match.
    return value is not None and (
        value == GATEWAY_OFF or any(row.off is not None and row.off.get("reasoning") == value for row in _ROWS))


def switch_off(payload: dict, row: Dialect) -> None:
    """The row's off switch, in place."""
    payload.update(copy.deepcopy(row.off))


def switch_on(payload: dict, url: str, word: str, budget: int) -> None:
    """Thinking on in the `thinking` spelling as the host's row has it, at effort `word` and `budget` tokens, in
    place."""
    row = host(url) or _GENERIC
    payload["thinking"] = dict(row.switch)
    if row.switch_effort:
        payload["reasoning_effort"] = word
    if row.switch_budget:
        payload["thinking"]["budget_tokens"] = budget
        payload.pop("temperature", None)


# What LiteLLM gives an assistant message that has no reasoning of its own: one space (litellm/llms/deepseek/chat/
# transformation.py, DeepSeekChatConfig._fill_reasoning_content).
PLACEHOLDER = " "
# https://ai.google.dev/gemini-api/docs/thought-signatures: Gemini 3 and 4 answer 400 when the first function call of
# a step has no signature; for a call the model did not generate, the page gives this value to send in its place.
UNSIGNED = "skip_thought_signature_validator"
# Finish reasons that mean the service stopped the answer itself: DeepSeek's when its inference system runs short
# (https://api-docs.deepseek.com/api/create-chat-completion). Read as an outage (HTTP 503), so the call is handed on
# as any other transient failure is; its words avoid the account words llm.classify_error reads.
_CUT_SHORT = {"insufficient_system_resource": "the service ran out of capacity mid-answer"}


def host(url: str) -> Dialect | None:
    """The row of the endpoint's host, or None for an address no row names."""
    name = (urlsplit(url or "").hostname or "").lower()
    for suffix, family_name in HOSTS.items():
        if name == suffix or name.endswith("." + suffix):
            return _BY_NAME[family_name]
    return None


def model_profile(url: str, model: str) -> dict:
    """The model's own needs (modelprofile.py), with the rows of this endpoint's host."""
    row = host(url)
    return modelprofile.profile(str(model or ""), row.name if row is not None else "")


def family(url: str, model: str) -> str:
    """DeepSeek's family, whose needs (`prepare`) hold on any host: its own host, or a model whose profile needs
    reasoning on every turn."""
    row = host(url)
    if row is not None and row.name == DEEPSEEK:
        return DEEPSEEK
    return DEEPSEEK if model_profile(url, model)["reasoning_every_turn"] else ""


def effort(model: str, word: str) -> str:
    """The effort word as this model spells it."""
    return modelprofile.profile(str(model or ""))["efforts"].get(word, word)


def always_thinks(model: str, url: str = "") -> bool:
    """Whether the model has no off switch."""
    return model_profile(url, model)["always_thinks"]


def _forced(url: str, model: str) -> str:
    """What a forced tool call becomes for this model at this host (`Dialect.forced`); the model's own rule first."""
    row = host(url)
    return model_profile(url, model)["forced"] or (row.forced if row is not None else "")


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
        # A request that may call no tool, asked as the same request without tools (as ModelClient.tool_round does when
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
    (https://api-docs.deepseek.com/guides/thinking_mode): a forced tool call is asked as `auto` (`_forced`); and with
    tools, every assistant message carries `reasoning_content`, since "the reasoning_content must be fully passed
    back to the API in all subsequent requests" or "the API will return a 400 error". A message without reasoning of
    its own (an earlier turn, a call the app made) gets LiteLLM's placeholder, as its _fill_reasoning_content does for
    every assistant message missing it; LiteLLM fills without tools too, where DeepSeek ignores it, so requests
    without tools are left as they are.

    Gemini's, at Google's host, for a model whose profile signs its calls: the first call of every assistant message carries a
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
    if row is not None and row.name == GEMINI and model_profile(url, model)["signs_calls"]:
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
