"""The one client every model call goes through: the official OpenAI SDK (AsyncOpenAI) on the person's own endpoint,
one per event loop. Only the key and standard headers leave the computer: the SDK's X-Stainless-* and environment
account headers are removed, and a keyless endpoint gets no Authorization header. An endpoint spoken to in Anthropic's
Messages API gets its key as `x-api-key` with `anthropic-version` in its place (platform.claude.com/docs/en/api/overview).
A 429 for a spent balance is never retried."""
from __future__ import annotations

import asyncio
import functools
import inspect
import weakref
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import httpx2

from mibo.model import chatgpt, dialects
from mibo.model.endpoints import model_problem
from mibo.store import paths, proxies

if TYPE_CHECKING:
    import openai

# Long keep-alive: turns are further apart than httpx's 5 s expiry.
_LIMITS = httpx2.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=300.0)
_OWN = {"openai-organization", "openai-project"}
_KEYLESS = "keyless"
# Where a service states no Retry-After: this many times the SDK's own backoff (AsyncOpenAI below).
WAIT_SCALE = 3

_clients: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


@functools.cache
def _sdk() -> tuple[type, frozenset]:
    """(the client class, what create() takes by name), made at the first call: importing the SDK takes about a
    second, two fifths of the app's start, and nothing needs it before the first request to a model."""
    import openai  # noqa: PLC0415 heavy
    from openai.resources.chat.completions import AsyncCompletions  # noqa: PLC0415 heavy

    class AsyncOpenAI(openai.AsyncOpenAI):
        """The SDK's client under its own name (which its User-Agent carries), waiting three times its own backoff
        (about 1.5 s, then 3 s) where a service says nothing of when to come back: OpenRouter's and DeepSeek's 429s
        carry no Retry-After, and the SDK's half-second first wait spends both retries inside a two-second limit
        window. A stated Retry-After is waited as it says."""

        def _calculate_retry_timeout(self, remaining_retries, options, response_headers=None) -> float:
            wait = super()._calculate_retry_timeout(remaining_retries, options, response_headers)
            return wait if self._parse_retry_after_header(response_headers) else WAIT_SCALE * wait

    # What create() takes by name; everything else goes in extra_body.
    named = set(inspect.signature(AsyncCompletions.create).parameters) - {
        "self", "extra_headers", "extra_query", "extra_body", "timeout"}
    return AsyncOpenAI, frozenset(named)


async def loaded() -> None:
    """The SDK loaded on a thread of its own: on the loop, the page's server would stand still for as long."""
    await asyncio.to_thread(_sdk)


def _quiet(unauthorized: bool):
    async def hook(request: httpx2.Request) -> None:
        for name in [n for n in request.headers if n.lower().startswith("x-stainless") or n.lower() in _OWN
                     or (unauthorized and n.lower() == "authorization")]:
            del request.headers[name]
    return hook


async def _account(response: httpx2.Response) -> None:
    """A 429 that says the balance, the quota or the plan's allowance is gone (OpenAI, Kimi, Zhipu, DashScope send one) is
    not asked again: x-should-retry, the SDK's own header for it, set on the answer."""
    if response.status_code == 429:
        await response.aread()
        if model_problem(429, response.text.lower()) in ("no_balance", "plan_limit"):
            response.headers["x-should-retry"] = "false"


def client(url: str, key: str, retries: int = 0) -> openai.AsyncOpenAI:
    """The client for `url` (a chat-completions or embeddings URL, as endpoints gives them) with `key`. It lives
    as long as its event loop: every caller on the loop shares its connections, so none closes it. It keeps to the system's
    proxies as they were when it was made, so another is made once they change."""
    import openai  # noqa: PLC0415 heavy

    kept = _clients.setdefault(asyncio.get_running_loop(), {})
    here = proxies.loopback(url)
    way = () if here else tuple(sorted(proxies.found().items()))
    slot = (url, key, retries, way)
    if slot not in kept:
        base = kept.get((url, key, 0, way))
        if base is None:
            parts = urlsplit(url)
            path = parts.path.removesuffix("/chat/completions").removesuffix("/embeddings").removesuffix("/responses")
            root = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
            native, headers = dialects.wire(url) == dialects.MESSAGES, None
            if native:
                from mibo.model import messages  # noqa: PLC0415 cycle

                headers = {"anthropic-version": messages.VERSION, **({"x-api-key": key} if key else {})}
            base = kept[(url, key, 0, way)] = _sdk()[0](
                base_url=root, api_key=key or _KEYLESS, max_retries=0,
                default_query=dict(parse_qsl(parts.query)) or None,
                default_headers=headers,
                http_client=openai.DefaultAsyncHttpxClient(limits=_LIMITS, trust_env=not here,
                                                           event_hooks={"request": [_quiet(not key or native)],
                                                                        "response": [_account]}))
        kept[slot] = base if retries == 0 else base.with_options(max_retries=retries)
    return kept[slot]


def completions(url: str, key: str, retries: int = 0):
    """What answers `create()` at `url`: the SDK's chat completions, or the wire the host is spoken to in (dialects.wire)
    behind the same call: OpenAI's Responses API, the ChatGPT plan's among them, or Anthropic's Messages API."""
    spoken = dialects.wire(url)
    if spoken == dialects.RESPONSES:
        from mibo.model import responses  # noqa: PLC0415 cycle

        return responses.Completions(client(url, key, retries), paths.ROOT, plan=chatgpt.serves(url))
    if spoken == dialects.MESSAGES:
        from mibo.model import messages  # noqa: PLC0415 cycle

        return messages.Completions(client(url, key, retries), url)
    return client(url, key, retries).chat.completions


def args(payload: dict) -> dict:
    takes = _sdk()[1]
    named = {k: v for k, v in payload.items() if k in takes}
    rest = {k: v for k, v in payload.items() if k not in takes}
    return {**named, "extra_body": rest} if rest else named

