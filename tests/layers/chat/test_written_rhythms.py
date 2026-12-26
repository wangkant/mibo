"""A time as a model writes it comes to what the person asked for: a day with no clock time is not midnight, "every
second week" starts with the next such day and not one already past, "for seven days" comes seven times, "until the 31st"
holds that day, and weekdays counted from 1 are not taken for others. A rule no words are kept for is said by its next
times, never as code."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from harness.clock import Clock

from mibo.engine import schedule as sd
from mibo.text.chatlangs import CODES

NEW_YORK = ZoneInfo("America/New_York")
# Wednesday 23 December 2026, 10:00 in New York.
NOW = datetime(2026, 12, 23, 10, 0, tzinfo=NEW_YORK).timestamp()


@pytest.fixture(autouse=True)
def _wednesday(monkeypatch):
    Clock(monkeypatch, NOW)


def _kept(raw: dict, tz=NEW_YORK) -> dict:
    rule = sd.clean_rule(raw, NOW, tz)
    assert rule is not None, raw
    # Read again from the store at the next start, it is the same rule.
    assert sd.clean_rule(rule, NOW + 86400 * 40, tz) == rule
    return rule


def _comes(raw: dict, most: int = 4, tz=NEW_YORK) -> list[str]:
    rule, at, times = _kept(raw, tz), NOW, []
    while len(times) < most and (at := sd.next_after(rule, at, tz)) is not None:
        times.append(sd.when_en(at, tz))
    return times


def _written(text: str, **more) -> dict:
    return {"repeat": "rrule", "rrule": text, "time": "08:00", **more}


@pytest.mark.parametrize(("raw", "at"), [
    ({"at": "2026-12-24"}, "Thu 24 Dec 09:00"),
    ({"at": "2026-12-24", "time": "15:00"}, "Thu 24 Dec 15:00"),
    ({"at": "2026-12-24 07:30", "time": "15:00"}, "Thu 24 Dec 07:30"),
    # A clock time alone is the next one.
    ({"time": "15:00"}, "Wed 23 Dec 15:00"),
    ({"time": "08:00"}, "Thu 24 Dec 08:00"),
])
def test_a_day_without_a_clock_time_is_never_midnight(raw, at):
    assert _comes({"repeat": "once", **raw}) == [at]


@pytest.mark.parametrize(("text", "times"), [
    # Made on a Wednesday at 10: this week's Monday is over, and so is 08:00 today.
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO", ["Mon 28 Dec 08:00", "Mon 11 Jan 2027 08:00"]),
    ("FREQ=MONTHLY;INTERVAL=3;BYMONTHDAY=1", ["Fri 1 Jan 2027 08:00", "Thu 1 Apr 2027 08:00"]),
    ("FREQ=DAILY;INTERVAL=2", ["Thu 24 Dec 08:00", "Sat 26 Dec 08:00"]),
    # A first day they named holds, whichever way it is written.
    ("DTSTART:20270104T080000\nRRULE:FREQ=WEEKLY;INTERVAL=2", ["Mon 4 Jan 2027 08:00", "Mon 18 Jan 2027 08:00"]),
    ("DTSTART;TZID=America/New_York:20270104\nRRULE:FREQ=DAILY", ["Mon 4 Jan 2027 08:00", "Tue 5 Jan 2027 08:00"]),
    ("DTSTART:20270104T130000Z\nRRULE:FREQ=DAILY", ["Mon 4 Jan 2027 08:00", "Tue 5 Jan 2027 08:00"]),
    # One already past keeps its weeks.
    ("DTSTART:20261221T080000\nRRULE:FREQ=WEEKLY;INTERVAL=2", ["Mon 4 Jan 2027 08:00", "Mon 18 Jan 2027 08:00"]),
    # Hours keep the steps their time sets.
    ("FREQ=HOURLY;INTERVAL=4", ["Wed 23 Dec 12:00", "Wed 23 Dec 16:00"]),
    ("FREQ=DAILY;BYHOUR=8,20", ["Wed 23 Dec 20:00", "Thu 24 Dec 08:00"]),
])
def test_a_written_rule_counts_from_its_first_time_to_come(text, times):
    assert _comes(_written(text), 2) == times


@pytest.mark.parametrize(("text", "last", "many"), [
    ("FREQ=DAILY;COUNT=7", "Wed 30 Dec 08:00", 7),
    ("FREQ=DAILY;BYHOUR=8,20;COUNT=6", "Sat 26 Dec 08:00", 6),
    *((f"FREQ=DAILY;UNTIL={end}", "Thu 31 Dec 08:00", 8)
      for end in ("20261231", "20261231T000000", "20261231T235959", "20261231T235959Z", "20270101T045959Z")),
    ("FREQ=DAILY;UNTIL=20261231T070000", "Wed 30 Dec 08:00", 7),
])
def test_a_rhythm_that_ends_comes_as_often_as_was_asked_and_through_its_last_day(text, last, many):
    times = _comes(_written(text), 20)
    assert (len(times), times[-1]) == (many, last)


@pytest.mark.parametrize("raw", [
    {"repeat": "weekly", "days": [1, 2, 3, 4, 5, 6, 7], "time": "08:00"},
    {"repeat": "weekly", "days": [6, 7], "time": "08:00"},
    {"repeat": "once"},
    _written("FREQ=NEVER"),
    _written(""),
    # No next time would ever be found, however long it is looked for.
    _written("FREQ=DAILY;INTERVAL=0"),
    _written("FREQ=HOURLY;BYMONTH=2;BYMONTHDAY=30"),
    _written("FREQ=MINUTELY;INTERVAL=30;BYSETPOS=5"),
])
def test_what_cannot_be_read_is_refused_and_not_kept_as_something_else(raw):
    assert sd.clean_rule(raw, NOW, NEW_YORK) is None


def test_a_rhythm_within_the_day_is_walked_once_to_count_its_runs(monkeypatch):
    # Every half hour of the working day, kept for a year: each walk goes from its first time on.
    rule = _kept(_written("FREQ=MINUTELY;INTERVAL=30;BYHOUR=9,10,11,12,13,14,15,16,17", time="09:00"))
    walks, rule_of = [], sd._rule_of
    monkeypatch.setattr(sd, "_rule_of", lambda *args: walks.append(args) or rule_of(*args))
    assert sd.per_day(rule, NOW + 365 * 86400, NEW_YORK) == 18 and len(walks) == 1


def test_the_times_counted_are_the_times_that_come_over_a_change_of_the_clocks():
    # 02:00 and 02:30 fall on 03:00 and 03:30 on 14 March 2027, which that day has once.
    rule = _kept(_written("FREQ=MINUTELY;INTERVAL=30;BYHOUR=1,2,3,4", time="01:00"))
    at = datetime(2027, 3, 13, 12, tzinfo=NEW_YORK).timestamp()
    counted, come = sd._sample(rule, at, NEW_YORK, days=2), []
    while len(come) < len(counted):
        come.append(at := sd.next_after(rule, at, NEW_YORK))
    assert counted == come and len(counted) == 14


def test_the_29th_of_february_is_a_day_that_comes():
    rule = _kept(_written("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29"))
    assert sd.problem(rule, NOW, NEW_YORK) == "" and _comes(rule, 1) == ["Tue 29 Feb 2028 08:00"]
    never = _kept(_written("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30"))
    assert sd.problem(never, NOW, NEW_YORK) == "none"


@pytest.mark.parametrize(("text", "said"), [
    ("FREQ=DAILY;BYHOUR=8,20", "Daily 08:00, 20:00"),
    ("BYDAY=MO,TU,WE,TH,FR;FREQ=HOURLY;BYHOUR=9,13,17;BYMINUTE=30", "Weekdays 09:30, 13:30, 17:30"),
    ("FREQ=WEEKLY;BYDAY=FR;INTERVAL=2", "Every 2 weeks on Fri 08:00"),
    ("FREQ=WEEKLY;BYDAY=SA,SU", "Sat, Sun 08:00"),
    ("FREQ=DAILY;COUNT=7", "Daily 08:00, 7 times in total"),
    ("FREQ=DAILY;UNTIL=20261231", "Daily 08:00, until Dec 31"),
    ("FREQ=WEEKLY;BYDAY=MO;UNTIL=20270201T235959Z", "Mon 08:00, until Feb 1, 2027"),
    ("FREQ=MONTHLY;BYMONTHDAY=-1", "Last day of each month 08:00"),
    ("FREQ=MONTHLY;BYMONTHDAY=15", "Monthly on day 15 08:00"),
    ("FREQ=YEARLY;BYMONTH=5;BYMONTHDAY=20", "Every year on May 20 08:00"),
    ("FREQ=HOURLY;INTERVAL=2", "Every 2 hours"),
    ("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR,SA,SU", "Daily 08:00"),
    ("FREQ=YEARLY;BYMONTHDAY=1", "Monthly on day 1 08:00"),
    # More often, or less, than its first parts say alone.
    ("FREQ=HOURLY;BYMINUTE=0,30", "Custom schedule: Wed, Dec 23, 10:30; Wed, Dec 23, 11:00; Wed, Dec 23, 11:30 …"),
    ("FREQ=MONTHLY;BYMONTHDAY=15;BYHOUR=8,20;BYSETPOS=2", "Custom schedule: Fri, Jan 15, 2027, 20:00; "
                                                           "Mon, Feb 15, 2027, 20:00; Mon, Mar 15, 2027, 20:00 …"),
    # Not in every month, or every year: said by the days it comes on.
    ("FREQ=MONTHLY;BYMONTHDAY=31", "Custom schedule: Thu, Dec 31, 08:00; Sun, Jan 31, 2027, 08:00; "
                                   "Wed, Mar 31, 2027, 08:00 …"),
    ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29;COUNT=1", "Custom schedule: Tue, Feb 29, 2028, 08:00"),
    ("FREQ=YEARLY;BYMONTH=12;BYMONTHDAY=31", "Every year on Dec 31 08:00"),
    ("FREQ=MONTHLY;BYDAY=-1FR", "Custom schedule: Fri, Dec 25, 08:00; Fri, Jan 29, 2027, 08:00; "
                                "Fri, Feb 26, 2027, 08:00 …"),
    ("FREQ=MONTHLY;BYDAY=1MO;COUNT=2", "Custom schedule: Mon, Jan 4, 2027, 08:00; Mon, Feb 1, 2027, 08:00"),
    ("FREQ=DAILY\nEXDATE:20261225T080000", "Custom schedule: Thu, Dec 24, 08:00; Sat, Dec 26, 08:00; "
                                           "Sun, Dec 27, 08:00 …"),
])
def test_a_written_rule_is_said_in_words_in_every_language_and_never_as_code(text, said):
    rule = _kept(_written(text))
    assert sd.describe(rule, NEW_YORK, "en") == said
    for code in CODES:
        shown = sd.describe(rule, NEW_YORK, code)
        assert not any(mark in shown for mark in ("FREQ", "BY", "COUNT", "UNTIL", "=", "{", "panels.")), (code, shown)


def test_the_model_reads_when_a_written_rule_ends():
    assert sd.describe_en(_kept(_written("FREQ=DAILY;UNTIL=20261231")), NEW_YORK) == "Daily 08:00 until Thu 31 Dec 23:59"
    assert sd.describe_en(_kept(_written("FREQ=DAILY;COUNT=7")), NEW_YORK) == "Daily 08:00, 7 times in all"
    assert sd.describe_en(_kept(_written("FREQ=MONTHLY;BYDAY=1MO")), NEW_YORK) == "Custom 08:00 (FREQ=MONTHLY;BYDAY=1MO)"


@pytest.mark.parametrize(("zone", "start", "times"), [
    # 02:30 is skipped on 14 March 2027 in New York and comes twice on 7 November; Lord Howe moves by half an hour.
    ("America/New_York", (2027, 3, 13, 12), ["Sun 14 Mar 2027 03:30", "Mon 15 Mar 2027 02:30"]),
    ("America/New_York", (2027, 11, 6, 12), ["Sun 7 Nov 2027 02:30", "Mon 8 Nov 2027 02:30"]),
    ("Australia/Lord_Howe", (2027, 10, 2, 12), ["Sun 3 Oct 2027 02:30", "Mon 4 Oct 2027 02:30"]),
    ("Asia/Kathmandu", (2027, 3, 13, 12), ["Sun 14 Mar 2027 02:30", "Mon 15 Mar 2027 02:30"]),
])
def test_a_written_rule_keeps_its_wall_time_over_a_change_of_the_clocks(zone, start, times):
    tz = ZoneInfo(zone)
    made = datetime(*start, tzinfo=tz).timestamp()
    rule, at, found = sd.clean_rule(_written("FREQ=DAILY", time="02:30"), made, tz), made, []
    for _ in times:
        at = sd.next_after(rule, at, tz)
        found.append(sd.when_en(at, tz))
    assert found == times
