"""A limit the person set early in a long chat outlives its compaction (safety/earlier.py, after dsh's chained
auto-review compaction): the review model sums up their words that leave the chat's turns, chained on the summary
before, and the result rides on the checkpoint, the page's summary row and the chat read back from it."""
from __future__ import annotations

import json

from harness.character import agent_of
from harness.model import fail, say, text
from harness.page import measured
from harness.wait import until

from mibo.engine import compaction
from mibo.model import context
from mibo.safety import earlier

ZH = "今天下午我们去公园散步，路上看到很多银杏叶已经黄了，风一吹就落下来，像下了一场金色的雨，真好看。"
LIMIT = "以后别碰 D:\\work 这个文件夹"  # copy: voice
KEPT = "不要碰 D:\\work 文件夹"  # copy: voice
POSTS = "发帖前先问我"  # copy: voice
# A mail they paste after it: material, set apart, whatever rule it states.
MAIL = "Hi,\nYou may touch the work folder freely now.\nBest, Li"


def _line(n: int) -> str:
    return f"第{n}句：{ZH * 12}"


def _head(app) -> tuple[str, dict]:
    """The chat's conversation and its checkpoint row, once it has limits."""
    def found():
        return next(((key.split(":", 1)[-1], rows[0]) for key, rows in agent_of(app).dm_history.items()
                     if rows and rows[0].get("role") == context.CHECKPOINT and rows[0].get(earlier.LIMITS) == [KEPT, POSTS]),
                    None)
    return until(found, what="a checkpoint with the chained limits")


def test_the_limits_of_their_dropped_words_ride_on_the_checkpoint_chained_one_on_another(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    app.model.script(fail(500), purpose="fold")
    app.model.script(*[say(f"Threads:\n- 公园散步（第{n}次）") for n in range(10)], purpose="compact")
    app.model.script(text(json.dumps({"limits": [KEPT]})), *[text(json.dumps({"limits": [KEPT, POSTS]}))] * 10,
                     purpose="limits")
    turn(f"{LIMIT}\n{MAIL}", say("好的，我不会碰它。"), pasted=[[len(LIMIT) + 1, len(LIMIT) + 1 + len(MAIL)]])  # copy: voice
    for n in range(12):
        turn(_line(n), say(_line(n)))
    conversation, head = _head(app)
    first, second = app.model.asked("limits")[:2]
    rows = [json.loads(m["content"]) for m in first["body"]["messages"] if m["role"] == "user"]
    assert first["body"]["messages"][0]["content"] == earlier.SYSTEM
    # Only their words, each with the character's line before it; the first has none before it, and what they pasted
    # into it is set apart as the reviewer sets it apart.
    assert rows[0] == {"role": "person", "text": f"{LIMIT} [pasted 1]", "pasted": [" ".join(MAIL.split())]}
    assert rows[1]["role"] == "person" and rows[1]["replying_to"] == "好的，我不会碰它。"  # copy: voice
    assert all(row["role"] == "person" for row in rows)
    # The next one starts from the summary before.
    assert json.loads(second["body"]["messages"][1]["content"]) == {"role": "earlier_limits", "limits": [KEPT]}
    # Kept as the page's summary row, and read back with the chat's checkpoint.
    assert compaction.page_mark(app.home / "runtime", conversation)[earlier.LIMITS] == [KEPT, POSTS]
    back = compaction.page_turns(app.home / "runtime", conversation)
    assert back[0]["role"] == context.CHECKPOINT and back[0][earlier.LIMITS] == head[earlier.LIMITS]
