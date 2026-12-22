"""The chat's tools for an endpoint that takes no tool calls: the same tools, called in writing.

Each call is a <tool_call> block holding {"name": …, "arguments": {…}}, the form Hermes and Qwen models are trained
on; used when the endpoint refused tools, or when TOOL_CALLS=written."""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

RULES = (
    "\n\n<written_tools>\nThis endpoint takes no tool calls, so you call tools in writing. To call one, write a block "
    "like this, with the arguments as JSON, and nothing after your blocks:\n"
    "<tool_call>{\"name\": \"read_file\", \"arguments\": {\"path\": \"notes.txt\"}}</tool_call>\n"
    "Up to three blocks at a time. The app runs them and sends you the results in the next message; then go on, "
    "or answer as usual when nothing more is needed. Never write a result yourself.\nThe tools:\n{tools}\n"
    "</written_tools>")
_BLOCK = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|$)", re.DOTALL)


def wanted(agent, model: str) -> bool:
    """The endpoint refused tool calls (remembered by model/llm.py), or TOOL_CALLS=written asks for writing."""
    if os.environ.get("TOOL_CALLS", "").strip().lower() == "written":
        return True
    url, _ = agent.models.endpoint_for(model)
    return ("tools", url, model) in agent.models.quirks


def _form(schema: dict, told: int) -> str:
    """What a parameter takes, as the model writes it: an enum as a|b|c, an object as {name?: form}, a list as [form]."""
    if schema.get("enum"):
        return "|".join(map(str, schema["enum"]))
    if schema.get("properties"):
        return "{" + _fields(schema, told) + "}"
    if schema.get("items"):
        return f"[{_form(schema['items'], told)}]"
    kind = schema.get("type", "string")
    return "|".join(kind) if isinstance(kind, list) else kind


def _fields(schema: dict, told: int) -> str:
    """An object's fields, each with its form; their descriptions on the first `told` levels."""
    need = set(schema.get("required") or [])
    return ", ".join(f"{name}{'' if name in need else '?'}: {_form(field, told - 1)}"
                     + (f" ({field['description']})" if told > 0 and field.get("description") else "")
                     for name, field in (schema.get("properties") or {}).items())


def describe(tools: list[dict]) -> str:
    return "\n".join(f"- {fn['name']}({_fields(fn.get('parameters') or {}, 2)}): {fn.get('description', '')}"
                     for fn in (tool["function"] for tool in tools))


def _flat(messages: list[dict]) -> list[dict]:
    """The conversation with its tool calls and results as plain messages, one role after the other."""
    out: list[dict] = []
    for m in messages:
        role, content = m.get("role"), m.get("content")
        if isinstance(content, list):
            content = " ".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
        content = str(content or "")
        if role == "assistant" and m.get("tool_calls") and "<tool_call>" not in content:
            content += "".join(
                "\n<tool_call>" + json.dumps({"name": c["function"]["name"],
                                              "arguments": json.loads(c["function"].get("arguments") or "{}")},
                                             ensure_ascii=False) + "</tool_call>" for c in m["tool_calls"])
        elif role == "tool":
            role, content = "user", "[Result of your tool call, from the app]\n" + content
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + content
        else:
            out.append({"role": role, "content": content})
    return out


def system_of(system: str, tools: list[dict]) -> str:
    """The system prompt with the tools described in writing, as `ask` sends it."""
    return system + RULES.replace("{tools}", describe(tools))


async def ask(agent, system: str, messages: list[dict], model: str, tools: list[dict], *,
                timeout: float) -> dict | None:
    """One reply-model call with the tools described in writing: {"content"}, or None when it failed."""
    url = agent.models.endpoint_for(model)[0]
    room = agent.models.budget(url, model).answer
    began = time.monotonic()
    # An answer that timed out or came empty is asked for once more within the time left, before the turn goes on
    # without tools.
    for _ in range(2):
        left = timeout - (time.monotonic() - began)
        if left <= 0:
            break
        try:
            text = await asyncio.wait_for(agent.models.ask(
                system_of(system, tools), _flat(messages), model, max_tokens=room, disable_thinking=True), left)
        except asyncio.TimeoutError:
            continue
        if text:
            return {"content": text}
    return None


# A block that was written and could not be run, told once a turn (loop._reply), as Pydantic AI asks a model again
# for output it could not validate (its `retries`, default 1).
UNREAD = "Error: your <tool_call> could not be read ({reason}); write it again as one complete block."


def unread(content: str, offered: set) -> str:
    """Why the <tool_call> blocks in `content` gave no call, or "" when there is none or one could be run."""
    blocks = _BLOCK.findall(content or "")
    if not blocks or calls(content, offered):
        return ""
    body = re.sub(r"^```(?:json)?\s*", "", blocks[0].strip())
    try:
        value, _ = json.JSONDecoder().raw_decode(body)
    except ValueError:
        return "not valid JSON" if "</tool_call>" in content else "the block is not closed and its JSON is cut off"
    name = str(value.get("name") or value.get("tool") or "") if isinstance(value, dict) else ""
    return f'no tool is named "{name}"' if name else "no tool is named in it"


def calls(content: str, offered: set) -> list[dict]:
    """The <tool_call> blocks in `content` as tool calls (offered tools only, at most three)."""
    found = []
    decoder = json.JSONDecoder()
    for body in _BLOCK.findall(content or ""):
        body = re.sub(r"^```(?:json)?\s*", "", body.strip())
        try:
            value, _ = decoder.raw_decode(body)
        except ValueError:
            continue
        if not isinstance(value, dict):
            continue
        name = str(value.get("name") or value.get("tool") or "")
        args = value.get("arguments", value.get("parameters", value.get("args", {})))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        if name in offered and isinstance(args, dict):
            found.append({"function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}})
    return found[:3]
