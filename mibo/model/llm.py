"""Calling the models: clients, endpoints, retries and fallback."""
from __future__ import annotations

import asyncio
import contextvars
import email.utils
import json
import logging
import math
import random
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple
from urllib.parse import urlsplit

from mibo.model import abilities, chatgpt, context, dialects, llmstream, spend, transport, turns
from mibo.model.answer import answer_text, as_written
from mibo.model.endpoints import (
    MODEL_PROBLEMS,
    PICTURE,
    PLAN_PROBLEMS,
    PROBLEMS,
    adapt_rejected_payload,
    chat_completions_url,
    endpoint_for,
    leave_out,
    model_problem,
    refused_pictures,
    without_pictures,
)
from mibo.model.modelfacts import Facts
from mibo.model.usage import UsageBook
from mibo.text import secretwords

if TYPE_CHECKING:
    import openai

logger = logging.getLogger("agent")

# max_tokens for `ModelClient.ask` that means the answer's room in the model's budget (context.budget), thinking included.
FROM_BUDGET = 0

# What the calls in this task are for, as counted in the usage tally
# (usage.PURPOSES); a context, so no caller of `ModelClient.ask` needs a new argument.
# Set while a request carries a picture of a window on their screen: the question that allowed it named the model
# service it goes to (desk/panel.Desk.service), so the request is never moved to a fallback served elsewhere.
home_only: contextvars.ContextVar[bool] = contextvars.ContextVar("model_call_home_only", default=False)
call_purpose: contextvars.ContextVar[str] = contextvars.ContextVar(
    "model_call_purpose", default="other")
# Where a call notes the model that answered it, the fallback when it took over ("model"): a round's guardrails are that
# model's (engine/loop.py, guards.resolve); and of a plain answer, whether it was cut off at its length limit ("cut") and its
# words as they were ("written"). A dict, so a call run in a task of its own (asyncio.wait_for) still reaches it.
ANSWERED: contextvars.ContextVar[dict | None] = contextvars.ContextVar("model_answered", default=None)


@contextmanager
def purpose(label: str) -> Iterator[None]:
    """The model calls made inside are counted under `label`."""
    token = call_purpose.set(label)
    try:
        yield
    finally:
        call_purpose.reset(token)


# A failed call is asked again on the same model on the OpenAI Python SDK's schedule (src/openai/_constants.py and
# `_calculate_retry_timeout` in src/openai/_base_client.py, github.com/openai/openai-python, read 2026-12-04):
# DEFAULT_MAX_RETRIES = 2 tries more (LLM_MAX_RETRIES in config/settings.py sets a count for every call),
# INITIAL_RETRY_DELAY = 0.5 s doubled for each one up to MAX_RETRY_DELAY = 8.0 s, less a random 0-25 %; a stated
# Retry-After is waited instead up to MAX_RETRY_AFTER_DELAY = 2 * 60 s, and a longer one is not waited at all
# (`_should_retry`).
_RETRY_FIRST_S, _RETRY_MAX_S, _RETRY_AFTER_MAX_S, _SDK_RETRIES = 0.5, 8.0, 120.0, 2
# The person's reply is asked again on dsh's schedule (packages/llm/llm/src/retry-policy.ts: DEFAULT_MAX_RETRIES = 5,
# DEFAULT_MAX_DELAY_MS = 10_000), between Codex's request_max_retries 4 and stream_max_retries 5
# (developers.openai.com/codex/config-reference). A scheduled run nobody waits on keeps asking for as long as its own
# time allows, as dsh's "always" mode (packages/llm/llm-retry/README.md) and Claude Code's CLAUDE_CODE_RETRY_WATCHDOG
# (code.claude.com/docs/en/env-vars) do for unattended work, once no backup is left: dsh's always mode lets downstream
# recovery go first, and Claude Code moves to a set fallback model rather than retrying on; read 2027-01-01.
_REPLY_RETRIES, _PATIENT_MAX_S = 5, 10.0
# Limits on requests and tokens are counted by the minute (platform.openai.com/docs/guides/rate-limits: RPM, TPM), and
# OpenRouter's and DeepSeek's 429s often name no time: a reply with no backup to go to is asked for again until a minute
# has gone by, the chat saying what it waits for.
_THROTTLED_S = 60.0
# The seconds a model known to reason may say nothing once its answer has begun: OpenAI's chat completions never show
# that it is thinking. Codex waits as long (`stream_idle_timeout_ms`, 300000: developers.openai.com/codex/config-reference).
_REASONING_S = 300.0
# [own choice] The longest a 429's Retry-After keeps a model out after the fallback took over: a day, the bound
# LLM_RATE_LIMIT_COOLDOWN_S itself has (config/settings.py), so a far-off number in it cannot keep the model out for good.
_PARK_MAX_S = 86_400.0
# [own choice] How long a model is kept out after the fallback took over from it, on gRPC's connection backoff
# (github.com/grpc/grpc, doc/connection-backoff.md, read 2026-12-04: MULTIPLIER = 1.6, MAX_BACKOFF = 120 seconds, and
# the backoff "should be reset ... when ... this connection was accepted by the server"): the settings' cooldown
# (LiteLLM's 5 s, config/settings.py) or the seconds its failed tries just took, whichever is longer, so a hung model is not
# back before the next message to cost it the same wait; each further hand-over with no answer from it in between
# multiplies the last stay by MULTIPLIER up to MAX_BACKOFF, never below what the tries took; an answer from it
# resets it. A 429's stated Retry-After is taken instead.
_PARK_MULTIPLIER, _PARK_BACKOFF_MAX_S = 1.6, 120.0


def _now() -> float:
    """The clock a model's stay out is counted on (a test moves it)."""
    return time.time()

# A refusal that speaks of tools, in the start of its body.
_TOOL_WORDS = re.compile(r"tool|function", re.IGNORECASE)
# A refusal that names the stream ("stream", "streaming", "stream_options"), and not a proxy's "upstream".
_STREAM_WORDS = re.compile(r"(?<![a-z])stream", re.IGNORECASE)


def _host(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def thinking_off(payload: dict, url: str, takes_thinking, lowest: str = "") -> dict:
    """Ask the model behind `url` to skip hidden reasoning in the spellings it accepts; a model with no off switch is
    asked for the `lowest` effort it takes. `takes_thinking` None sends the switch to find out, so only a caller that
    survives its refusal passes it."""
    model = str(payload.get("model") or "")
    row = dialects.host(url)
    router = row is not None and row.name == dialects.OPENROUTER
    if dialects.always_thinks(model, url):
        # Its least effort instead: left out, it thinks at its own default, the highest on Kimi K3, GLM-5.4 and MiniMax-M4.
        if lowest:
            payload.update({"reasoning": {"effort": lowest}} if router else {"reasoning_effort": lowest})
        return payload
    if row is not None and row.off is not None:
        dialects.switch_off(payload, row)
    else:
        if takes_thinking is not False:
            payload["thinking"] = {"type": "disabled"}
        # A vendor/model name on an address with no row is most often a gateway in front of a router (LiteLLM, a
        # local pass-through to OpenRouter), which ignores `thinking`: it gets the router's switch as well.
        if "/" in model:
            # The exclude/max_tokens form is 400-rejected by some upstreams.
            payload["reasoning"] = dict(dialects.GATEWAY_OFF)
    if lowest and not router:
        payload["reasoning_effort"] = lowest
    return payload


def _picked(body: dict) -> tuple[str, str]:
    """(the answer's words, its finish_reason) from a chat completion's body."""
    choice = (body.get("choices") or [{}])[0]
    finish = choice.get("finish_reason", "?")
    return answer_text(choice.get("message") or {}, finish == "length"), finish


def _hidden_reasoning(body: dict) -> str:
    """The answer's reasoning, only to decide on a retry and never to take text from: salvaging a reasoning fragment
    would cross the protocol boundary. `reasoning` is OpenRouter's and Ollama's spelling."""
    message = (body.get("choices") or [{}])[0].get("message") or {}
    return str(message.get("reasoning_content") or message.get("reasoning") or "").strip()


def _starved(text: str, finish: str, json_object: bool) -> bool:
    """Cut off at the token cap with no visible text, or with a half-written JSON object the parser would drop."""
    if finish != "length":
        return False
    if not text:
        return True
    if json_object:
        try:
            json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return True
    return False


def _log_cache(usage: dict, model: str) -> None:
    """The prompt cache's hits, in DeepSeek's and the OpenAI-style spelling; logged at hit=0 too, since a zero hit
    rate is what is worth noticing."""
    hit = usage.get("prompt_cache_hit_tokens")
    miss = usage.get("prompt_cache_miss_tokens")
    if hit is None and isinstance(usage.get("prompt_tokens_details"), dict):
        hit = usage["prompt_tokens_details"].get("cached_tokens")
    prompt = usage.get("prompt_tokens")
    if prompt or hit or miss:
        logger.info("[Agent] cache: hit=%s miss=%s in=%s (model=%s)", hit or 0, miss, prompt, model)


def _error_of(e: BaseException) -> dict | list | str | None:
    """The error object of a failed answer: the SDK's `body` (the `error` object, or the whole body where a host sends no
    such object, as SiliconFlow does), out of the list that Gemini's compatible endpoint puts it in
    (discuss.ai.google.dev/t/82899)."""
    body = getattr(e, "body", None)
    if isinstance(body, list) and body and isinstance(body[0], dict):
        body = body[0].get("error") or body[0]
    return body


def _sentence(error: dict) -> str:
    """An error object's own words: its message, or that of the service behind a router which only passes it on
    (OpenRouter's "Provider returned error" with the answer it got in `metadata.raw`)."""
    raw = error["metadata"].get("raw") if isinstance(error.get("metadata"), dict) else None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if isinstance(raw, dict):
        inner = raw.get("error") if isinstance(raw.get("error"), dict) else raw
        raw = inner.get("message")
    told = raw or error.get("message") or error.get("detail")
    return told if isinstance(told, str) else ""


def _said(e: openai.APIStatusError | ProviderError) -> str:
    """The service's own words in a failed answer: its error's (`_sentence`), or a body of plain words, not a proxy's page."""
    error = _error_of(e)
    if isinstance(error, dict):
        return _sentence(error)
    return error if isinstance(error, str) and "<" not in error else ""


def _provider_message(e: BaseException) -> str:
    """The provider's own message, code and type from an error body (`_error_of`)."""
    body = _error_of(e)
    if isinstance(body, str):
        # `{"error": "..."}` is the provider's message; a plain-text body may echo the request.
        return body[:300] if e.response.text.lstrip().startswith("{") else ""
    if not isinstance(body, dict):
        return ""
    return " ".join((_sentence(body), *(str(body.get(k) or "") for k in ("code", "type"))))[:300]


def _error_text(e: BaseException) -> str:
    """The error's words, lowercased: the whole body only on a status about the account, the provider's message
    on a refused request (where Gemini says the key is wrong and Claude or DashScope that the balance is gone),
    and nothing of a 5xx body, which describes an outage."""
    import openai  # noqa: PLC0415 heavy

    if not isinstance(e, openai.APIStatusError):
        return str(e).lower()
    status = e.status_code
    words = ""
    if status in (401, 402, 403, 429):
        words = e.response.text[:500]
    elif status in (400, 404, 422):
        words = _provider_message(e)
    return f"http {status} {words}".lower()


def _retry_after(e: BaseException) -> float | None:
    """The seconds a failed answer asks to be left alone, as the SDK reads them (`_parse_retry_after_header`):
    `retry-after-ms`, then `retry-after` in seconds, then `retry-after` as an HTTP date (RFC 9110, through
    email.utils.parsedate_tz as the SDK does); then OpenRouter's `X-RateLimit-Reset`, milliseconds since 1970, which an
    error sent inside a 200 carries in its metadata (openrouter.ai/docs/api/reference/limits); then the "retryDelay"
    ("53s") among the details of Google's errors (google.rpc.RetryInfo). None where it states none."""
    headers = getattr(getattr(e, "response", None), "headers", None) or {}
    if isinstance(e, ProviderError) and isinstance(e.body.get("metadata"), dict):
        headers = {str(k).lower(): str(v) for k, v in (e.body["metadata"].get("headers") or {}).items()}
    for name, unit in (("retry-after-ms", 1000.0), ("retry-after", 1.0)):
        try:
            seconds = float(headers.get(name) or "nan") / unit
        except ValueError:
            continue
        if math.isfinite(seconds):
            return seconds
    date = email.utils.parsedate_tz(str(headers.get("retry-after") or ""))
    if date is not None:
        return email.utils.mktime_tz(date) - time.time()
    # Of thirteen digits only: other services give seconds or a length of time under names like it.
    reset = str(headers.get("x-ratelimit-reset") or "")
    if re.fullmatch(r"\d{13}", reset):
        return int(reset) / 1000 - time.time()
    error = _error_of(e)
    details = error.get("details") if isinstance(error, dict) else None
    delays = (re.fullmatch(r"(\d+(?:\.\d+)?)s", str(one.get("retryDelay") or ""))
              for one in details or [] if isinstance(one, dict))
    return next((float(found[1]) for found in delays if found), None)


class ProviderError(Exception):
    """An error a provider sent inside a 200, such as OpenRouter's upstream
    failure; `status_code` routes it as the same HTTP status would."""

    def __init__(self, body: dict) -> None:
        error = body.get("error")
        self.body = error = error if isinstance(error, dict) else {"message": str(error or "")}
        code = error.get("code")
        try:
            self.status_code = int(code) if code is not None else None
        except (TypeError, ValueError):
            self.status_code = None
        message = _sentence(error)[:300] or "the answer had no choices"
        super().__init__(f"provider error {code}: {message}" if code is not None
                         else f"provider error: {message}")


class NoReply(ValueError):
    """A turn without words for a reason of its own: "empty" (the model wrote none), "window_small" (its window cannot
    hold the chat's set-up)."""

    def __init__(self, kind: str, words: str) -> None:
        super().__init__(words)
        self.kind = kind


class Failure(NamedTuple):
    """What ended a reply, as the chat names it (workspace.PROBLEM_CODES): its `kind`, one of endpoints.PROBLEMS, a
    NoReply's, or "unreached", "timeout", "down" and "rejected", "" where nothing is known; the service's own sentence
    where the kind does not say it all; and when the service takes requests again, 0 where it did not say."""
    kind: str
    said: str = ""
    until: float = 0.0


def classify_error(e: BaseException) -> str:
    """The recovery for a failed call: "rate_limit" (cool down, fallback now), "transient" (fallback now; also anything
    unknown), "fatal_auth" (re-raise), or "fatal_request" (no retry, but a fallback model may work)."""
    # The status the SDK's error or ProviderError carries; a connection error has none.
    status = getattr(e, "status_code", None)
    msg = _error_text(e)
    # Before the 429 check: OpenAI, Kimi and Zhipu answer an exhausted
    # quota with a 429; a wrong Gemini key is a 400.
    problem = model_problem(status, msg)
    if status == 402 or problem in ("no_balance", "key", *PLAN_PROBLEMS):
        return "fatal_auth"
    if problem == "context":
        return "fatal_request"
    if status in (429, 529) or any(k in msg for k in (
            "rate limit", "rate_limit", "too many requests", "overloaded")):
        return "rate_limit"
    if problem in ("refused", "region", *MODEL_PROBLEMS):
        return "fatal_request"
    if status in (401, 403) or any(k in msg for k in (
            "invalid api key", "authentication", "insufficient",
            "balance", "quota", "billing")):
        return "fatal_auth"
    if status in (400, 404, 422) or any(k in msg for k in (
            "model not found", "bad request", "invalid request", "unprocessable")):
        return "fatal_request"
    return "transient"


def problem_of(e: BaseException) -> str:
    """What the service said was wrong with a call that failed as `e`: a key of endpoints.PROBLEMS, or ""."""
    return model_problem(getattr(e, "status_code", None), _error_text(e))


def withheld(e: BaseException) -> bool:
    """Whether a service refused a request for what it says: its content review, or a refusal in words of its own that
    name neither the model nor the room."""
    return classify_error(e) == "fatal_request" and problem_of(e) not in ("context", *MODEL_PROBLEMS)


class UsageTally:
    """The service's per-model tally the page shows (usage.py), opened at the first answer and written soon after
    each; a tally that cannot be kept never costs the call."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.book: UsageBook | None = None
        self._flush: asyncio.TimerHandle | None = None

    def __call__(self, model: str, body: dict) -> None:
        # A scheduled run's own tally, for its record.
        turns.spend(model, body.get("usage"))
        if self.book is None:
            try:
                self.book = UsageBook(self.path)
            except OSError as e:
                logger.debug("[Agent] model use tally not read: %s", e)
                return
        book = self.book
        now = time.time()
        book.add(model, body.get("usage"), now, call_purpose.get())
        wait = book.due(now)
        try:
            if not wait:
                book.flush_soon(now)
            elif not self._flush:
                def later() -> None:
                    self._flush = None
                    try:
                        book.flush_soon(time.time())
                    except (OSError, RuntimeError) as e:
                        logger.debug("[Agent] model use tally not written: %s", e)
                self._flush = asyncio.get_running_loop().call_later(wait, later)
        except (OSError, RuntimeError) as e:
            logger.debug("[Agent] model use tally not written: %s", e)

    def flush(self) -> None:
        if self.book is not None:
            self.book.flush(time.time())


class ModelClient:
    """Asks the models of one configured service: the primary model's endpoint and a fallback's, the same model asked
    again on the SDK's schedule, then the fallback; what each endpoint refuses learned and kept; each answered request
    handed to `count` (model, body) for its tally; records read from and kept in the `runtime` folder (abilities.py,
    context.py, spend.py), None for none."""

    def __init__(self, base_url: str, api_key: str, model: str, *, fallback_model: str, fallback_base_url: str,
                 fallback_api_key: str, fallback_thinking: bool, timeout_s: float, max_retries: int | None,
                 rate_limit_cooldown_s: float, fallback_duration_s: float, context_window: int,
                 runtime: Path | None, count) -> None:
        self.base_url, self.api_key, self.model = base_url, api_key, model
        self.fallback_model = fallback_model
        self.fallback_base_url = fallback_base_url
        self.fallback_api_key = fallback_api_key
        self.fallback_thinking = fallback_thinking
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.rate_limit_cooldown_s = rate_limit_cooldown_s
        self.fallback_duration_s = fallback_duration_s
        # The context window the person set (CONTEXT_WINDOW); 0 when they did not.
        self.context_window = context_window
        self.runtime = runtime
        self.count = count
        # What each endpoint has shown it refuses or takes, learned per process: ("thinking", url, model) -> bool,
        # and (field, url, model) -> True for a `max_tokens` or `temperature` it refused.
        self.quirks: dict = {}
        # The (url, model, role) whose marked messages were answered (dialects.cached): a relay may take marks on the
        # system prompt and refuse them on a tool's result.
        self.marks_taken: set[tuple[str, str, str]] = set()
        # Error-driven fallback, per model name: armed only by throttling and outages, never by one refused request.
        self.unreachable_until: dict[str, float] = {}
        # The last stay out per model since it last answered (`_PARK_MULTIPLIER`).
        self._stays: dict[str, float] = {}
        # The (host, "billing" or "auth") problems already said once (`report_fatal`).
        self._fatal_reported: set = set()
        # The primary model failed to answer, until it answers again: what the page's status shows.
        self.unreachable = False
        # When an answer last came empty at every budget: what the background memory's health line reads.
        self.starved_at = 0.0
        # What the count learned per (url, model) in this process (context.py): the anchor, the ratio, an overflow's
        # window.
        self.learned: dict[tuple[str, str], dict] = {}
        # Measured afresh (abilities.check): refusals are neither folded in from the record nor kept to it.
        self.fresh = False
        # The stamp of the record whose refusals were last folded into `quirks` (abilities.seed).
        self.seeded: tuple | None = None
        # The first refusal (status, text) an ability check's call met (abilities._post).
        self.check_refusal: tuple[int, str] | None = None
        # The spending limit's pause already logged (spend.paused_for).
        self.paused_said = False
        # The pictures a service did not take (endpoints.refused_pictures): a task's later rounds carry the same ones.
        self.untaken: dict[int, str] = {}
        # Whether the (url, model) says when a streamed answer is over (`_says_end`): so once it did, not where its first
        # one did not.
        self.says_end: dict[tuple[str, str], bool] = {}

    def _retries(self, backed: bool) -> tuple[float, float]:
        """(tries more, the longest wait between them) for the call made now: LLM_MAX_RETRIES where it is set; else a
        scheduled run nobody watches, with no backup to go to (`backed`), as many as its time allows, the person's reply
        `_REPLY_RETRIES`, and the SDK's for the rest."""
        if self.max_retries is not None:
            return self.max_retries, _RETRY_MAX_S
        if turns.alone() and not backed and turns.time_left() is not None:
            return math.inf, _PATIENT_MAX_S
        if call_purpose.get() == "reply":
            return _REPLY_RETRIES, _PATIENT_MAX_S
        return _SDK_RETRIES, _RETRY_MAX_S

    def _retry_wait(self, e: BaseException, failed: int, since: float, throttled: bool, backed: bool) -> float | None:
        """The seconds to wait before asking the same model again after `e`, its `failed`-th failure in a row, on
        the SDK's schedule (`_RETRY_FIRST_S`) up to the call's longest wait (`_retries`); None when it is not asked
        again: its retries are spent, and for a reply held up by a limit alone (`throttled`) a minute since it was first
        asked, `since`, too; the answer asks for a longer wait than the SDK keeps; or the turn could no longer wait out
        a whole answer."""
        retries, longest = self._retries(backed)
        if failed > retries and not (throttled and retries and _now() - since < _THROTTLED_S):
            return None
        if (getattr(getattr(e, "response", None), "headers", None) or {}).get("x-should-retry") == "false":
            return None
        stated = _retry_after(e)
        if stated is not None and stated > _RETRY_AFTER_MAX_S:
            return None
        wait = stated if stated is not None and stated > 0 else (
            min(_RETRY_FIRST_S * 2 ** (failed - 1), longest) * (1 - 0.25 * random.random()))
        left = turns.time_left()
        # [own choice] Another try is worth its wait only with a whole answer's time (LLM_TIMEOUT_S) left in the
        # turn after it; else the fallback, or the failure line, comes now rather than when the turn runs out.
        if left is not None and left - wait < self.timeout_s:
            return None
        return wait

    def endpoint_for(self, model: str) -> tuple[str, str]:
        """(chat-completions URL, API key) for one model name; the fallback may have its own endpoint."""
        base, key = endpoint_for(
            model, primary_model=self.model, fallback_model=self.fallback_model,
            base_url=self.base_url, api_key=self.api_key,
            fallback_base_url=self.fallback_base_url,
            fallback_api_key=self.fallback_api_key)
        return chat_completions_url(base), key

    def thinking_verdict(self, url: str, model: str):
        """Whether `model` at `url` takes DeepSeek's `thinking` switch: True,
        False, or None when unknown (others 400 it rather than ignore it). What
        the endpoint answered wins; then the catalogue: a switch for a model with
        one, none for a model that does not reason or is lowered by effort."""
        # The person's LLM_FALLBACK_THINKING is the default, for the fallback's host alone.
        default = True if (self.fallback_thinking
                           and _host(url) == _host(self.fallback_base_url or self.base_url)) else None
        return Facts(url, model, seen=self.quirks).thinking_switch(default)

    def thinking_off(self, payload: dict, url: str) -> dict:
        """`thinking_off` with what this endpoint has shown so far; an unknown
        one is sent `thinking`, and `post` remembers its answer."""
        model = str(payload.get("model") or "")
        lowest = Facts(url, model).lowest_effort()
        if dialects.always_thinks(model, url) or lowest not in ("", "none"):
            # It thinks within max_tokens all the same: without room for it a short answer comes back empty.
            room = payload["max_tokens"] + abilities.LEVELS["probe"][1]
            payload["max_tokens"] = min(room, context.known_output(self, url, model) or room)
        return thinking_off(payload, url, self.thinking_verdict(url, model), lowest)

    def _apply_quirks(self, facts: Facts, payload: dict) -> None:
        """Spell `payload` the way its service has shown it accepts."""
        # What the abilities check and the other process learned (abilities.py).
        abilities.seed(self)
        if facts.refused("thinking"):
            payload.pop("thinking", None)
        if facts.refused("max_tokens") and "max_tokens" in payload:
            payload["max_completion_tokens"] = payload.pop("max_tokens")
        if facts.fixed_temperature():
            payload.pop("temperature", None)
        if facts.refused("reasoning") and dialects.reasoning_off(payload.get("reasoning")):
            payload["reasoning"] = {"effort": "minimal"}
        if facts.refused("reasoning_switch") and dialects.reasoning_off(payload.get("reasoning")):
            payload.pop("reasoning")
        if facts.refused("images"):
            without_pictures(payload)
        elif self.untaken:
            leave_out(payload, self.untaken)
        if facts.refused("response_format"):
            payload.pop("response_format", None)
        if facts.refused("enable_thinking"):
            payload.pop("enable_thinking", None)
        if facts.refused("reasoning_effort_none") and payload.get("reasoning_effort") == "none":
            payload["reasoning_effort"] = "low"
        if facts.refused("reasoning_effort"):
            payload.pop("reasoning_effort", None)
        if facts.refused("parallel_tool_calls"):
            payload.pop("parallel_tool_calls", None)

    def reply_effort(self, url: str, model: str):
        """(level, parameter) when this reply call should think at the level chosen
        in the composer (abilities.py); None leaves thinking as the call asks."""
        if call_purpose.get() != "reply":
            return None
        return abilities.reply_effort(self.runtime, url, model)

    def _setting(self, model: str) -> int:
        """The person's CONTEXT_WINDOW as `model`'s window: every model's but a fallback served apart
        (endpoints.endpoint_for)."""
        return 0 if model == self.fallback_model and model != self.model else self.context_window

    def budget(self, url: str, model: str, effort=None, fixed: int = 0) -> context.Budget:
        """The request budget of `model` at `url` (context.py), replies thinking at `effort`'s level, with `fixed`
        tokens of system prompt and tool definitions; a window past context.WINDOW_MOST is used up to it unless set."""
        window, source = context.known_window(self, url, model, self._setting(model))
        return context.budget(window if source == "setting" else min(window, context.WINDOW_MOST),
                              effort[0] if effort else "", fixed, context.known_output(self, url, model),
                              dialects.model_profile(url, model)["prefix_cache"])

    def remember_refusal(self, url: str, model: str, field: str) -> None:
        # A refused `thinking` is learned as False (no switch); every other field as True (refused).
        self.quirks[(field, url, model)] = field != "thinking"
        abilities.note_quirk(self, url, model, field, self.quirks[(field, url, model)])
        instead = {"max_tokens": "sending max_completion_tokens instead",
                   "reasoning": "asking for the lowest effort instead",
                   "images": "sending the words alone",
                   "tools": "answering without them",
                   "response_format": "asking for JSON in the prompt alone",
                   "reasoning_effort_none": "asking for low effort instead",
                   "stream": "asking for the answer whole instead",
                   "cache_control": "paying for the whole prompt each time"}.get(field, "leaving it out")
        logger.info("[Agent] %s does not take `%s` for model %s; %s from now on",
                    _host(url) or url, field, model, instead)

    @staticmethod
    def _reply_turn() -> turns.Turn | None:
        """The turn whose reply the model call made now is, or None: a message of the person's (not a scheduled
        task's run), in the reply's own call and not a helper's."""
        turn = turns.current_turn.get()
        if turn is None or turn.run is not None or call_purpose.get() != "reply" or not turns.reasoning_shown.get():
            return None
        return turn

    @staticmethod
    def _reasons(facts: Facts, payload: dict) -> bool:
        """Whether the request goes to a model known to reason and asks it with thinking on."""
        return facts.reasons() and dialects.thinks(payload, facts.off_honoured)

    def _shorter(self, url: str, model: str, payload: dict, e: openai.APIStatusError) -> bool:
        """Whether the answer's room was lowered to what the refusal `e` states: the most the model writes, kept from
        now on, or what the account still pays for, for this request alone."""
        room = next((k for k in ("max_tokens", "max_completion_tokens") if payload.get(k)), "")
        if not room or e.status_code not in (400, 402, 422):
            return False
        # Without the model's name, whose digits are no count, as an error's code is none.
        text = _said(e).replace(model, " ")
        if e.status_code == 402:
            most = context.affordable(text)
        elif (most := context.stated_output(text, payload[room])) and not _STREAM_WORDS.search(text):
            # Not the model's where it is of an answer sent whole (Fireworks: over 4096 tokens "must have stream=true").
            context.writes_at_most(self, url, model, most)
        if not 0 < most < payload[room]:
            return False
        logger.info("[Agent] %s takes at most %d tokens of answer for model %s (HTTP %d); asked again with that",
                    _host(url) or url, most, model, e.status_code)
        payload[room] = most
        return True

    def _says_end(self, url: str, model: str, said: bool) -> bool:
        """Whether a stream just read holds a whole answer (llmstream.completion): the service `said` so, or never has,
        this being its second that did not."""
        known = self.says_end.get((url, model))
        self.says_end[(url, model)] = said or bool(known)
        return said or known is False

    async def post(self, url: str, key: str, payload: dict, *,
                   timeout: float, retries: int = 0, shown: bool = False) -> dict:
        """One chat completion: the body as a dict, or raises the SDK's APIStatusError. A 400 refusing a field is resent
        without it and remembered; `shown` streams the reply, and a refused stream is asked whole."""
        import openai  # noqa: PLC0415 heavy

        model = str(payload.get("model") or "")
        facts = Facts(url, model, self.runtime, self.quirks)
        self._apply_quirks(facts, payload)
        # Whether the check saw this address honour the off switch (abilities._measure_json); None before a check.
        off_honoured = facts.off_honoured
        asking = ("thinking" in payload
                  and self.thinking_verdict(url, model) is None)
        refused: list[str] = []
        # OpenRouter answers 404 ("no endpoints found that support image input") for pictures to a model without eyes.
        pictured = any(isinstance(m.get("content"), list) for m in payload.get("messages") or [])
        completions = transport.completions(url, key, retries)
        # Every round of a reply is read as it comes, a scheduled run's and a helper's too: the service's silence is
        # then timed between pieces, and a long answer (a file written in one call) is not cut at the read timeout
        # and asked for again. Only the person's own reply is heard by its turn.
        turn = self._reply_turn() if shown else None
        streaming = shown and call_purpose.get() == "reply" and ("stream", url, model) not in self.quirks
        # A reply whose reasoning is shown has any unnamed refusal read as the stream's; every other stream is taken
        # to be refused where the service says so, and is otherwise tried whole once (`unnamed`).
        guessed = turn is not None and self._reasons(facts, payload)
        # A wire behind an adapter (the ChatGPT plan's, the Responses and Messages APIs) is always asked as a stream, so none
        # of its refusals is the stream's.
        whole_too = not dialects.wire(url)
        # The stream was refused, and nothing else of the request was changed since.
        whole_only = False
        # A streamed request's 400 that named nothing, while the same request is tried whole: the stream may be what
        # was refused in words of the service's own (before every reply was read as it comes, such a call was sent
        # whole and answered). The request's own fault when that is refused too, and raised as it first came. A
        # refusal that speaks of tools is the round's to read (`tool_round`), and is not tried whole.
        unnamed: openai.APIStatusError | None = None
        marks = not facts.refused("cache_control") and dialects.caches(url, model)
        # The status that answered a request marked where this address never took marks, while it is tried without them.
        unmarked = 0
        # A call given less than a whole one's time keeps to it.
        silent = _REASONING_S if timeout >= self.timeout_s and self._reasons(facts, payload) else 0.0
        for tries_left in range(4 + marks, -1, -1):
            # Again on each try: a resend without a refused switch may now run with thinking on.
            dialects.prepare(payload, url, off_honoured)
            sent = dialects.cached(payload, url, repeats=call_purpose.get() == "operate") if marks else payload
            marked = {(url, model, m["role"]) for m, was in zip(sent["messages"], payload["messages"]) if m is not was}
            if turn is not None:
                turn.hear_start()
            try:
                if streaming:
                    body = await llmstream.completion(completions, transport.args({**sent, **llmstream.ASK}),
                                                      timeout, turn.hear if turn is not None else (lambda *_: None),
                                                      silent=silent, says_end=lambda said: self._says_end(url, model, said))
                else:
                    body = (await completions.create(**transport.args(sent), timeout=timeout)).to_dict()
                break
            except openai.APIStatusError as e:
                if tries_left and self._shorter(url, model, payload, e):
                    continue
                if (tries_left and not marked <= self.marks_taken
                        and (e.status_code < 500 or dialects.host(url) is None)
                        and model_problem(e.status_code, e.response.text) in ("", "not_found")
                        and not adapt_rejected_payload(dict(payload), e.response.text)):
                    # Nothing says yet that this address takes marks, and no other field was named: a relay no row
                    # knows may refuse them in any words, or fail on them.
                    marks, unmarked = False, e.status_code
                    continue
                # Refused without marks too: they were not what was refused, or not alone. Asked about again next time.
                unmarked = 0
                # It answers 404 the same way when no host of the model takes JSON mode.
                if e.status_code not in (400, 422) and not (
                        e.status_code == 404 and (pictured or "response_format" in payload
                                                  or dialects.reasoning_off(payload.get("reasoning")))):
                    raise
                field = adapt_rejected_payload(payload, e.response.text)
                if field == PICTURE:
                    # Of the pictures sent, not of what the model takes: nothing is learned of the model.
                    self.untaken.update(refused_pictures(payload, e.response.text))
                    leave_out(payload, self.untaken)
                elif field:
                    # The service named the field it refuses: known from now on, to a call made beside this one too.
                    self.remember_refusal(url, model, field)
                elif (streaming and whole_too and tries_left and not model_problem(e.status_code, e.response.text)
                      and (guessed or _STREAM_WORDS.search(e.response.text))):
                    # No field named and nothing known of the failure: the stream may be what is refused.
                    streaming, whole_only = False, True
                    continue
                elif (streaming and whole_too and tries_left and e.status_code in (400, 422)
                      and not model_problem(e.status_code, e.response.text)
                      and not _TOOL_WORDS.search(e.response.text[:300])):
                    streaming, whole_only, unnamed = False, True, e
                    continue
                elif asking and "thinking" in payload and model_problem(e.status_code, e.response.text) != "context":
                    # An endpoint being asked may refuse it in words of its own: a guess, kept once the resend is
                    # answered. A request past the window refused no field: the turn fits it again (loop._reply).
                    payload.pop("thinking")
                    field = "thinking"
                    refused.append(field)
                if not field and unnamed is not None:
                    # Refused whole as well, with no field named: not the stream's refusal, and nothing is learned.
                    raise unnamed from None
                if not field or not tries_left:
                    raise
                # The refusal was of the field, so the stream is asked again on the next call.
                whole_only, unnamed = False, None
        body = dialects.normalise(body, url, model)
        self.count(model, body)
        if body.get("error") and not body.get("choices"):
            # A failure sent inside a 200 (`_answered` raises it): no answer, so it says nothing of what the service
            # takes and ends no problem.
            return body
        if whole_only:
            refused.append("stream")
        self.marks_taken |= marked
        if unmarked >= 500 or (unmarked and dialects.host(url) is not None):
            # An outage may have been what failed, or a passing fault of a host whose page takes marks: left out for as
            # long as this process runs, not kept.
            self.quirks[("cache_control", url, model)] = True
        elif unmarked:
            refused.append("cache_control")
        for field in refused:
            self.remember_refusal(url, model, field)
        if asking and "thinking" in payload:
            self.quirks[("thinking", url, model)] = True
        # Working again, so a later failure is worth a line again.
        host = _host(url)
        self._fatal_reported.difference_update([k for k in self._fatal_reported if k[0] == host])
        if model == self.model:
            self.unreachable = False
        abilities.answered(self.runtime, url, model)
        return body

    async def tool_round(self, system: str, messages: list[dict], model: str,
                         tools: list[dict], *, timeout: float, choice: str = "auto") -> dict | None:
        """One reply-model call that may call `tools`, with no response_format (with it, models stop calling tools): the
        answer's message; raises once the fallback fails too; None when the endpoint takes no tools or spending is paused."""
        import openai  # noqa: PLC0415 heavy

        if spend.paused_for(self, call_purpose.get(), model):
            return None
        began = time.monotonic()

        async def ask(mdl: str, room: int = 0) -> dict | None:
            url, key = self.endpoint_for(mdl)
            if ("tools", url, mdl) in self.quirks:
                abilities.needed(self, url, mdl, "tools")
                return None
            effort = self.reply_effort(url, mdl)
            sent = ([{"role": "system", "content": system}] if system else []) + list(messages)
            # Lowered to fit a request past the answer's reserve (context.budget's limit).
            fitted = self.budget(url, mdl, effort).fitted(context.count(self, url, mdl, {"messages": sent, "tools": tools}))
            payload = {"model": mdl, "max_tokens": room or fitted, "tools": tools,
                       "tool_choice": "auto" if ("tool_choice", url, mdl) in self.quirks else choice, "messages": sent}
            parallel = dialects.model_profile(url, mdl)["parallel_tool_calls"]
            if parallel is not None:
                payload["parallel_tool_calls"] = parallel
            if effort:
                abilities.thinking_on(payload, url, *effort)
            else:
                self.thinking_off(payload, url)
                payload["max_tokens"] = room or payload["max_tokens"]

            async def post() -> tuple[dict | None, openai.APIStatusError | None]:
                # The body, or the refusal of this request (400, 404, 422) to look at.
                try:
                    return await self.post(url, key, payload, timeout=timeout, shown=True), None
                except openai.APIStatusError as e:
                    if e.status_code not in (400, 404, 422):
                        raise
                    return None, e

            body, refusal = await post()
            if refusal and choice == "none" and "tools" in payload:
                # The last call of a turn: the same request without tools (a dialect may have sent it so already,
                # dialects._choose, and then the refusal is of something else).
                payload.pop("tools")
                payload.pop("tool_choice", None)
                payload.pop("parallel_tool_calls", None)
                body, refusal = await post()
            elif refusal and payload.get("tool_choice", "auto") != "auto":
                # Asked again with "auto", the round's own note saying it in words; taken that way, it is
                # the required call this endpoint refuses.
                payload["tool_choice"] = "auto"
                body, refusal = await post()
                if body is not None:
                    self.remember_refusal(url, mdl, "tool_choice")
            if refusal:
                if (_TOOL_WORDS.search(refusal.response.text[:300])
                        and await self._refuses_tools(url, key, mdl, timeout)):
                    self.remember_refusal(url, mdl, "tools")
                    return None
                raise refusal
            return self._answered(url, mdl, payload, body)

        def cut_words(body: dict) -> bool:
            # Words alone, which the turn goes on from (loop._Rounds.taken).
            message = body["choices"][0].get("message") or {}
            return bool(answer_text(message, cut=True)) and not message.get("tool_calls")

        body, used = await self.recovered(ask, model)
        if body is not None and body["choices"][0].get("finish_reason") == "length" and not cut_words(body):
            # Cut off at the token cap in its reasoning or in a call: asked once more with four times the room, within
            # what the window leaves.
            url = self.endpoint_for(used)[0]
            plan = self.budget(url, used, self.reply_effort(url, used))
            room = plan.retry(int((body.get("usage") or {}).get("prompt_tokens") or 0))
            try:
                body = (await ask(used, room) if room > plan.answer else None) or body
            except Exception as e:
                logger.warning("[Agent] tool round not asked again with more room (model=%s): %s",
                               used, type(e).__name__)
            if body["choices"][0].get("finish_reason") == "length":
                logger.warning("[Agent] tool round answer cut off at the model's token cap (model=%s)", used)
        if body is None:
            return None
        message = body["choices"][0].get("message") or {}
        if message.get("tool_calls"):
            abilities.called(self, self.endpoint_for(used)[0], used)
        if call_purpose.get() == "reply":
            abilities.note_reasoning(abilities.reasoning_of(message), time.monotonic() - began)
        # `cut`: at its length limit, so its words stop midway, or a call in it may end mid-argument (loop._call).
        # `written`: the words with the white space at their ends, where a cut answer goes on.
        cut = body["choices"][0].get("finish_reason") == "length"
        written = as_written(message, cut)
        return {**message, "content": written.strip(), "written": written, **({"cut": True} if cut else {})}

    async def _refuses_tools(self, url: str, key: str, model: str, timeout: float) -> bool:
        """Whether the endpoint refuses a tool in the plainest request: one message, one
        tool with the choice a turn's request leaves it (auto), no history. A turn's own
        request can be refused for what that turn carries (a malformed tool message),
        which says nothing of the endpoint."""
        import openai  # noqa: PLC0415 heavy

        payload = {"model": model, "max_tokens": 16, "tools": [abilities._TOOL], "tool_choice": "auto",
                   "messages": [{"role": "user", "content": "hi"}]}
        try:
            await self.post(url, key, payload, timeout=timeout)
        except openai.APIStatusError as e:
            return e.status_code in (400, 404, 422) and bool(_TOOL_WORDS.search(e.response.text[:300]))
        return False

    def _answered(self, url: str, model: str, payload: dict, body: dict) -> dict:
        """An answer's body, or the ProviderError of one that carries an error, no choices, a choice that failed
        (dialects.failed_choice) or a finish reason that says the service stopped it (dialects.cut_short), each
        handled as the same error at the top of the body would be; a reply's reported prompt tokens feed the count
        (context.measured)."""
        if body.get("error") or not body.get("choices"):
            raise ProviderError(body)
        stopped = dialects.failed_choice(body) or dialects.cut_short(body) or dialects.withheld(body)
        if stopped:
            raise ProviderError(stopped)
        if call_purpose.get() == "reply":
            context.measured(self, url, model, payload, body.get("usage"))
        return body

    def failure(self, e: BaseException) -> Failure:
        """What `e`, which ended a reply, was, for the chat to say."""
        import openai  # noqa: PLC0415 heavy

        if isinstance(e, NoReply):
            return Failure(e.kind)
        if isinstance(e, (openai.APITimeoutError, turns.OutOfTime, asyncio.TimeoutError)):
            return Failure("timeout")
        if isinstance(e, openai.APIConnectionError):
            return Failure("unreached")
        if not isinstance(e, (openai.APIStatusError, ProviderError)):
            return Failure("")
        kind = problem_of(e) or (
            "rejected" if classify_error(e) == "fatal_request" else "down")
        if kind in ("key", "no_balance", *PLAN_PROBLEMS):
            # Said in full by the kind, and the service's words may hold the key.
            return Failure(kind)
        said = _said(e)
        for key in filter(None, (self.api_key, self.fallback_api_key)):
            said = said.replace(key, "****")
        wait = _retry_after(e) if kind in ("limited", "down") else None
        return Failure(kind, secretwords.mask(" ".join(said.split())[:300], {})[0],
                       time.time() + wait if wait is not None and wait > 0 else 0.0)

    def report_fatal(self, e: BaseException, model: str) -> None:
        """One operator line per provider when the key or the account is the
        problem, naming the settings that fix it."""
        url, _key = self.endpoint_for(model)
        host = _host(url) or url
        status = getattr(e, "status_code", None)
        text = _error_text(e)
        problem = model_problem(status, text)
        billing = problem == "no_balance"
        kind = "billing" if billing else "auth"
        if (host, kind) in self._fatal_reported:
            return
        self._fatal_reported.add((host, kind))
        if problem in PLAN_PROBLEMS:
            logger.error("[Agent] %s", PROBLEMS[problem])
            return
        on_fallback = (model == self.fallback_model and model != self.model
                       and bool(self.fallback_base_url or self.fallback_api_key))
        key_name, url_name = (("LLM_FALLBACK_API_KEY", "LLM_FALLBACK_BASE_URL")
                              if on_fallback else ("LLM_API_KEY", "LLM_BASE_URL"))
        if billing:
            logger.error(
                "[Agent] the model provider at %s refused the call: the "
                "account's balance or quota is used up (HTTP %s). Top it up, "
                "or set %s / %s to another account.",
                host, status or "?", key_name, url_name)
        else:
            logger.error(
                "[Agent] the model provider at %s rejected the API key (HTTP "
                "%s). Check %s, and that %s is that provider's address.",
                host, status or "?", key_name, url_name)

    async def recovered(self, call, model: str):
        """Await `call(model)` with the recovery every model call gets: throttling, an outage, a dropped
        connection or a timeout is asked again on the same model (`_retry_wait`), then arms a short cooldown and
        moves to a distinct fallback; a refused request gets one last try there; a key or account problem is said
        once and raised, unless the fallback has an account of its own; a refusal of the ChatGPT plan's is always raised.
        Returns (what the call returned, the model that answered)."""
        import openai  # noqa: PLC0415 heavy

        cur_model = model
        # A model that was throttled or unreachable is skipped by every
        # caller while it cools down: a DM would otherwise sit through the
        # retries each turn. One refused request does not count.
        skipped, last_try = "", False
        # A request that stays with its service (`home_only`) has no fallback but one served at the same place.
        elsewhere = bool(self.fallback_model) and home_only.get() and _host(
            self.endpoint_for(self.fallback_model)[0]) != _host(self.endpoint_for(model)[0])
        if (self.fallback_model and cur_model != self.fallback_model and not elsewhere
                and self.unreachable_until.get(cur_model, 0.0) > _now()):
            skipped, cur_model = cur_model, self.fallback_model
        failed = 0
        replying = call_purpose.get() == "reply"
        stays = self._stays
        began = _now()
        while True:
            try:
                answer = await call(cur_model)
                stays.pop(cur_model, None)
                if ANSWERED.get() is not None:
                    ANSWERED.get()["model"] = cur_model
                return answer, cur_model
            except Exception as e:
                kind = classify_error(e)
                failed += 1
                backed = (self.fallback_model and not elsewhere and cur_model != self.fallback_model and not last_try
                          and not self._plan_refused(e, cur_model)
                          and (kind != "fatal_auth" or self._account_apart(cur_model)))
                throttled = kind == "rate_limit" and replying and not backed and not skipped
                wait = self._retry_wait(e, failed, began, throttled, bool(backed)) if kind in ("transient", "rate_limit") else None
                if wait is not None:
                    logger.warning("[Agent] model=%s failed (%s); asking it again in %.1f s: %s",
                                   cur_model, kind, wait, e)
                    with turns.held_up("" if not replying else "limited" if kind == "rate_limit" else "reconnect"):
                        await asyncio.sleep(wait)
                    continue
                failed = 0
                if (kind in ("transient", "rate_limit") or (backed and kind == "fatal_auth")) and self.fallback_model:
                    # A 429 keeps the model out as long as it asked; else `_PARK_MULTIPLIER`'s stay.
                    stated = _retry_after(e) if kind == "rate_limit" else None
                    if stated is not None and stated > 0:
                        stay = min(stated, _PARK_MAX_S)
                    else:
                        took = max(_now() - began, 0.0)
                        stay = max(self.rate_limit_cooldown_s if kind == "rate_limit"
                                   else self.fallback_duration_s, took)
                        if cur_model in stays:
                            stay = max(min(stays[cur_model] * _PARK_MULTIPLIER, _PARK_BACKOFF_MAX_S), stay)
                        stays[cur_model] = stay
                    self.unreachable_until[cur_model] = _now() + stay
                began = _now()
                # The fallback it started on failed too: the model that was
                # cooling down gets its one try after all.
                if skipped and kind != "fatal_auth":
                    cur_model, skipped, last_try = skipped, "", True
                    self.unreachable_until.pop(cur_model, None)
                    continue
                if kind == "fatal_auth":
                    self.report_fatal(e, cur_model)
                if backed:
                    # The fallback next, with retries of its own.
                    logger.warning("[Agent] model=%s failed (%s); asking fallback=%s: %s",
                                   cur_model, kind, self.fallback_model, e)
                    if kind == "fatal_auth":
                        self._note_problem(e, cur_model)
                    cur_model = self.fallback_model
                    continue
                if kind == "transient" and cur_model == self.model:
                    self.unreachable = True
                # A 429's body says which limit it was; the SDK's message gives only its `message`.
                logger.warning("[Agent] LLM call failed (model=%s, %s): %s %s",
                               cur_model, kind, e,
                               e.response.text[:300] if isinstance(e, openai.APIStatusError)
                               and kind == "rate_limit" else "")
                problem = self._note_problem(e, cur_model)
                if problem == "context":
                    # The window the error states is the model's from now on.
                    context.overflowed(self, self.endpoint_for(cur_model)[0], cur_model, _provider_message(e))
                if problem in ("context", "refused", "region", *MODEL_PROBLEMS):
                    logger.warning("[Agent] %s", PROBLEMS[problem])
                raise

    def _plan_refused(self, e: BaseException, model: str) -> bool:
        """Whether the ChatGPT plan refused the call for its limit, its account or the region: another way of paying is
        then the person's to choose."""
        problem = problem_of(e)
        return problem in PLAN_PROBLEMS or (problem == "region" and chatgpt.serves(self.endpoint_for(model)[0]))

    def _account_apart(self, model: str) -> bool:
        """Whether the fallback is served on another account than `model`: another address or another key."""
        return self.endpoint_for(self.fallback_model) != self.endpoint_for(model)

    def _note_problem(self, e: BaseException, model: str) -> str:
        """The problem the service named in `e`, if any, kept for Settings to say (abilities.problem_now)."""
        problem = problem_of(e)
        if problem:
            abilities.note_problem(self, problem, self.endpoint_for(model)[0], model)
        return problem

    async def ask(
        self,
        system: str,
        messages: list[dict],
        model: str,
        max_tokens: int = 4096,
        disable_thinking: bool = False,
        temperature: float | None = None,
        json_object: bool = False,
    ) -> str:
        """OpenAI-compatible chat completion with retries on the same model and
        error-driven fallback. `json_object` sets response_format, for the
        inner calls that answer in JSON. `max_tokens` FROM_BUDGET: the
        answer's room in the model's budget, thinking included."""
        if not (self.base_url and self.api_key):
            logger.warning("[Agent] missing base_url/api_key; cannot call LLM")
            return ""
        if spend.paused_for(self, call_purpose.get(), model):
            return ""
        began = time.monotonic()
        sent = {"room": max_tokens}

        async def _do_call(mtok: int, mdl: str, force_disable_thinking: bool = False, total: int = 0):
            # Per call: `mdl` changes across the rungs, and the endpoint with it. `total`: max_tokens as it is.
            _url, _key = self.endpoint_for(mdl)
            effort = None if force_disable_thinking else self.reply_effort(_url, mdl)
            plan = self.budget(_url, mdl, effort)
            payload = {"model": mdl, "max_tokens": total or mtok or plan.fitted(
                context.count(self, _url, mdl, {"messages": _oai_messages})), "messages": _oai_messages}
            if temperature is not None:
                payload["temperature"] = temperature
            if json_object:
                payload["response_format"] = {"type": "json_object"}
            if effort:
                thought = abilities.thinking_on(payload, _url, *effort)
                if mtok and not total:
                    payload["max_tokens"] = mtok + thought
            elif disable_thinking or force_disable_thinking:
                self.thinking_off(payload, _url)
            payload["max_tokens"] = total or plan.capped(payload["max_tokens"])
            sent["room"] = payload["max_tokens"]
            body = await self.post(_url, _key, payload, timeout=self.timeout_s, shown=True)
            return self._answered(_url, mdl, payload, body)

        # OpenAI endpoint uses a single system message; provider auto prefix-caches.
        _oai_messages = ([{"role": "system", "content": system}] if system else []) + list(messages)

        data, used_model = await self.recovered(lambda mdl: _do_call(max_tokens, mdl), model)
        try:
            text, finish = _picked(data)
            reasoning = _hidden_reasoning(data)
        except Exception as e:
            logger.warning("[Agent] failed to parse LLM response: %s; data=%.300s", e, str(data))
            return ""
        if call_purpose.get() == "reply":
            # The reply's reasoning, where the service returns it, for the page's activity line.
            abilities.note_reasoning(abilities.reasoning_of((data.get("choices") or [{}])[0].get("message") or {}),
                                     time.monotonic() - began)

        async def _once_more(what: str, mtok: int, **force):
            """Ask the model that answered one more time: (text, finish), or
            None when that failed. `data` becomes the new response, whose
            usage is the one reported."""
            nonlocal data
            try:
                data = await _do_call(mtok, used_model, **force)
                return _picked(data)
            except Exception as e:
                logger.warning("[Agent] %s failed: %s: %s",
                               what, type(e).__name__, e)
                return None

        if _starved(text, finish, json_object) and not disable_thinking:
            # Thinking may have used the whole budget: with it off the answer fits.
            logger.warning(
                "[Agent] empty reply, finish_reason=length (model=%s, max_tokens=%d); "
                "retrying once with thinking disabled", used_model, sent["room"])
            again = await _once_more("retry with thinking disabled", max_tokens,
                                     force_disable_thinking=True)
            if again is not None:
                text, finish = again
        if _starved(text, finish, json_object):
            # A reasoning model can spend the whole budget thinking: retry once
            # with four times the room, within what the window leaves, then say
            # plainly what happened.
            used_url = self.endpoint_for(used_model)[0]
            plan = self.budget(used_url, used_model)
            retry_tokens = plan.capped(min(4 * sent["room"],
                                           plan.window - int((data.get("usage") or {}).get("prompt_tokens") or 0)))
            logger.warning(
                "[Agent] empty reply, finish_reason=length (model=%s, "
                "max_tokens=%d) — retrying once at %d. If this repeats, the "
                "model is likely a reasoning model whose thinking tokens "
                "exhaust the budget before the answer; pick a non-reasoning "
                "model or raise the cap.",
                used_model, sent["room"], retry_tokens)
            again = (await _once_more("retry at a larger budget", max_tokens, total=retry_tokens)
                     if retry_tokens > sent["room"] else None)
            if again is not None:
                text, finish = again
            if not text:
                self.starved_at = time.time()
                logger.warning(
                    "[Agent] still empty at max_tokens=%d (model=%s). This model "
                    "cannot answer within the budget — switch to a non-reasoning "
                    "model, or one that accepts thinking off.",
                    retry_tokens, used_model)
        elif not text and finish == "stop" and not disable_thinking and reasoning:
            # Some thinking models put the whole answer in reasoning_content and
            # finish "stop" with blank content; thinking off answers in content.
            logger.warning(
                "[Agent] blank content with %d chars of reasoning_content "
                "(model=%s); retrying once with thinking disabled",
                len(reasoning), used_model)
            again = await _once_more("retry with thinking disabled", max_tokens,
                                     force_disable_thinking=True)
            if again is not None:
                text, finish = again
            if not text:
                logger.warning("[Agent] LLM returned empty text; finish_reason=%s (model=%s)",
                               finish, used_model)
        elif not text:
            logger.warning("[Agent] LLM returned empty text; finish_reason=%s (model=%s)",
                           finish, used_model)
        _log_cache(data.get("usage") or {}, used_model)
        if ANSWERED.get() is not None:
            ANSWERED.get().update(cut=bool(text) and finish == "length",
                                  written=as_written(data["choices"][0].get("message") or {}))
        return text
