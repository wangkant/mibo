"""Scheduled tasks (a reminder, a piece of work, a watched condition): rhythms, next times, their words, the store.
A one-time task keeps its instant; a repeating one keeps its wall time in the person's zone (dateutil rrule, zoneinfo).
A wall time skipped in spring falls an hour later; one that comes twice in autumn happens once, at the first."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
import uuid
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from dateutil import rrule as du

from mibo.feed import life
from mibo.store.appfiles import read_json
from mibo.store.storage import atomic_write_text, read_text_waiting
from mibo.text import i18n

FILE = "schedule.json"
KINDS = ("remind", "task", "watch")
# The one kind of act a task may be allowed when it is made: working in their browser. Sending,
# posting and buying there still wait for the person's yes.
ACTS = ("browser",)
# Ceilings, and why. Switched on at once: 20 (Gemini keeps 10, ChatGPT 3 to 15, Grok Bot 50; more than
# 20 is more than anyone reads). Kept in all: 50. The shortest rhythm of a task or watch: 30 minutes,
# since each run costs a model turn and a check every 30 minutes is already 48 a day. Model runs a day
# across all tasks: 48, the same day's worth, a check counting only when it asked the model (panels/checks.py). A
# reminder runs no model: it comes as often as every minute, the scheduler's step [own choice], and counts
# against neither.
ACTIVE_MAX = 20
STORED_MAX = 50
# [own choice] One-time tasks that ran stay for a while, to be set again by a new time; the oldest past this many go,
# and none of them counts as kept.
FINISHED_KEPT = 10
FLOOR_MIN = 30
REMIND_FLOOR_MIN = 1
DAY_RUNS_MAX = 48
# More model runs a day than this, or any allowed act: the task is offered on a card first.
ASK_ABOVE = 2
RETRY_S = 15 * 60
# Later than this after its time, a run says when it was due.
LATE_S = 120
RUNS_KEPT = 20
TITLE_MAX = 40
REQUEST_MAX = 600
REPEATS = ("once", "daily", "weekdays", "weekly", "monthly", "every", "rrule")


def _epoch(wall: datetime, tz: tzinfo) -> float:
    # fold 0: a time that comes twice is the first; a skipped one is read with the offset before the
    # change, which puts it an hour later.
    return wall.replace(tzinfo=tz, fold=0).timestamp()


def _wall(at: float, tz: tzinfo) -> datetime:
    return datetime.fromtimestamp(at, tz).replace(tzinfo=None)


# ---- rhythms -------------------------------------------------------------------

def _hm(text: str) -> tuple[int, int]:
    h, m = str(text or "09:00").split(":")
    return int(h), int(m)


def _rule_of(rule: dict, around: datetime):
    """The dateutil rule of a wall-time rhythm, started a day before `around`."""
    h, m = _hm(rule.get("time"))
    start = (around - timedelta(days=1)).replace(hour=h, minute=m, second=0, microsecond=0)
    base = {"dtstart": start, "byhour": h, "byminute": m, "bysecond": 0}
    repeat = rule["repeat"]
    if repeat == "daily":
        return du.rrule(du.DAILY, **base)
    if repeat == "weekdays":
        return du.rrule(du.WEEKLY, byweekday=(0, 1, 2, 3, 4), **base)
    if repeat == "weekly":
        return du.rrule(du.WEEKLY, byweekday=tuple(rule["days"]), **base)
    if repeat == "monthly":
        day = int(rule["day"])
        if day == -1 or day > 28:
            # The 31st in a short month is its last day.
            return du.rrule(du.MONTHLY, bymonthday=(day, -1) if day > 0 else (-1,), bysetpos=1, **base)
        return du.rrule(du.MONTHLY, bymonthday=day, **base)
    # A written rule counts from its first time (`_written`), so INTERVAL=2 keeps its weeks and COUNT its times; one an
    # earlier version kept has the day it was made.
    since = str(rule.get("since") or around.date().isoformat())
    start = datetime.fromisoformat(since)
    return du.rrulestr(rule["rrule"], dtstart=start if "T" in since else start.replace(hour=h, minute=m))


def _steps(rule: dict, at: float) -> int:
    """How many times of an "every" rhythm fall at or before `at`."""
    step, anchor = int(rule["minutes"]) * 60, float(rule["anchor"])
    return math.floor((at - anchor) / step) + 1 if at >= anchor else 0


def _times(rule: dict, after: float, until: float, tz: tzinfo):
    """The instants of a wall-time rhythm in its order, from three hours before `after` to three after `until`: a
    spring time pushed an hour later still counts that day."""
    wall, end = _wall(after, tz), _wall(until, tz) + timedelta(hours=3)
    for nxt in _rule_of(rule, wall).xafter(wall - timedelta(hours=3)):
        if nxt > end:
            return
        yield _epoch(nxt, tz)


def next_after(rule: dict, after: float, tz: tzinfo) -> float | None:
    """The first time of `rule` later than `after`; None when it has none left."""
    repeat = rule["repeat"]
    if repeat == "once":
        return rule["at"] if rule["at"] > after else None
    if repeat == "every":
        return float(rule["anchor"]) + _steps(rule, after) * int(rule["minutes"]) * 60
    wall = _wall(after, tz)
    for nxt in itertools.islice(_rule_of(rule, wall).xafter(wall - timedelta(hours=3)), 400):
        at = _epoch(nxt, tz)
        if at > after:
            return at
    return None


# [own choice] The most times a catch-up walks one by one, about a second: past it the count is a lower bound.
CATCH_UP_MAX = 100_000


def _last(rule: dict, after: float, now: float, tz: tzinfo) -> float:
    """The last time of a wall-time rhythm in (`after`, `now`], else `after`: looked for back from `now` over a span
    that doubles, so the times between are not walked."""
    span = 86400.0
    while True:
        start = max(after, now - span)
        found = [at for at in _times(rule, start, now, tz) if start < at <= now]
        if found or start == after:
            return max(found, default=after)
        span *= 2


def caught_up(rule: dict, due: float, now: float, tz: tzinfo) -> tuple[float, int, bool]:
    """After the app was closed: the last time at or before `now` from `due` on, how many fell, and whether that is
    all (False: more than that many fell, past CATCH_UP_MAX)."""
    repeat = rule["repeat"]
    if repeat == "once":
        return due, 1, True
    if repeat == "every":
        # A fixed step: counted, not walked.
        fell = _steps(rule, now) - _steps(rule, due)
        last = float(rule["anchor"]) + (_steps(rule, now) - 1) * int(rule["minutes"]) * 60
        return (last, fell + 1, True) if fell > 0 else (due, 1, True)
    last, count = due, 1
    for at in _times(rule, due, now, tz):
        # Two wall times fall at one instant about a change of the clocks (next_after takes it once).
        if last < at <= now:
            if count > CATCH_UP_MAX:
                return _last(rule, last, now, tz), count, False
            last, count = at, count + 1
    return last, count, True


def _sample(rule: dict, now: float, tz: tzinfo, days: int = 400) -> list[float]:
    """The times of a wall-time rhythm in the coming year, at most 3000, in one walk: asked for one by one, each would
    walk the rule from its start again."""
    out = [now]
    for at in _times(rule, now, now + days * 86400, tz):
        if at > out[-1]:
            out.append(at)
        if len(out) > 3000:
            break
    return out[1:]


def per_day(rule: dict, now: float, tz: tzinfo) -> int:
    """The most runs it makes on any one day in the coming year."""
    if rule["repeat"] in ("once", "daily", "weekdays", "weekly", "monthly"):
        return 1
    if rule["repeat"] == "every":
        return math.ceil(1440 / int(rule["minutes"]))
    days: dict = {}
    for at in _sample(rule, now, tz):
        key = _wall(at, tz).date()
        days[key] = days.get(key, 0) + 1
    return max(days.values(), default=0)


def a_month(rule: dict, now: float, tz: tzinfo) -> int:
    """How many runs it makes in the coming 30 days."""
    if rule["repeat"] == "every":
        return 30 * 1440 // int(rule["minutes"])
    return 1 if rule["repeat"] == "once" else len(_sample(rule, now, tz, days=30))


def floor_of(kind: str, floor: int = FLOOR_MIN) -> int:
    """The shortest rhythm a task of `kind` may keep, in minutes: a reminder's own, else `floor` (the guardrail set's
    task_floor_min; FLOOR_MIN in the full set)."""
    return REMIND_FLOOR_MIN if kind == "remind" else floor


def problem(rule: dict, now: float, tz: tzinfo, floor: int = FLOOR_MIN) -> str:
    """Why a rhythm cannot be kept at `floor` minutes at the shortest: "past", "too_often", "none" or ""."""
    if rule["repeat"] == "once":
        return "past" if rule["at"] <= now else ""
    if rule["repeat"] == "every":
        return "too_often" if int(rule["minutes"]) < floor else ""
    if rule["repeat"] != "rrule":
        return ""
    times = _sample(rule, now, tz)
    if not times:
        # The 29th of February comes round within no year's sample.
        return "none" if next_after(rule, now, tz) is None else ""
    if any(b - a < floor * 60 - 1 for a, b in itertools.pairwise(times)):
        return "too_often"
    return ""


def _once_at(raw: dict, now: float, tz: tzinfo) -> float:
    """The instant of a one-time rule: counted from now (`in`, minutes), so the model does no clock arithmetic; a day
    and its time; a day alone, at `time` or 09:00 as every other rhythm; or a `time` alone, the next one."""
    if raw.get("in") is not None:
        return now + float(raw["in"]) * 60
    at = raw.get("at")
    if at is None and raw.get("time"):
        return next_after(clean_rule({"repeat": "daily", "time": raw["time"]}, now, tz), now, tz)
    if isinstance(at, str):
        text = at.strip().replace(" ", "T")
        wall = datetime.fromisoformat(text)
        if "T" not in text:
            h, m = _hm(raw.get("time"))
            wall = wall.replace(hour=h, minute=m)
        at = wall.timestamp() if wall.tzinfo else _epoch(wall, tz)
    return float(at)


# A written rule's own first time, and its last (RFC 5545 DTSTART and UNTIL).
_DTSTART = re.compile(r"DTSTART[^:\n]*:(\d{8})(?:T(\d{6})(Z?))?\s*")
_UNTIL = re.compile(r"UNTIL=(\d{8})(?:T(\d{6})(Z?))?")
# No step, or steps within a day kept to days that may never come: dateutil would look for the next one without end.
_ENDLESS = re.compile(r"INTERVAL=0+\b|(?=.*FREQ=(?:HOURLY|MINUTELY|SECONDLY)).*BY(?:MONTH|YEARDAY|WEEKNO|EASTER|SETPOS)",
                      re.DOTALL)


def _written(raw: dict, now: float, tz: tzinfo) -> dict:
    """A written rule (RFC 5545) as it is kept: in wall times of their zone, as every rhythm here, and counted from its
    first time to come (`since`), as the RFC has DTSTART be the first; else COUNT counts a time already past today, and
    INTERVAL a week or month whose day is over."""
    def wall(day: str, clock: str, utc: str) -> datetime:
        at = datetime.strptime(day + clock, "%Y%m%d%H%M%S")
        return at.replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None) if utc else at

    def until(found: re.Match) -> str:
        day, clock, utc = found.groups()
        # "Until the 31st" holds that whole day; a day's start or end with a Z is written for the day, not worked out.
        end = wall(day, "235959", "") if clock in (None, "000000", "235959") else wall(day, clock, utc)
        return f"UNTIL={end:%Y%m%dT%H%M%S}"
    text = str(raw.get("rrule") or "").strip().upper()
    start, text = _DTSTART.search(text), _DTSTART.sub("", text).strip().removeprefix("RRULE:")
    text, hm, since = _UNTIL.sub(until, text), raw.get("time"), raw.get("since")
    if _ENDLESS.search(text):
        raise ValueError("a rule with no next time to find")
    if start:
        day, clock, utc = start.groups()
        anchor = wall(day, clock or "090000", utc)
        hm = hm or f"{anchor:%H:%M}"
    else:
        anchor = _wall(now, tz)
    h, m = _hm(hm)
    if not since:
        anchor = anchor.replace(hour=h, minute=m, second=0, microsecond=0)
        # A start they gave, and the time of a rhythm within a day, set which weeks, months or hours it keeps.
        aside = "COUNT" if start or re.search("FREQ=(HOURLY|MINUTELY)", text) else "COUNT|INTERVAL"
        first = du.rrulestr(re.sub(rf"(?:{aside})=\d+;?", "", text).strip(";"), dtstart=anchor).after(_wall(now, tz))
        since = (first or anchor).isoformat()
    du.rrulestr(text, dtstart=datetime.fromisoformat(since))
    return {"repeat": "rrule", "time": f"{h:02d}:{m:02d}", "rrule": text, "since": since}


def clean_rule(raw: dict, now: float, tz: tzinfo) -> dict | None:
    """A rule as the model sent it or the store kept it, kept to the fields its rhythm has; None when unreadable."""
    if not isinstance(raw, dict) or raw.get("repeat") not in REPEATS:
        return None
    repeat = raw["repeat"]
    try:
        if repeat == "once":
            return {"repeat": "once", "at": _once_at(raw, now, tz)}
        if repeat == "every":
            minutes = int(raw.get("minutes") or 0)
            return {"repeat": "every", "minutes": minutes, "anchor": float(raw.get("anchor") or now)} \
                if minutes > 0 else None
        if repeat == "rrule":
            return _written(raw, now, tz)
        h, m = _hm(raw.get("time") or "09:00")
        if not (0 <= h < 24 and 0 <= m < 60):
            return None
        rule = {"repeat": repeat, "time": f"{h:02d}:{m:02d}"}
        if repeat == "weekly":
            days = sorted({int(d) for d in raw.get("days") or []})
            # A 7 counts the days from 1: every day it names is another one.
            if not days or not set(days) <= set(range(7)):
                return None
            rule["days"] = days
        if repeat == "monthly":
            day = int(raw.get("day") or 0)
            if not (day == -1 or 1 <= day <= 31):
                return None
            rule["day"] = day
        return rule
    except (TypeError, ValueError, OverflowError):
        return None


# ---- saying it back --------------------------------------------------------------

# The model reads rhythms and times in English (`describe_en`, `when_en`); the page and its questions read them in the
# interface's language from the catalogs (panels.schedule), whose day and month names and date patterns are CLDR's
# abbreviated formats (https://cldr.unicode.org/translation/date-time/date-time-patterns).
_EN_WEEK = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_EN_MONTH = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_BYDAY = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_EN_RHYTHM = {
    "once": "Once · {when}", "hourly": "Hourly", "everyHours": "Every {count} hours",
    "everyMinutes": "Every {count} minutes", "daily": "Daily {clock}", "weekdays": "Weekdays {clock}",
    "weekly": "{days} {clock}", "monthlyLast": "Last day of each month {clock}",
    "monthlyDay": "Monthly on day {day} {clock}", "everyDays": "Every {count} days {clock}",
    "everyWeeks": "Every {count} weeks on {days} {clock}", "yearly": "Every year on {day} {month} {clock}",
    "custom": "Custom {clock} ({rule})",
}


def _this_year(wall: datetime, tz: tzinfo) -> bool:
    return wall.year == _wall(life.clock(), tz).year


def when_en(at: float, tz: tzinfo) -> str:
    """"Sat 21 Nov 08:00", the year only when it is not this one: for the model."""
    wall = _wall(at, tz)
    year = "" if _this_year(wall, tz) else f" {wall.year}"
    return f"{_EN_WEEK[wall.weekday()]} {wall.day} {_EN_MONTH[wall.month - 1]}{year} {wall:%H:%M}"


def _dated(pattern: str, wall: datetime, tz: tzinfo, lang: str) -> str:
    """`wall` by the catalog's `pattern` ("when", "date"), the year only when it is not this one."""
    return i18n.t(f"panels.schedule.{pattern}" + ("" if _this_year(wall, tz) else "Year"), lang,
                  year=wall.year, month=i18n.t(f"panels.schedule.month.{_MONTHS[wall.month - 1]}", lang), day=wall.day,
                  weekday=i18n.t(f"panels.schedule.day.{_DAYS[wall.weekday()]}", lang), clock=f"{wall:%H:%M}")


def when_text(at: float, tz: tzinfo, lang: str) -> str:
    """The time in `lang` for the page and its questions, the year only when it is not this one."""
    return _dated("when", _wall(at, tz), tz, lang)


def _weekly(days: list[int], clock: str, weeks: int = 1) -> tuple[str, dict]:
    if weeks > 1:
        return "everyWeeks", {"count": weeks, "days": days, "clock": clock}
    if len(days) == 7:
        return "daily", {"clock": clock}
    return ("weekdays", {"clock": clock}) if days == [0, 1, 2, 3, 4] else ("weekly", {"days": days, "clock": clock})


def _shape(rule: dict) -> tuple[str, dict]:
    """A rhythm as its words' key and slots: days as weekday numbers, a month as its number, several times a day in
    `clock` as a list; `until`, the wall time a written rule ends at, or `times`, how many times it comes, besides."""
    repeat, clock = rule["repeat"], rule.get("time", "")
    if repeat == "once":
        return "once", {}
    if repeat == "every":
        n = int(rule["minutes"])
        if n % 60:
            return "everyMinutes", {"count": n}
        return ("everyHours", {"count": n // 60}) if n > 60 else ("hourly", {})
    if repeat in ("daily", "weekdays"):
        return repeat, {"clock": clock}
    if repeat == "weekly":
        return _weekly(rule["days"], clock)
    if repeat == "monthly":
        return ("monthlyLast", {"clock": clock}) if rule["day"] == -1 else \
            ("monthlyDay", {"day": rule["day"], "clock": clock})
    try:
        return _written_shape(rule, clock)
    except (KeyError, ValueError):
        # A part of the rule no words are kept for.
        return "custom", {"clock": clock}


def _written_shape(rule: dict, clock: str) -> tuple[str, dict]:
    """The words of a written rule, whatever order its parts come in; a KeyError or ValueError when it has none."""
    parts = dict(part.split("=") for part in rule["rrule"].split(";"))
    since = datetime.fromisoformat(rule.get("since") or "2026-01-01")
    freq, every = parts.pop("FREQ"), int(parts.pop("INTERVAL", 1))
    parts.pop("WKST", None)
    ends = {"until": datetime.strptime(parts.pop("UNTIL"), "%Y%m%dT%H%M%S")} if "UNTIL" in parts else \
        {"times": int(parts.pop("COUNT"))} if "COUNT" in parts else {}
    if freq in ("DAILY", "HOURLY", "MINUTELY") and parts.get("BYDAY", "").count(",") == 6:
        del parts["BYDAY"]
    if freq == "YEARLY" and "BYMONTHDAY" in parts and "BYMONTH" not in parts:
        # That day of every month.
        freq = "MONTHLY"
    if freq in ("HOURLY", "MINUTELY") and "BYHOUR" not in parts:
        if freq == "HOURLY" and "," not in parts.get("BYMINUTE", ""):
            parts.pop("BYMINUTE", None)
        found = _shape({"repeat": "every", "minutes": every * (60 if freq == "HOURLY" else 1)})
    else:
        minute = int(parts.pop("BYMINUTE", clock[3:]))
        clock = [f"{hour:02d}:{minute:02d}" for hour in sorted(map(int, parts.pop("BYHOUR", clock[:2]).split(",")))]
        if freq == "HOURLY" and every == 1:
            freq = "DAILY"
        days = sorted(map(_BYDAY.index, parts.pop("BYDAY").split(","))) if "BYDAY" in parts and freq in (
            "DAILY", "WEEKLY") else []
        if freq == "WEEKLY" or (days and every == 1):
            found = _weekly(days or [since.weekday()], clock, every)
        elif freq == "DAILY" and not days:
            found = ("everyDays", {"count": every, "clock": clock}) if every > 1 else ("daily", {"clock": clock})
        elif freq in ("MONTHLY", "YEARLY") and every == 1:
            # "29,-1" with BYSETPOS=1: the 29th, or the last day of a shorter month; without it no such month has one.
            day = parts.pop("BYMONTHDAY", str(since.day))
            last = day.endswith(",-1") and len(clock) == 1 and parts.pop("BYSETPOS", "") == "1"
            day = day.removesuffix(",-1" if last else "")
            slots = {"day": int(day), "clock": clock}
            found = ("yearly", {**slots, "month": int(parts.pop("BYMONTH", since.month))}) if freq == "YEARLY" else \
                ("monthlyLast", slots) if day == "-1" else ("monthlyDay", slots)
            if int(day) > 28 and not last and found[1].get("month", 2) == 2:
                raise ValueError("no words for it")
        else:
            raise ValueError("no words for it")
    if parts or (found[0] in ("monthlyDay", "yearly") and found[1]["day"] < 1):
        raise ValueError("no words for it")
    return found[0], {**found[1], **ends}


def describe_en(rule: dict, tz: tzinfo) -> str:
    """The rhythm in a few words for the model: "Daily 08:00", "Mon, Wed, Fri 08:00", "Every 2 hours"."""
    key, slots = _shape(rule)
    if key == "once":
        slots["when"] = when_en(rule["at"], tz)
    if key == "custom":
        slots["rule"] = rule["rrule"]
    if "days" in slots:
        slots["days"] = ", ".join(_EN_WEEK[d] for d in slots["days"])
    if "month" in slots:
        slots["month"] = _EN_MONTH[slots["month"] - 1]
    if isinstance(slots.get("clock"), list):
        slots["clock"] = ", ".join(slots["clock"])
    said = _EN_RHYTHM[key].format(**slots)
    if "until" in slots:
        said += f" until {when_en(_epoch(slots['until'], tz), tz)}"
    return said + (f", {slots['times']} times in all" if "times" in slots else "")


# The times shown of a rhythm no words are kept for.
_SHOWN_TIMES = 3


def describe(rule: dict, tz: tzinfo, lang: str) -> str:
    """The rhythm in `lang` for the page and its questions (panels.schedule.rhythm); one with no words of its own is
    said by its next times, never by its rule."""
    key, slots = _shape(rule)
    if key == "once":
        slots["when"] = when_text(rule["at"], tz, lang)
    if key == "custom":
        at, shown = life.clock(), []
        while len(shown) <= _SHOWN_TIMES and (at := next_after(rule, at, tz)) is not None:
            shown.append(when_text(at, tz, lang))
        # One that ran its last time is said by its first.
        shown = shown or [when_text(_epoch(datetime.fromisoformat(rule["since"]), tz), tz, lang)]
        slots["times"] = i18n.t("schedulechat.scopeSep", lang).join(shown[:_SHOWN_TIMES]) + (
            " …" if len(shown) > _SHOWN_TIMES else "")
        return i18n.t("panels.schedule.rhythm.custom", lang, **slots)
    join = i18n.t("panels.listJoin", lang).join
    if "days" in slots:
        slots["days"] = join(i18n.t(f"panels.schedule.day.{_DAYS[d]}", lang) for d in slots["days"])
    if "month" in slots:
        slots["month"] = i18n.t(f"panels.schedule.month.{_MONTHS[slots['month'] - 1]}", lang)
    if isinstance(slots.get("clock"), list):
        slots["clock"] = join(slots["clock"])
    said = i18n.t(f"panels.schedule.rhythm.{key}", lang, **slots)
    if "until" in slots:
        return i18n.t("panels.schedule.rhythm.until", lang, rhythm=said, date=_dated("date", slots["until"], tz, lang))
    return i18n.t("panels.schedule.rhythm.times", lang, rhythm=said, count=slots["times"]) if "times" in slots else said


def _figure(value: float, digits: int, lang: str) -> str:
    return f"{value:,.{digits}f}".translate({ord(c): i18n.t(f"panels.schedule.number.{name}", lang)
                                             for c, name in ((",", "group"), (".", "decimal"))})


def amount(tokens: float, cost: float | None, lang: str) -> str:
    """A use of the model for the page and its questions: what it cost in USD, a small sum with more digits as the usage
    popover gives it (modelbar.js), else its tokens in two figures."""
    if cost is not None:
        digits = 2 if cost == 0 or cost >= 0.1 else 3 if cost >= 0.01 else 4
        return i18n.t("panels.schedule.number.usd", lang, n=_figure(cost, digits, lang))
    return i18n.t("panels.schedule.number.tokens", lang, n=_figure(float(f"{tokens:.2g}"), 0, lang))


# ---- the store -----------------------------------------------------------------

def mark(text: str) -> str:
    """What is kept of a page's or a folder's text, by which code tells later whether it changed."""
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:32]


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def finished(task: dict) -> bool:
    """A task that ran its last time: none is to come, and nobody paused it, holds it as an offer or waits for its run."""
    return not any(task.get(key) for key in ("active", "next", "offer", "held", "retry", "running", "now"))


class Store:
    """runtime/desktop/schedule.json: the tasks, the zone the times were worked out in, which notices were
    shown, and, by chat, the number of the person's latest message when a task was last made there ("used",
    schedule_tool.recent). Only the page process writes it, and every change is written at once."""

    def __init__(self, runtime: Path) -> None:
        self.path = Path(runtime) / "desktop" / FILE
        # A file that is no schedule (edited by hand) is put aside, never written over; one another program holds
        # raises, as an empty schedule would be saved over it.
        self.broken = False
        try:
            data = json.loads(read_text_waiting(self.path))
        except FileNotFoundError:
            data = {}
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("tasks", []), list) or \
                not isinstance(data.get("told", {}), dict):
            self.path.replace(self.path.with_name("schedule.unreadable.json"))
            self.broken, data = True, {}
        self.data = data
        self.data.setdefault("tasks", [])
        self.data.setdefault("told", {})

    @property
    def tasks(self) -> list[dict]:
        return self.data["tasks"]

    def get(self, ident: str) -> dict | None:
        return next((t for t in self.tasks if t["id"] == ident), None)

    def kept(self) -> int:
        """How many tasks are kept, the finished ones aside, of which only the latest FINISHED_KEPT stay."""
        done = sorted(filter(finished, self.tasks), key=lambda t: t["runs"][-1]["at"] if t.get("runs") else 0)
        for task in done[:-FINISHED_KEPT]:
            self.tasks.remove(task)
        return sum(not finished(task) for task in self.tasks)

    def save(self) -> None:
        atomic_write_text(self.path, json.dumps(self.data, ensure_ascii=False, indent=1))


def acts_of(runtime: Path) -> dict[str, list]:
    """{task id: [its acts, its scope]} of the stored tasks that work in their browser by themselves each run."""
    tasks = read_json(Path(runtime) / "desktop" / FILE).get("tasks")
    return {task["id"]: [task["acts"], task.get("scope")] for task in tasks if isinstance(task, dict)
            and task.get("acts") and isinstance(task.get("id"), str)} if isinstance(tasks, list) else {}


def restored(runtime: Path, before: dict[str, list]) -> None:
    """After a restore: a task the archive brought that acts by itself each run waits as an offer on its card, as
    one made in the chat is asked about first, unless this computer held that very task so (`before`, `acts_of`):
    no yes an archive holds was given here."""
    store = Store(runtime)
    brought = [task for task in store.tasks if isinstance(task, dict) and task.get("acts")
               and before.get(task.get("id")) != [task["acts"], task.get("scope")]]
    for task in brought:
        task.update(active=False, offer=True)
        for key in ("now", "retry", "running"):
            # Nothing of it is under way here.
            task.pop(key, None)
    if brought:
        store.save()
