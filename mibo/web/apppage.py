"""The app's page asked by the agent's service over its local API: the window, the programs and the questions live in the
page's process. A request the page took and never answered is told apart from one no page took."""
from __future__ import annotations

from pathlib import Path

import httpx

from mibo import guards
from mibo.store.appfiles import TOKEN_HEADER, page_info, read_json

# The status `_ask` gives a request that was sent and got no answer: what it asked for may have been done. No route
# of the page sends it.
NO_ANSWER = "no_answer"
# What a call that acts answers then, never "not done" and never sent again by the app: loop.OUTCOME_UNKNOWN's words
# for a call a stop cut off, said of a call the page took and never answered.
SENT_NO_ANSWER = ("Error: no answer from the app after this was sent; its outcome is unknown. Do not assume it "
                  "succeeded or failed: check the result before doing it again.")
# And a call that only reads, which changed nothing and may be made again (loop.FAULT_READ's manner).
READ_NO_ANSWER = "Error: no answer from the app; nothing came of it. Try it once more, or another way."


def unanswered(outcome: dict, reads: bool = False) -> str:
    """The line a call answers with when `_ask` sent it and no answer came; "" for any other outcome."""
    if outcome.get("status") != NO_ANSWER:
        return ""
    return READ_NO_ANSWER if reads else SENT_NO_ANSWER


def _ask(home: Path, method: str, path: str, timeout: float = 60, **sent) -> dict:
    """The app's page (it holds the app window and its browser), over its local API, from a thread
    of its own: the page's address and token are in welcome.json. {} when no page took the request,
    {"status": NO_ANSWER} when it was sent and no answer came, or the page's route failed (a 5xx)."""
    base, _, token = str(read_json(page_info(home)).get("url") or "").partition("/#token=")
    if not token:
        return {}
    try:
        # Over plain HTTP on this computer: loading the certificates took longer than the request.
        answer = httpx.request(method, base + path, timeout=timeout, trust_env=False, verify=False,
                               headers={TOKEN_HEADER: token}, **sent)
        answer.raise_for_status()
        # What a guardrail or the reviewer did in the page goes on the call under way (guards.mark).
        guards.carry(answer.headers.get(guards.HEADER))
        return answer.json()
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol,
            httpx.ProxyError):
        # By the exception's type, never its words (https://www.python-httpx.org/exceptions/: TransportError >
        # TimeoutException {ConnectTimeout, ReadTimeout, WriteTimeout, PoolTimeout}, NetworkError {ConnectError,
        # ReadError, WriteError, CloseError}, ProtocolError, ProxyError, UnsupportedProtocol): these are raised before
        # the request leaves, so it was not sent.
        return {}
    except httpx.RequestError:
        # Any other may come once the page has the request (a read or write timeout, a read or write error, a
        # protocol error, an answer that could not be decoded): sent, its outcome unknown.
        return {"status": NO_ANSWER}
    except httpx.HTTPStatusError as refused:
        # The page answered. A 4xx turned the request down before its route ran; a 5xx is a fault inside the route,
        # which may have done part of its work first: its outcome is unknown as well.
        return {"status": NO_ANSWER} if refused.response.status_code >= 500 else {}
    except ValueError:
        # A 200 whose body is no JSON: the route ran, and what it did is not known.
        return {"status": NO_ANSWER}
