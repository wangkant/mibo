"""One owner reads a language (mibo/langs) and one the person's clock (mibo/clock). The tables are what the three
copies each had (settings.normalize_lang, setup_wizard._lang_of, config_env.parse_tz_offset, schedule.zone_name and
zone, textproc.default_tz_offset) gave for the same inputs."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest
import tzlocal

from mibo.text import clock, langs
from mibo.text.textproc import TextProcessing

NOW = datetime(2026, 12, 4, 7, 30, tzinfo=timezone.utc).timestamp()


def test_a_language_setting_reads_as_it_did() -> None:
    table = [("zh-CN", "zh", "zh"), ("zh_cn", "zh", "zh"), ("cn", "zh", "zh"), ("Chinese", "zh", "zh"),
             (" ZH ", "zh", "zh"), ("en-US", "en", "en"), ("english", "en", "en"), ("", "en", "en"), (None, "en", "en"),
             ("ja", "ja", "en"), ("zh_hk", "zh-TW", "zh"), ("zh-Hant-TW", "zh-TW", "zh"), ("zh-TW", "zh-TW", "zh"),
             ("pt", "pt-BR", "en"), ("pt-PT", "pt-BR", "en"), ("fr-CA", "fr", "en"), ("ko_KR", "ko", "en"),
             ("xx", "xx", "xx"), ("Klingon", "klingon", "klingon"), ("中文", "zh", "zh"), ("ru", "ru", "en")]
    assert [(raw, langs.agent_lang(raw), langs.content_lang(raw)) for raw, _, _ in table] == table


def test_a_locale_name_reads_as_it_did() -> None:
    table = [("Chinese (Simplified)_China", "zh"), ("Chinese (Traditional)_Taiwan", "zh-TW"), ("C.UTF-8", ""),
             ("POSIX", ""), ("", ""), ("zh_CN.UTF-8", "zh"), ("en_US.UTF-8", "en"), ("ja_JP", "ja"),
             ("de_DE.UTF-8", "de"), ("xx_YY", "en"), ("Japanese_Japan.932", "ja"), ("pt_BR", "pt-BR")]
    assert [(tag, langs.of_locale(tag)) for tag, _ in table] == table


def test_an_offset_setting_reads_as_it_did() -> None:
    table = [("", None), (None, None), ("8", 8.0), ("-8", -8.0), (" 5.5 ", 5.5), ("15", None), ("-13", None),
             ("abc", None), ("14", 14.0), ("-12", -12.0), ("0", 0.0)]
    assert [(raw, clock.parse_tz_offset(raw)) for raw, _ in table] == table


@pytest.fixture
def in_los_angeles(monkeypatch):
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "America/Los_Angeles")
    monkeypatch.setattr(clock, "local_tz_offset", lambda: -8.0)
    for name in ("PERSONA_TZ_OFFSET_HOURS", clock.DESKTOP_ENV, "AGENT_LANG"):
        monkeypatch.delenv(name, raising=False)


def test_a_tasks_zone_is_named_as_it_was(in_los_angeles) -> None:
    table = [(None, "America/Los_Angeles", -7.0), (-8.0, "America/Los_Angeles", -7.0),
             (-7.0, "America/Los_Angeles", -7.0), (8.0, "UTC+08:00", 8.0), (5.5, "UTC+05:30", 5.5),
             (-3.5, "UTC-03:30", -3.5), (0.0, "UTC+00:00", 0.0), (14.0, "UTC+14:00", 14.0)]
    july = datetime(2026, 7, 1)
    assert [(hours, clock.zone_name(hours, NOW), clock.zone(clock.zone_name(hours, NOW)).utcoffset(july).total_seconds()
             / 3600) for hours, _, _ in table] == table
    assert str(clock.zone("")) == "UTC"


def test_the_zone_read_again_at_every_look_writes_nothing_to_the_log(monkeypatch, caplog) -> None:
    # What the library writes each time on a Linux whose two zone files differ (tzlocal.unix).
    monkeypatch.setattr(tzlocal, "reload_localzone",
                        lambda: logging.getLogger("tzlocal").warning("/etc/timezone is deprecated"))
    clock.reread_zone()
    assert caplog.records == []


def test_a_zone_changed_while_the_app_runs_is_the_models_clock_too(monkeypatch) -> None:
    monkeypatch.setenv(clock.DESKTOP_ENV, "1")
    monkeypatch.delenv("PERSONA_TZ_OFFSET_HOURS", raising=False)
    try:
        for zone, offset in (("Asia/Tokyo", "UTC+09:00"), ("Asia/Kathmandu", "UTC+05:45")):
            monkeypatch.setenv("TZ", zone)
            clock.reread_zone()
            assert clock.zone_name(None, NOW) == zone == str(clock.env_tz())
            assert offset in TextProcessing._current_time_str()
        # A TZ that is no zone's name: the computer's own zone is read, and nothing is raised.
        monkeypatch.setenv("TZ", "JST-9")
        clock.reread_zone()
        assert clock.zone_name(None, NOW) != "Asia/Kathmandu"
    finally:
        monkeypatch.undo()
        clock.reread_zone()


def test_a_blank_offset_defaults_as_it_did(in_los_angeles, monkeypatch) -> None:
    # (the desktop app, the language asked with, AGENT_LANG) -> hours
    table = [("", None, "", -8.0), ("", None, "zh", 8.0), ("", "zh", "", 8.0), ("", "zh-TW", "", 8.0),
             ("", "en", "zh", -8.0), ("", "ja", "", -8.0), ("", "zh_CN", "", 8.0),
             ("1", None, "zh", -8.0), ("1", "zh", "", -8.0), ("1", "zh_CN", "zh", -8.0)]
    found = []
    for desktop, lang, env_lang, _ in table:
        monkeypatch.setenv(clock.DESKTOP_ENV, desktop)
        monkeypatch.setenv("AGENT_LANG", env_lang)
        found.append((desktop, lang, env_lang, clock.default_tz_offset(lang)))
    assert found == table
