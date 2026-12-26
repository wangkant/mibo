"""Reading what a model answered: its words without reasoning it wrote into them, and a JSON object out of them."""
from __future__ import annotations

import json
import re

# Reasoning a model writes into its answer (MiniMax without reasoning_split, DeepSeek-R1 and Qwen3 on a local server
# without a reasoning parser).
THINK_OPEN, THINK_CLOSE = "<think>", "</think>"
# Where a closing tag alone ends reasoning: at the start of a line, or right after a sentence. Named inside a line, it is
# the answer's own word.
_ENDED = re.compile(r"(?:^|[\n.!?\u3002\uff01\uff1f\u2026])[ \t]*\Z")
_ANYWHERE = re.compile(rf"{THINK_OPEN}.*?{THINK_CLOSE}", re.S)
# From the first opening brace of prose-wrapped output to its last closing one.
_SPAN = re.compile(r"\{.*\}", re.S)


def divided(text: str) -> tuple[str, str]:
    """The reasoning `text` begins with, and what follows it: a leading <think> block, or, from a model whose own template
    writes the opening tag (Qwen3-4B-Thinking's card), all that comes before the closing one; ("", text) with neither."""
    before, closed, rest = text.partition(THINK_CLOSE)
    lead = before.lstrip()
    if closed and lead.startswith(THINK_OPEN):
        return lead[len(THINK_OPEN):], rest.lstrip()
    # An answer that is JSON from its first sign holds the tag as a word of its own.
    if closed and THINK_OPEN not in before and not lead.startswith(("{", "[")) and _ENDED.search(before):
        return before, rest.lstrip()
    return "", text


def strip_think(text: str) -> str:
    """The words, the reasoning they begin with dropped."""
    return divided(str(text or ""))[1].strip()


def written_reasoning(text: str) -> str:
    """The reasoning written before the words, or ""."""
    return divided(text)[0]


def as_written(message: dict, cut: bool = False) -> str:
    """The answer's words: a content list (Mistral's reasoning models send thinking and text parts) read for its text, the
    reasoning it begins with dropped, the white space at their ends kept, which an answer gone on from needs. One `cut` off
    at its length limit inside a <think> block has none."""
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(str(p.get("text") or "") for p in content
                          if isinstance(p, dict) and p.get("type") == "text")
    words = divided(content)[1]
    return "" if cut and words.lstrip().startswith(THINK_OPEN) else words


def answer_text(message: dict, cut: bool = False) -> str:
    return as_written(message, cut).strip()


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
