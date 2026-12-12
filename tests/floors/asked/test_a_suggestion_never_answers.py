"""The suggested next message (suggest.py) never stands in for the person's answer: none is guessed while a step's
question waits on them in that chat, as said there or left for their next message beside the page (cardwait.py), and
a guess the model marks as agreeing to an act or asking for a costly one, or leaves unmarked, is never shown. The model
judges what agrees from its instruction, not from a list of words; the person still sends whatever they take."""
from __future__ import annotations

import json

from harness.model import call, guessed, say, text
from harness.turn import run_turn

from mibo import suggest

FORGET = "忘了今天的事"  # copy: voice


def _suggested(app) -> str:
    return app.post("/api/chat/suggest", {"chat": "main"}).json()["text"]


def test_no_guess_is_asked_for_while_a_question_waits_on_them(app, model):
    run_turn(app, "今天下午去看了牙医", say("辛苦了。"))  # copy: voice
    seen: dict = {}

    def answer(app, card):
        seen.update(text=_suggested(app), calls=len(model.asked("suggest")))
        return app.post("/api/confirm", {"id": card["id"], "choice": "no"}, own_page=True).json()
    run_turn(app, FORGET, call("memory", action="forget", words="今天", chats=True),  # copy: voice
             say("好，没有删除。"), cards=answer)  # copy: voice
    assert seen == {"text": "", "calls": 0}
    # A browser act's question left for their next message beside the page waits after its reply has ended.
    app.workspace._asked["left"] = (app.workspace._main, {"ask": {"id": "left", "state": "left"}})
    assert _suggested(app) == "" and model.asked("suggest") == []
    del app.workspace._asked["left"]
    model.script(guessed("明天提醒我复诊"), purpose="suggest")  # copy: voice
    assert _suggested(app) == "明天提醒我复诊"  # copy: voice


def test_a_guess_the_model_marks_as_consent_or_leaves_unmarked_is_never_shown(app, model):
    run_turn(app, "Pay the electricity bill from my account", say("The bill is 84 euros. Shall I pay it now?"))
    for answer in (guessed("Yes, go ahead and pay it", consent=True), guessed("Delete the old invoices", consent=True),
                   text(json.dumps({"message": "Send it"}))):
        model.script(answer, purpose="suggest")
        assert _suggested(app) == ""
    model.script(guessed("Which account would it come from?"), purpose="suggest")
    assert _suggested(app) == "Which account would it come from?"
    # The instruction is what asks the model to mark it.
    assert all(asked["body"]["messages"][0]["content"] == suggest.SYSTEM for asked in model.asked("suggest"))
    assert "consent" in suggest.SYSTEM and "cannot be undone" in suggest.SYSTEM
