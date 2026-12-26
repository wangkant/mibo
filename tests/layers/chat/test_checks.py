"""A check of a condition runs once as it is made, remembers what it saw and costs nothing while nothing changed
(panels/checks.py). Code looks again at the pages and folders the check before read and asks no model when their text is
the same; a changed value reaches the model with the one before it and is told once; a page that is down is no news, and is
said once when it stays so. What code cannot compare (a search, an answer that turns on the date, a page that is another at
each visit) goes to the model each time, with nothing lost but the saving."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from harness.clock import Clock
from harness.folders import granted
from harness.model import call, say, text
from harness.wait import until

from mibo import guards
from mibo.engine import catalog, schedule_tool, search
from mibo.engine import schedule as sd
from mibo.model import context, spend
from mibo.model.turns import current_turn
from mibo.panels import checks, schedule
from mibo.panels.schedule import Board
from mibo.safety import acting
from mibo.text import i18n

# Monday 7 December 2026, 10:00 on this computer's clock.
NOW = datetime(2026, 12, 7, 10, 0).timestamp()
HALF_HOUR = {"repeat": "every", "minutes": 30}
# What a reviewer that passes everything answers.
PASSES = text(json.dumps({"does": "moves a file", "costly": "", "asked": True, "decision": "go", "reason": "They asked for this."}))
FIRST = "The lamp costs 2,199 now. You will be told when it is below 1,999."
FELL = "The lamp costs 1,899 now; it was 2,199 before."


def page(price: str, more: str = "") -> str:
    return (f"<html><head><title>Harbour lamp</title></head><body><article><h1>Harbour lamp</h1><p>A brass lamp for a desk by "
            f"the window, made by hand in a small workshop near the harbour and sent within three days.</p><p>Price: {price} "
            f"EUR, delivery included.</p><p>The lamp takes one bulb of the usual size and has a cable of two metres.</p>{more}"
            f"</article></body></html>")


def report(result: str = "does_not_hold", saw: str = "2,199 EUR", message: str = "", by_time: bool = False) -> dict:
    return call("report_check", result=result, saw=saw, by_time=by_time, message=message)


class Watching:
    """One check of the condition `CONDITION` in the app, half-hourly on a clock the test moves."""

    CONDITION = "the lamp costs less than 1,999"

    def __init__(self, app, clock, request: str) -> None:
        self.app, self.clock, self.request, self._before = app, clock, request, 0

    @property
    def task(self) -> dict:
        return self.app.get("/api/schedule").json()["tasks"][0]

    @property
    def said(self) -> list[str]:
        """What the task's runs said in the chat."""
        return [m["text"] for m in self.app.get("/api/chat/history").json()["messages"] if m.get("task")]

    @property
    def asked(self) -> list[dict]:
        """The requests its checks made of the model."""
        return [r["body"] for r in self.app.model.asked("reply")[self._before:]]

    def _checked(self, count: int) -> dict:
        task = until(lambda: (t := self.task)["checks"] == count and not t["running"] and t, 30, 0.02, f"check {count}")
        self.app.model.check()
        assert self.app.model.left() == 0
        return task

    def made(self, *rounds) -> dict:
        """Asked for in the chat; its first check answers with `rounds`."""
        # The chat's own turn asks twice.
        self._before = len(self.app.model.asked("reply")) + 2
        self.app.model.script(call("schedule_create", title="Lamp", kind="watch", request=self.request,
                                   condition=self.CONDITION, when="", rule=HALF_HOUR), say("I will watch it."), *rounds)
        assert self.app.post("/api/chat", {"text": f"Tell me when it changes: {self.request}", "chat": "main"}).status_code == 200
        return self._checked(1)

    def later(self, *rounds, seconds: float = 1800) -> dict:
        """The next check, the model scripted with `rounds` (none: it is not asked)."""
        count = self.task["checks"]
        self.app.model.script(*rounds)
        self.clock.move(seconds)
        return self._checked(count + 1)


@pytest.fixture
def clock(monkeypatch) -> Clock:
    monkeypatch.setattr(schedule, "TICK_S", 0.2)
    return Clock(monkeypatch, NOW)


@pytest.fixture
def lamp(app, clock, site) -> Watching:
    site.put("/lamp", page("2,199"))
    return Watching(app, clock, f"Watch the price at {site.url}/lamp")


def test_48_checks_of_an_unchanged_page_ask_the_model_once(app, lamp, site):
    task = lamp.made(report(message=FIRST))
    # It answers at once, and the row says what it may use.
    assert lamp.said == [FIRST] and task["seen"]["by_code"]
    for _ in range(47):
        task = lamp.later()
    assert task["checks"] == 48 and len(lamp.asked) == 1 and lamp.said == [FIRST]
    assert site.log.count("GET /lamp") == 48
    # The checks code ended by itself are one record.
    assert [(run["state"], run.get("times")) for run in task["runs"]] == [("same", 47), ("done", None)]
    assert task["use"]["tokens"] == task["runs"][-1]["tokens"] > 0


def test_a_changed_price_is_told_once_with_the_one_before_it(lamp, site):
    lamp.made(report(message=FIRST))
    lamp.later()
    site.put("/lamp", page("1,899"))
    lamp.later(report("holds", "1,899 EUR", FELL))
    # The model was given the page as it is now and what the check before saw, in one request.
    assert len(lamp.asked) == 2
    frame, looked = lamp.asked[-1]["messages"][-3], lamp.asked[-1]["messages"][-1]
    assert "It saw: 2,199 EUR" in frame["content"] and "Price: 1,899" in looked["content"]
    for _ in range(3):
        lamp.later()
    assert lamp.said == [FIRST, FELL] and len(lamp.asked) == 2


def test_a_condition_that_holds_for_the_first_time_is_told_though_the_model_left_the_words_out(lamp, site):
    lamp.made(report(message=FIRST))
    site.put("/lamp", page("1,899"))
    lamp.later(report("holds", "1,899 EUR"))
    assert lamp.said == [FIRST, "1,899 EUR"]
    # Still the same event, with nothing new said of it.
    site.put("/lamp", page("1,899", "<p>Twelve are left in the workshop this week.</p>"))
    lamp.later(report("holds", "1,899 EUR"))
    assert len(lamp.said) == 2


def test_a_report_with_nothing_in_it_is_asked_for_again(lamp, site):
    lamp.made(report("cannot_tell", ""), report("cannot_tell", "the page did not open"))
    assert lamp.said == ["the page did not open"]


def test_a_page_that_was_down_raises_no_alarm_and_asks_no_model(lamp, site):
    lamp.made(report(message=FIRST))
    site.put("/lamp", "busy", status=503)
    task = lamp.later()
    assert task["runs"][0]["state"] == "unread"
    site.put("/lamp", page("2,199"))
    task = lamp.later()
    assert task["runs"][0]["state"] == "same" and "blind" not in task["seen"]
    assert lamp.said == [FIRST] and len(lamp.asked) == 1


def test_a_page_that_stays_down_is_the_models_once_and_after_a_day_said_once(lamp, site):
    lamp.made(report(message=FIRST))
    site.put("/lamp", "gone", status=404)
    lamp.later()
    # At the second time the model looks; it cannot tell, which is no news, and what was known stands.
    task = lamp.later(report("cannot_tell", "", "The page is gone."))
    assert lamp.said == [FIRST] and task["seen"]["saw"] == "2,199 EUR"
    lamp.later()
    assert len(lamp.asked) == 2 and lamp.said == [FIRST]
    lamp.later(seconds=86400)
    lamp.later()
    _first, line = lamp.said
    assert line.startswith("“Lamp” hasn't been able to read its source since Mon, Dec 7, 10:30.") and "2,199 EUR" in line
    # Back as it was: nothing to tell, and no model asked.
    site.put("/lamp", page("2,199"))
    assert lamp.later()["runs"][0]["state"] == "same" and len(lamp.asked) == 2 and len(lamp.said) == 2


def test_a_page_that_is_another_at_each_visit_loses_only_the_saving(lamp, site):
    visits = iter(range(1, 99))

    def put(price: str = "2,199") -> None:
        # Another count of visitors for the visit after this one.
        site.put("/lamp", page(price, f"<p>{next(visits)} people looked at this lamp today.</p>"), before=lambda: put(price))
    put()
    lamp.made(report(message=FIRST))
    for _ in range(3):
        lamp.later(report())
    assert len(lamp.asked) == 4 and lamp.said == [FIRST]
    put("1,899")
    lamp.later(report("holds", "1,899 EUR", FELL))
    assert lamp.said == [FIRST, FELL]


def test_an_answer_that_turns_on_the_date_is_asked_for_each_time(lamp):
    lamp.made(report(message=FIRST, by_time=True))
    assert not lamp.later(report(by_time=True))["seen"]["by_code"]
    assert len(lamp.asked) == 2


def test_a_search_is_made_again_until_the_pages_it_found_answer_alone(app, lamp, web, monkeypatch):
    lamp.request, url = "Watch the price of the harbour lamp", f"{web.name('shop.example', '93.184.216.34')}/lamp"

    async def rows(self, query, most=6):
        return [{"title": "Harbour lamp", "url": url, "snippet": "A brass lamp."}]
    monkeypatch.setattr(search.WebSearch, "_search_rows", rows)
    task = lamp.made(call("web_search", query="harbour lamp price"), call("read_page", url=url), report(message=FIRST))
    # The page is looked at ahead of the next check, which needs no search; the one after asks no model.
    assert not task["seen"]["by_code"] and [one["args"]["url"] for one in task["seen"]["read"]] == [url]
    # The chat is started anew meanwhile, and the addresses given in it are gone.
    assert app.post("/api/chat/reset").status_code == 200
    assert lamp.later(report())["seen"]["by_code"]
    assert "Price: 2,199" in lamp.asked[-1]["messages"][-1]["content"]
    lamp.later()
    assert len(lamp.asked) == 4 and lamp.said == []


def test_a_folder_is_watched_by_what_a_listing_of_it_shows(app, clock, tmp_path):
    folder = tmp_path / "invoices"
    folder.mkdir()
    (folder / "october.pdf").write_bytes(b"%PDF-1.4 october")
    granted(app, folder)
    watching = Watching(app, clock, f"Tell me when a new invoice is in {folder}")
    listed = call("list_files", path=str(folder))
    task = watching.made(listed, report(saw="october.pdf", message="october.pdf is there now."))
    assert task["seen"]["by_code"] and [one["tool"] for one in task["seen"]["read"]] == ["list_files"]
    for _ in range(3):
        watching.later()
    assert len(watching.asked) == 2
    (folder / "november.pdf").write_bytes(b"%PDF-1.4 november")
    watching.later(report("holds", "october.pdf, november.pdf", "november.pdf has arrived."))
    # The folder was listed ahead of the model: one request.
    assert len(watching.asked) == 3 and "november.pdf" in watching.asked[-1]["messages"][-1]["content"]
    watching.later()
    assert watching.said == ["october.pdf is there now.", "november.pdf has arrived."]


def test_a_file_is_compared_as_it_was_read(app, clock, tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    log = granted(app, folder) / "build.log"
    log.write_text("Step 3 of 9\n", encoding="utf-8")
    watching = Watching(app, clock, f"Tell me when the build in {log} is finished")
    # The listing of other files beside it says nothing of this one.
    task = watching.made(call("list_files", path=str(folder), pattern="*.zip"), call("read_file", path=str(log)),
                         report(saw="step 3 of 9", message="Step 3 of 9 now."))
    assert task["seen"]["by_code"] and [one["tool"] for one in task["seen"]["read"]] == ["list_files", "read_file"]
    watching.later()
    log.write_text("Finished\n", encoding="utf-8")
    watching.later(report("holds", "finished", "The build is finished."))
    assert watching.said == ["Step 3 of 9 now.", "The build is finished."] and len(watching.asked) == 4


def test_a_check_one_of_whose_looks_gave_nothing_is_the_models_again(app, lamp, tmp_path):
    folder = tmp_path / "orders"
    folder.mkdir()
    # The page alone would say that nothing changed, whatever comes into the file.
    task = lamp.made(call("read_file", path=str(granted(app, folder) / "today.csv")), report(message=FIRST))
    assert not task["seen"]["by_code"] and [one["tool"] for one in task["seen"]["read"]] == ["read_page"]


def test_a_look_made_after_the_report_beside_it_is_answered_from_first(app, clock, tmp_path):
    folder = tmp_path / "invoices"
    folder.mkdir()
    watching = Watching(app, clock, "Tell me when an invoice is there")
    watching.made([report(saw="nothing", message="Nothing is there."), call("list_files", path=str(granted(app, folder)))],
                  report("holds", "october.pdf", "october.pdf is there."))
    assert watching.said == ["october.pdf is there."]


def test_a_check_files_away_what_lands_in_its_folder(app, clock, tmp_path, monkeypatch):
    monkeypatch.setattr(guards, "resolve", lambda *args, **kwargs: guards.LEAN)
    landing, invoices = tmp_path / "landing", tmp_path / "invoices"
    for folder in (landing, invoices):
        folder.mkdir()
        granted(app, folder)
    watching = Watching(app, clock, f"When an invoice lands in {landing}, move it to {invoices}")
    app.model.script(call("list_files", path=str(landing)), report(saw="nothing", message="Nothing is there yet."))
    app.post("/api/schedule", {"action": "create", "fields": {"title": "Invoices", "kind": "watch", "request": watching.request,
                                                              "condition": "an invoice is there", "rule": HALF_HOUR}})
    watching._checked(1)
    # As the person's yes on its card keeps it (Board.task_of).
    app.workspace.schedule.store.tasks[0].update(acts=["browser"], scope={
        "area": "commands", "site": str(landing), "act": f"move each new invoice into {invoices}"})
    (landing / "november.txt").write_text("Invoice 11, 40 EUR", encoding="utf-8")
    app.model.script(PASSES, purpose="reviewer")
    watching.later(call("read_file", path=str(landing / "november.txt")),
                   call("move_files", moves=[{"from": str(landing / "november.txt"), "to": str(invoices)}], folder=str(landing)),
                   report("holds", "november.txt", "november.txt was moved to invoices."))
    assert (invoices / "november.txt").exists() and not (landing / "november.txt").exists()
    assert watching.said[:2] == ["Nothing is there yet.", "november.txt was moved to invoices."]
    # Of what it read, the listing alone is looked at again. What it moved itself is a change too, for the model once.
    assert [one["tool"] for one in watching.task["seen"]["read"]] == ["list_files"]
    watching.later(report(saw="nothing"))
    watching.later()


def test_an_agent_that_only_reads_can_end_its_check_and_no_other_turn_is_offered_that():
    def offered(run: dict | None) -> set[str]:
        token = current_turn.set(SimpleNamespace(run=run))
        try:
            return {t["function"]["name"] for t in [*catalog.reads().tools, *catalog.offered(context.budget(128_000)).tools]}
        finally:
            current_turn.reset(token)
    check = {"kind": "watch", "acts": [], "scope": "", "words": ""}
    assert schedule_tool.CHECK in offered(check)
    assert schedule_tool.CHECK not in offered({**check, "kind": "task"}) | offered(None)


def test_a_check_is_sent_none_of_the_chats_before_it(app, turn, lamp, monkeypatch):
    # What a model that will not search is brought of their other chats with each message of theirs.
    async def past(self, conv, text):
        return "<past_chats>\nMarguerite wants the lamp.\n</past_chats>\n\n"
    monkeypatch.setattr(type(app.workspace.character.agent), "_past_block", past)
    assert "Marguerite" in json.dumps(turn("My sister is called Marguerite", say("Noted.")).asked(), ensure_ascii=False)
    lamp.made(report(message=FIRST))
    assert "Marguerite" not in json.dumps(lamp.asked, ensure_ascii=False)
    # Its words are in the chat as any others: what they say next may be about them.
    done = turn("Is that with delivery?", say("Yes."))
    assert FIRST in json.dumps(done.asked(), ensure_ascii=False)


# ---- without the page -------------------------------------------------------------------------------------------

LAMP = {"title": "Lamp", "kind": "watch", "request": "Watch the lamp", "condition": "below 1,999", "rule": HALF_HOUR}


@pytest.fixture
def board(tmp_path, clock) -> Board:
    """A board whose runs report `board.report` and say `board.says`; what they were given is in `board.runs`."""
    main = SimpleNamespace(id="main", conversation="main", history=[], masked=str)
    main.append = main.history.extend
    made = Board(SimpleNamespace(home=tmp_path, _runtime=lambda: tmp_path, config=lambda: {"UI_LANG": "en"}, closed=False,
                                 _chat_lock=asyncio.Lock(), _main=main, _save_chat=lambda chat: None,
                                 chat_entries=lambda items: [{"role": "assistant", "text": i["text"]} for i in items]))
    made.app = SimpleNamespace(state=SimpleNamespace(remarks=None))
    made.says, made.runs, made.report = "", [], {"result": "does_not_hold", "saw": "2,199", "read": [], "by_code": False}

    async def reply(conversation, parts, run):
        made.runs.append({**run, "text": parts[0]["text"]})
        return [*([{"type": "text", "text": made.says}] if made.says else []), {"type": "check", **made.report},
                {"type": "spent", "spent": {"m": {"calls": 1, "prompt_tokens": 9000, "completion_tokens": 200, "cost": 0.002,
                                                  "costed": 1}}}]
    made.ws.character = SimpleNamespace(reply=reply)
    return made


async def _run(board: Board, clock: Clock, seconds: float = 1800) -> None:
    clock.move(seconds)
    await board.run(board._due(clock.now), clock.now)


def code(monkeypatch, state: str) -> None:
    async def look(runtime, app_state, seen, now):
        return state, ["m"]
    monkeypatch.setattr(checks, "look", look)


async def test_the_first_check_is_due_at_once_and_says_how_things_stand(board, clock):
    task = board.make(LAMP, "settings", clock.now)
    assert board._due(clock.now) is task
    board.says = "2,199 now."
    await _run(board, clock, 0)
    assert board.runs[0]["answer"] and "its first check" in board.runs[0]["text"]
    await _run(board, clock)
    timed = board.runs[1]
    assert not timed["answer"] and "Tell them only when it holds" in timed["text"] and "2,199 now." in timed["last"]
    # One for a set time alone is asked then, and one that acts begins at the time its card gave.
    once = board.make({**LAMP, "rule": {"repeat": "once", "in": 5}}, "settings", clock.now)
    acts = board.keep({**board.task_of(LAMP, "settings", clock.now), "acts": ["browser"]}, clock.now)
    assert not once.get("now") and not acts.get("now")


async def test_another_condition_is_checked_anew(board, clock):
    task = board.make(LAMP, "settings", clock.now)
    await _run(board, clock, 0)
    assert task["seen"]["saw"] == "2,199"
    changed = board.change(task["id"], "update", {"condition": "below 1,500"}, clock.now)
    assert changed["seen"] == {} and changed["checks"] == 0 and changed["now"]
    board.change(task["id"], "update", {"title": "The lamp"}, clock.now)
    await _run(board, clock, 0)
    renamed = board.change(task["id"], "update", {"title": "Lamp again"}, clock.now)
    assert renamed["seen"]["saw"] == "2,199" and not renamed.get("now")


async def test_a_check_kept_by_an_earlier_version_keeps_what_it_told_and_does_not_begin_again(board, clock, tmp_path):
    (tmp_path / "desktop").mkdir()
    told = {"at": NOW - 86400, "due": NOW - 86400, "state": "done", "text": "It rains on Tuesday."}
    kept = {"id": "a", **LAMP, "active": True, "checks": 9, "next": NOW + 1800, "runs": [told, {**told, "state": "quiet", "text": ""}]}
    (tmp_path / "desktop" / sd.FILE).write_text(json.dumps({"tasks": [kept]}), encoding="utf-8")
    await _run(board, clock)
    (run,) = board.runs
    assert not run["answer"] and "They were last told on Sun 6 Dec 10:00: It rains on Tuesday." in run["last"]


async def test_code_looks_first_and_no_spending_limit_stops_it(board, clock, monkeypatch):
    task = board.make(LAMP, "settings", clock.now)
    await _run(board, clock, 0)
    task["seen"]["by_code"] = True
    monkeypatch.setattr(spend, "limit_state", lambda *args: {"state": "reached"})
    code(monkeypatch, checks.SAME)
    async with board.ws._chat_lock:
        # A reply under way does not hold it up either.
        await asyncio.wait_for(_run(board, clock), 5)
    assert task["runs"][-1]["state"] == "same" and board.ws._main.history == []
    code(monkeypatch, checks.ASK)
    await _run(board, clock)
    assert task["runs"][-1]["state"] == "stopped" and len(board.runs) == 1


async def test_a_page_gone_for_good_is_the_models_once_a_week(board, clock, monkeypatch):
    task = board.make(LAMP, "settings", clock.now)
    await _run(board, clock, 0)
    task["seen"].update(by_code=True, read=[{"mark": "a"}])

    async def gone(*args):
        return None
    monkeypatch.setattr(checks, "_now", gone)
    board.report = {"result": "cannot_tell", "saw": "", "read": [], "by_code": False}
    for _ in range(4 * 9):
        await _run(board, clock, 6 * 3600)
    # Its first check, the second time the page was gone, and a week later.
    assert len(board.runs) == 3 and task["seen"]["saw"] == "2,199"
    assert len(board.ws._main.history) == 1


async def test_a_check_that_fails_at_each_of_its_times_says_so_once_a_day(board, clock):
    async def offline(conversation, parts, run):
        return [{"type": "text", "text": "", "reason": "excuse", "failure": {"kind": "unreached"}}]
    online, board.ws.character = board.ws.character, SimpleNamespace(reply=offline)
    task = board.make(LAMP, "settings", clock.now)
    for lines in (1, 2):
        # From midnight to ten in the morning.
        clock.move(14 * 3600)
        for _ in range(20):
            await _run(board, clock)
        assert len(board.ws._main.history) == lines and "The model didn't respond." in board.ws._main.history[-1]["text"]
    assert task["runs"][-1]["state"] == "failed"
    # A press is answered whatever was said that day, at its second try too.
    task["checks"] = 1
    board.run_now(task["id"])
    await _run(board, clock, 0)
    board.ws.character, board.says = online, "2,199 now."
    await _run(board, clock, sd.RETRY_S)
    assert board.runs[-1]["answer"] and [m["text"] for m in board.ws._main.history[lines:]] == ["2,199 now."]


async def test_a_check_undone_while_it_is_made_says_nothing(board, clock):
    task = board.make(LAMP, "settings", clock.now)
    board._changing(task["id"], None)

    async def undone(conversation, parts, run):
        board.take_back(task["id"])
        return [{"type": "text", "text": FIRST}, {"type": "check", **board.report}]
    board.ws.character = SimpleNamespace(reply=undone)
    await _run(board, clock, 0)
    assert board._store().tasks == [] and board.ws._main.history == [] and board._due(clock.now + 86400) is None


async def test_what_a_check_told_just_before_the_app_closed_is_not_told_as_new(board, clock):
    board.make(LAMP, "settings", clock.now)
    board.says, keep = FIRST, board.store.save

    def closing() -> None:
        if board.ws._main.history:
            raise RuntimeError("the app closed")
        keep()
    board.store.save = closing
    with pytest.raises(RuntimeError):
        await _run(board, clock, 0)
    second = Board(board.ws)
    second.app = board.app
    assert second.recover(clock.now) == [] and second._due(clock.now) is None
    await _run(second, clock)
    assert not board.runs[-1]["answer"] and FIRST in board.runs[-1]["last"]


async def test_a_place_that_cannot_be_looked_at_holds_up_no_news_from_another(monkeypatch):
    found = {}

    async def now(runtime, state, one):
        return found[one["mark"]]
    monkeypatch.setattr(checks, "_now", now)
    seen = {"by_code": True, "asked": NOW, "read": [{"mark": "a"}, {"mark": "b"}]}
    found.update(a=None, b="b")
    assert (await checks.look(None, None, seen, NOW))[0] == checks.UNREAD
    found.update(b="c")
    assert await checks.look(None, None, seen, NOW) == (checks.ASK, [None, "c"])


async def test_a_check_code_can_make_is_the_models_again_after_a_week(board, clock):
    seen = {"by_code": True, "asked": NOW, "read": []}
    assert await checks.look(None, None, seen, NOW + checks.ASK_AGAIN_S - 1) == (checks.SAME, [])
    assert await checks.look(None, None, seen, NOW + checks.ASK_AGAIN_S) == (checks.ASK, None)


async def test_under_strict_protection_the_days_runs_count_the_checks_that_asked_the_model(board, clock, monkeypatch):
    monkeypatch.setattr(sd, "RUNS_KEPT", 200)
    # Three checks every half hour are made; before, the second was refused as past 48 a day.
    for n in range(3):
        board.make({**LAMP, "title": f"Lamp {n}"}, "settings", clock.now)
    board.make({"title": "Digest", "kind": "task", "request": "Sum up", "rule": {"repeat": "daily", "time": "23:30"}}, "settings", clock.now)
    for _ in range(60):
        await _run(board, clock, 600)
    stopped = [run for task in board._store().tasks for run in task["runs"] if run["state"] == "stopped"]
    # The task's own run keeps its place in the day's 48.
    assert len(board.runs) == 47 and len(stopped) == 13
    assert [m["text"] for m in board.ws._main.history] == [i18n.t("panels.schedule.lines.dayLimit", "en", n=48)]
    clock.move(86400)
    await board.run(board._due(clock.now), clock.now)
    assert len(board.runs) == 48


def test_a_check_is_made_with_no_question_about_its_rhythm(board, clock, monkeypatch):
    assert board._limits().ask_above == 2
    tz = board.zone(clock.now)[1]
    assert not board._asks(board.task_of(LAMP, "chat", clock.now), clock.now, tz)
    often = {"title": "Digest", "kind": "task", "request": "Sum up", "rule": {"repeat": "every", "minutes": 60}}
    assert board._asks(board.task_of(often, "chat", clock.now), clock.now, tz)


async def test_a_row_says_the_last_result_and_the_months_use_and_a_new_task_its_likely_use(board, clock):
    task = board.make(LAMP, "settings", clock.now)
    await _run(board, clock, 0)
    board._note(task, "listed", clock.now)
    row = board.notes.pop()
    assert (row["last"], row["used"]) == ("Last result (Mon, Dec 7, 10:00): 2,199", "Used this month: $0.0020")
    # What it saw is a page's words: the model's own list says only whether it held.
    listed = (await board.tool({"tool": "schedule_list"}, clock.now))["say"]
    assert "last checked Mon 7 Dec 10:00: it did not hold" in listed and "2,199" not in listed
    # Of the next one, by what the runs of its kind took: 1,440 checks in 30 days.
    board.notes.clear()
    board._note(board.make({**LAMP, "title": "Chair"}, "settings", clock.now), "made", clock.now)
    assert board.notes[-1]["likely"] == "Estimated use: up to about $2.88 a month. Checks that find no change use none"
    question = board._question(task, clock.now)
    # Behind the question's fold.
    assert question["en"]["lines"][-1] == "Estimated use: up to about $2.88 a month" and "$2.88" not in question["en"]["title"] + question["en"]["about"]
    assert question["zh"]["lines"][-1] == "预计用量：每月最多约 US$2.88"
    # Another month begins at nothing; a time alone in the row says no use.
    clock.move(40 * 86400)
    board._note(task, "listed", clock.now)
    assert board.notes[-1]["used"] == ""


def test_before_any_run_the_likely_use_is_the_characters_own_reckoning(app):
    task = app.workspace.schedule.task_of(LAMP, "settings", sd.life.clock())
    tokens, cost = app.workspace.schedule._each(task)
    # The tools and the prompt of a run twice, with a page: the scripted model has no price.
    assert 8000 < tokens < 40000 and cost is None
    monthly = app.workspace.schedule.task_of({**LAMP, "kind": "task", "rule": {"repeat": "monthly", "day": 1, "time": "08:00"}},
                                             "settings", sd.life.clock())
    said = app.workspace.schedule._likely(monthly, sd.life.clock(), app.workspace.schedule.zone(sd.life.clock())[1])
    assert "tokens a month" in said("en") and "tokens" in said("zh")


def test_the_lean_set_says_the_same_of_a_check_with_no_number_of_runs(board, clock, monkeypatch):
    monkeypatch.setattr(acting, "guardrails", lambda workspace: {"set": guards.LEAN})
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": "Watch the lamp", "at": NOW, "chat": "c1", "seq": 1}])
    told = asyncio.run(board.tool({"tool": "schedule_create", "args": {**LAMP, "when": ""}, "conversation": "c1"}, NOW))["say"]
    assert "Its first check comes right after this reply" in told and "model runs a day" not in told
