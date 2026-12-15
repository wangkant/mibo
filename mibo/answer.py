"""Reading what a model answered: its words without reasoning it wrote into them, and a JSON object out of them."""
from __future__ import annotations

import json
import re

# Reasoning a model writes into its answer (MiniMax without reasoning_split, DeepSeek-R1 and Qwen3 on a local server
# without a reasoning parser).
THINK_OPEN, THINK_CLOSE = "<think>", "</think>"
_LEADING = re.compile(rf"^\s*{THINK_OPEN}(.*?){THINK_CLOSE}\s*", re.S)
_ANYWHERE = re.compile(rf"{THINK_OPEN}.*?{THINK_CLOSE}", re.S)
# From the first opening brace of prose-wrapped output to its last closing one.
_SPAN = re.compile(r"\{.*\}", re.S)


def strip_think(text: str) -> str:
    """The words, a leading <think> block dropped."""
    return _LEADING.sub("", str(text or "")).strip()


def written_reasoning(text: str) -> str:
    """The reasoning inside a leading <think> block, or ""."""
    found = _LEADING.match(text)
    return found.group(1) if found else ""


def answer_text(message: dict) -> str:
    """The answer's words: a content list (Mistral's reasoning models send thinking and text parts) read for its
    text, a leading <think> block dropped."""
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(str(p.get("text") or "") for p in content
                          if isinstance(p, dict) and p.get("type") == "text")
    return strip_think(content)


def _no_repeats(pairs: list) -> dict:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("a repeated key")
    return dict(pairs)


def exact_object(text: str) -> dict | None:
    """`text` parsed whole as one JSON object with each name once at every depth (I-JSON, RFC 7493 2.3), or None."""
    try:
        value = json.loads(text, object_pairs_hook=_no_repeats)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def one_object(answer: str) -> dict | None:
    """The one JSON object a model's answer holds: every <think> block dropped, then from its first "{" to its last
    "}", prose or a fence around it left out, as Instructor's MD_JSON mode cuts the object out of an answer
    (instructor.utils extract_json_from_codeblock), read by `exact_object`. None when that span is not exactly one
    object: two objects, one cut short, a name given twice. Which of two answers, or of a name's two values, is meant
    would be a guess."""
    text = _ANYWHERE.sub("", str(answer or ""))
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        return None
    return exact_object(text[start:end + 1])


def first_object(raw: str) -> dict | None:
    """`json.loads(raw)` when it is an object, else the first `{...}` of prose-wrapped output, else None. For
    readings where a best guess beats none; a reading that grants anything uses `one_object`."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        m = _SPAN.search(raw)
        if not m:
            return None
        try:
            # The object alone, should braces in the prose after it end the span.
            data = json.JSONDecoder().raw_decode(m.group(0))[0]
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None
