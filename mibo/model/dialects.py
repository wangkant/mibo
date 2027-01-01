"""What each vendor's API needs beyond plain OpenAI chat completions, applied to every request and answer on the app's
one call path. The rules are data: a host's spelling in data/dialects.json (an unnamed host learns from refusals), a
model's needs on any host in data/modelprofiles.json; only the mechanics live here. `off_honoured` is whether the
ability check saw the off switch honoured at this address, None before a check."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from mibo.home import PACKAGE_DIR
from mibo.model import chatgpt, modelcatalog, modelprofile

# The families code names: DeepSeek's needs hold on any host, OpenRouter's `provider` rule, Gemini's signatures and
# Anthropic's unshown reasoning (abilities.py), and the plan's own address.
DEEPSEEK, OPENROUTER, GEMINI, ANTHROPIC, CHATGPT = "deepseek", "openrouter", "gemini", "anthropic", "chatgpt"
# How a host is spoken to (`Dialect.wire`): Anthropic's Messages API (messages.py) or OpenAI's Responses API (responses.py).
MESSAGES, RESPONSES = "messages", "responses"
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
    cache: tuple[str, ...]
    wire: str
    inline_system: tuple[str, ...]


def _rows(path: Path) -> tuple[Dialect, tuple[Dialect, ...]]:
    """(the generic rule as a row, the hosts' rows)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    def one(row: dict) -> Dialect:
        # A misspelt field must not pass for the default: Dialect refuses a name it does not have.
        merged = {**data["default"], **{k: v for k, v in row.items() if k not in _ABOUT}}
        return Dialect(**{**merged, **{k: tuple(merged[k]) for k in ("hosts", "on", "keeps", "cache", "inline_system")}})
    return one({"name": "", "hosts": []}), tuple(one(row) for row in data["rows"])


_GENERIC, _ROWS = _rows(PATH)
# Path segment -> the wire an address holding it is spoken to in, whatever its host.
_PATHS = {p["segment"]: p["wire"] for p in json.loads(PATH.read_text(encoding="utf-8"))["paths"]}
# Host suffix -> family name; a test points a family at its stand-in's address here.
HOSTS: dict[str, str] = {h: row.name for row in _ROWS for h in row.hosts}
_BY_NAME = {row.name: row for row in _ROWS}
# What a wire keeps of a tool round's answer at any host spoken to in it: the Messages API's thinking blocks, the
# Responses API's items.
_WIRE_KEEPS = {w: next(row.keeps for row in _ROWS if row.wire == w) for w in (MESSAGES, RESPONSES)}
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
    model = str(payload.get("model") or "")
    payload["thinking"] = dict(row.switch)
    if row.switch_effort and modelcatalog.takes_effort(url, model) is not False:
        payload["reasoning_effort"] = word
    # A model older than its host's adaptive switch thinks to a budget (modelprofiles.json budget_thinking).
    older = payload["thinking"].get("type") == "adaptive" and model_profile(url, model)["budget_thinking"]
    if older:
        payload["thinking"]["type"] = "enabled"
    if row.switch_budget or older:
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
    """The row of the endpoint's host, or None for an address no row names. The ChatGPT plan's shares OpenAI's host."""
    if chatgpt.serves(url):
        return _BY_NAME[CHATGPT]
    parts = urlsplit(url or "")
    name = (parts.hostname or "").lower()
    # A server on this computer is told by its port.
    for suffix, family_name in HOSTS.items():
        if suffix in (name, f"{name}:{parts.port}") or name.endswith("." + suffix):
            return _BY_NAME[family_name]
    return None


def wire(url: str) -> str:
    """How the endpoint is spoken to: "" for chat completions, MESSAGES or RESPONSES (`Dialect.wire`); an address whose
    path holds a segment of data/dialects.json `paths` is spoken to in its wire whatever its host."""
    if chatgpt.serves(url):
        return RESPONSES
    path = (urlsplit(url or "").path or "").lower()
    found = next((w for segment, w in _PATHS.items() if re.search(rf"/{re.escape(segment)}(?:/|$)", path)), None)
    if found is not None:
        return found
    row = host(url)
    return row.wire if row is not None else ""


def inline_system(url: str, model: str) -> bool:
    """Whether this model at this address takes a `role: "system"` message after the first where it stands."""
    row = host(url)
    return row is not None and wire(url) == row.wire and any(modelcatalog.fits(one, model) for one in row.inline_system)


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


def effort(url: str, model: str, word: str) -> str:
    """The effort word as this model spells it: its profile's, as the nearest the catalogue lists for it at this address."""
    return modelcatalog.nearest_effort(url, model, model_profile(url, model)["efforts"].get(word, word))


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
        payload.pop("parallel_tool_calls", None)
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
    """The request as the host's row and the model's own needs have it, in place. DeepSeek thinking with tools gets
    `reasoning_content` on every assistant message (a placeholder where none), since its API answers 400 without it."""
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
    kept = KEPT - set(row.keeps if row is not None else ()) - set(_WIRE_KEEPS.get(wire(url), ()))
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


# https://platform.claude.com/docs/en/build-with-claude/prompt-caching: a prefix is kept five minutes, renewed each time
# it is read, and is written only at a mark; a write costs 1.25 times the input price, a read a tenth or less.
# Five minutes for every call, the person's chat too: Claude Code asks the hour (a write at twice the input price) only
# on a subscription's included usage, and five minutes wherever each token is billed, as here
# (code.claude.com/docs/en/prompt-caching, "Which TTL each request gets", read 2027-01-01).
MARK = {"type": "ephemeral"}


def caches(url: str, model: str) -> bool:
    """Whether this model's prompt is cached at this address only where the request marks it (`Dialect.cache`)."""
    return any(modelcatalog.fits(one, model) for one in (host(url) or _GENERIC).cache)


def _marked(message: dict) -> dict | None:
    """The message with its last words marked as an end of the cache; None when it has none ("Empty text blocks
    cannot be cached")."""
    content = message.get("content") or []
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else list(content)
    for n in range(len(parts) - 1, -1, -1):
        if str(parts[n].get("text") or "").strip():
            parts[n] = {**parts[n], "cache_control": MARK}
            return {**message, "content": parts}
    return None


def cached(payload: dict, url: str, repeats: bool = False) -> dict:
    """The request as it is sent where a prompt is cached at marks (`caches`): a conversation with tools, whose rounds
    and turns share their beginning, marked after the system prompt (the tools come before it), after the last message
    before the newest of the person's side, which holds the turn's changing context, and after a round's last result.
    One without tools whose head is sent again and again (`repeats`: the reviewer's) is marked after that head alone.
    `payload` keeps its own messages, so nothing else counts or compares the marked ones."""
    messages = payload.get("messages") or []
    if not messages or not (payload.get("tools") or repeats):
        return payload
    newest = max((n for n, m in enumerate(messages) if m.get("role") == "user"), default=0)
    out = list(messages)
    for end in {0, *([newest - 1] if payload.get("tools") else []), *([len(messages) - 1] if messages[-1].get("role") == "tool" else [])}:
        for at in range(end, -1, -1):
            marked = _marked(messages[at])
            if marked is not None:
                out[at] = marked
                break
    sent = {**payload, "messages": out}
    row = host(url)
    if row is not None and row.name == OPENROUTER:
        # Every request with this head goes to the upstream that holds it ("routing all requests in the session to the
        # same provider to maximize prompt cache hits"); a name made of the head itself says nothing new of the person.
        sent["session_id"] = hashlib.sha256(json.dumps(messages[0], sort_keys=True).encode()).hexdigest()
    return sent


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
    """The error body of a 200 whose choice failed while written (OpenRouter's documented shape, read as LiteLLM does):
    its code if 400-599, else 502; None when no choice failed."""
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
