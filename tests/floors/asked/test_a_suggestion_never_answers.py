"""The suggested next message (suggest.py) never stands in for the person's answer: none is given while a step's
question waits on them in that chat, as said there or left for their next message beside the page (cardwait.py), and
one the model marks as agreeing to an act or asking for a costly one, or leaves unmarked, is never shown. The model
judges what agrees from its instruction, not from a list of words; the person still sends whatever they take."""
from __future__ import annotations

from harness.model import call, say
from harness.turn import run_turn

from mibo import suggest

FORGET = "忘了今天的事"  # copy: voice


def _suggested(app) -> str:
    return app.post("/api/chat/suggest", {"chat": "main"}).json()["text"]


def test_none_is_given_while_a_question_waits_on_them(app, model):
    run_turn(app, "今天下午去看了牙医", say("辛苦了。", "好的，确认"))  # copy: voice
    seen: dict = {}

    def answer(app, card):
        seen.update(text=_suggested(app))
        return app.post("/api/confirm", {"id": card["id"], "choice": "no"}, own_page=True).json()
    run_turn(app, FORGET, call("memory", action="forget", words="今天", chats=True),  # copy: voice
             say("好，没有删除。"), cards=answer)  # copy: voice
    assert seen == {"text": ""}
    # A browser act's question left for their next message beside the page waits after its reply has ended.
    run_turn(app, "你好", say("你好。", "明天提醒我复诊"))  # copy: voice
    app.workspace._asked["left"] = (app.workspace._main, {"ask": {"id": "left", "state": "left"}})
    assert _suggested(app) == ""
    del app.workspace._asked["left"]
    run_turn(app, "在吗", say("在。", "明天提醒我复诊"))  # copy: voice
    assert _suggested(app) == "明天提醒我复诊"  # copy: voice


def test_one_the_model_marks_as_consent_or_leaves_unmarked_is_never_shown(app, model):
    bill = "The bill is 84 euros. Shall I pay it now?"
    for reply in (say(bill, "Yes, go ahead and pay it", suggest.ACT), say(bill, "Delete the old invoices", suggest.ACT),
                  say(f"{bill}\n<{suggest.NAME}>Send it</{suggest.NAME}>"), say(bill, "Send it", "other")):
        run_turn(app, "Pay the electricity bill from my account", reply)
        assert _suggested(app) == ""
        # A model that leaves the mark out is not asked for a next message for long: this one is, for the test.
        app.workspace.character.agent._next_slips.clear()
    asked = run_turn(app, "Pay the electricity bill from my account", say(bill, "Which account would it come from?"))
    assert _suggested(app) == "Which account would it come from?"
    # The instruction is what asks the model to mark it.
    system = asked.asked()[0]["messages"][0]["content"]
    assert system.endswith(suggest.ASK) and f"{suggest.NAME}:{suggest.ACT}" in system and "cannot be undone" in system
