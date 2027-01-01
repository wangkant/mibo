"""The model-use tally the runtime panel shows (usage.UsageBook): each answered request counted under its model,
day and purpose, written at most once a minute off the thread that asked, and a reply through the page
counted as one."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
from harness.model import say

from mibo.feed import profile, taste
from mibo.model import abilities, spend, turns, usage
from mibo.model.llm import UsageTally
from mibo.store import appfiles, storage

NOW = 1_700_000_000.0


def test_each_answer_is_counted_under_its_model_day_and_purpose(tmp_path) -> None:
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    # Cached tokens come in DeepSeek's spelling or the OpenAI-style one.
    book.add("primary", {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.002,
                         "prompt_tokens_details": {"cached_tokens": 60}}, NOW, "reply")
    book.add("primary", {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.002,
                         "prompt_cache_hit_tokens": 60}, NOW, "reply")
    # An answer without usage is a call with no tokens; a purpose not on the list is "other".
    book.add("fallback", None, NOW, "made-up")
    book.add("fallback", {}, NOW - 2 * 86400, "gate")
    today = book.days[usage.day_of(NOW)]
    assert today["primary"] == {"calls": 2, "prompt_tokens": 200, "completion_tokens": 40, "cached_tokens": 120,
                                "cache_write_tokens": 0, "cost": 0.004, "costed": 2, "purposes": {"reply": 2},
                                "in_by": {"reply": 200}, "out_by": {"reply": 40}}
    assert today["fallback"] == {"calls": 1, "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0,
                                 "cache_write_tokens": 0, "purposes": {"other": 1}, "in_by": {"other": 0}, "out_by": {"other": 0}}
    shown = usage.summary(book.days, NOW)
    assert (shown["today"]["calls"], shown["today"]["tokens"]) == (3, 240)
    assert abs(shown["today"]["cost"] - 0.004) < 1e-9 and shown["week"]["calls"] == 4
    assert shown["todayPurposes"] == {"reply": 2, "other": 1}
    assert [(m["model"], m["calls"]) for m in shown["models"]] == [("fallback", 2), ("primary", 2)]


def test_cache_writes_and_reads_in_each_spelling_are_counted_and_priced_at_their_own_rates(tmp_path) -> None:
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    # OpenRouter's spelling, then Anthropic's as a relay in front of Claude passes it on.
    book.add("claude", {"prompt_tokens": 1_000_000, "completion_tokens": 0,
                        "prompt_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 600_000}}, NOW, "reply")
    book.add("claude", {"prompt_tokens": 1_000_000, "completion_tokens": 0, "cache_read_input_tokens": 600_000,
                        "cache_creation_input_tokens": 100_000}, NOW, "reply")
    book.flush(NOW)
    row = book.days[usage.day_of(NOW)]["claude"]
    assert (row["cached_tokens"], row["cache_write_tokens"]) == (600_000, 700_000)
    # Claude Opus 4.7's list price per million: input 5, output 25, cache read 0.5, cache write 6.25.
    spend.keep_prices(tmp_path, {"claude": (5e-6, 25e-6, 0.5e-6, 6.25e-6)}, {"claude"})
    assert spend.month_view(tmp_path, now=NOW)["month"]["cost"] == pytest.approx(
        0.7 * 5 + 0.6 * 0.5 + 0.7 * 6.25)
    # A price kept before cache writes were priced counts them as input.
    spend.keep_prices(tmp_path, {"claude": (5e-6, 25e-6, 0.5e-6)}, {"claude"})
    assert spend.month_view(tmp_path, now=NOW)["month"]["cost"] == pytest.approx(1.4 * 5 + 0.6 * 0.5)


def test_the_tally_is_written_at_most_once_a_minute_and_keeps_a_month_of_days(tmp_path) -> None:
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    book.add("m", {"prompt_tokens": 5}, 1000.0)
    assert book.due(1000.0) == 0, "the first count may be written at once"
    book.flush(1000.0)
    book.add("m", {"prompt_tokens": 5}, 1010.0)
    assert book.due(1010.0) == 50.0, "a later one waits for the rest of the minute"
    book.flush(1060.0)
    again = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    assert again.days[usage.day_of(1000.0)]["m"]["calls"] == 2, "a restart goes on from the file"
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    assert usage.load(tmp_path / "broken.json") == {}, "a damaged file reads as empty"
    long = usage.UsageBook(tmp_path / "long.json")
    for day in range(usage.KEEP_DAYS + 4):
        long.add("m", {}, 1_000_000.0 + 86400 * day)
    long.flush(5_000_000.0)
    kept = usage.load(tmp_path / "long.json")
    assert len(kept) == usage.KEEP_DAYS and usage.day_of(1_000_000.0 + 86400 * (usage.KEEP_DAYS + 3)) in kept


def test_a_monthly_limit_counts_every_day_of_the_month(tmp_path) -> None:
    # A thousand tokens on each day of December, the tally written each day.
    spend.set_limit(tmp_path, {"kind": "tokens", "value": 20_000})
    book, states = usage.UsageBook(tmp_path / usage.USAGE_FILE), {}
    for day in range(1, 32):
        noon = datetime(2026, 12, day, 12).timestamp()
        book.add("m", {"prompt_tokens": 1000}, noon, "reply")
        book.flush(noon)
        assert spend.month_view(tmp_path, {}, noon)["month"]["tokens"] == 1000 * day
        states[day] = spend.limit_state(tmp_path, now=noon)["state"]
    assert (states[15], states[16], states[19], states[20], states[31]) == ("ok", "near", "near", "reached", "reached")


def test_a_money_limit_counts_what_is_known_when_one_model_has_no_price(tmp_path) -> None:
    spend.set_limit(tmp_path, {"kind": "cost", "value": 10})
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    for name in ("priced", "unlisted"):
        book.add(name, {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}, NOW, "reply")
    book.flush(NOW)
    spend.keep_prices(tmp_path, {"priced": (4e-6, 5e-6, None)}, {"priced"})
    month = spend.month_view(tmp_path, now=NOW)["month"]
    assert month["cost"] is None and month["known"] == 9.0
    state = spend.limit_state(tmp_path, now=NOW)
    assert (state["state"], state["used"]) == ("near", 9.0)


def test_the_months_cost_stays_known_after_a_change_of_service(tmp_path) -> None:
    now = time.time()
    book = usage.UsageBook(tmp_path / "runtime" / usage.PAGE_USAGE_FILE)
    book.add("deepseek-flash", {"prompt_tokens": 1_000_000, "completion_tokens": 0}, now, "reply")
    book.flush(now)

    def cost(base: str) -> float | None:
        return spend._spent(tmp_path, {"LLM_BASE_URL": base})[0]["month"]["cost"]
    assert cost("https://api.deepseek.com") == 0.15
    assert cost("https://api.openai.com/v1") == 0.15


def test_a_file_another_program_holds_is_never_written_over(tmp_path, monkeypatch) -> None:
    # The ranking is fitted a little after a like, and reads the file: what was read once is known while it is held.
    monkeypatch.setattr(taste, "fit", lambda runtime, soon=False: None)
    spend.set_limit(tmp_path, {"kind": "tokens", "value": 1000})
    abilities.add_recent(tmp_path, "https://api.here.example/v1", "one")
    profile.like(tmp_path, "tide pools", NOW)
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    book.add("m", {"prompt_tokens": 5}, NOW)
    book.flush(NOW)
    before = {path.name: path.read_bytes() for path in tmp_path.glob("*.json")}
    assert len(before) >= 4

    def held(path, encoding="utf-8"):
        raise PermissionError(13, "in use", str(path))
    for module in (appfiles, storage):
        monkeypatch.setattr(module, "read_text_waiting", held)
    for write in (lambda: spend.set_limit(tmp_path, None), lambda: profile.like(tmp_path, "kites", NOW),
                  lambda: abilities.add_recent(tmp_path, "https://api.here.example/v1", "two")):
        with pytest.raises(PermissionError):
            write()
    # The call itself goes on, and is counted once the file can be read; a scheduled run keeps its own count.
    tally = UsageTally(tmp_path / usage.USAGE_FILE)
    turn = turns.Turn(run={})
    token = turns.current_turn.set(turn)
    tally("m", {"usage": {"prompt_tokens": 5}})
    turns.current_turn.reset(token)
    assert turn.run["spent"]["m"]["prompt_tokens"] == 5
    # A reply reads how they asked to be treated, and is not lost for it.
    assert profile.manner_lines(tmp_path) == []
    tally.book.flush(NOW)
    assert {path.name: path.read_bytes() for path in tmp_path.glob("*.json")} == before
    monkeypatch.undo()
    tally.book.flush(NOW)
    assert sum(models["m"]["calls"] for models in usage.load(tmp_path / usage.USAGE_FILE).values()) == 2


def test_a_tally_walks_left_is_still_counted_under_other(tmp_path) -> None:
    # Walks counted their calls as "roam"; the tally from before they were removed stays as it was on disk.
    row = {"calls": 3, "prompt_tokens": 900, "completion_tokens": 100, "purposes": {"roam": 2, "reply": 1},
           "in_by": {"roam": 600, "reply": 300}, "out_by": {"roam": 60, "reply": 40}}
    (tmp_path / usage.USAGE_FILE).write_text(json.dumps({"days": {usage.day_of(NOW): {"m": row}}}), encoding="utf-8")
    assert usage.summary(usage.load(tmp_path / usage.USAGE_FILE), NOW)["todayPurposes"] == {"other": 2, "reply": 1}
    today = spend.month_view(tmp_path, {}, NOW)["today"]
    assert today["tokens"] == 1000
    assert {group["group"]: group["tokens"] for group in today["by"]} == {"chat": 340, "other": 660}


def test_a_write_soon_happens_off_the_thread_that_asked(tmp_path, monkeypatch) -> None:
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    writers: list[threading.Thread] = []
    release = threading.Event()
    real = storage.atomic_write_text

    def held(path, text, **kwargs):
        writers.append(threading.current_thread())
        # A slow disk: the write waits until the test lets it go.
        release.wait(5)
        real(path, text, **kwargs)

    monkeypatch.setattr(storage, "atomic_write_text", held)
    book.add("m", {"prompt_tokens": 7}, NOW)
    # Returns while the write is still held: the turn that asked does not wait on the disk.
    book.flush_soon(NOW)
    assert not (tmp_path / usage.USAGE_FILE).exists()
    release.set()
    book.flush(NOW)
    assert writers and writers[0] is not threading.current_thread()
    assert usage.load(tmp_path / usage.USAGE_FILE)[usage.day_of(NOW)]["m"]["prompt_tokens"] == 7


def test_a_flush_waits_for_the_write_in_flight_and_ends_newest(tmp_path, monkeypatch) -> None:
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    started, release, landed = threading.Event(), threading.Event(), threading.Semaphore(0)
    real = storage.atomic_write_text

    def held(path, text, **kwargs):
        # The first write is held on a slow disk until the test lets it go.
        if not started.is_set():
            started.set()
            release.wait(5)
        real(path, text, **kwargs)
        landed.release()

    monkeypatch.setattr(storage, "atomic_write_text", held)
    book.add("m", {"prompt_tokens": 1}, 1000.0)
    book.flush_soon(1000.0)
    assert started.wait(5)
    book.add("m", {"prompt_tokens": 1}, 1001.0)
    # The held write is let go a moment after the flush has begun.
    threading.Timer(0.05, release.set).start()
    book.flush(1001.0)
    assert landed.acquire(timeout=5) and landed.acquire(timeout=5), "both writes landed"
    assert usage.load(tmp_path / usage.USAGE_FILE)[usage.day_of(1000.0)]["m"]["calls"] == 2


def test_a_reply_through_the_page_is_counted_under_reply(app) -> None:
    app.model.script(say("hello"))
    assert app.post("/api/chat", {"text": "hi"}).status_code == 200
    replies = len(app.model.asked("reply"))
    # Closing the app writes the tally out, as the window's close does.
    app.close()
    shown = usage.read_summary(Path(os.environ["AGENT_HOME"]) / "runtime" / usage.USAGE_FILE, time.time())
    assert shown["todayPurposes"].get("reply") == replies >= 1
    assert shown["today"]["tokens"] >= 15 * replies
