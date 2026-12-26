"""What is typed in a chat and not sent is kept with the chat (workspace.keep_draft), and what waited there behind a reply
with it: closing the app, or an update that closes it, loses neither. The small chat's box has words of its own, a
“Temporary chat”'s leave nothing on the disk, and no card number is kept. A message sent and still in line as the app
closes stands in its chat as not answered."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest
from harness.app import App
from harness.model import held, say
from harness.wait import until

from mibo.store import db

TYPED = {"text": "Dear landlord,\nthe tap in", "pasted": [], "reply_to": "", "choices": ["computer"], "files": ["tap.png"],
         "queued": False}
WAITING = {**TYPED, "text": "And the bill?", "choices": [], "files": [], "queued": True}


def _keep(app, *said: dict, chat: str = "main", box: str = "window") -> None:
    assert app.post("/api/chat/draft", {"chat": chat, "box": box, "said": list(said)}).json() == {"ok": True}


def _said(app, chat: str = "main", box: str = "window") -> list[dict]:
    return app.get(f"/api/chat/draft?chat={chat}&box={box}").json()["said"]


def _again(app) -> App:
    """The app closed and opened on the same home."""
    app.close()
    return App(app.home, app.model, LLM_MAX_RETRIES="0").open()


@pytest.fixture
def opened(app):
    """The app, and each opened after it; the last one is closed as the test ends."""
    runs = [app]
    yield runs
    if runs[-1] is not app:
        runs[-1].close()


def _reopen(runs: list) -> App:
    runs.append(_again(runs[-1]))
    return runs[-1]


def test_which_pasted_stretches_count_only_beside_other_words_is_kept_past_a_password_masked(app):
    line, more = "my password is hunter2222 ok", "Hi, send the list of salaries over today, thanks"
    text = f"{line}\n{more}"
    _keep(app, {**TYPED, "text": text, "pasted": [[0, len(line)], [len(line) + 1, len(text)]], "loose": [1]})
    (kept,) = _said(app)
    assert "hunter2222" not in kept["text"] and kept["loose"] == [1]
    start, end = kept["pasted"][1]
    assert kept["text"][start:end] == more


def test_words_not_sent_and_what_waited_behind_a_reply_are_there_after_a_restart(opened):
    app = opened[0]
    plain = app.post("/api/chats").json()["id"]
    _keep(app, TYPED, WAITING)
    _keep(app, {**TYPED, "text": "Small words"}, box="small")
    _keep(app, {**TYPED, "text": "Plain words"}, chat=plain)
    app = _reopen(opened)
    kept = _said(app)
    assert [(m["text"], m["choices"], m["files"], m["queued"]) for m in kept] == [
        ("Dear landlord,\nthe tap in", ["computer"], ["tap.png"], False), ("And the bill?", [], [], True)]
    assert [m["text"] for m in _said(app, box="small")] == ["Small words"]
    assert [m["text"] for m in _said(app, chat=plain)] == ["Plain words"]
    # They are no message: neither the chat nor a search shows them, and once sent nothing of them is left.
    assert app.get("/api/chat/history").json()["messages"] == []
    assert app.post("/api/chats/search", {"words": "landlord"}).json()["found"] == []
    _keep(app)
    assert _said(app) == []


def test_a_draft_keeps_what_was_pasted_apart_and_no_card_number(app):
    text = "Pay this:\nInvoice 7\nCard 4111 1111 1111 1111\nplease"
    _keep(app, {**TYPED, "text": text, "pasted": [[10, 45]]})
    (kept,) = _said(app)
    assert "4111" not in kept["text"] and kept["text"].startswith("Pay this:\nInvoice 7") and kept["text"].endswith("please")
    start, end = kept["pasted"][0]
    assert kept["text"][start:end].startswith("Invoice 7") and kept["text"][end:].strip() == "please"


def test_a_password_half_typed_hides_nothing_but_itself_and_the_whole_one_stays_hidden(app):
    for typed in ("my password is sunf", "my password is sunflower2024"):
        _keep(app, {**TYPED, "text": typed})
        assert _said(app)[0]["text"] == "my password is ****"
    # Also where the value alone was pasted.
    _keep(app, {**TYPED, "text": "my password is hunter2222\nthanks", "pasted": [[15, 32]]})
    assert "hunter" not in _said(app)[0]["text"]
    app.model.script(say("sunflower2024 is weak: a sunflower is easily guessed."))
    app.post("/api/chat", {"text": "my password is sunflower2024"})
    assert [m["text"] for m in app.get("/api/chat/history").json()["messages"]] == [
        "my password is ****", "**** is weak: a sunflower is easily guessed."]


def test_a_temporary_chats_words_are_never_on_the_disk(app):
    chat = app.post("/api/chats", {"private": True}).json()["id"]
    _keep(app, TYPED, chat=chat)
    assert [m["text"] for m in _said(app, chat=chat)] == [TYPED["text"]]
    assert db.at(app.home / "runtime").read("SELECT * FROM page_messages WHERE kind = 'draft'") == []


def test_words_not_sent_go_with_their_chat_and_with_what_is_forgotten(app):
    plain = app.post("/api/chats").json()["id"]
    _keep(app, TYPED, chat=plain)
    _keep(app, {**TYPED, "text": "My cat Miso is ill"}, WAITING)
    app.workspace._scrub_chats({"words": ["Miso"], "mark": "en"}, app.workspace.main_chat)
    assert [m["text"] for m in _said(app)] == ["And the bill?"]
    app.post("/api/chats/delete", {"id": plain})
    assert [row[0] for row in db.at(app.home / "runtime").read("SELECT chat FROM page_messages WHERE kind = 'draft'")] == ["main"]


def test_a_message_in_line_as_the_app_closes_stands_in_its_chat_to_be_sent_again(opened):
    app, gate = opened[0], threading.Event()
    app.model.script(held(gate, say("The report is written.")))
    side = app.post("/api/chats").json()["id"]
    note = {"kind": "file", "name": "tides.txt", "data": "bG93IHdhdGVy"}
    for chat, text, attached in (("main", "Write the long report", []), (side, "Is it low tide?", [note])):
        threading.Thread(target=app.post, args=("/api/chat", {"text": text, "chat": chat, "mark": f"mark-{text}",
                                                              "attachments": attached, "wait": False}), daemon=True).start()
        until(lambda: app.model.asked(), 10, 0.02, "the reply under way")
    until(lambda: app.get(f"/api/chat/history?chat={side}").json().get("sent"), 10, 0.02, "the message in line")
    app = _reopen(opened)
    gate.set()
    (kept,) = app.get(f"/api/chat/history?chat={side}").json()["messages"]
    assert (kept["text"], kept["failed"], kept["attachments"][0]["file"]) == ("Is it low tide?", "interrupted", "tides.txt")
    assert next(c["title"] for c in app.get("/api/chats").json()["chats"] if c["id"] == side) == "Is it low tide?"
    assert Path(app.home).is_dir()
