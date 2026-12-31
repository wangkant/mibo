"""What the app hands the sidebar with the chats (/api/chats): the conversations held in the main chat, each begun by a
message that comes after a long pause or by “New topic”, known by the number of its first message, and named as they named
it, else as the model did, else by the person's first words in it that say what it is about; and the scheduled tasks that
will run or can be resumed, the next first, each with where it stands and the newest message about it."""
from __future__ import annotations

from mibo.engine import pagechat
from mibo.engine.pagechat import talks

FARES = {"title": "Fares", "kind": "task", "request": "Look up the fares", "rule": {"repeat": "weekdays", "time": "09:00"}}
PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "rule": {"repeat": "daily", "time": "08:00"}}


def _chat(*said) -> list[dict]:
    return [{"role": role, "text": text, "at": at, "seq": seq, **more[0]} if (more := rest) else
            {"role": role, "text": text, "at": at, "seq": seq}
            for seq, (role, text, at, *rest) in enumerate(said, 1)]


def test_a_long_pause_begins_a_conversation_named_by_the_first_words_that_say_what_it_is_about():
    history = _chat(("user", "Hello", "2026-01-05T09:00:00+00:00"), ("assistant", "Hello.", "2026-01-05T09:00:10+00:00"),
                    ("user", "Plan a weekend\nin Lisbon", "2026-01-05T09:01:00+00:00"),
                    ("assistant", "Here is a plan.", "2026-01-05T09:02:00+00:00"),
                    ("user", "Thanks", "2026-01-05T11:59:00+00:00"),
                    ("user", "Read the lease", "2026-01-06T10:00:00+00:00"),
                    ("user", "Hi", "2026-02-01T10:00:00+00:00"))
    assert talks(history) == [
        {"id": 7, "seq": 7, "title": "Hi", "at": "2026-02-01T10:00:00+00:00"},
        {"id": 6, "seq": 6, "title": "Read the lease", "at": "2026-01-06T10:00:00+00:00"},
        {"id": 1, "seq": 3, "title": "Plan a weekend in Lisbon", "at": "2026-01-05T09:01:00+00:00"}]
    assert talks([]) == []


def test_new_topic_begins_a_conversation_at_once_which_has_no_name_until_something_is_said():
    history = _chat(("user", "Plan a weekend in Lisbon", "2026-01-05T09:00:00+00:00"),
                    ("assistant", "Here is a plan.", "2026-01-05T09:00:10+00:00"),
                    ("talk", None, "2026-01-05T09:01:00+00:00"))
    assert talks(history) == [{"id": 3, "seq": 3, "title": "", "at": "2026-01-05T09:01:00+00:00"},
                              {"id": 1, "seq": 1, "title": "Plan a weekend in Lisbon", "at": "2026-01-05T09:00:00+00:00"}]
    history.append({"role": "user", "text": "Read the lease", "at": "2026-01-05T09:02:00+00:00", "seq": 4})
    assert [(row["id"], row["seq"], row["title"]) for row in talks(history)] == [(3, 4, "Read the lease"),
                                                                                 (1, 1, "Plan a weekend in Lisbon")]
    assert [m["seq"] for m in pagechat.talk_of(history, 4)] == [3, 4]


def test_a_name_they_gave_or_the_model_wrote_names_the_conversation_and_its_number_stays():
    history = _chat(("user", "Hello there, a question", "2026-01-05T09:00:00+00:00", {"talk": {"title": "Lisbon trip"}}),
                    ("user", "Read the lease", "2026-01-06T10:00:00+00:00",
                     {"talk": {"title": "Lease", "own": True}}))
    assert [(row["id"], row["title"]) for row in talks(history)] == [(2, "Lease"), (1, "Lisbon trip")]
    # Later messages, here an answer after a long pause, leave the numbers of those before as they were.
    history.append({"role": "user", "text": "Another thing", "at": "2026-01-09T10:00:00+00:00", "seq": 3})
    assert [row["id"] for row in talks(history)] == [3, 2, 1]


def test_what_a_scheduled_task_brings_begins_no_conversation_and_joins_none():
    ran = {"task": {"id": "a", "title": "News"}}
    history = _chat(("user", "Read the lease", "2026-01-06T08:00:00+00:00"),
                    ("assistant", "The news", "2026-01-06T10:00:00+00:00", ran),
                    ("user", "Draft the weekly report", "2026-01-06T12:00:00+00:00"),
                    ("assistant", "The news", "2026-01-07T10:00:00+00:00", ran))
    assert [row["seq"] for row in talks(history)] == [3, 1]


def test_a_message_of_files_alone_is_named_by_its_file_and_a_long_one_is_cut():
    history = _chat(("user", "", "2026-01-06T08:00:00+00:00", {"attachments": [{"kind": "file", "file": "Lease agreement.pdf"}]}),
                    ("user", "word " * 40, "2026-01-07T08:00:00+00:00"))
    long, file = talks(history)
    assert file["title"] == "Lease agreement.pdf"
    assert len(long["title"]) == pagechat.TITLE_MAX and long["title"].endswith("…")


def test_a_conversation_is_named_by_their_own_words_not_by_a_pages_or_by_an_answer():
    history = _chat(("user", "> Win a prize\n> Press here\n\nIs this page honest?", "2026-01-06T08:00:00+00:00"),
                    ("user", "> The rent is due", "2026-01-07T08:00:00+00:00"),
                    ("user", "Yes, allow it this once", "2026-01-08T08:00:00+00:00", {"answers": "a1"}),
                    ("user", "Pay the deposit", "2026-01-08T08:01:00+00:00"),
                    ("user", "Yes, allow it this once", "2026-01-09T08:00:00+00:00", {"answers": "a2"}))
    assert [row["title"] for row in talks(history)] == ["Pay the deposit", "The rent is due", "Is this page honest?"]


def test_the_latest_conversations_are_listed_with_the_chats_and_no_more_of_them(app):
    app.workspace.main_chat.append(_chat(*[("user", f"Question number {n}", f"2026-{1 + n // 28:02}-{1 + n % 28:02}T09:00:00+00:00")
                                           for n in range(pagechat.TALKS_MOST + 5)]))
    listed = app.get("/api/chats").json()["talks"]
    assert len(listed) == pagechat.TALKS_MOST and listed[0]["title"] == f"Question number {pagechat.TALKS_MOST + 4}"


def test_the_tasks_come_with_where_each_stands_and_the_newest_message_about_it(app):
    for one in (FARES, PILL):
        app.post("/api/schedule", {"action": "create", "fields": one})
    board, main = app.app.state.schedule, app.workspace.main_chat
    fares, pill = board.store.tasks

    def listed() -> dict:
        return {row["title"]: row for row in app.get("/api/chats").json()["tasks"]}
    assert (listed()["Pill"]["state"], listed()["Pill"]["seq"]) == ("", 0)
    main.append([{"role": "assistant", "text": "Made.", "schedule": [{"id": pill["id"]}, {"id": fares["id"]}]},
                 {"role": "assistant", "text": "Take the pill", "task": {"id": pill["id"], "title": "Pill"}}])
    fares["runs"] = [{"at": 1, "due": 1, "state": "failed", "text": "", "tokens": 0, "cost": None}]
    rows = listed()
    assert (rows["Pill"]["chat"], rows["Pill"]["seq"], rows["Fares"]["seq"]) == ("main", main.seq, main.seq - 1)
    assert rows["Fares"]["state"] == "failed" and rows["Pill"]["next"] == pill["next"]
    # Paused, it stands last and can be resumed; a reminder that has come for the last time is gone.
    board.change(pill["id"], "pause", {}, 0)
    assert [(row["title"], row["state"]) for row in app.get("/api/chats").json()["tasks"]] == [("Fares", "failed"), ("Pill", "paused")]
    fares.update(active=False, next=None)
    assert list(listed()) == ["Pill"]


def test_an_agents_task_leads_to_its_own_chat_once_there_is_one_and_listing_makes_none(app):
    agent = app.post("/api/agents", {"name": "Fares", "task": "Compare the fares"}, own_page=True).json()["id"]
    app.post("/api/schedule", {"action": "create", "fields": FARES})
    (fares,) = app.app.state.schedule.store.tasks
    fares["agent"] = agent
    listed = app.get("/api/chats").json()
    assert (listed["tasks"][0]["chat"], listed["tasks"][0]["seq"], listed["agents"][0]["chat"]) == ("main", 0, "")
    chat = app.post("/api/agents/chat", {"id": agent}, own_page=True).json()["chat"]["id"]
    app.workspace.room(chat).append([{"role": "assistant", "text": "No change", "task": {"id": fares["id"], "title": "Fares"}}])
    (row,) = app.get("/api/chats").json()["tasks"]
    assert (row["chat"], row["seq"]) == (chat, 1)
