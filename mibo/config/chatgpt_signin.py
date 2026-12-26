"""Sign in with ChatGPT: OpenAI's flow for an open-source app on the person's own computer, which registers itself at the
first sign-in and has no secret (developers.openai.com/siwc/token-sharing-open-source/sign-in, read 2026-12-24). What it
brings back is kept by model/chatgpt.py. PKCE is openrouter_signin's."""
from __future__ import annotations

import logging
import secrets
from urllib.parse import urlencode

import httpx

from mibo.config.openrouter_signin import EXCHANGE_TIMEOUT_S, SignInError, challenge, clean_code
from mibo.model import chatgpt
from mibo.store import proxies

logger = logging.getLogger("agent")

# Module constants only, never settings: a test replaces them, an .env cannot.
AUTHORIZE_URL = chatgpt.ISSUER + "/api/accounts/authorize"
#: The client id a first sign-in is asked with; the callback brings the one to keep.
REGISTERING = "dynamic_agent_client"
APP_NAME = "Mibo"
SCOPES = f"openid profile email offline_access resource.invoke {chatgpt.PLAN_SCOPE}"
MAX_CLIENT = 200
#: How far a home computer's clock may be off: "no more than a few minutes" (RFC 7519, 4.1.4).
LEEWAY_S = 120


def authorize_url(verifier: str, *, callback: str, state: str, nonce: str, host: str, known: dict | None) -> str:
    """OpenAI's approval page: for a new registration, or for the account `known` (chatgpt.accounts), whose mail address
    preselects it. An account that said no to its plan before is asked again."""
    asked = {"client_id": known["client"], **({"login_hint": known["email"]} if known["email"] else {}),
             **({"prompt": "consent"} if known["declined"] else {})} if known else {
                 "client_id": REGISTERING, "agent_name_hint": APP_NAME}
    return f"{AUTHORIZE_URL}?" + urlencode({
        **asked, "ext_agent_host_id": host, "response_type": "code", "redirect_uri": callback, "scope": SCOPES,
        "resource": chatgpt.API, "state": state, "nonce": nonce, "code_challenge_method": "S256",
        "code_challenge": challenge(verifier)})


def issued(client: str, known: dict | None) -> str:
    """The client id the callback stands for: the one it brings for a new registration, `known`'s own otherwise."""
    client = client.strip()
    if known:
        if client not in ("", known["client"]):
            raise SignInError("signin_link_invalid")
        return known["client"]
    if not client or client == REGISTERING or len(client) > MAX_CLIENT or not client.isascii() or not client.isprintable():
        raise SignInError("signin_chatgpt_failed")
    return client


def exchange(home, code: str, verifier: str, *, callback: str, client: str, nonce: str) -> tuple[dict, dict]:
    """(who signed in, {"sub", "email"}; the tokens) for an authorization code, or chatgpt.Refused; never logs the answer's
    text."""
    code = clean_code(code)
    try:
        with httpx.Client(trust_env=not proxies.loopback(chatgpt.TOKEN_URL), timeout=EXCHANGE_TIMEOUT_S) as http:
            # Before the code is spent: without them the session it begins could not be used, nor known whose it is.
            keys = chatgpt.allowed(http.get(chatgpt.discovered("jwks_uri"))).json()["keys"]
            answer = chatgpt.allowed(http.post(chatgpt.TOKEN_URL, data={
                "grant_type": "authorization_code", "client_id": client, "code": code, "code_verifier": verifier,
                "redirect_uri": callback, "resource": chatgpt.API}))
            body = answer.json()
        if answer.status_code != 200:
            refused = chatgpt.error_code(body)
            logger.warning("[Agent] the sign-in with ChatGPT was refused: HTTP %s %s", answer.status_code, refused[:80])
            if refused == chatgpt.UNKNOWN_CLIENT:
                chatgpt.unregister(home, client)
            raise SignInError("signin_chatgpt_code" if refused == "invalid_grant" else "signin_chatgpt_failed")
        try:
            return _identity(str(body["id_token"]), keys, client, nonce), body
        except SignInError:
            chatgpt.end(client, body.get("refresh_token"))
            raise
    except chatgpt.Refused:
        raise
    except (httpx.HTTPError, chatgpt.Unreachable):
        raise SignInError("signin_chatgpt_unreachable") from None
    except (ValueError, KeyError, TypeError):
        raise SignInError("signin_chatgpt_failed") from None


def allows_plan(tokens: dict) -> bool:
    """Whether the person let the app use their plan: signing in alone does not ("Check the token response's granted scopes")."""
    return chatgpt.PLAN_SCOPE in str(tokens.get("scope")).split() and bool(tokens.get("access_token"))


def _identity(token: str, keys: list[dict], client: str, nonce: str) -> dict:
    """The verified identity of an ID token: its signature by OpenAI's published keys, issuer, audience, end and nonce, as
    developers.openai.com/siwc/website checks them."""
    import jwt  # noqa: PLC0415 heavy

    try:
        named = jwt.get_unverified_header(token).get("kid")
        key = next(jwt.PyJWK(one) for one in keys if one.get("kid") == named)
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=client, issuer=chatgpt.ISSUER, leeway=LEEWAY_S,
                            options={"require": ["iss", "aud", "exp", "iat", "sub", "nonce"]})
    except (jwt.ExpiredSignatureError, jwt.ImmatureSignatureError):
        # Signed by OpenAI a moment ago: it is this computer's clock that is off.
        raise SignInError("signin_chatgpt_clock") from None
    except (jwt.PyJWTError, StopIteration):
        raise SignInError("signin_chatgpt_failed") from None
    # Made out to several, or by its own word to another, it is not this app's.
    party = claims.get("azp") or (claims["aud"] if isinstance(claims["aud"], str) else ",".join(claims["aud"]))
    if party != client or not secrets.compare_digest(str(claims["nonce"]).encode(), nonce.encode()):
        raise SignInError("signin_chatgpt_failed")
    return {"sub": str(claims["sub"]), "email": str(claims.get("email") or "")}
