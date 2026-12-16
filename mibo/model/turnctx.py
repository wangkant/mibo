"""Lines a module adds to a turn's context: a provider (said, chat, window) -> lines of each, registered by the engine
as it starts (agent.TURN_LINES, in a fixed order, never by an import), and the prompt (engine/prompt.py) appends what they
give after its own context, in the order they registered. `window` is the model's
window in tokens, for a provider whose list grows with it; `cuts`, while the lines are made, what the chat's set-up
gives up at that window (prompt.SHRINK, dm._setup), for a provider whose lines depend on it."""
from __future__ import annotations

import contextvars
from collections.abc import Callable

Provider = Callable[[str, str, int], list]

_PROVIDERS: list[Provider] = []
cuts: contextvars.ContextVar[frozenset] = contextvars.ContextVar("turnctx_cuts", default=frozenset())


def register(provider: Provider) -> None:
    if provider not in _PROVIDERS:
        _PROVIDERS.append(provider)


def lines(said: str, chat: str, window: int, cut: frozenset = frozenset()) -> list[str]:
    """Every provider's lines for the person's message `said` in the chat `chat`, in registration order, with the
    set-up's `cut`."""
    token = cuts.set(cut)
    try:
        return [str(line) for provider in _PROVIDERS for line in provider(said, chat, window) or []]
    finally:
        cuts.reset(token)
