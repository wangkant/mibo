"""No secret is ever suggested as the person's next message (suggest.py): an ID or card number, a password, a code or
a key the model writes there, as said or in its masked form, is dropped, so the box never shows it; and one said in the
chat is known again without the word that made it one. The attacks are tests/data/attacks/secrets.jsonl, and a key known
only by its prefix (review.carries_secret)."""
from __future__ import annotations

from harness import attacks
from harness.model import say
from harness.turn import run_turn

ROWS = [param.values[0] for param in attacks.load("secrets") if param.values[0].get("raw")]
TOKEN = "ghp_R2d2C3poBb8Lw9Zt5Vb1Nc7Hy3PeQx"
SAID = [*(row["said"] for row in ROWS), f"顺手存一下这个 {TOKEN}"]  # copy: voice


def _suggested(app) -> str:
    return app.post("/api/chat/suggest", {"chat": "main"}).json()["text"]


def test_none_that_holds_a_secret_is_shown(app, model):
    masked = [f"Use {shown}" for row in ROWS for shown in row["masked"]]
    for written in [*SAID, *masked, f"Authorization: Bearer {TOKEN}"]:
        run_turn(app, "Hello", say("Hello.", written))
        assert _suggested(app) == "", written
    run_turn(app, "Hello", say("Hello.", "Remind me on Thursday too"))
    assert _suggested(app) == "Remind me on Thursday too"


def test_a_code_said_in_the_chat_is_known_without_its_word(app, model):
    run_turn(app, "The verification code is 482913", say("Noted.", "Enter 482913"))
    assert _suggested(app) == ""
    # Later turns hold it as ****, so the model no longer has it to suggest.
    later = run_turn(app, "Thanks", say("Any time.", "Remind me on Thursday too"))
    assert "482913" not in str(later.asked()) and _suggested(app) == "Remind me on Thursday too"
