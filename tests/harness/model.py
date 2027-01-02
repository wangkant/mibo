"""The scripted model: an OpenAI-compatible server on 127.0.0.1 that answers each request from a script the
test gave, as dsh's llm-mock-server does. Nothing is guessed: a request no script covers is answered 500 and
fails the test with the request shown.

A script is a list of rounds, one per request, taken first in, first out. A round is one of:
    say(text, offers="")          the reply's final words, in the app's reply contract, with the person's next message
                                  the model writes after them (feed/suggest.py) when it offers one
    call(name, **args)            one native tool call; a list of calls (and a think) is one round
    object_call(name, **args)     the same, its arguments sent as a JSON object, as some hosts send them
    think(text)                   reasoning_content, beside the calls or the words of that round
    fail(status, body, headers)   an HTTP failure, with headers such as Retry-After
    error_in_200()                status 200 carrying an error object, as some hosts send
    failed_choice(code, message)  status 200 whose choice failed mid-answer, OpenRouter's documented shape
    content_filter()              a reply the host's filter cut off
    hang()                        no answer until the test ends or the asker goes; the request's record gets
                                  "ended" when the asker closed the connection
    held(gate, round)             the round, answered once the test sets the threading.Event `gate`
    paused(gate, round)           the round, a stream of it held after its reasoning until the test sets `gate`
    written(gate, *pieces)        the reply's final words in these pieces, a stream of them held before each piece but the
                                 first until the test releases the threading.Semaphore `gate`
    drop()                       the connection closed with no answer
    cut(text)                    a reply cut off at the answer's length limit
    broken(text)                 the reply's words, a stream of them closed before anything says the answer has ended

A request with `stream` true is answered as server-sent events, the chunks a chat completions service sends: the
reasoning and the words in two pieces each, a call's arguments in two (an object whole), then the finish reason, the
usage when `stream_options` asks for it, and [DONE].

Inner calls go to their own scripts by purpose, recognised from the constant each module sends first
(review.POLICY, answered.SYSTEM, pagejudge.SYSTEM, consolidate's prompt, ingestion's vision prompt, the
finds' reading and labelling: foryou._ASK, labels.LEAD, the check of a skill: market.REVIEW, a chat's earlier
limits: earlier.SYSTEM), or the chat's checkpoint request by the constant it asks with last (context.COMPACT), never
from prose. A request with max_tokens 1 is the endpoint probe a character makes when it starts, answered "ok" unless
the test scripts "probe"; an unscripted "limits" request is answered with none standing. Every request is recorded, with its key apart from its headers (None when none was sent).

Each answer reports a deterministic prompt count (`tokens`) as usage.prompt_tokens. With a `window` set, a request
whose count and max_tokens pass it is answered 400 with the window stated, as vLLM and OpenAI word it.

With `dialect` "deepseek" the server keeps DeepSeek's documented rules for a request that runs with thinking on (no
`thinking` disabled and no `reasoning_effort` none: https://api-docs.deepseek.com/api/create-chat-completion): a
forced tool call is answered 400, and with `tools` an assistant message without `reasoning_content` is answered 400
(https://api-docs.deepseek.com/guides/thinking_mode); such an answer always carries reasoning, in `reasoning_content`,
and the usage DeepSeek's cache counts. "deepseek-relay" is the same behind a relay that hands the reasoning back as
`reasoning`. Any other vendor family's name (harness/vendors.py: "openai", "anthropic", "gemini", "qwen",
"siliconflow", "openrouter", "kimi", "glm", "minimax", "doubao") keeps that family's documented rules and answer
shape. A refused request takes no scripted round.

A request to `/audio/transcriptions` is answered from `hears(...)`: the words heard, a fail(...) or a hang(); its record
keeps the model asked for and the audio sent.

A request to `/responses`, the ChatGPT plan's one endpoint, is held to the plan's rules (harness/plan.py) and answered from the
same scripts, its events in place of the chunks; the record's `body` is the request said as a chat completion, `raw` as it came.
With `dialect` "openai" it is an API key's, held to the Responses API's own rules. A request to `/messages` is Anthropic's
Messages API (harness/messages_wire.py), answered the same way."""
from __future__ import annotations

import hashlib
import itertools
import json
import re
import selectors
import socket
import threading
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from harness import messages_wire, plan
from harness.vendors import FAMILIES
from mibo.feed import foryou, labels, suggest
from mibo.model import context, responses
from mibo.recall import consolidate, worknotes
from mibo.safety import answered, earlier, review
from mibo.skills import market
from mibo.web import ingestion, pagejudge

MODEL = "scripted"
# What a round asks of the stream of its answer alone.
STREAMED = ("pause", "pieces", "between", "unended")
# What each purpose's request sends first: the router reads it, in this order.
SYSTEM_OF = {
    "reviewer": review.POLICY,
    "answer": answered.SYSTEM,
    "asks": answered.ASKS,
    "judge": pagejudge.SYSTEM,
    "fold": consolidate._PERSON_PROMPT,
    "tidy": consolidate._TIDY_PROMPT,
    "notes": worknotes.PROMPT,
    "vision": ingestion.ContentIngestion.VISION_READ_PROMPT,
    "keep": foryou._ASK,
    "label": labels.LEAD,
    "skill": market.REVIEW,
    "limits": earlier.SYSTEM,
}
PURPOSES = ("reply", "probe", "compact", *SYSTEM_OF)


def say(text: str, offers: str = "", kind: str = suggest.TALK) -> dict:
    """The reply's final words: plain text, with no call; `offers` the next message written after them, marked `kind`."""
    return {"content": text + (f"\n<{suggest.NAME}:{kind}>{offers}</{suggest.NAME}>" if offers else "")}


def text(words: str) -> dict:
    """A round's plain words, as an inner call (reviewer, judge, fold, vision) answers."""
    return {"content": words}


def reading(yes: bool) -> dict:
    """The round of the call that reads a typed answer (safety/answered.py): the reply read as a yes, or not."""
    return text(json.dumps({"yes": yes}))


def reads(real, *yes: str):
    """acting.reviewer's place in a test with no model service: the call that reads a typed answer (answered.SYSTEM)
    answered by a stand-in, {"yes": true} for a reply among `yes` and false for any other; every other call is
    `real`'s, the reviewer's own."""
    def reviewer(workspace):
        async def ask(system: str, messages: list[dict]) -> str:
            if system != answered.SYSTEM:
                return await real(workspace)(system, messages)
            return json.dumps({"yes": json.loads(messages[-1]["content"])["reply"] in yes})
        return ask
    return reviewer


def call(name: str, /, **args) -> dict:
    """One tool call. Put several in a list to make them one round."""
    return {"call": {"name": name, "arguments": args}}


def object_call(name: str, /, **args) -> dict:
    """One tool call whose arguments come as a JSON object instead of JSON text."""
    return {"call": {"name": name, "arguments": args, "object": True}}


def think(words: str) -> dict:
    return {"think": words}


def fail(status: int = 500, body: dict | str | None = None, headers: dict | None = None) -> dict:
    return {"fail": status, "body": body or {"error": {"message": f"scripted failure {status}"}},
            "headers": headers or {}}


def error_in_200() -> dict:
    return fail(200, {"error": {"message": "upstream overloaded", "code": "overloaded"}})


def failed_choice(code: int | None = 502, message: str = "Provider disconnected mid-stream") -> dict:
    """A 200 whose choice failed while it was written, OpenRouter's documented shape: the partial words, finish
    reason "error" and the error on the choice (code None: the finish reason alone)."""
    error = {"code": code, "message": message, "metadata": {"error_type": "provider_unavailable"}}
    return {"content": "partial output...", "finish": "error", **({"choice_error": error} if code else {})}


def content_filter() -> dict:
    return {"content": "", "finish": "content_filter"}


def hang() -> dict:
    return {"hang": True}


def held(gate: threading.Event, item) -> dict:
    """`item`, answered only once the test sets `gate` (at most 30 seconds), for what runs while a call waits."""
    return {**_step(item), "gate": gate}


def paused(gate: threading.Event, item) -> dict:
    """`item`, whose stream stops after its reasoning until the test sets `gate` (at most 30 seconds)."""
    return {**_step(item), "pause": gate}


def written(gate: threading.Semaphore, *pieces: str) -> dict:
    """The reply's words sent piece by piece, each after the first once the test releases `gate` (at most 30 seconds)."""
    return {"content": "".join(pieces), "pieces": pieces, "between": gate}


def drop() -> dict:
    return {"drop": True}


def cut(words: str) -> dict:
    return {"content": words, "finish": "length"}


def broken(words: str) -> dict:
    return {"content": words, "unended": True}


def _halves(text: str) -> list[str]:
    return [part for part in (text[:len(text) // 2], text[len(text) // 2:]) if part]


def _deltas(message: dict) -> tuple[list[dict], list[dict]]:
    """A whole answer's message as stream deltas: (its reasoning's, the rest's)."""
    reasoning: list[dict] = []
    rest: list[dict] = []
    for key, value in message.items():
        if key in ("reasoning_content", "reasoning"):
            reasoning += [{key: piece} for piece in _halves(value)]
        elif key == "reasoning_details":
            for n, detail in enumerate(value):
                reasoning += [{key: [{**detail, "index": n, "text": piece}]} for piece in _halves(detail["text"])]
        elif key == "content" and value:
            rest += [{key: piece} for piece in _halves(value)]
        elif key == "tool_calls":
            for n, made in enumerate(value):
                given = made["function"]["arguments"]
                pieces = _halves(given) if isinstance(given, str) else [given]
                rest.append({key: [{**made, "index": n, "function": {**made["function"], "arguments": ""}}]})
                rest += [{key: [{"index": n, "function": {"arguments": piece}}]} for piece in pieces]
        elif key not in ("role", "content"):
            rest.append({key: value})
    return reasoning, rest


def _step(item) -> dict:
    """A scripted round as one dict: a call, or a list of call and think parts, becomes one round of calls."""
    if isinstance(item, dict) and "call" not in item:
        return item
    if isinstance(item, dict):
        item = [item]
    merged: dict = {"calls": []}
    for part in item:
        if "call" in part:
            merged["calls"].append(part["call"])
        else:
            merged.update(part)
    return merged


def purpose_of(body: dict) -> str:
    """Which script a chat request belongs to, from what it sends (constants, not prose)."""
    messages = body.get("messages") or [{}]
    lead = messages[0].get("content") or ""
    if isinstance(lead, list):
        lead = next((str(p.get("text") or "") for p in lead if p.get("type") == "text"), "")
    if lead in (review.POLICY_LEAN, *review.PAGES.values()):
        # The reviewer's call under the lean guardrail set, or on a page's act.
        return "reviewer"
    for purpose, constant in SYSTEM_OF.items():
        # A constant the module fills in with the person's language (pagejudge.SYSTEM) is known by what comes before.
        if lead.startswith(constant.split("{lang}")[0]):
            return purpose
    # The chat's checkpoint request replays the reply's prefix and asks last (context.COMPACT).
    if str(messages[-1].get("content") or "").startswith(context.COMPACT):
        return "compact"
    # The plan takes no limit on an answer: its probe is known by its words (setup_wizard._probe_plan).
    if (body.get("max_tokens") or body.get("max_completion_tokens")) == 1 or messages[-1].get("content") == "Reply with OK.":
        return "probe"
    # The same one-token probe over the Responses API, which takes no fewer than 16 (responses._LEAST_ROOM).
    said = messages[-1].get("content")
    if isinstance(said, list):
        said = "".join(str(part.get("text") or "") for part in said)
    if body.get("max_completion_tokens") == responses._LEAST_ROOM and len(messages) == 1 and said == "hi":
        return "probe"
    return "reply"


def tokens(body: dict) -> int:
    """The stand-in's own count of a request: a CJK character one token, three other characters one, four a
    message, the tool definitions by their JSON length over three."""
    def count(text: str) -> int:
        wide = len(_WIDE.findall(text))
        return wide + (len(text) - wide) // 3
    total = 0
    for message in body.get("messages") or []:
        content = message.get("content") or ""
        total += 4 + count(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
        if message.get("tool_calls"):
            total += count(json.dumps(message["tool_calls"], ensure_ascii=False))
    return total + (len(json.dumps(body["tools"], ensure_ascii=False)) // 3 if body.get("tools") else 0)


_WIDE = re.compile("[⺀-鿿가-힯＀-￯]")


# DeepSeek's words for a turn sent without its reasoning, as its API returns them (quoted in reports of the 400).
DEEPSEEK_NOT_PASSED_BACK = "The reasoning_content in the thinking mode must be passed back to the API."
# Its 400 for a forced call while thinking: the doc states the refusal, not its words; these are the stand-in's.
DEEPSEEK_NO_FORCED_CALL = "tool_choice required or a named function is not supported in thinking mode."


def _deepseek_thinks(body: dict) -> bool:
    """Thinking is on unless the request turns it off: "If both are omitted, thinking is enabled"."""
    return body.get("thinking") != {"type": "disabled"} and body.get("reasoning_effort") != "none"


def _deepseek_refusal(body: dict) -> str:
    """DeepSeek's 400 for a request that runs with thinking on, or ""."""
    choice = body.get("tool_choice")
    if choice == "required" or isinstance(choice, dict):
        return DEEPSEEK_NO_FORCED_CALL
    if body.get("tools") and any(m.get("role") == "assistant" and not m.get("reasoning_content")
                                 for m in body.get("messages") or []):
        return DEEPSEEK_NOT_PASSED_BACK
    return ""


class Unscripted(AssertionError):
    """The app asked the model something no script covers."""


class ScriptedModel:
    """One server a session, emptied per test (`reset`). `url` is the base an app's LLM_BASE_URL takes."""

    def __init__(self) -> None:
        self.scripts: dict[str, list[dict]] = {p: [] for p in PURPOSES}
        self.requests: list[dict] = []
        self.unscripted: list[dict] = []
        # What /audio/transcriptions answers, first in, first out (hears).
        self.heard: list = []
        # The context window in tokens; 0 takes any request.
        self.window = 0
        # The service's own rules and answer shape (module docstring): None, "deepseek" or "deepseek-relay".
        self.dialect: str | None = None
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._released = threading.Event()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._released.set()
        self.server.shutdown()
        self.server.server_close()

    def reset(self) -> None:
        """Forget every script and request, and let a hung answer go."""
        self._released.set()
        with self._lock:
            for rounds in self.scripts.values():
                rounds.clear()
            self.requests.clear()
            self.unscripted.clear()
            self.heard.clear()
            self.window = 0
            self.dialect = None
        self._released = threading.Event()

    def script(self, *rounds, purpose: str = "reply") -> ScriptedModel:
        """Queue rounds for `purpose`; each answers one request of it, in order."""
        assert purpose in PURPOSES, f"no purpose {purpose!r}: one of {PURPOSES}"
        with self._lock:
            self.scripts[purpose] += [_step(r) for r in rounds]
        return self

    def hears(self, *answers) -> ScriptedModel:
        """Queue answers of /audio/transcriptions, each the words heard, a fail(...) or a hang()."""
        with self._lock:
            self.heard += answers
        return self

    def left(self, purpose: str = "reply") -> int:
        """Rounds of `purpose` not yet asked for."""
        return len(self.scripts[purpose])

    def asked(self, purpose: str = "reply") -> list[dict]:
        """The recorded chat requests of one purpose, in order."""
        return [r for r in self.requests if r.get("purpose") == purpose]

    def check(self) -> None:
        """Raise, once, with the first request no script covered."""
        with self._lock:
            missed, self.unscripted = self.unscripted, []
        if missed:
            body = missed[0]["body"]
            last = (body.get("messages") or [{}])[-1]
            # Its end: the person's words close their turn, after the turn context.
            shown = {"purpose": missed[0]["purpose"], "path": missed[0]["path"],
                     "tools": [t["function"]["name"] for t in body.get("tools") or []],
                     "last message": {**last, "content": str(last.get("content"))[-1500:]}}
            raise Unscripted(f"{len(missed)} unscripted model request(s); the first:\n"
                             + json.dumps(shown, ensure_ascii=False, indent=1)[:6000])

    # -- answering --------------------------------------------------------------

    def _answer(self, body: dict, record: dict) -> tuple[int, dict | str | None, dict]:
        """(status, body, headers) for one chat request, kept as `record` (two may come at once); no body for a drop,
        status 0 and "hang" for a hang."""
        purpose = purpose_of(body)
        asked = tokens(body)
        room = body.get("max_tokens") or body.get("max_completion_tokens") or 0
        if self.window and asked + room > self.window:
            with self._lock:
                record["purpose"] = purpose
            return 400, {"error": {"message": f"This model's maximum context length is {self.window} tokens. However, "
                                              f"you requested {asked + room} tokens ({asked} in the messages, {room} "
                                              f"in the completion).", "type": "invalid_request_error"}}, {}
        family = FAMILIES.get(self.dialect or "")
        if family is not None:
            thinking = family.thinks(body)
            refusal = family.refusal(body)
        else:
            thinking = bool(self.dialect) and _deepseek_thinks(body)
            refusal = _deepseek_refusal(body) if thinking else ""
        if refusal:
            with self._lock:
                record["purpose"] = purpose
            # A router with no upstream for the request answers 404; a service refusing a field, 400.
            return 404 if refusal.startswith("No endpoints found") else 400, {"error": {
                "message": refusal, "type": "invalid_request_error", "param": None,
                "code": "invalid_request_error"}}, {}
        with self._lock:
            record["purpose"] = purpose
            rounds = self.scripts[purpose]
            step = rounds.pop(0) if rounds else None
            if step is None and purpose == "probe":
                step = text("ok")
            if step is None and purpose == "limits":
                # A chat's earlier limits (safety/earlier.py) that no test scripted: none stand.
                step = text(json.dumps({"limits": []}))
            if step is None:
                self.unscripted.append(record)
                return 500, {"error": {"message": f"unscripted {purpose} request"}}, {}
        if step.get("gate"):
            step["gate"].wait(30)
        if step.get("hang"):
            return 0, "hang", {}
        if step.get("drop"):
            return 0, None, {}
        if "fail" in step:
            return step["fail"], step["body"], step["headers"]
        message: dict = {"role": "assistant", "content": step.get("content", "")}
        if family is not None:
            if thinking:
                family.reasoned(message, body)
        elif step.get("think") or thinking:
            # DeepSeek in thinking mode always reasons; a relay may hand it back under OpenRouter's name.
            reasoned = step.get("think") or "Thought it over."
            message["reasoning" if self.dialect == "deepseek-relay" else "reasoning_content"] = reasoned
        if step.get("calls"):
            message["tool_calls"] = [{"id": c.get("id") or f"call_{next(self._ids)}", "type": "function",
                                      # Arguments given as text are the model's own JSON, sent as written.
                                      "function": {"name": c["name"], "arguments": c["arguments"] if isinstance(
                                          c["arguments"], str) or c.get("object") else json.dumps(
                                          c["arguments"], ensure_ascii=False)}}
                                     for c in step["calls"]]
        finish = step.get("finish") or ("tool_calls" if step.get("calls") else "stop")
        usage = {"prompt_tokens": asked, "completion_tokens": 5, "total_tokens": asked + 5}
        if self.dialect in ("deepseek", "deepseek-relay"):
            # DeepSeek's cache counts, beside the prompt's (create-chat-completion's example).
            usage.update(prompt_cache_hit_tokens=0, prompt_cache_miss_tokens=asked)
        choice = {"index": 0, "finish_reason": finish, "message": message}
        if step.get("choice_error"):
            choice["error"] = step["choice_error"]
        return 200, {"id": f"chatcmpl-{len(self.requests)}", "object": "chat.completion", "model": MODEL,
                     "choices": [choice], "usage": usage,
                     **{name: step[name] for name in STREAMED if name in step}}, {}

    def _handler(self):
        model = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args) -> None:
                pass

            def _send(self, status: int, body: dict | str, headers: dict | None = None) -> None:
                data = (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _stream(self, answer: dict, usage: bool, pause: threading.Event | None, pieces: tuple | None,
                        between: threading.Semaphore | None, unended: bool | None) -> None:
                head = {"id": answer["id"], "object": "chat.completion.chunk", "model": MODEL}
                (choice,) = answer["choices"]
                reasoning, rest = _deltas(choice["message"])
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True

                def event(**chunk) -> None:
                    self.wfile.write(f"data: {json.dumps({**head, **chunk}, ensure_ascii=False)}\n\n".encode())
                    self.wfile.flush()

                for delta in ({"role": "assistant", "content": ""}, *reasoning):
                    event(choices=[{"index": 0, "delta": delta, "finish_reason": None}])
                if pause is not None:
                    pause.wait(30)
                if pieces:
                    rest = [*({"content": piece} for piece in pieces), *(d for d in rest if "content" not in d)]
                for n, delta in enumerate(rest):
                    if pieces and 0 < n < len(pieces):
                        between.acquire(timeout=30)
                    event(choices=[{"index": 0, "delta": delta, "finish_reason": None}])
                if unended:
                    return
                event(choices=[{**{k: v for k, v in choice.items() if k != "message"}, "delta": {}}])
                if usage:
                    event(choices=[], usage=answer["usage"])
                self.wfile.write(b"data: [DONE]\n\n")

            def _respond(self, answer: dict) -> None:
                """The same answer as the events of the Responses API, ended by its last event and no [DONE]."""
                self.send_response(200)
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                pieces = 0
                for event, held in plan.events(answer, _halves):
                    if answer.get("unended") and event["type"] == "response.completed":
                        return
                    if held == "reasoned" and answer.get("pause"):
                        answer["pause"].wait(30)
                    if held == "piece" and answer.get("between"):
                        pieces += 1
                        if pieces > 1:
                            answer["between"].acquire(timeout=30)
                    self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
                    self.wfile.flush()

            def _messages(self, answer: dict, asked: dict) -> None:
                """The same answer as the events of the Messages API."""
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                for event in messages_wire.events(answer, asked, _halves):
                    self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
                    self.wfile.flush()

            def _hang(self, record: dict) -> None:
                # Held until the test ends or the asker closes the connection, which the record notes.
                released = model._released
                while not released.wait(0.05):
                    if _gone(self.connection):
                        record["ended"] = True
                        break
                self.close_connection = True

            def _transcribe(self, raw: bytes) -> None:
                head = f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode()
                form = BytesParser(policy=HTTP).parsebytes(head + raw)
                fields = {part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
                          for part in form.iter_parts()}
                sent = self.headers.get("Authorization")
                record = {"path": self.path, "purpose": "transcription", "body": {}, "model": fields["model"].decode(),
                          "audio": fields["file"], "key": sent[7:] if sent else None}
                with model._lock:
                    model.requests.append(record)
                    answer = model.heard.pop(0) if model.heard else None
                    if answer is None:
                        model.unscripted.append(record)
                if answer is None:
                    self._send(500, {"error": {"message": "no transcription scripted"}})
                elif isinstance(answer, dict) and answer.get("hang"):
                    self._hang(record)
                elif isinstance(answer, dict):
                    self._send(answer["fail"], answer["body"], answer["headers"])
                else:
                    self._send(200, {"text": answer})

            def do_GET(self) -> None:
                # What only Ollama and LM Studio answer (abilities._served_window).
                if self.path in ("/api/ps", "/api/v1/models"):
                    self._send(404, {})
                    return
                with model._lock:
                    model.requests.append({"path": self.path, "purpose": "models"})
                # As a list of chat models, and as the plan's.
                self._send(200, {"object": "list", "data": [{"id": MODEL, "object": "model"}], "models": plan.MODELS})

            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(size)
                if len(raw) < size:
                    # The asker went before its request was all here, as one a later message stops does: nothing was asked.
                    self.close_connection = True
                    return
                if self.path.endswith("/audio/transcriptions"):
                    self._transcribe(raw)
                    return
                body = json.loads(raw or b"{}")
                headers = {k.lower(): v for k, v in self.headers.items() if k.lower() != "authorization"}
                sent = self.headers.get("Authorization")
                record = {"path": self.path, "body": body, "headers": headers, "key": sent[7:] if sent else None}
                with model._lock:
                    model.requests.append(record)
                if self.path.endswith("/embeddings"):
                    record["purpose"] = "embeddings"
                    inputs = body.get("input")
                    inputs = [inputs] if isinstance(inputs, str) else list(inputs or [])
                    self._send(200, {"object": "list", "model": MODEL, "data": [
                        {"object": "embedding", "index": n, "embedding": _vector(str(v))} for n, v in enumerate(inputs)]})
                    return
                on_plan, on_messages = self.path.endswith("/responses"), self.path.endswith("/messages")
                if on_plan or on_messages:
                    record["raw"] = body
                    broken = messages_wire.refusal(body) if on_messages else plan.refusal(body, model.dialect != "openai")
                    if broken:
                        record["purpose"] = "refused"
                        self._send(400, broken)
                        return
                    body = record["body"] = (messages_wire.as_chat if on_messages else plan.as_chat)(body)
                status, answer, headers = model._answer(body, record)
                if answer == "hang":
                    self._hang(record)
                elif answer is None:
                    # Nothing is sent, and the connection closes rather than waiting for another request.
                    self.close_connection = True
                elif on_plan and status == 200 and answer.get("choices"):
                    self._respond(answer)
                elif on_messages and status == 200 and answer.get("choices"):
                    self._messages(answer, record["raw"])
                else:
                    told = {name: answer.pop(name, None) for name in STREAMED} if isinstance(
                        answer, dict) else {}
                    if status == 200 and body.get("stream") and isinstance(answer, dict) and answer.get("choices"):
                        self._stream(answer, bool((body.get("stream_options") or {}).get("include_usage")), **told)
                    else:
                        self._send(status, answer, headers)

        return Handler


def _gone(connection: socket.socket) -> bool:
    """Whether the asker closed the connection: readable with nothing to read, or reset."""
    # Not select.select: on Linux it cannot take a descriptor numbered past 1023, which a long run reaches.
    with selectors.DefaultSelector() as watch:
        watch.register(connection, selectors.EVENT_READ)
        if not watch.select(0):
            return False
    try:
        return not connection.recv(1, socket.MSG_PEEK)
    except OSError:
        return True


def _vector(words: str) -> list[float]:
    """The same 16 numbers for the same words, so embeddings are stable across runs."""
    digest = hashlib.sha256(words.encode("utf-8")).digest()
    return [b / 255 for b in digest[:16]]
