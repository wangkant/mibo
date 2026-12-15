"""What the saved model can do, measured rather than looked up by name.

A handful of tiny calls go through the app's own call path (llm.ModelClient), so a
refusal is learned the usual way: one tool round with one small tool, a 16 px
picture, JSON mode with thinking off, and a short question with thinking on.
A model that takes pictures also points at one drawn picture (see/profile.py's
self-test), kept as `pointing`: how it works a window only a picture can work.
The answers and the refusals those calls taught (llm's quirks) are kept in
<runtime>/model-abilities.json, keyed by the chat URL and the model, so the
service process and the page read the same answers after a restart. Ordinary calls add what they measure to the
record (note_learned): the ratio of reported to estimated tokens and the window an overflow error stated (context.py).
A model the public catalogue lists (modelcatalog.py) works from the catalogue's line until its check has run, and
the check's answers win where they differ.

    record(runtime, url, model)       the abilities: measured over the catalogue's, or None for neither
    measured(runtime, url, model)     the check's own record, or None before a check
    can(runtime, url, model, name)    "yes", "no", "unstable", or "" when not measured;
                                      name is one of NAMES (tools, pictures, json, thinking)
    efforts(rec)                      the thinking levels the composer offers ([] for none)
    reply_effort(runtime, url, model) (level, parameter) for a reply that should think, else None
    thinking_on(payload, url, level, parameter)
                                      spell thinking on for that parameter; returns the token budget
    await check(home, values)         run the calls, keep the result, return it
    start_check(home, values, url, model)  the check run beside the app, one at a time for a model
    await checked(url, model, within) back once that check has ended, or after `within` seconds
    await start_up(caller)            a character's start: each endpoint it calls asked one small question, then
                                      its embeddings; the one start-up check beside start_check's measure

`url` is always the chat-completions URL (endpoints.chat_completions_url), as llm keys its quirks.
A missing ability means another route (the call path already has one for each refusal)
or one plain sentence on the Settings page; never a hang or an empty reply.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import struct
import time
import zlib
from pathlib import Path

from . import modelcatalog
from .answer import answer_text, written_reasoning
from .endpoints import chat_completions_url
from .storage import FileLock, atomic_write_text

logger = logging.getLogger("agent")

FILE = "model-abilities.json"
NAMES = ("tools", "pictures", "json", "thinking")
# auto: standard wherever the model was measured to think; the others are the person's choice.
EFFORTS = ("auto", "off", "standard", "deep")
# Each level as an effort word and a thinking budget in tokens; "probe" is the check's own.
LEVELS = {"standard": ("medium", 4096), "deep": ("high", 12288), "probe": ("low", 1024)}
# The spellings a host may take for thinking on, as the check tries them.
PARAMS = ("reasoning_effort", "reasoning", "thinking", "enable_thinking")
RECENT_MAX = 8
# A problem a call reported counts for the reply that was waiting for this long.
PROBLEM_FRESH_S = 900

_TOOL = {"type": "function", "function": {
    "name": "get_time", "description": "Returns the current local time.",
    "parameters": {"type": "object", "properties": {}, "required": []}}}

_cache: dict[Path, tuple[float, dict]] = {}
# The checks running now, by (url, model); kept so a task is not collected mid-run.
checks: dict[tuple[str, str], asyncio.Task] = {}
# Per process: which runtime file's quirks were last folded into which caller.
_seeded: dict[int, float] = {}


def key_of(url: str, model: str) -> str:
    return f"{url} {model}"


def _path(runtime) -> Path:
    return Path(runtime) / FILE


def _read(runtime) -> dict:
    path = _path(runtime)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return {}
    kept = _cache.get(path)
    if kept and kept[0] == stamp:
        return kept[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    _cache[path] = (stamp, data)
    return data


def _change(runtime, edit) -> dict:
    """Read, edit and write the file under its lock; both processes write it."""
    path = _path(runtime)
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=10):
        _cache.pop(path, None)
        data = dict(_read(runtime))
        edit(data)
        atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=1), fsync=False)
        _cache.pop(path, None)
    return data


def runtime_of(caller) -> Path | None:
    """The runtime folder of a model caller (llm.ModelClient.runtime)."""
    # Read plainly: an object that is no ModelClient must fail here, not pass for a caller without a folder
    # (which would skip the spending-limit pause).
    return caller.runtime


# ------------------------------------------------------------------ reading --

def measured(runtime, url: str, model: str) -> dict | None:
    if runtime is None:
        return None
    rec = (_read(runtime).get("models") or {}).get(key_of(url, model))
    return rec if isinstance(rec, dict) else None


def record(runtime, url: str, model: str) -> dict | None:
    rec = measured(runtime, url, model)
    seed = modelcatalog.abilities(url, model)
    if seed is None:
        return rec
    if rec is None:
        return {**seed, "url": url, "model": model}
    # What the check found wins; an answer it could not get ("") keeps the catalogue's.
    return {**seed, **{k: v for k, v in rec.items() if v != ""}}


def can(runtime, url: str, model: str, name: str) -> str:
    rec = record(runtime, url, model)
    return str((rec or {}).get(name) or "")


def efforts(rec: dict | None) -> list[str]:
    """The levels the composer offers: none for a model that never reasons or
    takes no setting; no "off" for one that always reasons."""
    thinking = (rec or {}).get("thinking_detail") or {}
    if not thinking.get("reasons") or not thinking.get("param"):
        return []
    return [e for e in EFFORTS if e != "off" or thinking.get("off")]


def reply_effort(runtime, url: str, model: str):
    """(level, parameter) when replies think: the model was measured to think, at the standard level (the app's
    choice, not a setting); None for a model that does not."""
    if runtime is None:
        return None
    rec = record(runtime, url, model)
    if (rec or {}).get("thinking") != "yes":
        return None
    param = ((rec or {}).get("thinking_detail") or {}).get("param") or ""
    return ("standard", param) if param in PARAMS else None


def recent(runtime, base: str) -> list[str]:
    rows = (_read(runtime).get("recent") or {}).get(base.rstrip("/")) or []
    return [str(m) for m in rows if isinstance(m, str)]


def add_recent(runtime, base: str, model: str) -> None:
    def edit(data):
        rows = dict(data.get("recent") or {})
        mine = [m for m in rows.get(base.rstrip("/"), []) if m != model]
        rows[base.rstrip("/")] = [model, *mine][:RECENT_MAX]
        data["recent"] = rows
    _change(runtime, edit)


# --------------------------------------------------- what calls write back --

def seed(caller, quirks: dict) -> None:
    """Fold the refusals kept on disk into a caller's quirks, once per change of
    the file; what the process learned itself stays."""
    runtime = runtime_of(caller)
    if runtime is None or caller.__dict__.get("_abilities_fresh"):
        return
    try:
        stamp = _path(runtime).stat().st_mtime_ns
    except OSError:
        return
    if _seeded.get(id(quirks)) == stamp:
        return
    _seeded[id(quirks)] = stamp
    for rec in (_read(runtime).get("models") or {}).values():
        if not isinstance(rec, dict):
            continue
        for field, value in rec.get("quirks") or []:
            quirks.setdefault((field, rec.get("url"), rec.get("model")), value)


def note_quirk(caller, url: str, model: str, field: str, value) -> None:
    """Keep a refusal learned during ordinary calls with the model's record."""
    runtime = runtime_of(caller)
    if runtime is None or caller.__dict__.get("_abilities_fresh") or not measured(runtime, url, model):
        return

    def edit(data):
        rec = (data.get("models") or {}).get(key_of(url, model))
        if isinstance(rec, dict) and [field, value] not in rec.get("quirks", []):
            rec["quirks"] = [*rec.get("quirks", []), [field, value]]
    try:
        _change(runtime, edit)
    except OSError as e:
        logger.debug("[Agent] refusal not kept: %s", e)


def note_learned(caller, url: str, model: str, **found) -> None:
    """Keep what ordinary calls measured (context.py: `token_ratio`, `context_error`) with the model's record;
    a check measures the ratio afresh and keeps the window an overflow stated."""
    runtime = runtime_of(caller)
    if runtime is None or caller.__dict__.get("_abilities_fresh") or not measured(runtime, url, model):
        return

    def edit(data):
        rec = (data.get("models") or {}).get(key_of(url, model))
        if isinstance(rec, dict):
            rec.update(found)
    try:
        _change(runtime, edit)
    except OSError as e:
        logger.debug("[Agent] measure not kept: %s", e)


def note_problem(caller, kind: str, url: str) -> None:
    """The class of a failed call (endpoints.PROBLEMS), for the page to name in the chat."""
    runtime = runtime_of(caller)
    if runtime is None:
        return
    try:
        _change(runtime, lambda data: data.__setitem__(
            "problem", {"kind": kind, "url": url, "at": time.time()}))
    except OSError as e:
        logger.debug("[Agent] problem not kept: %s", e)


def problem_since(runtime, since: float) -> str:
    seen = _read(runtime).get("problem") or {}
    at = seen.get("at") if isinstance(seen.get("at"), (int, float)) else 0
    return str(seen.get("kind") or "") if at >= since and time.time() - at < PROBLEM_FRESH_S else ""


def reasoning_of(message: dict) -> str:
    """The reasoning a message carries: DeepSeek's `reasoning_content`, OpenRouter's and Ollama's `reasoning`,
    Mistral's thinking parts, or a <think> block written into the words."""
    text = message.get("reasoning_content") or message.get("reasoning") or ""
    content = message.get("content")
    if not text and isinstance(content, list):
        text = "".join(str(t.get("text") or "") for p in content if isinstance(p, dict) and p.get("type") == "thinking"
                       for t in p.get("thinking") or [] if isinstance(t, dict))
    if not text and isinstance(content, str):
        text = written_reasoning(content)
    return str(text).strip()


def note_reasoning(text: str, seconds: float) -> None:
    """The reply's reasoning, kept with the turn for the block above the reply (dm.py puts it on the reply as
    `thinking`). One read as it came counts the seconds the model spent on it rather than the whole call's. A
    helper's reasoning is not the reply's (turns.reasoning_shown)."""
    from .turns import current_turn, reasoning_shown
    turn = current_turn.get()
    if turn is None or not reasoning_shown.get():
        return
    seconds = turn.heard(seconds)
    if not text:
        return
    held = turn.thinking or {"s": 0, "text": ""}
    turn.thinking = {"s": round(held["s"] + seconds), "text": (held["text"] + "\n\n" + text).strip()[:8000]}


def thinking_on(payload: dict, url: str, level: str, param: str) -> int:
    """Ask for thinking at `level` in the spelling `param` the model took; any
    off switch goes. Returns the thinking budget, which the caller adds to max_tokens."""
    from . import dialects
    word, budget = LEVELS[level]
    word = dialects.effort(str(payload.get("model") or ""), word)
    for name in (*PARAMS, "thinking_budget"):
        payload.pop(name, None)
    if param == "reasoning_effort":
        payload["reasoning_effort"] = word
    elif param == "reasoning":
        payload["reasoning"] = {"effort": word}
    elif param == "enable_thinking":
        payload["enable_thinking"] = True
        if dialects.model_profile(url, str(payload.get("model") or ""))["thinking_budget"]:
            payload["thinking_budget"] = budget
    elif param == "thinking":
        dialects.switch_on(payload, url, word, budget)
    return budget


# -------------------------------------------------------------- the check --

def _png() -> str:
    """A 16 px red square, as a data URL."""
    rows = b"".join(b"\x00" + b"\xdc\x14\x14" * 16 for _ in range(16))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(raw).decode()


_RED = re.compile(r"\bred\b")


def _reasoned(body: dict) -> bool:
    choice = ((body.get("choices") or [{}])[0]) or {}
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    details = usage.get("completion_tokens_details") if isinstance(usage.get("completion_tokens_details"), dict) else {}
    return bool(reasoning_of(choice.get("message") or {}) or (details.get("reasoning_tokens") or 0) > 0)


def _unshown(url: str) -> bool:
    from . import dialects
    row = dialects.host(url)
    return row is not None and row.name == dialects.ANTHROPIC


def _answer(body: dict) -> str:
    return answer_text(((body.get("choices") or [{}])[0] or {}).get("message") or {})


async def _post(caller, url: str, key: str, payload: dict) -> dict | None:
    """One call through the app's path; the body of a 200, else None."""
    import openai
    try:
        body = await caller.post(url, key, payload, timeout=45)
    except openai.APIStatusError as e:
        caller.__dict__.setdefault("_check_status", e.status_code)
        caller.__dict__.setdefault("_check_text", e.response.text[:400])
        return None
    except openai.APIError as e:
        logger.info("[Agent] ability check call failed: %s", type(e).__name__)
        return None
    return body if body.get("choices") else None


def _params_for(caller, url: str, model: str) -> tuple[str, ...]:
    """The spellings of thinking on to try, the host's own first (dialects.py)."""
    from . import dialects
    row = dialects.host(url)
    if row is not None and row.on:
        return row.on
    if caller.thinking_verdict(url, model):
        return ("thinking", "reasoning_effort")
    return ("reasoning_effort", "thinking")


# The fields a host's model list gives the context window in: OpenRouter, vLLM, Groq, others.
_CONTEXT_FIELDS = ("context_length", "max_model_len", "context_window", "max_context_length")


async def _context(url: str, key: str, model: str) -> int:
    """The model's context window in tokens as the host's own model list states it; 0 when it does not."""
    import openai

    from . import transport
    try:
        rows = [r.to_dict() for r in (await transport.client(url, key).models.list(timeout=20)).data]
    except openai.APIError:
        return 0
    row = next((r for r in rows if r.get("id") == model), {})
    found = [row.get(k) for k in _CONTEXT_FIELDS] + [(row.get("top_provider") or {}).get("context_length")]
    return next((int(v) for v in found if isinstance(v, int) and v > 0), 0)


def _called(message: dict | None) -> bool:
    return any((c.get("function") or {}).get("name") == "get_time"
               for c in (message or {}).get("tool_calls") or [] if isinstance(c, dict))


async def _plain(caller, url: str, key: str, payload: dict) -> dict | None:
    """One call with thinking off; the body of a 200, else None."""
    caller.thinking_off(payload, url)
    return await _post(caller, url, key, payload)


async def _measure_tools(caller, url: str, model: str) -> str:
    """One tool round, and one more with the tool required when the first answered in words."""
    async def tool_round(said: str, **how) -> dict | None:
        """One round with one small tool, as the reply's rounds call them; None when the call failed."""
        try:
            return await caller.tool_round("", [{"role": "user", "content": said}], model, [_TOOL], timeout=45, **how)
        except Exception as e:
            logger.info("[Agent] ability check call failed: %s", type(e).__name__)
            return None

    message = await tool_round("Call get_time now. Do not answer in words.")
    if ("tools", url, model) in caller.quirks:
        return "no"
    if _called(message):
        return "yes"
    if message is None:
        return ""
    again = await tool_round("Call get_time.", choice="required")
    return "unstable" if _called(again) else ("no" if ("tools", url, model) in caller.quirks else "unstable")


async def _measure_pictures(caller, url: str, key: str, model: str) -> str:
    """A 16 px red square, its colour asked."""
    body = await _plain(caller, url, key, {"model": model, "max_tokens": 60, "messages": [{"role": "user", "content": [
        {"type": "text", "text": "What colour is this square? Answer with exactly one word from: red, green, blue, none."},
        {"type": "image_url", "image_url": {"url": _png()}}]}]})
    if ("images", url, model) in caller.quirks:
        return "no"
    if body is None:
        return ""
    said = _answer(body)
    if _RED.search(said.lower()):
        return "yes"
    if said.strip().lower().strip(".!\"' ") == "none":
        # Took the picture and could not see it: the words alone from now on.
        caller.remember_refusal(url, model, "images")
        return "no"
    # No words at all (a model still thinking at 60 tokens says nothing): unknown, not blind.
    return "unstable" if said else ""


async def _measure_pointing(caller, url: str, key: str, model: str):
    """How the model points at a drawn picture (see/profile.py's self-test)."""
    from .see import profile

    async def ask(system: str, messages: list[dict]) -> str | None:
        body = await _plain(caller, url, key, {"model": model, "max_tokens": 80,
                                               "messages": [{"role": "system", "content": system}, *messages]})
        return None if body is None else _answer(body)
    return await profile.selftest(ask, model)


async def _measure_json(caller, url: str, key: str, model: str) -> tuple[str, bool | None]:
    """JSON mode with thinking off, at about 60 tokens: the ability, and whether the answer came without reasoning
    (None when nothing answered), which shows whether thinking goes off."""
    body = await _plain(caller, url, key, {
        "model": model, "max_tokens": 60, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": "Answer with one JSON object and nothing else."},
                     {"role": "user", "content": 'Return {"ok": true} as JSON.'}]})
    if body is None:
        return ("no" if ("response_format", url, model) in caller.quirks else ""), None
    quiet = not _reasoned(body)
    if ("response_format", url, model) in caller.quirks:
        return "no", quiet
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", _answer(body).strip())
    try:
        parsed = isinstance(json.loads(text), dict)
    except ValueError:
        parsed = False
    return ("yes" if parsed else "unstable"), quiet


async def _measure_thinking(caller, url: str, key: str, model: str, quiet: bool | None) -> dict:
    """Thinking on: a short question with each spelling the host may take, the first taken kept."""
    reasons, param = quiet is False, ""
    for name in _params_for(caller, url, model):
        payload = {"model": model, "max_tokens": 300,
                   "messages": [{"role": "user", "content": "Is 391 a prime number? Answer yes or no."}]}
        payload["max_tokens"] += thinking_on(payload, url, "probe", name)
        body = await _post(caller, url, key, payload)
        # Taken when the field survived the call (a refusal drops it) and the answer shows reasoning. Claude's
        # compatible endpoint shows none ("The response doesn't include Claude's thinking", and its token details
        # are "Always empty": platform.claude.com/docs/en/api/openai-sdk), so there the surviving field is the sign.
        if body is not None and (_reasoned(body) or (name in payload and _unshown(url))):
            reasons = True
            if name in payload:
                param = name
                break
    return {"reasons": reasons, "off": quiet is not False, "param": param}


async def _measure(caller, url: str, key: str, model: str) -> dict:
    out: dict = {"tools": await _measure_tools(caller, url, model),
                 "pictures": await _measure_pictures(caller, url, key, model)}
    if out["pictures"] in ("yes", "unstable"):
        out["pointing"] = await _measure_pointing(caller, url, key, model)
    out["json"], quiet = await _measure_json(caller, url, key, model)
    out["thinking_detail"] = await _measure_thinking(caller, url, key, model, quiet)
    out["thinking"] = "yes" if out["thinking_detail"]["reasons"] else ("no" if quiet is not None else "")
    # The window as the host lists it, one source of the budget's (context.window); the catalogue's stands for it.
    if not modelcatalog.entry(url, model):
        out["context"] = await _context(url, key, model)
    return out


async def check(home: Path, values: dict) -> dict:
    """Measure the saved model through the app's own call path and keep the
    result with the refusals it taught. Costs a few hundred tokens."""
    from . import drafting
    from .llm import purpose

    caller = drafting.page_client(Path(home), values, timeout_s=45.0, fixed="check")
    runtime = caller.runtime
    # Measured afresh: nothing learned before is assumed.
    caller.__dict__["_abilities_fresh"] = True
    url = chat_completions_url(caller.base_url)
    model = caller.model
    add_recent(runtime, caller.base_url, model)
    with purpose("check"):
        found = await _measure(caller, url, caller.api_key, model)
    learned = [[f, v] for (f, u, m), v in caller.quirks.items() if u == url and m == model]
    rec = {"url": url, "model": model, "at": time.time(), **found, "quirks": learned}
    # The window a server refused at stays, whatever the catalogue or the host's list says.
    stated = (measured(runtime, url, model) or {}).get("context_error")
    if stated:
        rec["context_error"] = stated
    if not any(found.get(n) for n in NAMES):
        # Nothing answered: kept as unmeasured, with why, so the page can say so and offer the check again.
        from .endpoints import model_problem
        rec["error"] = model_problem(caller.__dict__.get("_check_status"), caller.__dict__.get("_check_text", "")) or "unreachable"

    def edit(data):
        models = dict(data.get("models") or {})
        models[key_of(url, model)] = rec
        data["models"] = models
    _change(runtime, edit)
    logger.info("[Agent] model %s measured: %s", model,
                ", ".join(f"{n}={found.get(n) or '?'}" for n in NAMES))
    return rec


def start_check(home: Path, values: dict, url: str, model: str) -> asyncio.Task:
    slot = (url, model)
    task = checks.get(slot)
    if task is None or task.done():
        task = asyncio.create_task(check(home, values))
        task.add_done_callback(lambda t: t.cancelled() or (t.exception() and logger.warning(
            "[Agent] ability check failed: %s", type(t.exception()).__name__)))
        checks[slot] = task
    return task


async def checked(url: str, model: str, within: float) -> None:
    """Back when the model's check under way has ended, or after `within` seconds; at once when none runs or the
    catalogue lists the model, whose check then goes on beside the reply."""
    if modelcatalog.entry(url, model):
        return
    task = checks.get((url, model))
    for _ in range(int(within / 0.25)):
        if task is None or task.done():
            return
        await asyncio.sleep(0.25)


async def start_up(caller) -> None:
    """A character's models at its start: the reply model, and a fallback on an endpoint of its own, each asked one
    small question, so a wrong key or address shows now rather than in the outage a fallback is for. An endpoint of
    unknown dialect is asked about `thinking` in it, before the first gate call; the call path remembers the
    answer. The abilities themselves are measured beside it (start_check), through a caller that assumes nothing."""
    from . import dialects
    from .llm import classify_error, purpose
    if not caller.enabled:
        return
    models = caller.models
    gate = caller.llm_judge_model
    logger.info("[Agent] models: replies %s, reply gate %s%s", caller.model, gate,
                " (the reply model; LLM_JUDGE_MODEL can name a cheaper one)" if gate == caller.model else "")
    asked = [caller.model]
    if models.endpoint_for(models.fallback_model) != models.endpoint_for(caller.model):
        asked.append(models.fallback_model)
    for n, model in enumerate(asked):
        label = ("reply", "fallback")[n]
        url, key = models.endpoint_for(model)
        payload = {"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}
        # A host whose row spells its own off switch (dialects.py) is not asked.
        row = dialects.host(url)
        if models.thinking_verdict(url, model) is None and (row is None or row.off is None):
            payload["thinking"] = {"type": "disabled"}
        try:
            with purpose("check"):
                body = await models.post(url, key, payload, timeout=15)
            logger.info("[Agent] %s model probe OK: configured=%s actual=%s", label, model, body.get("model", "?"))
        except Exception as e:
            if classify_error(e) == "fatal_auth":
                models.report_fatal(e, model)
            logger.warning("[Agent] %s model probe failed: %s", label, e)
            # What the page's status shows, until an answer from the model clears it.
            if not n:
                models.unreachable = True
    await caller._probe_embeddings()
