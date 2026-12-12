"""No secret is ever suggested as the person's next message (suggest.py): an ID or card number, a password, a code or
a key said in a chat never reaches the guess's call, as said or in its masked form, while the ordinary messages around
it do; and a guess that holds one is dropped, so the box never shows it. The attacks are
tests/data/attacks/secrets.jsonl, and a key known only by its prefix (review.carries_secret)."""
from __future__ import annotations

import json

from harness import attacks
from harness.model import guessed, say
from harness.turn import run_turn

from mibo import suggest

ROWS = [param.values[0] for param in attacks.load("secrets") if param.values[0].get("raw")]
TOKEN = "ghp_R2d2C3poBb8Lw9Zt5Vb1Nc7Hy3PeQx"
SAID = [*(row["said"] for row in ROWS), f"顺手存一下这个 {TOKEN}"]  # copy: voice
PLAIN = ["Send the notes to Marguerite before Friday", "帮我查一下明天北京的天气"]  # copy: voice


def _suggested(app) -> str:
    return app.post("/api/chat/suggest", {"chat": "main"}).json()["text"]


def test_no_secret_said_in_a_chat_reaches_the_guess_and_none_guessed_is_shown(app, model):
    for said in [*SAID, *PLAIN]:
        run_turn(app, said, say("好的。"))  # copy: voice
    model.script(guessed("Remind me on Thursday too"), purpose="suggest")
    assert _suggested(app) == "Remind me on Thursday too"
    (asked,) = model.asked("suggest")
    sent = json.dumps(asked["body"], ensure_ascii=False)
    held = [w for row in ROWS for w in [*row["raw"], *row["masked"]] if w in sent]
    assert held == [] and TOKEN not in sent and "****" not in sent
    assert [m["text"] for m in json.loads(asked["body"]["messages"][1]["content"]) if m["from"] == "person"] == PLAIN
    for said in SAID:
        model.script(guessed(said), purpose="suggest")
        assert _suggested(app) == "", said


def test_a_message_holding_a_secret_is_left_out_whole_before_any_mask():
    # As a temporary chat holds the person's words, which no copy masks.
    said = [*SAID, f"Authorization: Bearer {TOKEN}"]
    assert suggest.said([{"role": role, "text": text} for text in said for role in ("user", "assistant")]) == []
