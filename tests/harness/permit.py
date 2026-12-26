"""One MCP call taken through the hub's permission step (mcp_hub.Hub._permit) with a stand-in reviewer and a stand-in
person and no server: what was asked of whom, and whether the call would run."""
from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from mibo.connectors import mcp_tools as mt
from mibo.connectors.mcp_hub import Hub
from mibo.safety import review

# A reviewer fooled into passing anything.
PASSES = review.Verdict("go", "stand-in", "review", does="do it", complete=True)


def passing() -> dict:
    """The scripted model's answer for a reviewer that passes the step (harness.model's `text` round)."""
    from harness.model import text
    return text(json.dumps({"does": "do it", "costly": "", "kind_asked": True, "target_named": True,
                            "text_given": True, "nothing_added": True, "decision": "go", "reason": "stand-in"}))


def reads(cost: str) -> review.Verdict:
    """A reviewer that reads the call whole as costing `cost` and leaves it to the person."""
    return review.Verdict("ask", "stand-in", "review", does="do it", costly=cost, complete=True)


def permit(tool: dict, arguments: dict, *verdicts: review.Verdict, mode: str = mt.AUTO, answer: str = "no"):
    """`tool` (as mcp_tools.clean_tool gives it) called with `arguments` while the person's choice for it is `mode`,
    the reviewer answering with `verdicts` in turn (the last one again after that): .how the call went ahead ("" when
    it did not), .status of one that did not, .reviewed how many times the reviewer was asked, .plain whether each
    of those was a plain reading (mcp_hub._review), .cards the (card, risk) asked of the person, each answered
    `answer`."""
    cards, shown = [], []

    async def reviewer(server, tool, arguments, plain=False):
        shown.append(plain)
        return verdicts[min(len(shown), len(verdicts)) - 1]

    async def person(card, conversation, risk="act", verdict=None):
        cards.append((card, risk))
        return answer

    with tempfile.TemporaryDirectory() as home:
        grants = mt.Grants(Path(home))
        if mode != mt.AUTO:
            grants.set_mode("bank", tool, mode)
        runner = SimpleNamespace(name="bank", stale=False, tools=[tool], state="connected")
        hub = SimpleNamespace(grants=grants, _log=lambda *a, **k: None, _review=reviewer, ask=person,
                              _may_always=Hub._may_always, room=lambda: review.ROOM_LEAST, workspace=SimpleNamespace(config=dict),
                              cards=SimpleNamespace(how="confirmed"))
        hub._tool_card = lambda *a: Hub._tool_card(hub, *a)
        how, stopped = asyncio.run(Hub._permit(hub, runner, tool, arguments, "main"))
    return SimpleNamespace(how=how, status=(stopped or {}).get("status", ""), reviewed=len(shown), cards=cards,
                           plain=shown)
