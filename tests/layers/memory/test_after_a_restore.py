"""A home moved to another computer goes on as before: the record of the chats takes in what the restored pages hold, so
a search finds it and a forget reaches it, and a chat's new lines are numbered on from what memory had read, so it
learns from them at once."""
from __future__ import annotations

import json

import pytest
from harness.app import App
from harness.character import agent_of
from harness.home import holding
from harness.model import say
from harness.turn import run_turn

from mibo.panels import desk
from mibo.recall import chatlog, consolidate
from mibo.store import db
from mibo.store.storage import atomic_write_text

PLACE = "Lena moved to Oslo"
READ_TO = 904


@pytest.mark.parametrize("recent", [True, False], ids=["within-three-days", "later"])
def test_a_chat_restored_on_another_computer_is_searched_forgotten_and_learned_from(app, model, tmp_path, monkeypatch,
                                                                                    recent):
    # No fold is due in the few lines of this test.
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 10_000)
    chat = app.post("/api/chats").json()["id"]
    run_turn(app, PLACE, say("Good for her."), conversation=chat)
    conv = next(c for c in chatlog.ChatLog(app.home / "runtime").private_chats("browser"))
    store = agent_of(app).person_store
    store.data["fold"].setdefault("upto", {})[conv] = READ_TO
    store.save()
    app.close()
    if not recent:
        # Quiet for longer than recent.json keeps a chat.
        (app.home / "runtime" / "recent.json").unlink()
    archive = desk.write(app.home, tmp_path / "out", False)
    db.close(app.home / "runtime")

    there = App(tmp_path / "there", model, LLM_MAX_RETRIES="0").open()
    run_turn(there, "hello", say("Hi."))
    there.close()
    atomic_write_text(there.home.joinpath(*desk.PENDING), json.dumps({"restore": str(archive)}))
    desk.apply_pending(there.home)
    assert json.loads(there.home.joinpath(*desk.RESTORED).read_text(encoding="utf-8")) == {"error": ""}
    again = App(there.home, model, LLM_MAX_RETRIES="0").open()
    try:
        log = chatlog.ChatLog(there.home / "runtime")
        assert [r["text"] for r in log.search(conv, "Lena Oslo")] == [PLACE]
        run_turn(again, "She likes the snow there", say("Lovely."), conversation=chat)
        new = [r["seq"] for r in log.read(conv) if r["seq"] > 2]
        assert len(new) == 2 and new[0] > READ_TO
        assert log.unread({conv: READ_TO})["theirs"] == 1
        assert again.post("/api/chats/delete", {"id": chat}).json() == {"ok": True}
        assert [f for f in holding(there.home / "runtime", [PLACE])[PLACE] if f.startswith("mibo.db")] == []
    finally:
        again.close()


def _restored(home, archive) -> None:
    db.close(home / "runtime")
    atomic_write_text(home.joinpath(*desk.PENDING), json.dumps({"restore": str(archive)}))
    desk.apply_pending(home)
    assert json.loads(home.joinpath(*desk.RESTORED).read_text(encoding="utf-8")) == {"error": ""}


def test_after_an_older_backup_on_the_same_computer_new_lines_are_recorded_and_learned_from(app, model, tmp_path,
                                                                                            monkeypatch):
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 10_000)
    chat = app.post("/api/chats").json()["id"]
    run_turn(app, PLACE, say("Good for her."), conversation=chat)
    app.close()
    archive = desk.write(app.home, tmp_path / "out", False)
    since = App(app.home, model, LLM_MAX_RETRIES="0").open()
    for n in range(3):
        run_turn(since, f"Line {n} after the backup", say("Yes."), conversation=chat)
    since.close()
    log = chatlog.ChatLog(app.home / "runtime")
    conv = next(iter(log.private_chats("browser")))
    last = log.last_seq(conv)
    _restored(app.home, archive)
    again = App(app.home, model, LLM_MAX_RETRIES="0").open()
    try:
        run_turn(again, "She likes the snow there", say("Lovely."), conversation=chat)
        log = chatlog.ChatLog(app.home / "runtime")
        assert [(r["seq"] > last, r["text"]) for r in log.search(conv, "snow")] == [(True, "She likes the snow there")]
        assert log.unread({conv: last})["theirs"] == 1
    finally:
        again.close()


def test_the_main_chat_restored_over_one_already_begun_there_holds_each_line_once(app, model, tmp_path, monkeypatch):
    monkeypatch.setattr(consolidate, "PERSON_FOLD_LINES", 10_000)
    run_turn(app, PLACE, say("Good for her."))
    store = agent_of(app).person_store
    conv = next(c for c in chatlog.ChatLog(app.home / "runtime").private_chats("browser"))
    store.data["fold"].setdefault("upto", {})[conv] = READ_TO
    store.save()
    app.close()
    recent = app.home / "runtime" / "recent.json"
    # Long used: its recent turns have numbers a chat begun anew does not reach.
    saved = json.loads(recent.read_text(encoding="utf-8"))
    for n, turn in enumerate(saved["convs"][conv]["dm"]):
        turn["seq"] = READ_TO - 1 + n
    saved["convs"][conv]["seq"] = READ_TO
    recent.write_text(json.dumps(saved), encoding="utf-8")
    archive = desk.write(app.home, tmp_path / "out", False)
    db.close(app.home / "runtime")
    there = App(tmp_path / "there", model, LLM_MAX_RETRIES="0").open()
    run_turn(there, "hello", say("Hi."))
    there.close()
    # The chat had the same key there, as a home restored twice does.
    with db.at(there.home / "runtime").write() as conn:
        conn.execute("UPDATE chatlog SET conv = ?, t = t + 3600", (conv,))
    _restored(there.home, archive)
    again = App(there.home, model, LLM_MAX_RETRIES="0").open()
    try:
        run_turn(again, "She likes the snow there", say("Lovely."))
        log = chatlog.ChatLog(there.home / "runtime")
        assert [r["text"] for r in log.search(conv, "Lena Oslo")] == [PLACE]
        assert [r["seq"] > READ_TO for r in log.search(conv, "snow")] == [True]
    finally:
        again.close()
