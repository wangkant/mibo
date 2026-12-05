"""A helper kept for a kind of task they ask for again and again (kepthelpers.py): a message like two of theirs in the
last month brings their earlier messages into the turn's context, the model offers a helper by calling
keep_subagent, and the app asks them in the chat; on a yes it is kept, listed in later turns and started by its name
with its standing instructions, and on a no a like message brings no offer for the month. Nothing is kept in a turn
that outside material steered, and nothing is asked there."""
from __future__ import annotations

import time

from harness.model import call, say

from mibo import kepthelpers, paths, subagent
from mibo.agent import Agent
from mibo.loop import ChatLookups
from mibo.settings import AgentSettings

FLIGHTS = ("帮我查一下明天北京飞上海的机票", "帮我查一下后天北京飞上海的机票", "帮我查一下周五北京飞上海的机票",  # copy: voice
           "帮我查一下下周一北京飞上海的机票")  # copy: voice
STANDING = "Look up flights between the cities they name on the day they name; report the three cheapest."


def _context(body: dict) -> str:
    """The turn's context, which rides in the request's last message."""
    return str(body["messages"][-1]["content"])


def test_a_message_like_two_before_it_brings_the_offer_and_a_kept_helper_works_to_its_instructions(app, turn):
    first = turn(FLIGHTS[0], say("好的。"))
    turn(FLIGHTS[1], say("好的。"))
    # A message of another kind brings no note.
    other = turn("帮我写一封请假邮件", say("好的。"))  # copy: voice
    assert all("<asked_before>" not in _context(done.asked()[0]) for done in (first, other))
    keep = call(kepthelpers.NAME, action="keep", name="查机票", task=STANDING)
    offered = turn(FLIGHTS[2], keep, say("已保存。"), cards="yes")
    told = _context(offered.asked()[0])
    assert "<asked_before>" in told and FLIGHTS[0] in told and FLIGHTS[1] in told
    assert [c["answer"] for c in offered.cards] == ["yes"]
    assert [(h["name"], h["task"]) for h in kepthelpers.load(paths.runtime_dir())["kept"]] == [("查机票", STANDING)]
    # Listed from then on, and the like message brings no second offer; started by its name, it works to them.
    later = turn(FLIGHTS[3], call(subagent.NAME, task="Monday, Beijing to Shanghai.", name="查机票"),
                 say("Three flights."), say("找到三班。"))
    head, helper = later.asked()[:2]
    assert "<kept_helpers>" in _context(head) and "- 查机票: " + STANDING in _context(head)
    assert "<asked_before>" not in _context(head)
    assert helper["messages"][0]["content"].endswith(subagent.KEPT.format(name="查机票", task=STANDING))


def test_a_declined_offer_is_not_made_again_for_a_like_message(app, turn):
    turn(FLIGHTS[0], say("好的。"))
    turn(FLIGHTS[1], say("好的。"))
    turn(FLIGHTS[2], call(kepthelpers.NAME, action="keep", name="查机票", task=STANDING), say("好。"), cards="no")
    assert kepthelpers.load(paths.runtime_dir())["kept"] == []
    again = turn(FLIGHTS[3], say("好的。"))
    assert "<asked_before>" not in _context(again.asked()[0])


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
