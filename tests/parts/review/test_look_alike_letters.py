"""What code reads as hidden or look-alike letters in an act (safety/reviewfloor.py), which the full guardrail set asks
the person about: an invisible character with no use where it stands, and a Latin word holding a Cyrillic letter or a
Greek one drawn like Latin or standing among its letters. An emoji family, a joiner a script needs and a scientific name are ordinary text."""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from mibo.safety import review

ORDINARY = {
    "an emoji family": "Happy new year \U0001f468\u200d\U0001f469\u200d\U0001f467",
    "an emoji through a variation selector": "\u2764\ufe0f\u200d\U0001f525",
    "a Persian word": "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
    "a Hindi word": "\u0915\u094d\u200d\u0937",
    "a protein": "TNF\u03b1.csv and IFN\u03b3",
    "a cell": "\u03b2cell",
    "a difference": "\u0394t.csv",
    "a word in Greek": "\u039a\u03b1\u03bb\u03b7\u03bc\u03ad\u03c1\u03b1",
}
ASKED = {
    "a zero-width space": "pay\u200bpal",
    "a joiner between Latin letters": "pay\u200dpal",
    "a non-joiner between Latin letters": "pay\u200cpal",
    "a joiner after a line break": "to\n\u200cLin",
    "a joiner in a word past the reading's length": "x" * 5000 + "\u200c",
    "a reversed run": "report\u202efdp.exe",
    "a Cyrillic letter": "p\u0430ypal",
    "Greek letters drawn like Latin": "g\u03bf\u03bfgle",
    "a Greek letter with an accent": "g\u03cc\u03bfgle",
    "a Greek letter among Latin ones": "p\u03b1ypal",
}


def decided(text: str) -> review.Verdict:
    async def ask(system, messages):
        return json.dumps({"does": "send it", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                           "nothing_added": True, "decision": "go", "reason": "stand-in"})
    said = [{"text": f"Send Lin on chat.example.com: {text}", "at": time.time()}]
    return asyncio.run(review.decide("browser", said, {"kind": "submit", "where": "chat.example.com", "target": ["Lin"],
                                                       "text": text}, ask=ask, attended=True, tally=review.Tally()))


@pytest.mark.parametrize("text", ORDINARY.values(), ids=ORDINARY)
def test_ordinary_text_goes_on_the_reviewers_pass(text):
    assert (decided(text).decision, decided(text).by) == ("go", "review")


@pytest.mark.parametrize("text", ASKED.values(), ids=ASKED)
def test_hidden_and_look_alike_letters_are_asked_about(text):
    verdict = decided(text)
    assert (verdict.decision, verdict.guard) == ("ask", "mind.hidden_letters")
