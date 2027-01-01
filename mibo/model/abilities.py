"""What the saved model can do, measured by a few tiny calls on the app's own call path (tools, a 16 px picture, JSON
mode, thinking) rather than looked up by name; kept in <runtime>/model-abilities.json by chat-completions URL and model.
Until the check has run, the public catalogue's line stands in; the check wins where they differ, but what it left
unsettled ("unstable") is as the catalogue has it, else as use shows it. What a turn needed and could not have is asked
about again by itself (`needed`, `due`). A missing ability means another route or one short line beside the model's name,
never a hang or an empty reply."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import struct
import time
import zlib
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from mibo.model import chatgpt, dialects, modelcatalog, transport
from mibo.model.answer import answer_text, written_reasoning
from mibo.model.endpoints import MODEL_PROBLEMS, chat_completions_url, model_problem
from mibo.model.turns import current_turn, reasoning_shown
from mibo.store import proxies
from mibo.store.appfiles import json_known, json_to_change
from mibo.store.storage import FileLock, atomic_write_text, file_stamp

logger = logging.getLogger("agent")

FILE = "model-abilities.json"
NAMES = ("tools", "pictures", "json", "thinking")
# Each level as an effort word and a thinking budget in tokens; "probe" is the check's own, and each effort word is the
# level of a model whose replies think at it by default (modelprofiles.json default_effort). xhigh and max [own choice]:
# max at 32768, the largest budget Gemini 2.5 Pro takes (ai.google.dev/gemini-api/docs/thinking), xhigh between.
LEVELS = {"standard": ("medium", 4096), "deep": ("high", 12288), "probe": ("low", 1024),
          "low": ("low", 1024), "medium": ("medium", 4096), "high": ("high", 12288), "xhigh": ("xhigh", 24576),
          "max": ("max", 32768)}
# The spellings a host may take for thinking on, as the check tries them.
PARAMS = ("reasoning_effort", "reasoning", "thinking", "enable_thinking")
RECENT_MAX = 8
# The refusals that take an ability from a model, by the field refused.
REFUSALS = {"tools": "tools", "images": "pictures"}
# [own choice] Seconds after a need that was not met until the model is asked again: the first time, and later ones.
AGAIN_S = (3600, 86400)

_TOOL = {"type": "function", "function": {
    "name": "get_time", "description": "Returns the current local time.",
    "parameters": {"type": "object", "properties": {}, "required": []}}}

# Seconds a server on this computer is given to read a model from the disk: as long as Ollama gives itself
# (OLLAMA_LOAD_TIMEOUT, 5 minutes); it gives the load up when the one that asked leaves.
LOAD_S = 300
# The least window that holds the chat's smallest set-up (dm._REFUSE_SHARE; tests/layers/chat/test_setup_fits.py). Ollama
# cuts what is past the window off the front, the rules and the tools, and says nothing.
LEAST_WINDOW = 7168

_cache: dict[Path, tuple[tuple, dict]] = {}
# The window each server on this computer was last seen to run a model at, by (url, model): known before the model is
# measured.
windows: dict[tuple[str, str], int] = {}
# The programs on this computer that list no loaded models, which Ollama and LM Studio do: asked for them once, not at each turn.
_silent: set[str] = set()
# The checks running now, by (url, model); kept so a task is not collected mid-run.
checks: dict[tuple[str, str], asyncio.Task] = {}


def key_of(url: str, model: str) -> str:
    return f"{url} {model}"


def _path(runtime) -> Path:
    return Path(runtime) / FILE


def _read(runtime) -> dict:
    path = _path(runtime)
    # By its time alone, a record written over within one tick of Windows' clock would never be read.
    stamp = file_stamp(path)
    if stamp is None:
        return {}
    kept = _cache.get(path)
    if kept and kept[0] == stamp:
        return kept[1]
    try:
        data = json_known(path)
    except OSError:
        return {}
    _cache[path] = (stamp, data)
    return data


def _change(runtime, edit) -> dict:
    """Read, edit and write the file under its lock; both processes write it."""
    path = _path(runtime)
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=10):
        _cache.pop(path, None)
        data = json_to_change(path)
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
    rec = _record(runtime, url, model)
    served = windows.get((url, model))
    return {**(rec or {}), "served": served} if served else rec


def _record(runtime, url: str, model: str) -> dict | None:
    rec = measured(runtime, url, model)
    seed = modelcatalog.abilities(url, model)
    if seed is None:
        return rec
    if rec is None:
        return {**seed, "url": url, "model": model}
    # What the check found wins; what it got no answer for ("") is as the catalogue has it, and so is what a person is told
    # of that it could not settle.
    return {**seed, **{k: v for k, v in rec.items() if v != "" and not (v == "unstable" and k in REFUSALS.values())}}


def can(runtime, url: str, model: str, name: str) -> str:
    rec = record(runtime, url, model)
    return str((rec or {}).get(name) or "")


def _refused(rec: dict | None) -> set[str]:
    return {REFUSALS[field] for field, _ in (rec or {}).get("quirks") or [] if field in REFUSALS}


def told(rec: dict | None, name: str) -> str:
    """What a person is told of an ability in `rec` (`record`): "yes", "no", or "" while neither is settled."""
    value = "no" if name in _refused(rec) else str((rec or {}).get(name) or "")
    return value if value in ("yes", "no") else ""


def _doubted(rec: dict, name: str) -> bool:
    """Whether the kept record leaves `name` open, or has it missing where the catalogue or the check itself had it."""
    listed = (rec.get("listed") or {}).get(name) or ""
    if name in _refused(rec) or rec.get(name) == "no":
        return "yes" in (listed, rec.get(name))
    return rec.get(name) in ("", "unstable") and not listed


def needed(caller, url: str, model: str, name: str) -> None:
    """A turn needed `name` of the model: kept where its record leaves that in doubt, to be asked about again (`due`)."""
    rec = measured(runtime_of(caller), url, model)
    if rec is None or rec.get("error") or not _doubted(rec, name):
        return
    at, times = (rec.get("again") or {}).get(name) or (0, 0)
    if not at:
        note_learned(caller, url, model, again={**(rec.get("again") or {}), name: [time.time(), times]})


def due(rec: dict, now: float) -> tuple[str, ...]:
    """The abilities a turn needed and could not have, long enough ago to be asked about again."""
    return tuple(name for name, (at, times) in (rec.get("again") or {}).items()
                 if at and now - at >= AGAIN_S[min(times, 1)])


def called(caller, url: str, model: str) -> None:
    """The model called a tool in use, whatever the check made of it."""
    rec = measured(runtime_of(caller), url, model)
    if rec is not None and rec.get("tools") != "yes":
        note_learned(caller, url, model, tools="yes")


def listed(url: str, model: str) -> dict:
    """What the catalogue says of the abilities a person is told of, kept with a check: another word there later asks for a
    new one (panels/modelbar.py)."""
    line = modelcatalog.abilities(url, model) or {}
    return {name: line.get(name) or "" for name in REFUSALS.values()}


def reply_effort(runtime, url: str, model: str):
    """(level, parameter) when replies think: the model was measured to think, at its own default effort
    (modelprofiles.json default_effort), else the standard level; data, not a setting. None for a model that does not."""
    if runtime is None:
        return None
    rec = record(runtime, url, model)
    if (rec or {}).get("thinking") != "yes":
        return None
    param = ((rec or {}).get("thinking_detail") or {}).get("param") or ""
    return (dialects.model_profile(url, model)["default_effort"] or "standard", param) if param in PARAMS else None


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

def seed(caller) -> None:
    """Fold the refusals kept on disk into a caller's quirks, once per change of
    the file; what the process learned itself stays."""
    runtime, quirks = runtime_of(caller), caller.quirks
    if runtime is None or caller.fresh:
        return
    stamp = file_stamp(_path(runtime))
    if stamp is None or caller.seeded == stamp:
        return
    caller.seeded = stamp
    for rec in (_read(runtime).get("models") or {}).values():
        if not isinstance(rec, dict):
            continue
        kept = dict(rec.get("quirks") or [])
        for field, value in kept.items():
            quirks.setdefault((field, rec.get("url"), rec.get("model")), value)
        for field in REFUSALS:
            if field not in kept:
                # Asked again since, the model has the ability.
                quirks.pop((field, rec.get("url"), rec.get("model")), None)


def note_quirk(caller, url: str, model: str, field: str, value) -> None:
    """Keep a refusal learned during ordinary calls with the model's record."""
    runtime = runtime_of(caller)
    if runtime is None or caller.fresh or not measured(runtime, url, model):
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
    if runtime is None or caller.fresh or not measured(runtime, url, model):
        return

    def edit(data):
        rec = (data.get("models") or {}).get(key_of(url, model))
        if isinstance(rec, dict):
            rec.update(found)
    try:
        _change(runtime, edit)
    except OSError as e:
        logger.debug("[Agent] measure not kept: %s", e)


def note_problem(caller, kind: str, url: str, model: str = "") -> None:
    """The class of a failed call (endpoints.PROBLEMS), for the page to name in Settings."""
    runtime = runtime_of(caller)
    if runtime is None:
        return
    try:
        _change(runtime, lambda data: data.__setitem__(
            "problem", {"kind": kind, "url": url, "model": model, "at": time.time()}))
    except OSError as e:
        logger.debug("[Agent] problem not kept: %s", e)


def _standing(data: dict, url: str, model: str) -> dict:
    """The last problem, while it says something of the model `model` at `url` and nothing was answered since; else {}.
    The key, the account and its limit are the service's; what is of the model (MODEL_PROBLEMS) is that model's alone."""
    seen = data.get("problem") or {}
    theirs = seen.get("url") == url and (seen.get("kind") not in MODEL_PROBLEMS or seen.get("model") == model)
    return seen if theirs and not seen.get("answered") else {}


def answered(runtime, url: str, model: str) -> None:
    """The service answered as `model`: what was held against it before is over (problem_now, modelbar._view)."""
    if runtime is None:
        return

    def held(data: dict) -> list[dict]:
        """The problem that stands, and a check of the model that got no answer."""
        rec = (data.get("models") or {}).get(key_of(url, model)) or {}
        return [one for one in (_standing(data, url, model), rec if rec.get("error") else {})
                if one and not one.get("answered")]

    if not held(_read(runtime)):
        return

    def edit(data):
        for one in held(data):
            one["answered"] = time.time()
    try:
        _change(runtime, edit)
    except OSError as e:
        logger.debug("[Agent] answer not kept: %s", e)


def problem_now(runtime, url: str, model: str) -> str:
    """The class of the last failed call of the model in use, "" once the service has answered since; "window_small" for
    as long as a server on this computer runs it at a window that holds no chat."""
    if windows.get((url, model), LEAST_WINDOW) < LEAST_WINDOW:
        return "window_small"
    return str(_standing(_read(runtime), url, model).get("kind") or "")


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
    """The reply's reasoning, kept with the turn for the block above the reply (engine/dm.py puts it on the reply as
    `thinking`). One read as it came counts the seconds the model spent on it rather than the whole call's. A
    helper's reasoning is not the reply's (turns.reasoning_shown)."""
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
    word, budget = LEVELS[level]
    word = dialects.effort(url, str(payload.get("model") or ""), word)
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
    row = dialects.host(url)
    return row is not None and row.name == dialects.ANTHROPIC


def _answer(body: dict) -> str:
    return answer_text(((body.get("choices") or [{}])[0] or {}).get("message") or {})


async def _post(caller, url: str, key: str, payload: dict) -> dict | None:
    """One call through the app's path; the body of a 200, else None."""
    import openai  # noqa: PLC0415 heavy
    try:
        body = await caller.post(url, key, payload, timeout=45)
    except openai.APIStatusError as e:
        if caller.check_refusal is None:
            caller.check_refusal = (e.status_code, e.response.text[:400])
        return None
    except openai.APIError as e:
        logger.info("[Agent] ability check call failed: %s", type(e).__name__)
        return None
    return body if body.get("choices") else None


def _params_for(caller, url: str, model: str) -> tuple[str, ...]:
    """The spellings of thinking on to try, the host's own first (dialects.py)."""
    row = dialects.host(url)
    if row is not None and row.on:
        # A model with no switch is asked by its effort first: a switch it ignores would be taken for the one that works.
        first = "reasoning_effort" if dialects.always_thinks(model, url) else ""
        return tuple(sorted(row.on, key=lambda name: name != first))
    if caller.thinking_verdict(url, model):
        return ("thinking", "reasoning_effort")
    return ("reasoning_effort", "thinking")


# The fields a host's model list gives the context window in: OpenRouter, vLLM, Groq, others.
CONTEXT_FIELDS = ("context_length", "max_model_len", "context_window", "max_context_length")


def _run_at(row: dict, model: str) -> int:
    """The context length a local server's row says it runs `model` at: Ollama's `context_length` (its name may leave
    the tag `latest` out), LM Studio's of the loaded instance; 0 when the row is another model's."""
    if model in {str(row.get("name")), str(row.get("name")).removesuffix(":latest")}:
        return int(row.get("context_length") or 0)
    return next((int((one.get("config") or {}).get("context_length") or 0) for one in row.get("loaded_instances") or []
                 if model in (one.get("id"), row.get("key"))), 0)


async def _served_window(url: str, model: str) -> int | None:
    """The context length a server on this computer runs `model` at, 0 while it is not loaded: Ollama's GET /api/ps
    (https://docs.ollama.com/api/ps), LM Studio's GET /api/v1/models (https://lmstudio.ai/docs/developer/rest/list). None
    at any other address, and from another program."""
    if not proxies.loopback(url) or url in _silent:
        return None
    parts = urlsplit(url)
    found = None
    # Loopback only: no proxy has a say, and no certificates are loaded, for which the page would stand still.
    async with httpx.AsyncClient(base_url=f"{parts.scheme}://{parts.netloc}", trust_env=False, verify=False, timeout=5) as client:
        for path in ("/api/ps", "/api/v1/models"):
            try:
                body = (await client.get(path)).json()
            except httpx.HTTPError:
                # Not running, or too busy to say.
                return None
            except ValueError:
                continue
            if isinstance(body, dict) and isinstance(body.get("models"), list):
                found = found or next((n for row in body["models"] if isinstance(row, dict) and (n := _run_at(row, model))), 0)
    if found is None:
        _silent.add(url)
    return found


async def _load(url: str, key: str, model: str) -> bool:
    """A model asked for one token, which has a server on this computer read it from the disk first; False when it did not
    answer within LOAD_S. A refusal is told by the request that follows."""
    try:
        async with httpx.AsyncClient(trust_env=False, verify=False, timeout=httpx.Timeout(LOAD_S, connect=5)) as client:
            await client.post(url, headers={"Authorization": f"Bearer {key}"} if key else {}, json={
                "model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]})
    except httpx.ReadTimeout:
        return False
    except httpx.HTTPError:
        pass
    return True


async def _seen_window(url: str, model: str) -> int | None:
    found = await _served_window(url, model)
    if found:
        windows[(url, model)] = found
    return found


async def load(base: str, key: str, model: str) -> None:
    """Before a model of a server on this computer is tried: loaded, however long its disk takes, and its window read, so
    the chat never sends more than it holds. A ValueError where neither can be; at any other address nothing."""
    url = chat_completions_url(base)
    if not proxies.loopback(url):
        return
    found = await _seen_window(url, model)
    if not found:
        if not await _load(url, key, model):
            raise ValueError("model_timeout")
        found = await _seen_window(url, model)
    if found and found < LEAST_WINDOW:
        raise ValueError("model_window_small")


async def reread_window(caller, url: str, model: str) -> bool:
    """Whether the window a server on this computer runs `model` at was read anew and kept with its record: the person
    may have given it another since. A model that is not loaded is loaded first."""
    found = await _seen_window(url, model)
    if found == 0:
        await _load(url, caller.endpoint_for(model)[1], model)
        found = await _seen_window(url, model)
    if found:
        # What it refused at before was the window it had then.
        caller.learned.get((url, model), {}).pop("context_error", None)
        kept = measured(runtime_of(caller), url, model) or {}
        if (kept.get("context"), kept.get("context_error") or 0) != (found, 0):
            note_learned(caller, url, model, context=found, context_error=0)
    return bool(found)


async def _context(url: str, key: str, model: str) -> int:
    """The model's context window in tokens as a server on this computer runs it, else as the host's own model list states
    it; 0 when neither does. Ollama gives a model 4,096 on a card under 24 GB (https://docs.ollama.com/context-length),
    whatever the model's own is, and leaves out unsaid what is past it."""
    import openai  # noqa: PLC0415 heavy
    served = await _served_window(url, model)
    if served:
        return served
    try:
        rows = [r.to_dict() for r in (await transport.client(url, key).models.list(timeout=20)).data]
    except openai.APIError:
        return 0
    row = next((r for r in rows if r.get("id") == model), {})
    found = [row.get(k) for k in CONTEXT_FIELDS] + [(row.get("top_provider") or {}).get("context_length")]
    return next((int(v) for v in found if isinstance(v, int) and v > 0), 0)


def _called(message: dict | None) -> bool:
    return any((c.get("function") or {}).get("name") == "get_time"
               for c in (message or {}).get("tool_calls") or [] if isinstance(c, dict))


async def _plain(caller, url: str, key: str, payload: dict) -> dict | None:
    """One call with thinking off; the body of a 200, else None."""
    caller.thinking_off(payload, url)
    return await _post(caller, url, key, payload)


async def _measure_tools(caller, url: str, model: str) -> str:
    """One tool round, and one more with the tool required when the first answered in words, unless the catalogue settles
    it. A model that answers both in words calls none."""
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
    if modelcatalog.entry(url, model):
        return "unstable"
    again = await tool_round("Call get_time.", choice="required")
    return "unstable" if _called(again) or (again is None and ("tools", url, model) not in caller.quirks) else "no"


async def _measure_pictures(caller, url: str, key: str, model: str) -> dict:
    """{"pictures", "pointing"}: where a circle is in one drawn picture (_measure_pointing). Its right place shows both;
    anything else but a refusal of pictures leaves open whether a model the catalogue does not have as seeing sees, and a
    16 px red square asks that."""
    pointing = await _measure_pointing(caller, url, key, model)
    if ("images", url, model) in caller.quirks:
        return {"pictures": "no"}
    if pointing in ("px", "norm") or (pointing == "none" and (modelcatalog.entry(url, model) or {}).get("images")):
        return {"pictures": "yes", "pointing": pointing}
    pictures = await _measure_colour(caller, url, key, model)
    return {"pictures": pictures, **({"pointing": pointing} if pictures in ("yes", "unstable") else {})}


async def _measure_colour(caller, url: str, key: str, model: str) -> str:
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
    from mibo.see import profile  # noqa: PLC0415 up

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
    line = modelcatalog.entry(url, model)
    out: dict = {"tools": await _measure_tools(caller, url, model), **await _measure_pictures(caller, url, key, model)}
    out["json"], quiet = await _measure_json(caller, url, key, model)
    # One the catalogue has as a model that does not reason, and that showed no reasoning, is not asked to.
    out["thinking_detail"] = ({"reasons": False, "off": True, "param": ""} if quiet and line and not line.get("reasoning")
                              else await _measure_thinking(caller, url, key, model, quiet))
    out["thinking"] = "yes" if out["thinking_detail"]["reasons"] else ("no" if quiet is not None else "")
    # The window as the host lists it, one source of the budget's (context.window); the catalogue's stands for it.
    if not line:
        out["context"] = await _context(url, key, model)
    return out


async def _on_the_plan(home: Path, caller, url: str, model: str) -> dict:
    """The same for a model of the ChatGPT plan, from the account's own list and the catalogue and without a request, as each
    counts against the allowance: every request there may carry tools and ask for JSON (model/responses.py)."""
    try:
        listed = {row["id"]: row for row in await asyncio.to_thread(chatgpt.models, home)}
    except (chatgpt.SignedOut, chatgpt.Unreachable) as e:
        caller.check_refusal = ((401, chatgpt.SIGNED_OUT) if isinstance(e, chatgpt.SignedOut)
                                else (403, str(e)) if isinstance(e, chatgpt.Refused) else None)
        return {}
    row = listed.get(model)
    if row is None:
        caller.check_refusal = (404, "")
        return {}
    known = modelcatalog.abilities(url, model) or {}
    efforts = row.get("efforts")
    least = efforts[0] if efforts else modelcatalog.lowest_effort(modelcatalog.entry(url, model))
    reasons = bool(efforts) if efforts is not None else known.get("thinking") != "no"
    return {"name": row["name"], "tools": "yes", "json": "yes",
            "pictures": {True: "yes", False: "no", None: ""}[row.get("pictures")],
            "thinking": "yes" if reasons else "no", "context": row.get("context") or 0,
            "thinking_detail": {"reasons": reasons, "param": "reasoning_effort" if reasons else "",
                                "off": least in ("none", "minimal")}}


async def _measure_again(caller, url: str, key: str, model: str, before: dict, names: tuple[str, ...]) -> dict:
    """The kept record `before` with only `names` measured anew, everything else it learned assumed."""
    caller.quirks.update({(field, url, model): value for field, value in before.get("quirks") or []
                          if REFUSALS.get(field) not in names})
    found = {**({"tools": await _measure_tools(caller, url, model)} if "tools" in names else {}),
             **(await _measure_pictures(caller, url, key, model) if "pictures" in names else {})}
    # No answer now: what was refused before still is.
    caller.quirks.update({(field, url, model): value for field, value in before.get("quirks") or []
                          if REFUSALS.get(field) in names and not found[REFUSALS[field]]})
    again = {name: [0, times + (name in names)] for name, (_, times) in before["again"].items()}
    return {**before, **{name: value for name, value in found.items() if value}, "again": again}


async def check(home: Path, values: dict, first: Callable[[], Awaitable[None]] | None = None,
                names: tuple[str, ...] = ()) -> dict:
    """Measure the saved model through the app's own call path and keep the
    result with the refusals it taught. Costs a few hundred tokens. `first`: awaited before; `names`: these abilities
    alone, a model of the ChatGPT plan's all together, as that asks it nothing."""
    from mibo.model import drafting  # noqa: PLC0415 cycle
    from mibo.model.llm import purpose  # noqa: PLC0415 cycle

    if first is not None:
        await first()
    await transport.loaded()
    caller = drafting.page_client(Path(home), values, timeout_s=45.0, fixed="check")
    runtime = caller.runtime
    # Measured afresh: nothing learned before is assumed.
    caller.fresh = True
    url = chat_completions_url(caller.base_url)
    model = caller.model
    add_recent(runtime, caller.base_url, model)
    # Loaded before its first question, which has less time than a disk may take.
    await reread_window(caller, url, model)
    before = measured(runtime, url, model) or {}
    with purpose("check"):
        found = await (_on_the_plan(Path(home), caller, url, model) if chatgpt.serves(url)
                       else _measure_again(caller, url, caller.api_key, model, before, names) if names
                       else _measure(caller, url, caller.api_key, model))
    learned = [[f, v] for (f, u, m), v in caller.quirks.items() if u == url and m == model]
    rec = {"url": url, "model": model, **found, "at": time.time(), "quirks": learned, "listed": listed(url, model)}
    # The window a server refused at and the longest answer it said it writes stay, whatever the catalogue or the host's
    # list says; a server on this computer says what window it gives now.
    stated = {k: before[k] for k in ("context_error", "output_error") if before.get(k)}
    if "context_error" in stated and await _served_window(url, model):
        del stated["context_error"]
    rec.update(stated)
    if not any(found.get(n) for n in NAMES):
        # Nothing answered: kept as unmeasured, with why, so the page can say so and the next run asks again.
        rec["error"] = model_problem(*(caller.check_refusal or (None, ""))) or "unreachable"

    def edit(data):
        models = dict(data.get("models") or {})
        models[key_of(url, model)] = rec
        data["models"] = models
    _change(runtime, edit)
    logger.info("[Agent] model %s measured: %s", model,
                ", ".join(f"{n}={found.get(n) or '?'}" for n in NAMES))
    return rec


def start_check(home: Path, values: dict, url: str, model: str,
                first: Callable[[], Awaitable[None]] | None = None, names: tuple[str, ...] = ()) -> asyncio.Task:
    slot = (url, model)
    task = checks.get(slot)
    if task is None or task.done():
        # `model` may be the one set for the chat alone.
        task = asyncio.create_task(check(home, {**values, "LLM_MODEL": model}, first, names))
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


def _asked_now(runtime, url: str, model: str) -> bool:
    """Whether a check of the model is under way, or one of this run of the app got its answers."""
    task = checks.get((url, model))
    return task is not None and (not task.done() or not (measured(runtime, url, model) or {"error": "none kept"}).get("error"))


async def start_up(caller) -> None:
    """A character's models at its start: the reply model, and a fallback on an endpoint of its own, each asked one
    small question, so a wrong key or address shows now rather than in the outage a fallback is for. An endpoint of
    unknown dialect is asked about `thinking` in it, before the first gate call; the call path remembers the
    answer. The abilities themselves are measured beside it (start_check), through a caller that assumes nothing; a model
    asked there in this run of the app, as one just connected is, is not asked again."""
    from mibo.model.llm import classify_error, purpose  # noqa: PLC0415 cycle
    if not caller.enabled:
        return
    await transport.loaded()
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
        if chatgpt.serves(url) or _asked_now(models.runtime, url, model):
            # The plan's allowance is for the person's requests: the check of the account's list says as much.
            continue
        payload = {"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}
        # A host whose row spells its own off switch (dialects.py) is not asked.
        row = dialects.host(url)
        if models.thinking_verdict(url, model) is None and (row is None or row.off is None):
            payload["thinking"] = {"type": "disabled"}
        # Loaded first, however long its disk takes: the question has 15 seconds.
        await reread_window(models, url, model)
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
        else:
            # Loaded by the question: the person may have given it another window since the check.
            await reread_window(models, url, model)
    await caller.vectors.probe()
