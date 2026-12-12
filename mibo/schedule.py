"""Scheduled tasks: their rhythms, when each next falls, the words that say them, and the store.

A task is something the person asked for once that the character then does on its own: a reminder
said back in words, a piece of work run as a turn of the character, or a condition checked on a
rhythm that speaks only when it holds. The page process keeps the store and runs them
(panels/schedule.py); the character's tools reach the page (schedule_tool.py).

Times: a one-time task keeps its instant; a repeating one keeps its wall time ("08:00 on weekdays")
in the person's zone, and dateutil's rrule finds the next one, zoneinfo (tzdata on Windows) turning it
into an instant with daylight saving. A wall time skipped in spring falls an hour later; one that
comes twice in autumn happens once, at the first.
"""

from __future__ import annotations

import itertools
import json
import math
import re
import uuid
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

import tzlocal
from dateutil import rrule as du

from . import i18n, life
from .storage import atomic_write_text

FILE = "schedule.json"
KINDS = ("remind", "task", "watch")
# The one kind of act a task may be allowed when it is made: working in the app's browser. Sending,
# posting and buying there still wait for a press on a card (web/operate.py).
ACTS = ("browser",)
# Ceilings, and why. Switched on at once: 20 (Gemini keeps 10, ChatGPT 3 to 15, Grok Bot 50; more than
# 20 is more than anyone reads). Kept in all: 50. The shortest rhythm of a task or watch: 30 minutes,
# since each run costs a model turn and a check every 30 minutes is already 48 a day. Model runs a day
# across all tasks: 48, the same day's worth. A reminder runs no model: it comes as often as every
# minute, the scheduler's step [own choice], and counts against neither.
ACTIVE_MAX = 20
STORED_MAX = 50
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


# ---- zones ---------------------------------------------------------------------

def zone_name(offset_hours: float | None, now: float) -> str:
    """The person's zone: this computer's named zone, daylight saving kept; a fixed offset when
    PERSONA_TZ_OFFSET_HOURS names another one than this computer's now."""
    name = tzlocal.get_localzone_name() or "UTC"
    if offset_hours is None:
        return name
    # Either of this zone's offsets in the year (-8 for Los Angeles is its winter one): the named zone, so
    # its summer time still counts.
    year = datetime.fromtimestamp(now, timezone.utc).year
    offsets = {datetime(year, month, 15, 12, tzinfo=ZoneInfo(name)).utcoffset().total_seconds() / 3600
               for month in (1, 7)}
    if any(abs(here - offset_hours) < 0.01 for here in offsets):
        return name
    minutes = round(offset_hours * 60)
    return f"UTC{'+' if minutes >= 0 else '-'}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def zone(name: str) -> tzinfo:
    fixed = re.fullmatch(r"UTC([+-])(\d\d):(\d\d)", name or "")
    if fixed:
        sign = 1 if fixed.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(fixed.group(2)), minutes=int(fixed.group(3))))
    return ZoneInfo(name or "UTC")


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
    # A written rule counts from the day it was made, so INTERVAL=2 keeps its weeks.
    since = datetime.fromisoformat(rule.get("since") or around.date().isoformat())
    return du.rrulestr(rule["rrule"], dtstart=since.replace(hour=h, minute=m))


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
    out, at = [], now
    while len(out) < 3000:
        at = next_after(rule, at, tz)
        if at is None or at > now + days * 86400:
            break
        out.append(at)
    return out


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
        return "none"
    if any(b - a < floor * 60 - 1 for a, b in itertools.pairwise(times)):
        return "too_often"
    return ""


def clean_rule(raw: dict, now: float, tz: tzinfo) -> dict | None:
    """A rule as the model sent it or the store kept it, kept to the fields its rhythm has; None when unreadable. A
    once counted from now (`in`, minutes) is made an instant here, so the model does no clock arithmetic."""
    if not isinstance(raw, dict) or raw.get("repeat") not in REPEATS:
        return None
    repeat = raw["repeat"]
    try:
        if repeat == "once":
            if raw.get("in") is not None:
                return {"repeat": "once", "at": now + float(raw["in"]) * 60}
            at = raw.get("at")
            if isinstance(at, str):
                wall = datetime.fromisoformat(at.strip().replace(" ", "T"))
                at = wall.timestamp() if wall.tzinfo else _epoch(wall, tz)
            return {"repeat": "once", "at": float(at)}
        if repeat == "every":
            minutes = int(raw.get("minutes") or 0)
            return {"repeat": "every", "minutes": minutes, "anchor": float(raw.get("anchor") or now)} \
                if minutes > 0 else None
        h, m = _hm(raw.get("time") or "09:00")
        if not (0 <= h < 24 and 0 <= m < 60):
            return None
        rule = {"repeat": repeat, "time": f"{h:02d}:{m:02d}"}
        if repeat == "weekly":
            days = sorted({int(d) for d in raw.get("days") or []} & set(range(7)))
            if not days:
                return None
            rule["days"] = days
        if repeat == "monthly":
            day = int(raw.get("day") or 0)
            if not (day == -1 or 1 <= day <= 31):
                return None
            rule["day"] = day
        if repeat == "rrule":
            text = str(raw.get("rrule") or "").strip().upper().removeprefix("RRULE:")
            du.rrulestr(text, dtstart=datetime(2026, 1, 1))
            rule.update(rrule=text, since=str(raw.get("since") or _wall(now, tz).date().isoformat()))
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


def when_text(at: float, tz: tzinfo, lang: str) -> str:
    """The time in `lang` for the page and its questions, the year only when it is not this one."""
    wall = _wall(at, tz)
    return i18n.t("panels.schedule.when" if _this_year(wall, tz) else "panels.schedule.whenYear", lang,
                  year=wall.year, month=i18n.t(f"panels.schedule.month.{_MONTHS[wall.month - 1]}", lang), day=wall.day,
                  weekday=i18n.t(f"panels.schedule.day.{_DAYS[wall.weekday()]}", lang), clock=f"{wall:%H:%M}")


def _shape(rule: dict) -> tuple[str, dict]:
    """A rhythm as its words' key and slots: days as weekday numbers, a month as its number."""
    repeat, clock = rule["repeat"], rule.get("time", "")
    if repeat == "once":
        return "once", {}
    if repeat == "every":
        n = int(rule["minutes"])
        if n % 60:
            return "everyMinutes", {"count": n}
        return ("everyHours", {"count": n // 60}) if n > 60 else ("hourly", {})
    if repeat in ("daily", "weekdays") or (repeat == "weekly" and len(rule["days"]) == 7):
        return ("weekdays" if repeat == "weekdays" else "daily"), {"clock": clock}
    if repeat == "weekly":
        return "weekly", {"days": rule["days"], "clock": clock}
    if repeat == "monthly":
        return ("monthlyLast", {"clock": clock}) if rule["day"] == -1 else \
            ("monthlyDay", {"day": rule["day"], "clock": clock})
    interval = re.search(r"FREQ=DAILY;INTERVAL=(\d+)$", rule["rrule"])
    if interval:
        return "everyDays", {"count": int(interval.group(1)), "clock": clock}
    weeks = re.fullmatch(r"FREQ=WEEKLY;INTERVAL=(\d+);BYDAY=((?:MO|TU|WE|TH|FR|SA|SU)(?:,(?:MO|TU|WE|TH|FR|SA|SU))*)",
                         rule["rrule"])
    if weeks:
        return "everyWeeks", {"count": int(weeks.group(1)), "clock": clock,
                              "days": [_BYDAY.index(d) for d in weeks.group(2).split(",")]}
    yearly = re.fullmatch(r"FREQ=YEARLY;BYMONTH=(\d+);BYMONTHDAY=(\d+)(?:,-1;BYSETPOS=1)?", rule["rrule"])
    if yearly:
        return "yearly", {"month": int(yearly.group(1)), "day": int(yearly.group(2)), "clock": clock}
    return "custom", {"clock": clock, "rule": rule["rrule"]}


def describe_en(rule: dict, tz: tzinfo) -> str:
    """The rhythm in a few words for the model: "Daily 08:00", "Mon, Wed, Fri 08:00", "Every 2 hours"."""
    key, slots = _shape(rule)
    if key == "once":
        slots["when"] = when_en(rule["at"], tz)
    if "days" in slots:
        slots["days"] = ", ".join(_EN_WEEK[d] for d in slots["days"])
    if "month" in slots:
        slots["month"] = _EN_MONTH[slots["month"] - 1]
    return _EN_RHYTHM[key].format(**slots)


def describe(rule: dict, tz: tzinfo, lang: str) -> str:
    """The rhythm in `lang` for the page and its questions (panels.schedule.rhythm)."""
    key, slots = _shape(rule)
    if key == "once":
        slots["when"] = when_text(rule["at"], tz, lang)
    if "days" in slots:
        slots["days"] = i18n.t("panels.listJoin", lang).join(
            i18n.t(f"panels.schedule.day.{_DAYS[d]}", lang) for d in slots["days"])
    if "month" in slots:
        slots["month"] = i18n.t(f"panels.schedule.month.{_MONTHS[slots['month'] - 1]}", lang)
    return i18n.t(f"panels.schedule.rhythm.{key}", lang, **slots)


# ---- the store -----------------------------------------------------------------

def new_id() -> str:
    return uuid.uuid4().hex[:10]


class Store:
    """runtime/desktop/schedule.json: the tasks, the zone the times were worked out in, which notices were
    shown, and, by chat, the number of the person's latest message when a task was last made there ("used",
    schedule_tool.recent). Only the page process writes it, and every change is written at once."""

    def __init__(self, runtime: Path) -> None:
        self.path = Path(runtime) / "desktop" / FILE
        # A file that cannot be read (edited by hand) is put aside, never written over.
        self.broken = False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError:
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

    def save(self) -> None:
        atomic_write_text(self.path, json.dumps(self.data, ensure_ascii=False, indent=1))


def acts_of(runtime: Path) -> dict[str, list]:
    """{task id: [its acts, its scope]} of the stored tasks that work in the app's browser by themselves each run."""
    try:
        tasks = json.loads((Path(runtime) / "desktop" / FILE).read_text(encoding="utf-8")).get("tasks")
    except (OSError, ValueError, AttributeError):
        return {}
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
    if brought:
        store.save()
