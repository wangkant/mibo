"""Scheduled tasks in everyday use: reminders that came never fill the list, a one-time task the month's limit held is run
once it may, a watch tells an event once and answers a press either way, a notification reads as words under the task's
name, the clock's zone changed on a journey is noticed while the app runs and loses no time that came due, and what a
press in a task's menu does (pause, resume, delete with its undo, a reminder again later) is what the task then is."""
from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from harness.clock import Clock
from harness.model import call, say

from mibo.engine import schedule as sd
from mibo.model import spend
from mibo.panels.schedule import Board
from mibo.text import i18n
from mibo.text.clock import reread_zone

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "rule": {"repeat": "daily", "time": "11:00"}}
WEEK = {"title": "Week", "kind": "task", "request": "Sum up the week", "rule": {"repeat": "once", "in": 5}}
SOON = {**PILL, "rule": {"repeat": "once", "in": 5}}
NEWS = "## Morning news\n\n- **Tides** are [high](https://example.com/a?b=c)\n"


@pytest.fixture
def clock(monkeypatch) -> Clock:
    return Clock(monkeypatch, NOW)


@pytest.fixture
def made(tmp_path, clock) -> Board:
    """A board whose runs say `made.says` and keep what they were asked in `made.asked`; what it notifies is in
    `made.told`."""
    main = SimpleNamespace(id="main", conversation="main", history=[], masked=str)
    main.append = main.history.extend
    board = Board(SimpleNamespace(home=tmp_path, _runtime=lambda: tmp_path, config=lambda: {"UI_LANG": "en"}, closed=False,
                                  _chat_lock=asyncio.Lock(), _main=main, _save_chat=lambda chat: None,
                                  chat_entries=lambda items: [{"role": "assistant", "text": i["text"]} for i in items]))
    board.app = SimpleNamespace(state=SimpleNamespace(remarks=SimpleNamespace(pending=None)))
    board.says, board.asked, board.told = NEWS, [], []
    board.notify = lambda words, front, title, chat: board.told.append((title, words))

    async def reply(conversation, parts, run):
        board.asked.append(parts[0]["text"])
        return [{"type": "text", "text": board.says}] if board.says else []
    board.ws.character = SimpleNamespace(reply=reply)
    return board


async def test_reminders_that_came_do_not_fill_the_list_and_the_latest_can_be_set_again(made, clock):
    paused = made.make({**PILL, "title": "Kept"}, "settings", clock.now)
    made.change(paused["id"], "pause", {}, clock.now)
    for n in range(sd.STORED_MAX + 10):
        made.make({**SOON, "title": f"Reminder {n}"}, "settings", clock.now)
        clock.move(600)
        await made.run(made._due(clock.now), clock.now)
    left = [task["title"] for task in made._store().tasks]
    assert left[0] == "Kept" and len(left) <= sd.FINISHED_KEPT + 2 and left[-1] == f"Reminder {sd.STORED_MAX + 9}"
    last = made._store().tasks[-1]
    again = made.change(last["id"], "update", {"rule": {"repeat": "once", "in": 30}}, clock.now)
    assert again["active"] and again["next"] == clock.now + 1800


def test_fifty_tasks_that_are_still_to_come_or_paused_are_the_most_kept(made, clock):
    for n in range(sd.STORED_MAX):
        task = made.make({**PILL, "title": f"Task {n}"}, "settings", clock.now)
        made.change(task["id"], "pause", {}, clock.now)
    with pytest.raises(ValueError, match="schedule_too_many"):
        made.make(PILL, "settings", clock.now)


async def test_a_one_time_task_the_months_limit_held_runs_once_the_limit_lets_it(made, clock, monkeypatch):
    limit = {"state": "reached"}
    monkeypatch.setattr(spend, "limit_state", lambda *args: limit)
    for title in ("Week", "Month"):
        made.make({**WEEK, "title": title}, "settings", clock.now)
    clock.move(600)
    for _ in range(2):
        await made.run(made._due(clock.now), clock.now)
    assert made.asked == [] and made._due(clock.now) is None
    limit["state"] = "ok"
    clock.move(sd.RETRY_S)
    for _ in range(2):
        await made.run(made._due(clock.now), clock.now)
    assert len(made.asked) == 2 and all("comes late" in frame for frame in made.asked)
    assert all(sd.finished(task) and [run["state"] for run in task["runs"]] == ["done"] for task in made._store().tasks)


@pytest.mark.parametrize("hand", [False, True], ids=["at its time", "by a press"])
async def test_a_task_whose_limit_another_program_holds_is_tried_again_and_not_lost(made, clock, monkeypatch, hand):
    known = []

    def state(*args):
        if not known:
            raise PermissionError(13, "in use")
    monkeypatch.setattr(spend, "limit_state", state)
    task = made.make({**WEEK, "rule": {"repeat": "daily", "time": "11:00"}}, "settings", clock.now)
    if hand:
        made.run_now(task["id"])
    else:
        clock.move(86400)
    await made.run(made._due(clock.now), clock.now)
    assert made.asked == [] and made._due(clock.now) is None and made.ws._main.history == []
    known.append(True)
    clock.move(sd.RETRY_S)
    await made.run(made._due(clock.now), clock.now)
    assert len(made.asked) == 1 and [run["by"] for run in task["runs"]] == ["hand" if hand else "time"]


async def test_a_run_asked_for_by_a_press_over_the_months_limit_says_each_time_why_it_does_not_come(made, clock, monkeypatch):
    monkeypatch.setattr(spend, "limit_state", lambda *args: {"state": "reached"})
    task = made.make({**WEEK, "rule": {"repeat": "daily", "time": "11:00"}}, "settings", clock.now)
    for hand, said in ((False, 1), (False, 1), (True, 2), (True, 3)):
        clock.move(0 if hand else 86400)
        if hand:
            made.run_now(task["id"])
        await made.run(made._due(clock.now), clock.now)
        assert [m["text"] for m in made.ws._main.history] == [i18n.t("panels.schedule.lines.limit", "en")] * said


def test_a_new_time_for_a_one_time_task_stands_for_the_try_it_was_waiting_for(made, clock):
    held = made.make(WEEK, "settings", clock.now)
    held.update(active=False, next=None, retry={"at": clock.now + 900, "due": clock.now, "tries": 0})
    moved = made.change(held["id"], "update", {"rule": {"repeat": "once", "in": 600}}, clock.now)
    assert moved["active"] and "retry" not in moved
    # A reminder that repeats, told to come again in an hour, still does when its rhythm is changed.
    pill = made.make(PILL, "settings", clock.now)
    made.later(pill["id"], 60, clock.now)
    assert made.change(pill["id"], "update", {"rule": {"repeat": "daily", "time": "12:00"}}, clock.now)["retry"]


async def test_what_a_run_did_by_itself_is_not_said_under_the_word_paused(made, clock):
    task = made.make({**WEEK, "title": "Post"}, "settings", clock.now)
    run = made.ws.character.reply

    async def acting(*args, **more):
        made.acted.append({"inside": True, "site": "example.com", "does": "post", "to": ""})
        return await run(*args, **more)
    made.ws.character.reply = acting
    clock.move(600)
    await made.run(task, clock.now)
    _reply, did = made.ws._main.history
    assert "example.com" in did["text"] and "notice" not in did["task"] and "failed" not in did["task"]


async def test_a_check_answered_in_words_alone_is_given_what_it_last_said_so_that_one_event_is_told_once(made, clock):
    task = made.make({"title": "Price", "kind": "watch", "request": "Tell me when it is under 500", "condition": "under 500",
                      "rule": {"repeat": "daily", "time": "11:00"}}, "settings", clock.now)
    # A model that writes its answer in place of the call that ends a check (schedule_tool.CHECK).
    made.says = "It is **480** now."
    for days in (0, 1):
        clock.move(86400 * days)
        await made.run(made._due(clock.now), clock.now)
    first, second = made.asked
    assert "stands below" not in first and "stands below" in second
    assert made._before(task, made.zone(clock.now)[1]).endswith("It is **480** now.")
    # One that did not hold is no telling.
    made.says = ""
    clock.move(86400)
    await made.run(made._due(clock.now), clock.now)
    assert made._before(task, made.zone(clock.now)[1]).endswith("It is **480** now.")


async def test_a_watch_checked_by_a_press_is_answered_whether_it_holds_or_not(made, clock):
    task = made.make({"title": "Price", "kind": "watch", "request": "Tell me when it is under 500", "condition": "under 500",
                      "rule": {"repeat": "daily", "time": "11:00"}}, "settings", clock.now)
    await made.run(made._due(clock.now), clock.now)
    made.run_now(task["id"])
    await made.run(made._due(clock.now), clock.now)
    clock.move(86400)
    await made.run(made._due(clock.now), clock.now)
    _first, pressed, timed = made.asked
    assert "They pressed" in pressed and "whether it holds, with what you found" in pressed and "under 500" in pressed
    assert "They pressed" not in timed and "only when it holds" in timed


async def test_a_result_is_notified_in_plain_words_under_its_tasks_name(made, clock):
    made.make(WEEK, "settings", clock.now)
    clock.move(600)
    await made.run(made._due(clock.now), clock.now)
    assert made.told == [("Week", "Morning news\nTides are high")]
    assert made.app.state.remarks.pending["text"] == "Morning news\nTides are high"
    assert made.ws._main.history[0]["text"] == NEWS


def test_a_zone_changed_while_the_app_runs_moves_what_repeats_and_keeps_what_comes_once(made, clock, monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    reread_zone()
    try:
        made._rezone(clock.now)
        daily = made.make(PILL, "settings", clock.now)
        once = made.make(SOON, "settings", clock.now)
        kept = once["next"]
        monkeypatch.setenv("TZ", "Asia/Tokyo")
        made._rezone(clock.now)
        there = datetime.fromtimestamp(daily["next"], ZoneInfo("Asia/Tokyo"))
        assert (there.hour, there.minute) == (11, 0) and 0 < daily["next"] - clock.now <= 86400
        assert once["next"] == kept
        # One that came due on the way, the computer asleep, still runs, and so does a last day already over there.
        made.change(once["id"], "delete", {}, clock.now)
        due = daily["next"]
        clock.move(due + 60 - clock.now)
        last = made.make({**PILL, "rule": {"repeat": "rrule", "rrule": "FREQ=DAILY;COUNT=1", "time": "15:00"}}, "settings",
                         clock.now)
        comes = last["next"]
        monkeypatch.setenv("TZ", "Pacific/Auckland")
        made._rezone(clock.now)
        assert daily["next"] == due and made._due(clock.now) is daily and last["next"] == comes
    finally:
        monkeypatch.undo()
        reread_zone()


def test_a_task_renamed_keeps_the_second_try_it_waits_for_and_one_that_came_is_not_resumed(made, clock):
    task = made.make(WEEK, "settings", clock.now)
    task.update(active=False, next=None, retry={"at": clock.now + 900, "due": clock.now, "tries": 1})
    renamed = made.change(task["id"], "update", {"title": "The week"}, clock.now)
    assert renamed["title"] == "The week" and renamed["retry"]["tries"] == 1
    made.change(task["id"], "pause", {}, clock.now)
    clock.move(3600)
    with pytest.raises(ValueError, match="schedule_past"):
        made.change(task["id"], "resume", {}, clock.now)
    assert not made._store().get(task["id"])["active"]


def test_an_offer_whose_only_time_has_passed_is_not_said_to_be_made(made, clock):
    task = made.make(WEEK, "settings", clock.now)
    task.update(offer=True, active=False)
    clock.move(3600)
    with pytest.raises(ValueError, match="schedule_past"):
        made.answer_offer(task["id"], True, clock.now)
    assert task["offer"] and not task["active"]


async def test_a_reminder_is_told_again_when_they_ask_and_not_before(made, clock):
    task = made.make({**PILL, "rule": {"repeat": "every", "minutes": 5}}, "settings", clock.now)
    clock.move(300)
    await made.run(made._due(clock.now), clock.now)
    made.later(task["id"], 10, clock.now)
    clock.move(599)
    assert made._due(clock.now) is None
    clock.move(1)
    await made.run(made._due(clock.now), clock.now)
    assert [words for _title, words in made.told] == ["Take the pill"] * 2
    # Its own rhythm goes on, with none of the times between counted as missed.
    assert task["next"] == NOW + 1200 and "late" not in made.ws._main.history[-1]["task"]
    digest = made.make(WEEK, "settings", clock.now)
    for ident, minutes in ((digest["id"], 10), (task["id"], 0), ("none", 10)):
        with pytest.raises(ValueError, match="schedule_gone"):
            made.later(ident, minutes, clock.now)


# ---- the page and the character's tools, through the app -------------------------------------------------------

def _tasks(app) -> list[dict]:
    return app.get("/api/schedule").json()["tasks"]


def _press(app, action: str, ident: str, own_page: bool = True, **more) -> int:
    return app.post("/api/schedule", {"action": action, "id": ident, **more}, own_page=own_page).status_code


def test_a_press_in_a_tasks_menu_pauses_resumes_and_deletes_it_and_a_deletion_is_undone(app):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": PILL}).json()["tasks"]
    assert _press(app, "pause", task["id"]) == 200 and not _tasks(app)[0]["active"]
    assert _press(app, "resume", task["id"]) == 200 and _tasks(app)[0]["active"]
    assert _press(app, "later", task["id"], minutes=10) == 200 and _tasks(app)[0]["retry"]
    assert _press(app, "delete", task["id"]) == 200 and _tasks(app) == []
    assert app.post("/api/schedule/undo", {"id": task["id"], "deleted": True}).status_code == 200
    assert [(t["id"], t["active"]) for t in _tasks(app)] == [(task["id"], True)]
    assert _press(app, "pause", "none") == 400


def test_the_undo_of_a_reply_and_the_undo_of_a_deletion_in_the_menu_are_two(app, turn):
    done = turn("Remind me of the pill every day at 11", call("schedule_create", **PILL, when="every day at 11"), say("Every day at 11."))
    (task,) = _tasks(app)
    reply = next(entry["schedule"][0]["reply"] for entry in done.entries if entry.get("schedule"))

    def undo(**more) -> int:
        return app.post("/api/schedule/undo", {"id": task["id"], "reply": reply, **more}).status_code
    # The reply's undo takes the task away, not back to before a press in the menu.
    _press(app, "pause", task["id"])
    _press(app, "resume", task["id"])
    _press(app, "delete", task["id"])
    assert undo(deleted=True) == 200 and [t["title"] for t in _tasks(app)] == ["Pill"]
    assert undo(deleted=True) == 400 and undo() == 200 and _tasks(app) == []


def test_the_menus_presses_are_taken_from_the_apps_own_page_alone(app):
    (task,) = app.post("/api/schedule", {"action": "create", "fields": PILL}).json()["tasks"]
    app.app.state.window = SimpleNamespace(is_own_page=lambda key: key == "window", compact_key="", pet_look=lambda: None)
    for action in ("pause", "resume", "delete", "later"):
        assert _press(app, action, task["id"], own_page=False, minutes=10) == 403
    assert len(_tasks(app)) == 1 and _tasks(app)[0]["active"] and not _tasks(app)[0]["retry"]


def test_the_tasks_they_ask_about_stand_under_the_reply_and_a_list_read_to_change_one_does_not(app, turn):
    for title in ("Pill", "Water"):
        app.post("/api/schedule", {"action": "create", "fields": {**PILL, "title": title}})
    (pill, water) = _tasks(app)
    _press(app, "pause", water["id"])
    turn("What reminders do I have?", call("schedule_list"), say("You have two."))
    rows = app.get("/api/chat/history").json()["messages"][-1]["schedule"]
    assert [(r["state"], r["title"], r["active"], bool(r["next"])) for r in rows] == [
        ("listed", "Pill", True, True), ("listed", "Water", False, False)]
    turn("Delete the pill reminder", call("schedule_list"),
         call("schedule_edit", id=pill["id"], action="delete"), say("Done."))
    rows = app.get("/api/chat/history").json()["messages"][-1]["schedule"]
    assert [(r["state"], r["title"]) for r in rows] == [("deleted", "Pill")]


def test_a_question_about_a_one_time_task_says_its_time_once(made, clock):
    for rule in ({"repeat": "once", "in": 30}, {"repeat": "rrule", "rrule": "FREQ=MONTHLY;BYDAY=1MO", "time": "08:00"}):
        task = made.task_of({**PILL, "rule": rule}, "chat", clock.now)
        asked, comes = made._question(task, clock.now)["en"], sd.when_text(task["next"], made.zone(clock.now)[1], "en")
        assert asked["about"].count(comes) == 1 and asked["lines"] == []


def test_a_question_says_the_rhythm_first_as_each_language_writes_it_and_the_next_time_behind_its_fold(made, clock):
    task = made.task_of({**PILL, "rule": {"repeat": "daily", "time": "08:00"}}, "chat", clock.now)
    card = made._question(task, clock.now)
    tz = made.zone(clock.now)[1]
    asked = {code: card[code] for code in card if isinstance(card[code], dict)}
    assert len(asked) == 10
    for code, one in asked.items():
        assert one["about"].startswith(sd.describe(task["rule"], tz, code) + " · "), code
        assert one["lines"] == [i18n.t("schedulechat.next", code, next=sd.when_text(task["next"], tz, code))], code
