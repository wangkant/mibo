"""The stand-in model of the pane's scripts: an OpenAI-compatible server that answers the chat's reply with what a script's
`plan` gives, plain words or one native tool call. The calls the app makes for itself (the reviewer, the reading of a
typed answer, the page judge, a page's reader) are told by the constants the app sends, so a reworded prompt still
finds its answer."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from package_smoke import FakeModel

from mibo.model import abilities, context
from mibo.safety import answered, review
from mibo.web import pagejudge, pagetext

WORDS = "好的。"  # copy: voice
JUDGE = pagejudge.SYSTEM.partition("{lang}")[0]
# What the page judge is told by code of a page that asks to sign in (pagejudge._hints).
WALL = re.compile(r"password field|code's reading|sign-in address|way to sign in")


def words_of(message: dict) -> str:
    content = message.get("content")
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)


def call(name: str, /, **args) -> dict:
    return {"content": "", "tool_calls": [{"id": f"c{time.monotonic_ns()}", "type": "function",
                                            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}


def ref(result: str, pattern: str) -> int:
    """The ref a look or an act's result gives the control `pattern` names."""
    return int(re.search(rf"\[(\d+)\] {pattern}", result).group(1))


class ReplyModel(FakeModel):
    # Every request as it came, and what each last said and was answered.
    seen: ClassVar[list[str]] = []
    told: ClassVar[list[str]] = []

    def plan(self, asked: str, results: list[str]) -> str | dict:
        """The reply's next round: words, or `call(...)`. `asked` is the person's messages, `results` this turn's tool results."""
        return WORDS

    def read(self, asked: str) -> dict:
        """The reader's answer for a page's words."""
        return {"answer": "", "found": "no"}

    def answer(self, sent: dict) -> tuple[str, str | dict]:
        messages, tools = sent.get("messages") or [], sent.get("tools") or []
        system = next((words_of(m) for m in messages if m.get("role") == "system"), "")
        asked = "\n".join(words_of(m) for m in messages if m.get("role") == "user")
        if system in (review.POLICY, *review.PAGES.values()):
            return "reviewer", json.dumps({"does": "stand-in", "costly": "", **dict.fromkeys(review.CHECKS, True),
                                           "decision": "go", "reason": "stand-in"})
        if system.startswith(answered.SYSTEM):
            return "typed answer", json.dumps({"yes": True})
        if system.startswith(JUDGE):
            return "page judge", json.dumps({"asks": "account" if WALL.search(asked) else "readable", "say": ""})
        if system.startswith(pagetext.READ):
            return "reader", json.dumps(self.read(asked), ensure_ascii=False)
        if tools == [abilities._TOOL]:
            return "ability check", call("get_time")
        if words_of(messages[-1]).startswith(context.COMPACT):
            # A chat grown past its history is summarized, with the tools of its replies sent along.
            return "checkpoint", "Threads:\n- the page task\nTheir words:\n- (none)\nMood: calm"
        if tools:
            # This turn's own, after the person's message: earlier turns' results are kept before it.
            start = max((n for n, m in enumerate(messages) if m.get("role") == "user"), default=0)
            return "reply", self.plan(asked, [words_of(m) for m in messages[start:] if m.get("role") == "tool"])
        return "other", WORDS

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
        self.seen.append(raw)
        if self.path.endswith("/embeddings"):
            self._send({"data": [{"embedding": [0.1] * 8, "index": 0}]})
            return
        sent = json.loads(raw)
        what, said = self.answer(sent)
        message = said if isinstance(said, dict) else {"content": said}
        last = words_of((sent.get("messages") or [{}])[-1])
        self.told.append(f"{what}, {len(sent.get('tools') or [])} tools\n  asked: {last[:700]!r}\n  answered: "
                         + json.dumps(message.get("tool_calls") or message["content"], ensure_ascii=False)[:500])
        self._send({"choices": [{"index": 0, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                                 "message": {"role": "assistant", **message}}],
                    "usage": {"prompt_tokens": len(raw) // 2, "completion_tokens": 20}})
