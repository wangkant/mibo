"""A tab: one page somebody can drive, the one shape reading uses, over the headless visitor's Playwright page. Every method
is a coroutine; `goto` raises TabError with the browser's reason and `evaluate` scripts stay synchronous. No tab reads
cookies or storage out, and none opens a debugging port.
"""
from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

# How long an address may take to start answering, and its document to be parsed after.
OPEN_S = 30.0
PARSED_S = 20.0


class TabError(Exception):
    """A navigation the browser itself failed; the message is the browser's reason."""


@dataclass
class Answer:
    url: str
    status: int = 0
    kind: str = ""                     # the content type, lower case
    length: int = 0                    # the declared content length, 0 when none
    body: Callable[[], Awaitable[bytes]] | None = None
    mitigated: str = ""                # Cloudflare's cf-mitigated header, lower case


class Tab:
    """The shape every tab has; see the module's words."""

    @property
    def url(self) -> str:
        raise NotImplementedError

    async def goto(self, url: str, *, referer: str = "", timeout_s: float = OPEN_S) -> Answer:
        raise NotImplementedError

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        raise NotImplementedError

    async def scroll(self, screens: float = 1.0) -> None:
        raise NotImplementedError


class PlaywrightTab(Tab):
    """A tab over one Playwright page: the visitor's headless, signed-out browser (visitor.Visitor),
    whose own guards check every request the page makes."""

    def __init__(self, page: Any):
        self.page = page

    @property
    def url(self) -> str:
        return self.page.url

    async def goto(self, url: str, *, referer: str = "", timeout_s: float = OPEN_S) -> Answer:
        try:
            response = await self.page.goto(url, referer=referer or None, wait_until="commit",
                                            timeout=int(timeout_s * 1000))
        except Exception as exc:
            raise TabError(" ".join(str(exc).split())[:300]) from None
        # A slow document is read as far as it got.
        with contextlib.suppress(Exception):
            await self.page.wait_for_load_state("domcontentloaded", timeout=int(PARSED_S * 1000))
        if response is None:
            return Answer(self.page.url)
        headers = response.headers
        try:
            length = int(headers.get("content-length") or 0)
        except ValueError:
            length = 0
        return Answer(self.page.url, response.status, headers.get("content-type", "").lower(), length, response.body,
                      headers.get("cf-mitigated", "").lower())

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        return await self.page.evaluate(script, arg)

    async def scroll(self, screens: float = 1.0) -> None:
        width, height = await self.page.evaluate("() => [innerWidth, innerHeight]")
        # A wheel over the middle of the page: virtual lists listen for wheels, not for scrollTo.
        await self.page.mouse.move(width / 2, height / 2)
        await self.page.mouse.wheel(0, height * screens)
