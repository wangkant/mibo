"""The person's ChatGPT plan as a model service: the account signed in with (config/chatgpt_signin.py) in the credential
store, its access token renewed as it runs out, the models it may use, and its end. OpenAI's way for open-source apps on
the person's own computer: developers.openai.com/siwc/token-sharing-open-source, with /profiles-and-sessions,
/token-reference, /models-and-inference and /errors-and-recovery, read 2026-12-24."""
from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
import uuid

import httpx

from mibo.store import proxies, secretstore

logger = logging.getLogger("agent")

# Module constants only, never settings: a test replaces them, an .env cannot. A token goes to these addresses alone.
ISSUER = "https://auth.openai.com"
TOKEN_URL = ISSUER + "/api/accounts/oauth/token"
API = "https://api.openai.com/v1"
#: The one endpoint the plan is served at, and the LLM_BASE_URL that names it.
URL = API + "/responses"
#: What LLM_API_KEY holds while the plan is the model service: no secret, the token is looked up for each request.
KEY = "chatgpt-plan"
#: The credential store's entry: {"host", "accounts": {client: {"sub", "email", "declined"}}, "active", "tokens"}.
ENTRY = "CHATGPT_ACCOUNT"
#: Where the person sees what the plan was used for and sets a weekly limit for one app.
USAGE_PAGE = "https://chatgpt.com/settings/usage"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
# An access token lasts an hour (token-reference): renewed this many seconds before its end.
EARLY_S = 300
TIMEOUT_S = 20
# "retry with backoff" for a sign-out the service did not hear (profiles-and-sessions): the tries, the wait added before
# each, and how long one may take while the person waits for the sign-out.
REVOKE_TRIES, REVOKE_WAIT_S, REVOKE_TIMEOUT_S = 3, 0.5, 5
#: The refresh errors after which the tokens are of no more use (errors-and-recovery), and the one of the registration.
UNUSABLE = frozenset({"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                      "refresh_token_invalidated", "refresh_token_reused"})
UNKNOWN_CLIENT = "invalid_client"
#: What a refusal without a code of its own is told as (endpoints._PROBLEM_WORDS): the session's (a 401), and the account's,
#: workspace's or permission's, or the region's (a 403).
SIGNED_OUT, NOT_ALLOWED = "chatgpt_signed_out", "subscription_sharing_user_not_eligible"
REGION = "unsupported_country_region_territory"

# One renewal at a time: the refresh token changes with each, and one used twice ends the session.
_lock = threading.RLock()
# {service: record} that the credential store did not take: the refresh token before it is spent, so only this one holds.
_unkept: dict[str, dict] = {}


class SignedOut(Exception):
    """No account is signed in, or its session has ended; `str()` is the service's code for it."""


class Unreachable(Exception):
    """OpenAI could not be asked; `str()` says how, never what was sent."""


class Refused(Unreachable):
    """OpenAI does not serve this account, its workspace or this region: `str()` is the code of it, NOT_ALLOWED or REGION."""


def serves(url: str) -> bool:
    return (url or "").strip().rstrip("/") == URL


def _client(timeout: float = TIMEOUT_S) -> httpx.Client:
    # A proxy may carry this to OpenAI, never to a server on this computer.
    return httpx.Client(trust_env=not proxies.loopback(API), timeout=timeout)


def allowed(answer: httpx.Response) -> httpx.Response:
    """`answer`, unless it is a 403: "a policy or permission check, such as the permitted serving region"."""
    if answer.status_code != 403:
        return answer
    from mibo.model.endpoints import model_problem  # noqa: PLC0415 cycle

    raise Refused(REGION if model_problem(403, answer.text) == "region" else NOT_ALLOWED)


def _read(home) -> dict:
    if unkept := _unkept.get(secretstore.service(home)):
        return {**unkept}
    # A record cut short (the app closed between the parts of a write) reads as signed out.
    try:
        kept = json.loads(secretstore.get(home, ENTRY) or "{}")
    except ValueError:
        kept = {}
    return {"host": "", "accounts": {}, "active": "", "tokens": None, **(kept if isinstance(kept, dict) else {})}


def _write(home, kept: dict) -> None:
    secretstore.put(home, ENTRY, json.dumps(kept))
    _unkept.pop(secretstore.service(home), None)


def _keep(home, kept: dict) -> None:
    """`_write` after a renewal, whose old refresh token holds no more: where the store takes nothing now (locked, its
    question dismissed), the new one is held until the next renewal or the app's end."""
    try:
        _write(home, kept)
    except Exception as error:  # each store raises kinds of its own
        logger.warning("[Agent] the renewed sign-in with ChatGPT could not be stored: %s", type(error).__name__)
        _unkept[secretstore.service(home)] = kept


def host_id(home) -> str:
    """This installation's `ext_agent_host_id`: made once, before the first sign-in, and the same for every account."""
    with _lock:
        kept = _read(home)
        if not kept["host"]:
            kept["host"] = f"urn:uuid:{uuid.uuid4()}"
            _write(home, kept)
        return kept["host"]


def account(home) -> dict | None:
    """The account signed in, {"client", "sub", "email"}, or None."""
    kept = _read(home)
    known = kept["accounts"].get(kept["active"])
    return {"client": kept["active"], **known} if known and kept["tokens"] else None


def accounts(home) -> list[dict]:
    """Every account signed in with before, the latest first; signing in to one again takes its own registration."""
    kept = _read(home)
    return [{"client": client, **known} for client, known in reversed(kept["accounts"].items())]


def register(home, client: str) -> None:
    """The client id the browser brought back, kept before its code is exchanged: a code that fails is asked for again
    with it, not with another registration."""
    with _lock:
        kept = _read(home)
        kept["accounts"].setdefault(client, {"sub": "", "email": "", "declined": False})
        _write(home, kept)


def unregister(home, client: str) -> None:
    """A client id OpenAI does not know any more (errors-and-recovery, "Invalid client"): the next sign-in registers anew."""
    with _lock:
        kept = _read(home)
        kept["accounts"].pop(client, None)
        if kept["active"] == client:
            kept.update(active="", tokens=None)
        _write(home, kept)


def declined(home, client: str) -> None:
    """The person signed in without the plan: asked for it again at the next sign-in, and nothing kept to ask with."""
    with _lock:
        kept = _read(home)
        kept["accounts"][client]["declined"] = True
        _write(home, kept)


def signed_in(home, client: str, who: dict, tokens: dict) -> None:
    """`client`'s account, {"sub", "email"}, is the one in use with these tokens; another's session is ended."""
    with _lock:
        kept = _read(home)
        before = (kept["active"], kept["tokens"]) if kept["active"] != client else ("", None)
        kept["accounts"].pop(client, None)
        kept["accounts"][client] = {**who, "declined": False}
        kept.update(active=client, tokens=_held(tokens, ""))
        _write(home, kept)
    if before[1]:
        end(before[0], before[1]["refresh"])


def _held(answer: dict, refresh: str) -> dict:
    return {"access": answer["access_token"], "refresh": answer.get("refresh_token") or refresh,
            "until": time.time() + float(answer.get("expires_in") or 0)}


def token(home, refused: str = "") -> str:
    """The access token a request goes with, renewed when it runs out or is the one the service `refused`."""
    with _lock:
        kept = _read(home)
        held = kept["tokens"]
        if not held:
            raise SignedOut
        if held["access"] != refused and time.time() < held["until"] - EARLY_S:
            return held["access"]
        try:
            kept["tokens"] = _held(_renewed(kept["active"], held["refresh"]), held["refresh"])
        except (SignedOut, Unreachable) as failed:
            if str(failed) in UNUSABLE | {UNKNOWN_CLIENT}:
                kept["tokens"] = None
                if str(failed) == UNKNOWN_CLIENT:
                    kept["accounts"].pop(kept["active"], None)
                _keep(home, kept)
            elif held["access"] != refused and time.time() < held["until"]:
                return held["access"]
            raise
        _keep(home, kept)
        return kept["tokens"]["access"]


def _renewed(client: str, refresh: str) -> dict:
    """The answer to a renewal. A refusal by a code the pages do not list says no more than that, so what is kept stays."""
    try:
        with _client() as http:
            answer = allowed(http.post(TOKEN_URL, data={"grant_type": "refresh_token", "client_id": client,
                                                        "refresh_token": refresh, "resource": API}))
            body = answer.json()
    except httpx.HTTPError as error:
        raise Unreachable(type(error).__name__) from None
    except ValueError:
        raise Unreachable(f"HTTP {answer.status_code}") from None
    if answer.status_code == 200 and body.get("access_token"):
        return body
    if answer.status_code in (400, 401) or error_code(body) in UNUSABLE | {UNKNOWN_CLIENT}:
        logger.warning("[Agent] the sign-in with ChatGPT was not renewed: HTTP %s %s", answer.status_code, error_code(body)[:80])
        raise SignedOut(error_code(body))
    raise Unreachable(f"HTTP {answer.status_code}")


def error_code(body) -> str:
    """The machine-readable code of a refusal: OAuth's `error`, or the `code` of an API's error object."""
    error = body.get("error") if isinstance(body, dict) else None
    return str((error.get("code") if isinstance(error, dict) else error) or "")


def models(home) -> list[dict]:
    """The models the account may use, in the service's own order: {"id", "name"}, and where the service tells them
    "context", "pictures" and "efforts"."""
    sent = token(home)
    answer = _listed(sent)
    if answer.status_code == 401:
        answer = _listed(token(home, sent))
    if answer.status_code != 200:
        raise Unreachable(f"HTTP {answer.status_code}")
    try:
        rows = [row for row in answer.json()["models"] if row.get("visibility") == "list"]
        # The pages name `visibility` alone: this mark, which the service may send too, leaves models out, never all of them.
        return [_model(row) for row in [row for row in rows if row.get("supported_in_api") is not False] or rows]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Unreachable("the list of models could not be read") from None


def _listed(sent: str) -> httpx.Response:
    try:
        with _client() as http:
            return allowed(http.get(API + "/models", headers={"Authorization": f"Bearer {sent}"}))
    except httpx.HTTPError as error:
        raise Unreachable(type(error).__name__) from None


def _model(row: dict) -> dict:
    found = {"id": row["slug"], "name": row["display_name"]}
    if isinstance(row.get("context_window"), int):
        found["context"] = row["context_window"]
    if isinstance(row.get("input_modalities"), list):
        found["pictures"] = "image" in row["input_modalities"]
    # No page describes this field: in another shape it says nothing, and the list holds.
    with contextlib.suppress(KeyError, TypeError):
        found["efforts"] = [level["effort"] for level in row["supported_reasoning_levels"]]
    return found


def sign_out(home) -> bool:
    """The session ended at OpenAI, then the tokens deleted here; False where OpenAI did not confirm its part. The
    registration stays for a later sign-in to the same account, as its limits in ChatGPT do."""
    with _lock:
        kept = _read(home)
        client, held = kept["active"], kept["tokens"]
        if held is None:
            return True
        agreed = end(client, held["refresh"])
        kept.update(active="", tokens=None)
        _write(home, kept)
    return agreed


def discovered(name: str, timeout: float = TIMEOUT_S) -> str:
    """An address of OpenAI's sign-in by its name in the discovery document, taken only at OpenAI's own."""
    try:
        with _client(timeout) as http:
            found = str(allowed(http.get(ISSUER + "/.well-known/openid-configuration")).json()[name])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise Unreachable(name) from None
    if not found.startswith(ISSUER + "/"):
        raise Unreachable(name)
    return found


def end(client: str, refresh: str | None) -> bool:
    """The session of a refresh token ended at OpenAI; whether it confirmed that."""
    for wait in range(REVOKE_TRIES):
        time.sleep(REVOKE_WAIT_S * wait)
        with contextlib.suppress(httpx.HTTPError, Unreachable):
            url = discovered("revocation_endpoint", REVOKE_TIMEOUT_S)
            with _client(REVOKE_TIMEOUT_S) as http:
                answer = http.post(url, data={"token": refresh, "token_type_hint": "refresh_token",
                                              "client_id": client})
            if answer.status_code < 500:
                return answer.status_code == 200
    return False
