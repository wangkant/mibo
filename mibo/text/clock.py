"""The person's clock: the PERSONA_TZ_OFFSET_HOURS setting, the zone an instant is placed in, and the zone a
scheduled task keeps."""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

import tzlocal

from mibo.text.langs import content_lang

#: The UTC offsets in use, in hours: PERSONA_TZ_OFFSET_HOURS outside this is
#: replaced by the default at run time.
TZ_OFFSET_RANGE = (-12.0, 14.0)

# Set by the desktop app for itself and the character it starts: the character keeps this computer's clock.
DESKTOP_ENV = "MIBO_DESKTOP"


def parse_tz_offset(raw) -> float | None:
    """A PERSONA_TZ_OFFSET_HOURS value as hours; None when it is blank or not
    a UTC offset."""
    try:
        hours = float(str(raw or "").strip())
    except ValueError:
        return None
    low, high = TZ_OFFSET_RANGE
    return hours if low <= hours <= high else None


def local_tz_offset() -> float:
    """This machine's current UTC offset in hours, daylight saving included."""
    offset = datetime.now().astimezone().utcoffset()
    return offset.total_seconds() / 3600 if offset is not None else 0.0


def default_tz_offset(lang: str | None = None) -> float:
    """Offset for a blank PERSONA_TZ_OFFSET_HOURS: this computer's in the desktop app;
    elsewhere UTC+8 for zh (`lang`, else AGENT_LANG), else local."""
    if not os.environ.get(DESKTOP_ENV) and content_lang(
            os.environ.get("AGENT_LANG", "") if lang is None else lang) == "zh":
        return 8.0
    return local_tz_offset()


def env_tz_offset() -> float:
    """PERSONA_TZ_OFFSET_HOURS in hours, else `default_tz_offset()`. Read on
    every call so a reload or a test can change it."""
    hours = parse_tz_offset(os.environ.get("PERSONA_TZ_OFFSET_HOURS", ""))
    return default_tz_offset() if hours is None else hours


def env_tz() -> tzinfo:
    """The zone an instant is placed on a day and an hour with: the one of the prompt's "Current local time"
    (`env_tz_offset`), with its rules. While that clock is this computer's (the setting blank, or naming the
    offset this computer has now) it is this computer's named zone (tzlocal's name for it, read by zoneinfo from
    the IANA database; tzdata on Windows), so an instant in the other half of the year is on the day and at the
    hour it had for the person: a fixed offset of today's puts a summer instant an hour early in winter, and one
    just after midnight on the day before. A fixed offset when the setting names another clock, or when the
    computer's zone has no name."""
    hours = env_tz_offset()
    name = tzlocal.get_localzone_name() if abs(hours - local_tz_offset()) < 0.01 else None
    return ZoneInfo(name) if name else timezone(timedelta(hours=hours))


def zone_name(offset_hours: float | None, now: float) -> str:
    """The zone a scheduled task keeps: this computer's named zone, daylight saving kept; a fixed offset when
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
    """The zone `zone_name` named."""
    fixed = re.fullmatch(r"UTC([+-])(\d\d):(\d\d)", name or "")
    if fixed:
        sign = 1 if fixed.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(fixed.group(2)), minutes=int(fixed.group(3))))
    return ZoneInfo(name or "UTC")
