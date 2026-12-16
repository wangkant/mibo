"""A helper the person keeps for a kind of task (engine/kepthelpers.py): the model keeps one by calling keep_subagent when
they ask for it, and the app asks them in the chat; on a yes it is kept, listed in later turns and started by its name
with its standing instructions, and on a no nothing is kept. A request they make again and again brings no note
pushing the model to offer one. Nothing is kept in a turn that outside material steered, and nothing is asked there."""
from __future__ import annotations

import time

from harness.model import call, say

from mibo.config.settings import AgentSettings
from mibo.engine import kepthelpers, subagent
from mibo.engine.agent import Agent
from mibo.engine.loop import ChatLookups
from mibo.store import paths
from mibo.text.textproc import fence_user_data

FLIGHTS = ("帮我查一下明天北京飞上海的机票", "帮我查一下后天北京飞上海的机票", "帮我查一下周五北京飞上海的机票")  # copy: voice
STANDING = "Look up flights between the cities they name on the day they name; report the three cheapest."


def _context(body: dict) -> str:
    """The turn's context, which rides in the request's last message."""
    return str(body["messages"][-1]["content"])


def test_a_helper_they_ask_to_keep_is_kept_on_their_yes_and_works_to_its_instructions(app, turn):
    # The same request again and again brings the model no note to offer a helper.
    asked = [turn(said, say("好的。")).asked()[0] for said in FLIGHTS]
    assert all("<kept_helpers>" not in _context(body) and kepthelpers.NAME not in _context(body) for body in asked)
    keep = call(kepthelpers.NAME, action="keep", name="查机票", task=STANDING)
    kept = turn("以后查机票这种事交给一个专门的助手", keep, say("已保存。"), cards="yes")  # copy: voice
    assert [c["answer"] for c in kept.cards] == ["yes"]
    assert [(h["name"], h["task"]) for h in kepthelpers.load(paths.runtime_dir())["kept"]] == [("查机票", STANDING)]
    # Listed from then on; started by its name, it works to them.
    later = turn("查一下下周一的", call(subagent.NAME, task="Monday, Beijing to Shanghai.", name="查机票"),  # copy: voice
                 say("Three flights."), say("找到三班。"))
    head, helper = later.asked()[:2]
    assert "<kept_helpers>" in _context(head) and "- 查机票: " + STANDING in _context(head)
    kept_note = subagent.KEPT.format(name=fence_user_data("查机票"), task=fence_user_data(STANDING))
    assert helper["messages"][0]["content"].endswith(kept_note)


def test_a_no_keeps_nothing(app, turn):
    done = turn("以后查机票这种事交给一个专门的助手", call(kepthelpers.NAME, action="keep", name="查机票", task=STANDING),  # copy: voice
                say("好。"), cards="no")
    assert done.result_of(done.calls()[0]["id"]) == "(not kept: they said no)"
    assert kepthelpers.load(paths.runtime_dir())["kept"] == []


async def test_no_helper_is_kept_or_asked_for_in_a_turn_that_outside_material_steered(tmp_path):
    agent = Agent(AgentSettings(api_key="test-key", persona_name="小夏", lang="zh", persona="A friend.",
                                memory_file=str(tmp_path / "memory.json")))
    asked = []

    async def ask(conversation, card, risk):
        asked.append(card)
        return True
    agent.ask_in_chat = ask
    lookups = ChatLookups(None, "c1")
    lookups.crossing.untyped.append("page")
    said = await kepthelpers.use(agent, {"action": "keep", "name": "查机票", "task": STANDING}, lookups)
    assert said.startswith("(not kept:") and asked == []
    assert kepthelpers.load(tmp_path)["kept"] == []
    # The same call in a turn of their own words is asked, and kept on the yes.
    said = await kepthelpers.use(agent, {"action": "keep", "name": "查机票", "task": STANDING}, ChatLookups(None, "c1"))
    assert said.startswith("(kept:") and len(asked) == 1
    assert kepthelpers.named(tmp_path, " 查机票 ")["task"] == STANDING
    assert time.time() - kepthelpers.named(tmp_path, "查机票")["at"] < 60
