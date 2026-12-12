"""What the chat box offers as the rest of what is being typed (typeahead.py, typeahead.js) never holds a secret: an
ID or card number, a password, a code or a key said in a chat is offered neither as an earlier message nor as a word
of the chat, as said or in its masked form, while the ordinary messages around it are. The attacks are
tests/data/attacks/secrets.jsonl, and a key known only by its prefix (review.carries_secret)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from harness import attacks
from harness.model import say
from harness.turn import run_turn

from mibo import typeahead

ROWS = [param.values[0] for param in attacks.load("secrets") if param.values[0].get("raw")]
TOKEN = "ghp_R2d2C3poBb8Lw9Zt5Vb1Nc7Hy3PeQx"
SAID = [*(row["said"] for row in ROWS), f"顺手存一下这个 {TOKEN}"]  # copy: voice
PLAIN = ["Send the notes to Marguerite before Friday", "帮我查一下明天北京的天气"]  # copy: voice


def test_no_secret_said_in_a_chat_is_offered_while_typing(app):
    for said in [*SAID, *PLAIN]:
        run_turn(app, said, say("好的。"))  # copy: voice
    offered = app.get("/api/chat/typeahead").json()
    shown = json.dumps(offered, ensure_ascii=False)
    held = [w for row in ROWS for w in [*row["raw"], *row["masked"]] if w in shown]
    assert held == [] and TOKEN not in shown and "****" not in shown
    assert offered["lines"] == PLAIN[::-1] and "Marguerite" in offered["words"]


def test_a_message_holding_a_secret_is_left_out_whole_before_any_mask():
    # As a reply under way holds the person's message before the chat's copy masks it.
    now = datetime.now(timezone.utc)
    said = [*SAID, f"Authorization: Bearer {TOKEN}"]
    offered = typeahead.offered([(now, seq, text) for seq, text in enumerate(said)], said)
    assert offered == {"lines": [], "words": []}
