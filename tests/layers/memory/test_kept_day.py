"""The day and the hour an instant is shown with are the ones it had for the person (textproc._env_tz). The zone was
today's offset, fixed: in winter every instant of last summer was placed an hour early, so a fact kept just after
midnight was shown as kept the day before, and a line of an old chat an hour off. Now, while the prompt's clock is
this computer's, the zone is the computer's named one with its rules. The computer here is in Los Angeles in
winter, whatever the zone and the hour of whoever runs the tests."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
import tzlocal

from mibo import chatlog, person, personview, textproc
from mibo.retrieval import Retrieval

# 00:30 on 18 May in Los Angeles (daylight time, UTC-7), and 23:30 on 3 December (standard time, UTC-8).
KEPT = datetime(2026, 5, 18, 7, 30, tzinfo=timezone.utc).timestamp()
NOW = datetime(2026, 12, 4, 7, 30, tzinfo=timezone.utc).timestamp()


@pytest.fixture(autouse=True)
def winter_in_los_angeles(monkeypatch):
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "America/Los_Angeles")
    monkeypatch.setattr(textproc, "_local_tz_offset", lambda: -8.0)
    monkeypatch.delenv("PERSONA_TZ_OFFSET_HOURS", raising=False)


@pytest.fixture
def store(tmp_path):
    kept = person.Person(tmp_path / person.FILE)
    kept.data["facts"] = [{"id": "f1", "kind": "life", "slot": "", "text": "养了一只叫豆豆的柯基", "at": KEPT,
                           "born": KEPT, "src": "fold", "imp": 3, "status": "active", "conv": "", "refs": []}]
    return kept


def test_an_instant_of_last_summer_is_on_the_day_and_at_the_hour_it_had_and_now_is_as_the_prompt_says():
    tz = Retrieval._prompt_tz()
    assert datetime.fromtimestamp(KEPT, tz).strftime("%Y-%m-%d %H:%M") == "2026-05-18 00:30"
    # Today's offset, fixed, put it on the day before.
    assert datetime.fromtimestamp(KEPT, timezone(timedelta(hours=-8))).strftime("%Y-%m-%d %H:%M") == "2026-05-17 23:30"
    assert datetime.fromtimestamp(NOW, tz).strftime("%Y-%m-%d %H:%M %z") == "2026-12-03 23:30 -0800"


def test_the_memory_tool_the_export_and_an_earlier_chats_line_show_that_day(store):
    tz = Retrieval._prompt_tz()
    assert personview.kept_one(store, "f1", NOW, tz).splitlines()[1] == (
        '- [f1] "养了一只叫豆豆的柯基" (life, kept 2026-05-18, still true)')
    assert "kept 2026-05-18" in personview.kept_listing(store, NOW, tz)
    assert "kept 2026-05-18" in personview.kept_found(store, "豆豆", "zh", NOW, tz, 3)[0]
    exported = json.loads(personview.export(store, "json", "zh", NOW, tz))
    assert "2026-05-18" in json.dumps(exported) and "2026-05-17" not in json.dumps(exported)
    assert chatlog.quote({"t": KEPT, "name": "lin", "text": "hi"}, tz) == "2026-05-18 00:30 lin: hi"


def test_a_setting_that_names_this_computers_offset_is_still_this_computers_zone(monkeypatch):
    monkeypatch.setenv("PERSONA_TZ_OFFSET_HOURS", "-8")
    assert datetime.fromtimestamp(KEPT, textproc._env_tz()).strftime("%Y-%m-%d %H:%M") == "2026-05-18 00:30"


def test_another_clock_or_a_zone_with_no_name_keeps_one_offset_all_year(monkeypatch):
    monkeypatch.setenv("PERSONA_TZ_OFFSET_HOURS", "8")
    assert textproc._env_tz() == timezone(timedelta(hours=8))
    monkeypatch.delenv("PERSONA_TZ_OFFSET_HOURS")
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: None)
    assert textproc._env_tz() == timezone(timedelta(hours=-8))
