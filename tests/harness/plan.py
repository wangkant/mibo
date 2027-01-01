"""The ChatGPT plan as the scripted model serves it (harness/model.py) and the sign-in before it: what OpenAI's pages state
for an open-source app, each rule as it is written there (developers.openai.com/siwc/token-sharing-open-source, with /sign-in,
/models-and-inference, /preview-limitations, /profiles-and-sessions and /errors-and-recovery, read 2026-12-23). A request to
`/responses` that breaks one is refused as the service refuses it; one that keeps them all is answered from the same scripts as
a chat completion, as the Responses API's events (developers.openai.com/api/reference/resources/responses)."""
from __future__ import annotations

import base64
import hashlib
import itertools
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

# preview-limitations, "Unsupported fields: Omit ...".
REFUSED_FIELDS = ("background", "conversation", "max_output_tokens", "max_tool_calls", "metadata", "moderation",
                  "multi_agent", "prompt", "prompt_cache_retention", "safety_identifier", "temperature", "top_logprobs",
                  "top_p", "truncation", "user", "previous_response_id")
# The body fields of the Responses API; anything else is a field the service does not know.
FIELDS = frozenset({"model", "input", "instructions", "store", "stream", "tools", "tool_choice", "reasoning", "text",
                    "parallel_tool_calls", "prompt_cache_key", "include", "stream_options", "service_tier"})
# What the Responses API takes of an API key's request beside those (developers.openai.com/api/reference/resources/responses).
KEYED_FIELDS = frozenset({"max_output_tokens", "temperature", "top_p", "metadata"})
MODELS = [
    {"slug": "scripted", "display_name": "Scripted", "visibility": "list", "supported_in_api": True,
     "context_window": 272_000, "input_modalities": ["text", "image"],
     "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium", "high")]},
    {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2 Sol", "visibility": "list"},
    {"slug": "internal", "display_name": "Internal", "visibility": "hide"}]


def error(code: str, param: str = "", message: str = "") -> dict:
    return {"error": {"message": message or f"{code} {param}".strip(), "type": "invalid_request_error", "param": param or None,
                      "code": code}}


def refusal(body: dict, plan: bool = True) -> dict | None:
    """The 400 of a request that breaks a rule of the plan or of the Responses API, or None; with `plan` false, of the
    Responses API alone, as an API key is held to it."""
    broken = lambda param: error("subscription_sharing_unsupported_capability", param)  # noqa: E731
    if not plan:
        if field := next((f for f in body if f not in FIELDS | KEYED_FIELDS), ""):
            return error("unknown_parameter", field)
        # "minimum: 16" (the reference's max_output_tokens).
        if body.get("max_output_tokens", 16) < 16:
            return error("integer_below_min_value", "max_output_tokens", "Invalid 'max_output_tokens': integer below "
                         f"minimum value. Expected a value >= 16, but got {body['max_output_tokens']} instead.")
    elif field := next((f for f in (*REFUSED_FIELDS, *body) if f in body and (f in REFUSED_FIELDS or f not in FIELDS)), ""):
        return broken(field)
    # "Set `store: false` and `stream: true`. Send `input` as an array".
    if body.get("store") is not False or body.get("stream") is not True or not isinstance(body.get("input"), list):
        return broken("store" if body.get("store") is not False else "stream" if body.get("stream") is not True else "input")
    # "Group function/custom tools in namespaces or supply them through `additional_tools` input items".
    if plan and any(tool.get("type") != "namespace" for tool in body.get("tools") or []):
        return broken("tools")
    called: set[str] = set()
    answered: set[str] = set()
    for at, item in enumerate(body["input"]):
        kind = item.get("type", "message")
        if kind == "message" and item.get("role") not in ("user", "assistant", "developer"):
            return broken(f"input[{at}].role")
        if kind == "additional_tools" and (item.get("role") != "developer" or any(
                t.get("type") != "function" or not t.get("name") or not isinstance(t.get("parameters"), dict) for t in item["tools"])):
            return broken(f"input[{at}].tools")
        if kind == "reasoning":
            # Nothing is stored, so a reasoning item is its encrypted content and stands before what it led to.
            if not item.get("encrypted_content"):
                return error("invalid_value", f"input[{at}]", "Item with id not found: items are not persisted when store is false.")
            if at + 1 == len(body["input"]) or body["input"][at + 1].get("type") not in ("function_call", "message", "reasoning"):
                return error("invalid_value", f"input[{at}]", "Item of type reasoning was provided without its required following item.")
        if kind == "function_call":
            called.add(item["call_id"])
        if kind == "function_call_output":
            if item["call_id"] not in called:
                return error("invalid_value", "input", f"No tool call found for function call output with call_id {item['call_id']}.")
            answered.add(item["call_id"])
        if None in item.values():
            return error("invalid_type", f"input[{at}]")
    if called - answered:
        return error("invalid_value", "input", f"No tool output found for function call {min(called - answered)}.")
    form = (body.get("text") or {}).get("format") or {}
    if form.get("type") == "json_object" and "json" not in json.dumps(body["input"]).lower():
        return error("invalid_value", "input", "Response input messages must contain the word 'json' in some form.")
    if "summary" in (body.get("reasoning") or {}) and body["reasoning"]["summary"] not in ("auto", "concise", "detailed"):
        return error("invalid_value", "reasoning.summary")
    return None


def _parts(content) -> str | list:
    if isinstance(content, str):
        return content
    return [{"type": "image_url", "image_url": {"url": part["image_url"]}} if part["type"] == "input_image"
            else {"type": "text", "text": part["text"]} for part in content]


def as_chat(body: dict) -> dict:
    """The same request as a chat completion, as the scripts and the suite's own looks at a request read one."""
    chat: dict = {"model": body["model"], "messages": [], "stream": True, "stream_options": {"include_usage": True}}
    messages = chat["messages"]
    for item in body["input"]:
        kind = item.get("type", "message")
        if kind == "additional_tools":
            chat["tools"] = [{"type": "function", "function": {k: v for k, v in t.items() if k not in ("type", "strict")}}
                             for t in item["tools"]]
            chat["tool_choice"] = "auto"
        elif kind == "message":
            words = _parts(item["content"])
            if item["role"] == "assistant" and isinstance(words, list):
                words = "".join(part["text"] for part in words)
            messages.append({"role": "system" if item["role"] == "developer" else item["role"], "content": words})
        elif kind == "function_call":
            if not messages or messages[-1]["role"] != "assistant":
                messages.append({"role": "assistant", "content": ""})
            messages[-1].setdefault("tool_calls", []).append({"id": item["call_id"], "type": "function", "function": {
                "name": item["name"], "arguments": item["arguments"]}})
        elif kind == "function_call_output":
            messages.append({"role": "tool", "tool_call_id": item["call_id"], "content": _parts(item["output"])})
    if body.get("tools"):
        chat["tools"] = [{"type": "function", "function": {k: v for k, v in t.items() if k not in ("type", "strict")}}
                         for t in body["tools"]]
        chat["tool_choice"] = "auto"
    if "max_output_tokens" in body:
        chat["max_completion_tokens"] = body["max_output_tokens"]
    if "tool_choice" in body:
        choice = body["tool_choice"]
        chat["tool_choice"] = choice if isinstance(choice, str) else {"type": "function", "function": {"name": choice["name"]}}
    if (body.get("reasoning") or {}).get("effort"):
        chat["reasoning_effort"] = body["reasoning"]["effort"]
    if form := (body.get("text") or {}).get("format"):
        chat["response_format"] = form
    return chat


_ids = itertools.count(1)


def events(answer: dict, halves):
    """The Responses events of a scripted chat completion `answer`, reasoning first; `halves` cuts a text in two pieces.
    Yields (event, "" | "reasoned" | "piece"): where the script holds the stream."""
    (choice,) = answer["choices"]
    message, usage = choice["message"], answer["usage"]
    head = {"id": f"resp_{next(_ids)}", "object": "response", "model": answer["model"], "status": "in_progress", "output": [],
            "error": None, "incomplete_details": None, "usage": None}
    yield {"type": "response.created", "response": head}, ""
    yield {"type": "response.in_progress", "response": head}, ""
    at, items = 0, []

    def added(item: dict):
        return {"type": "response.output_item.added", "output_index": at, "item": item}

    def done(item: dict):
        items.append(item)
        return {"type": "response.output_item.done", "output_index": at, "item": item}

    reasoned = message.get("reasoning_content")
    if reasoned or message.get("tool_calls"):
        # Every model of the plan reasons; its words are a summary, sent only where the request asked for one.
        ident, parts = f"rs_{next(_ids)}", [{"type": "summary_text", "text": reasoned}] if reasoned else []
        yield added({"id": ident, "type": "reasoning", "summary": []}), ""
        for piece in halves(reasoned) if reasoned else []:
            yield {"type": "response.reasoning_summary_text.delta", "item_id": ident, "output_index": at, "summary_index": 0,
                   "delta": piece}, ""
        yield done({"id": ident, "type": "reasoning", "summary": parts, "encrypted_content": f"sealed-{ident}", "status": None}), ""
        at += 1
    yield {"type": "response.in_progress", "response": head}, "reasoned"
    if message["content"]:
        ident = f"msg_{next(_ids)}"
        yield added({"id": ident, "type": "message", "role": "assistant", "status": "in_progress", "content": []}), ""
        for piece in answer.get("pieces") or halves(message["content"]):
            yield {"type": "response.output_text.delta", "item_id": ident, "output_index": at, "content_index": 0, "delta": piece}, "piece"
        yield done({"id": ident, "type": "message", "role": "assistant", "status": "completed", "phase": "final_answer", "content": [
            {"type": "output_text", "text": message["content"], "annotations": []}]}), ""
        at += 1
    for made in message.get("tool_calls") or []:
        ident, given = f"fc_{next(_ids)}", made["function"]["arguments"]
        given = given if isinstance(given, str) else json.dumps(given, ensure_ascii=False)
        call = {"id": ident, "type": "function_call", "call_id": made["id"], "name": made["function"]["name"]}
        yield added({**call, "arguments": "", "status": "in_progress"}), ""
        for piece in halves(given):
            yield {"type": "response.function_call_arguments.delta", "item_id": ident, "output_index": at, "delta": piece}, ""
        yield done({**call, "arguments": given, "status": "completed"}), ""
        at += 1
    told = {**head, "output": items, "usage": {"input_tokens": usage["prompt_tokens"], "output_tokens": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"], "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0}}}
    finish = choice["finish_reason"]
    if finish == "error":
        failed = choice.get("error") or {"code": "server_error", "message": "the answer failed"}
        yield {"type": "response.failed", "response": {**told, "status": "failed", "error": {
            "code": "server_error", "message": failed["message"]}}}, ""
    elif finish in ("length", "content_filter"):
        why = "max_output_tokens" if finish == "length" else "content_filter"
        yield {"type": "response.incomplete", "response": {**told, "status": "incomplete", "incomplete_details": {"reason": why}}}, ""
    else:
        yield {"type": "response.completed", "response": {**told, "status": "completed"}}, ""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class OpenAI:
    """auth.openai.com and api.openai.com's list of models for one person: the approval page hands out a code for a PKCE
    challenge, the token endpoint trades it once, a refresh token holds once and is replaced, and a revoked session is over."""

    def __init__(self) -> None:
        from cryptography.hazmat.primitives.asymmetric import rsa

        self.key = self.signing = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.reset()
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _send(self, status: int, body) -> None:
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._send(*stand_in.got(self.path, self.headers.get("Authorization") or ""))

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                form = {name: values[0] for name, values in parse_qs(raw).items()}
                self._send(*stand_in.posted(urlsplit(self.path).path, form))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def reset(self) -> None:
        self.email, self.sub, self.scopes = "ada@example.com", "user-ada", None
        self.signing = self.key
        self.models = [dict(row) for row in MODELS]
        # What each endpoint answers in place of its own, by the last part of its path: (status, body).
        self.instead: dict[str, tuple[int, dict | None]] = {}
        self.lifetime = 3600
        self.asked: list[dict] = []
        self.seen: list[tuple[str, dict]] = []
        self.codes: dict[str, dict] = {}
        self.refresh: dict[str, str] = {}
        self.live: set[str] = set()
        self.claims: dict = {}

    def approve(self, url: str, **changes) -> dict:
        """What a person approving in the browser has OpenAI send back to the callback."""
        asked = {name: values[0] for name, values in parse_qs(urlsplit(url).query, keep_blank_values=True).items()}
        self.asked.append(asked)
        client = asked["client_id"]
        if client == "dynamic_agent_client":
            client = f"oaiapp_{len(self.asked)}"
        code = f"code-{len(self.codes)}"
        self.codes[code] = {**asked, "client": client}
        return {"code": code, "state": asked["state"], "scope": asked["scope"], "iss": self.base,
                **({"client_id": client} if asked["client_id"] == "dynamic_agent_client" else {}), **changes}

    def got(self, path: str, authorization: str) -> tuple[int, dict | None]:
        name = path.rsplit("/", 1)[-1]
        if name in self.instead:
            return self.instead[name]
        if path.endswith("/.well-known/openid-configuration"):
            return 200, {"issuer": self.base, "revocation_endpoint": self.base + "/api/accounts/oauth/revoke",
                         "jwks_uri": self.base + "/.well-known/jwks.json"}
        if path.endswith("jwks.json"):
            numbers = self.key.public_key().public_numbers()
            return 200, {"keys": [{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": "k1", "e": "AQAB",
                                   "n": _b64(numbers.n.to_bytes(256, "big"))}]}
        if path.endswith("/models"):
            if authorization.removeprefix("Bearer ") not in self.live:
                return 401, {"detail": "Unauthorized"}
            return 200, {"models": self.models}
        return 404, {}

    def posted(self, path: str, form: dict) -> tuple[int, dict | None]:
        name = path.rsplit("/", 1)[-1]
        self.seen.append((name, form))
        if name in self.instead:
            return self.instead[name]
        if name == "revoke":
            self.refresh.pop(form["token"], None)
            self.live.clear()
            return 200, None
        if not form.get("resource"):
            return 400, {"error": "invalid_request"}
        if form["grant_type"] == "refresh_token":
            if self.refresh.pop(form["refresh_token"], None) != form["client_id"]:
                return 400, {"error": "invalid_grant"}
            return 200, self.tokens(form["client_id"])
        held = self.codes.pop(form.get("code"), None)
        met = held and _b64(hashlib.sha256(form["code_verifier"].encode()).digest()) == held["code_challenge"]
        if not met or held["client"] != form["client_id"] or held["redirect_uri"] != form["redirect_uri"]:
            return 400, {"error": "invalid_grant"}
        return 200, {**self.tokens(form["client_id"]), "id_token": self.identity(form["client_id"], held["nonce"]),
                     "scope": self.scopes or held["scope"]}

    def tokens(self, client: str) -> dict:
        n = next(_ids)
        self.live = {f"access-{n}"}
        self.refresh[f"refresh-{n}"] = client
        return {"access_token": f"access-{n}", "refresh_token": f"refresh-{n}", "token_type": "Bearer",
                "expires_in": self.lifetime}

    def identity(self, client: str, nonce: str) -> str:
        import jwt

        now = int(time.time())
        return jwt.encode({"iss": self.base, "aud": client, "sub": self.sub, "email": self.email, "name": "Ada", "nonce": nonce,
                           "iat": now, "exp": now + 3600, **self.claims}, self.signing, algorithm="RS256", headers={"kid": "k1"})

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def point(monkeypatch, auth: OpenAI, api: str) -> None:
    """The app's addresses of OpenAI on the stand-ins: the sign-in at `auth`, the API at `api` (its /v1)."""
    from mibo.config import chatgpt_signin
    from mibo.model import chatgpt

    monkeypatch.setattr(chatgpt, "ISSUER", auth.base)
    monkeypatch.setattr(chatgpt, "TOKEN_URL", auth.base + "/api/accounts/oauth/token")
    monkeypatch.setattr(chatgpt, "API", api)
    monkeypatch.setattr(chatgpt, "URL", api + "/responses")
    monkeypatch.setattr(chatgpt, "REVOKE_WAIT_S", 0)
    monkeypatch.setattr(chatgpt_signin, "AUTHORIZE_URL", auth.base + "/api/accounts/authorize")
