"""What a model wrote in place of a tool call, and the app's notes under search results.

Rules only; nothing here calls a model.
"""
from __future__ import annotations

import json
import re

_WRITTEN = re.compile(r"(?:<tool_call>\s*)?(\{[^{}]*\"name\"\s*:\s*\"(\w+)\"[^{}]*(\{[^{}]*\})?[^{}]*\})", re.S)
_WRITTEN_FN = re.compile(r"\b(\w+)\(\s*(?:(\w+)\s*=\s*)?[\"']([^\"']{1,300})[\"']\s*\)")


# A tag or a model's mark in angle brackets: <tool_call>, </tool_call>, <end_of_turn>, <|im_end|>, and DeepSeek's
# end-of-sentence mark, whose bars are full-width (U+FF5C) and whose words are joined by U+2581.
_MARK = r"</?[|\uFF5C]?[\w\u2581]+[|\uFF5C]?>"
# What may stand after a written call that closes a message: space, a code fence's backticks, a closing tag or a
# model's end mark, the comma or bracket of a list of calls, the brace of an object the call was wrapped in, and the
# full stop of a call written as a sentence. [own choice]
_CLOSES = re.compile(rf"(?:\s|`|{_MARK}|[,\]}}.!?\u3002\uFF01\uFF1F])*")
# The same on the call's own line, for a call that opens a message.
_CLOSES_LINE = re.compile(rf"(?:[^\S\n]|`|{_MARK}|[,\]}}.!?\u3002\uFF01\uFF1F])*(?:\n|\Z)")
# What may stand before a written call that opens a message: space, a model's opening mark, the bracket of a list.
_OPENS = re.compile(rf"(?:\s|{_MARK}|\[)*")


def _closing(content: str, found: list) -> list:
    """Those of `found` (a match and its call, in the text's order) that close `content`: nothing but closing
    marks after the last, nor between it and the ones before it. A model that writes its call ends its message
    with it; an answer that explains a tool names it mid-sentence, and that is no call."""
    kept, end = [], len(content)
    for match, call in reversed(found):
        if not _CLOSES.fullmatch(content, match.end(), end):
            break
        kept.append((match, call))
        end = match.start()
    return kept[::-1]


def _opening(content: str, found: list) -> list:
    """Those of `found` that open `content`: nothing but opening marks before the first, nothing but closing marks
    between it and the ones after it, and the last ending its line. A model that writes its call and then a line
    about it ("I'll search for that now.") has still made the call; an answer that goes on in the call's own line
    ("… is how a search is written") or shows it in a code fence speaks of it."""
    kept, start = [], 0
    for match, call in found:
        if not (_CLOSES if kept else _OPENS).fullmatch(content, start, match.start()):
            break
        kept.append((match, call))
        start = match.end()
    return kept if kept and _CLOSES_LINE.match(content, start) else []


def _taken(content: str, found: list) -> list:
    """Those of `found` that are calls: the ones that open `content` and the ones that close it, in the text's
    order."""
    opening, closing = _opening(content, found), _closing(content, found)
    return opening + [one for one in closing if one not in opening]


def _written(content: str, offered: set) -> list:
    """The calls written at the start or the end of `content`, each with its match: the JSON form, else the
    web_search("…") form."""
    found = []
    for match in _WRITTEN.finditer(content):
        whole, name = match.group(1), match.group(2)
        if name not in offered:
            continue
        try:
            value = json.loads(whole)
        except ValueError:
            continue
        args = value.get("arguments", value.get("parameters", {}))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        found.append((match, {"function": {"name": name, "arguments": json.dumps(
            args if isinstance(args, dict) else {}, ensure_ascii=False)}}))
    kept = _taken(content, found)
    if not kept:
        found = []
        for match in _WRITTEN_FN.finditer(content):
            name, key, value = match.groups()
            if name in offered:
                key = key or ("url" if name == "read_page" else "query")
                found.append((match, {"function": {"name": name,
                                                   "arguments": json.dumps({key: value}, ensure_ascii=False)}}))
        kept = _taken(content, found)
    return kept


def written_calls(content: str, offered: set) -> list[dict]:
    """Tool calls a model wrote into its text instead of sending them: {"name": …, "arguments": {…}}
    (in a <tool_call> tag or bare), or web_search("…"). Offered tools only, at most three, and only where they
    open the message on a line of their own or close it: one named in the middle of an answer is the answer's own
    words."""
    return [call for _, call in _written(content or "", offered)][:3]


def without_written(content: str, offered: set) -> str:
    """`content` without the calls written_calls takes from it; every other word of it, a call form an answer
    only mentions too, is left as it is."""
    content = content or ""
    for match, _ in reversed(_written(content, offered)):
        content = content[:match.start()] + content[match.end():]
    return content


def after_search(found: bool, queries: list[str]) -> str:
    """The app's note under a search's results, outside their fence."""
    if not found:
        return ("\n[Note from the app] Nothing was found for: " + "; ".join(queries) + ". Search once more with "
                "other words (the full or English name) if that may help. For something current, otherwise tell "
                "them plainly that nothing was found and what you searched for, and never fill the gap from "
                "memory; lasting general knowledge you are sure of you may still answer yourself.")
    return ("\n[Note from the app] If these snippets do not hold what was asked (a forecast, a score, a price, "
            "a table), read_page the best result first. Then answer with the fact first, in your own voice, with "
            "its date when it matters, and nothing the results do not say: figures (temperatures, scores, prices) "
            "that neither the snippets nor a page you read give, you say you could not find, never guess. The "
            "pages you used are shown under your reply by themselves, so write no bare address; a [title](link) only "
            "where a skill or their message asks for sources or links.")


# The answer of a search no engine took (search.SearchDown).
UNSEARCHED = ("[Note from the app] The search could not be made: no search engine could be reached or would answer "
              "from this computer. That says nothing about whether it exists. Do not search again in this reply. Tell "
              "them in one sentence that the search failed, and fill nothing current from memory. If it keeps "
              "failing, a search service of their own helps: the settings tool opens it at privacy/search-key.")

# The app's note under a page that could not be read.
UNREAD = ("\n[Note from the app] When this is a link they sent, read it with read_with_their_session (the app's "
          "browser reads what a plain fetch cannot) before giving up. Otherwise read another result or answer "
          "from the search snippets; what those do not say, you do not know.")

