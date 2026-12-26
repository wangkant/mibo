"""The message the person would likely send next (feed/suggest.py, POST /api/chat/suggest): the model writes it after its
reply, in the reply's own request, and the page asks for it once the reply has come. It never shows in the reply, as it is
written, kept or sent back to the model, however badly it is written; a model that writes it badly is asked no more. None
while the switch in Settings is off or in an agent's own chat; nothing of it is kept. That outside material leaves none,
that none answers a question or consents, and that none holds a secret are floors (tests/floors)."""
from __future__ import annotations

import threading

import pytest
from harness.model import cut, say, think, written
from harness.turn import run_turn
from harness.wait import until

from mibo.feed import suggest
from mibo.model import abilities, dialects

CAFE = ("Find a quiet café near the office", "Café Lumen is two streets away. Want its opening hours?")
SUNDAY = "What time does it open on Sunday?"


def _suggested(app, chat: str = "main") -> str:
    return app.post("/api/chat/suggest", {"chat": chat}).json()["text"]


def _asked(model) -> list[str]:
    """What the model was asked for, the start's own question of whether it is there aside."""
    return [r["purpose"] for r in model.requests if r["purpose"] != "probe"]


def test_it_comes_with_the_reply_in_one_request_and_never_shows_in_it(app, model):
    done = run_turn(app, CAFE[0], say(CAFE[1], SUNDAY))
    assert done.reply == CAFE[1] and [m["text"] for m in done.messages] == list(CAFE)
    assert _suggested(app) == SUNDAY and _asked(model) == ["reply"]
    # Given once; what the model reads of the chat later has the reply alone, under the same system prompt.
    assert _suggested(app) == ""
    again = run_turn(app, "And on Monday?", say("From eight."))
    first, then = done.asked()[0]["messages"], again.asked()[0]["messages"]
    assert then[0] == first[0] and first[0]["content"].endswith(suggest.ASK)
    assert then[2] == {"role": "assistant", "content": CAFE[1]} and SUNDAY not in str(then)
    assert _suggested(app) == ""


@pytest.mark.parametrize("answer,reply,next_message", [
    (f"Hi.\n<next_message:talk>{SUNDAY}</next_message:talk>", "Hi.", SUNDAY),
    (f"Hi.\n`<next_message: talk>{SUNDAY}</next_message>`", "Hi.", SUNDAY),
    (f"Hi. ＜next_message：talk＞{SUNDAY}＜/next_message＞\n", "Hi.", SUNDAY),
    # Badly written: taken out all the same, and none is shown.
    (f"Hi.\n<next_message:talk>{SUNDAY}", "Hi.", ""),
    (f"Hi.\n<next_message:talk>{SUNDAY}\nMore.", "Hi.\n\nMore.", ""),
    (f"Hi.\n<next_message:talk>{SUNDAY}</next_message>\nMore.", "Hi.\n\nMore.", ""),
    (f"Hi.\n<next_message:talk>{SUNDAY}</next_message>\n<next_message:talk>{SUNDAY}</next_message>", "Hi.", ""),
    ("<next_message:talk>The whole reply.</next_message>", "The whole reply.", ""),
    (f"Hi.\n<next_message:talk>{'word ' * 60}</next_message>", "Hi.", ""),
    ("Hi.\n</next_message>", "Hi.", ""),
    (f'Hi.\n\nnext_message: "{SUNDAY}"', "Hi.", ""),
    # In other brackets, under a rule or in a code block, or with no brackets on a line of its own.
    (f"Hi.\n\n---\n\\<next_message:talk\\>{SUNDAY}\\</next_message\\>", "Hi.", SUNDAY),
    (f"Hi.\n＜next_message：talk＞{SUNDAY}＜／next_message＞", "Hi.", SUNDAY),
    (f"Hi.\n[next_message:talk]{SUNDAY}[/next_message]", "Hi.", SUNDAY),
    (f"Hi.\n&lt;next_message:talk&gt;{SUNDAY}&lt;/next_message&gt;", "Hi.", SUNDAY),
    (f"Hi.\n```xml\n<next_message:talk>{SUNDAY}</next_message>\n```", "Hi.", ""),
    (f"Hi.\n<next_message: {SUNDAY}", "Hi.", ""),
    (f"Hi.\n**next_message:talk**\n{SUNDAY}", "Hi.", ""),
    (f"Hi.\n\n`next_message:talk>{SUNDAY}</next_message>`\n\nMore.", "Hi.\n\n\nMore.", ""),
    ("Hi.\n<next_message:talk>...</next_message>", "Hi.", ""),
    # Words about the tag, a button's name and a name in their code are the reply's own.
    ("The app reads `<next_message:talk>` there.", "The app reads `<next_message:talk>` there.", ""),
    ("Press [Next message] to go on.", "Press [Next message] to go on.", ""),
    ("```\nnext_message: str\n```", "```\nnext_message: str\n```", ""),
    # Their own words, or the reply's, are no next message.
    ("Hi.\n<next_message:talk>hello!</next_message>", "Hi.", ""),
])
def test_however_it_is_written_the_reply_is_whole_and_holds_none_of_it(app, answer, reply, next_message):
    done = run_turn(app, "Hello", say(answer))
    assert done.reply == reply and _suggested(app) == next_message


@pytest.mark.parametrize("pieces,next_message", [
    (("Lumen is ", "near. a < b", "\n<", "next_mess", "age:ta", "lk>Is it", " open late?</next", "_message>"), "Is it open late?"),
    (("Lumen is ", "near. a < b", "\n\n", "next_mess", "age: ", "Is it", " open late?"), "")])
def test_no_piece_of_it_shows_while_the_reply_is_written(app, model, pieces, next_message):
    gate, shown = threading.Semaphore(0), []
    asking = threading.Thread(target=lambda: shown.append(run_turn(app, CAFE[0], written(gate, *pieces))), daemon=True)
    asking.start()
    live = app.workspace.character.agent.live_reply
    conversation = app.workspace._main.conversation
    for n in range(1, len(pieces)):
        so_far = "".join(pieces[:n])
        until(lambda so_far=so_far: (turn := app.workspace.character.agent._answering.get(conversation)) and turn.words == so_far,
              step=0.01, what="the piece read")
        words = live(conversation)["words"]
        assert "Lumen is near. a < b".startswith(words) and (n < 3 or words == "Lumen is near. a < b"), words
        gate.release()
    asking.join(10)
    assert shown[0].reply == "Lumen is near. a < b" and _suggested(app) == next_message


def test_nor_does_it_show_in_the_reasoning(app):
    done = run_turn(app, "Hello", {**say("Hi.", SUNDAY), **think(f"Hm. <next_message:talk>{SUNDAY}</next_message> Yes.")})
    shown = done.entries[-1]["thinking"]["text"]
    assert shown.startswith("Hm.") and SUNDAY not in shown and _suggested(app) == SUNDAY


@pytest.mark.parametrize("torn", ["<next_mess", "<next_message:ta", "<next_message:talk>What time does"])
def test_an_answer_cut_off_in_it_is_whole_and_is_not_gone_on_from(app, model, torn):
    done = run_turn(app, CAFE[0], cut(f"{CAFE[1]}\n{torn}"))
    assert done.reply == CAFE[1] and _asked(model) == ["reply"] and not done.entries[-1].get("short")
    assert _suggested(app) == ""


def test_a_model_that_writes_it_badly_is_asked_no_more_and_the_app_remembers(app, model, monkeypatch):
    agent = app.workspace.character.agent
    kept = []
    monkeypatch.setattr(abilities, "note_quirk", lambda *found: kept.append(found[1:]))
    # One written well in between starts the count again.
    run_turn(app, "Begin", say("Once.\n<next_message>And then?"))
    run_turn(app, "Go on", say("There was a mill.", "Who lived in it?"))
    model.requests.clear()
    for n in range(suggest.BADLY + 1):
        asked = run_turn(app, "Go on", say(f"Part {n}.\n<next_message>And then?"))
        assert asked.reply == f"Part {n}."
        assert asked.asked()[0]["messages"][0]["content"].endswith(suggest.ASK) is (n < suggest.BADLY)
    url = agent.models.endpoint_for(agent.llm_dm_model)[0]
    assert kept == [(url, agent.llm_dm_model, suggest.NAME, True)] and _asked(model) == ["reply"] * (suggest.BADLY + 1)


def test_one_in_plain_words_stays_as_it_may_be_the_replys_own_and_the_model_is_asked_no_more(app):
    draft = 'First message: "Are you home?"\nNext message: "Shall I come by?"'
    for _ in range(suggest.BADLY):
        assert run_turn(app, "Draft two messages for Sam", say(draft)).reply == draft
    assert suggest.NAME not in run_turn(app, "Thanks", say("Any time.")).asked()[0]["messages"][0]["content"]


def test_the_backups_slips_are_not_the_models_own(app, model, monkeypatch):
    agent = app.workspace.character.agent
    models = agent.models
    monkeypatch.setattr(models, "fallback_model", "backup")
    for _ in range(suggest.BADLY):
        monkeypatch.setitem(models.unreachable_until, agent.llm_dm_model, float("inf"))
        run_turn(app, "Go on", say("Part.\n<next_message>And then?"))
    models.unreachable_until.clear()
    asked = run_turn(app, "Go on", say("The end.", "Another one"))
    assert asked.asked()[0]["model"] == agent.llm_dm_model and _suggested(app) == "Another one"


def test_a_checkpoint_of_the_chat_keeps_none(app, model):
    run_turn(app, CAFE[0], say(f"{CAFE[1]} {'It is quiet and bright. ' * 40}"))
    run_turn(app, "Is it far?", say("Two streets."))
    model.script(say("They look for a café.", SUNDAY), purpose="compact")
    assert app.post("/api/chat/compact", {"chat": "main"}, own_page=True).json()["compacted"]
    later = str(run_turn(app, "And on foot?", say("Five minutes.")).asked()[0]["messages"][1:])
    assert "They look for a café." in later and suggest.NAME not in later and SUNDAY not in later


def test_a_model_whose_profile_says_it_cannot_is_never_asked(app, monkeypatch):
    real = dialects.model_profile
    monkeypatch.setattr(dialects, "model_profile", lambda url, model: {**real(url, model), "next_message": False})
    asked = run_turn(app, "Hello", say("Hello."))
    assert suggest.NAME not in asked.asked()[0]["messages"][0]["content"]


def test_a_temporary_chat_gets_one_and_nothing_of_any_is_kept(app, model):
    temporary = app.post("/api/chats", {"private": True}).json()["id"]
    run_turn(app, "Plan a quiet evening", say("A walk by the river, then tea?", "Which tea goes well after dinner?"),
             conversation=temporary)
    assert _suggested(app, temporary) == "Which tea goes well after dinner?"
    run_turn(app, CAFE[0], say(CAFE[1], "Is it open late?"))
    assert _suggested(app) == "Is it open late?"
    kept = [str(path) for path in app.home.rglob("*") if path.is_file() and any(
        words.encode() in path.read_bytes() for words in ("Which tea goes well", "open late?"))]
    assert kept == []


@pytest.mark.parametrize("free", ["openrouter/free", "vendor/some-model:free"])
def test_a_free_model_whose_requests_are_counted_by_the_day_gives_one_too(app, model, monkeypatch, free):
    monkeypatch.setattr(app.workspace.character.agent, "llm_dm_model", free)
    run_turn(app, CAFE[0], say(CAFE[1], SUNDAY))
    assert _suggested(app) == SUNDAY and _asked(model) == ["reply"]


def test_an_agents_own_chat_gets_none_as_the_model_writes_its_assignments(app, model):
    made = app.post("/api/agents", {"name": "Tidy", "task": "Keep the work folder tidy."}, own_page=True).json()
    chat = app.post("/api/agents/chat", {"id": made["id"]}).json()["chat"]["id"]
    asked = run_turn(app, "Sort the invoices by month", say("Sorted.", "Now by size"), conversation=chat)
    assert suggest.NAME not in asked.asked()[0]["messages"][0]["content"] and _suggested(app, chat) == ""
    assert app.post("/api/chat/suggest", {"chat": "nowhere"}).json() == {"error": "invalid_chat"}


def test_a_message_sent_in_the_chat_leaves_the_one_before_it_behind(app, model):
    run_turn(app, CAFE[0], say(CAFE[1], SUNDAY))
    run_turn(app, "Book a table there for eight", say("Booked for eight."))
    assert _suggested(app) == ""
