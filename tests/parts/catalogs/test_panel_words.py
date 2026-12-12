"""The words of a lookup's report, of scheduled tasks and of turning an ability on come from the catalogs
(panels.*) in every interface language, days, months and dates as CLDR's abbreviated formats write them
(CLDR 48 through ICU 78); what the model reads of them is English whatever the chat's language."""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from mibo import browsed, life, loop, pastchats, turnon
from mibo import schedule as sd
from mibo.chatlangs import CODES
from mibo.dm import DirectMessages
from mibo.panels import compose
from mibo.roam import WEB

TZ = ZoneInfo("Asia/Shanghai")
# Monday 7 December 2026, 10:00 in Shanghai.
NOW = datetime(2026, 12, 7, 10, 0, tzinfo=TZ).timestamp()
EIGHT_PM = datetime(2026, 12, 7, 20, 0, tzinfo=TZ).timestamp()
NEXT_YEAR = datetime(2027, 3, 2, 8, 5, tzinfo=TZ).timestamp()
# Each shape of rhythm, and what the model is told of it.
RHYTHMS = [
    ({"repeat": "once", "at": EIGHT_PM}, "Once · Mon 7 Dec 20:00"),
    ({"repeat": "every", "minutes": 60}, "Hourly"),
    ({"repeat": "every", "minutes": 180}, "Every 3 hours"),
    ({"repeat": "every", "minutes": 45}, "Every 45 minutes"),
    ({"repeat": "daily", "time": "08:00"}, "Daily 08:00"),
    ({"repeat": "weekdays", "time": "08:00"}, "Weekdays 08:00"),
    ({"repeat": "weekly", "days": [0, 2, 4], "time": "08:00"}, "Mon, Wed, Fri 08:00"),
    ({"repeat": "weekly", "days": list(range(7)), "time": "08:00"}, "Daily 08:00"),
    ({"repeat": "monthly", "day": -1, "time": "08:00"}, "Last day of each month 08:00"),
    ({"repeat": "monthly", "day": 15, "time": "08:00"}, "Monthly on day 15 08:00"),
    ({"repeat": "rrule", "rrule": "FREQ=DAILY;INTERVAL=3", "time": "08:00"}, "Every 3 days 08:00"),
    ({"repeat": "rrule", "rrule": "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH", "time": "08:00"},
     "Every 2 weeks on Mon, Thu 08:00"),
    ({"repeat": "rrule", "rrule": "FREQ=YEARLY;BYMONTH=3;BYMONTHDAY=2", "time": "08:00"}, "Every year on 2 Mar 08:00"),
    ({"repeat": "rrule", "rrule": "FREQ=MONTHLY;BYDAY=1MO", "time": "08:00"}, "Custom 08:00 (FREQ=MONTHLY;BYDAY=1MO)"),
]


@pytest.fixture(autouse=True)
def _monday(monkeypatch):
    monkeypatch.setattr(life, "clock", lambda: NOW)


@pytest.mark.parametrize(("rule", "english"), RHYTHMS)
def test_the_model_reads_each_rhythm_in_english_and_the_page_in_every_language_from_the_catalog(rule, english):
    assert sd.describe_en(rule, TZ) == english
    for code in CODES:
        said = sd.describe(rule, TZ, code)
        assert said and "panels." not in said and "{" not in said, (code, said)


def test_the_chinese_rhythms_and_times_read_as_they_always_have():
    said = [sd.describe(rule, TZ, "zh") for rule, _ in RHYTHMS]
    assert said == ["仅一次 · 12月7日 周一 20:00", "每小时", "每 3 小时", "每 45 分钟", "每天 08:00", "每个工作日 08:00",
                    "每周一、三、五 08:00", "每天 08:00", "每月最后一天 08:00", "每月 15 日 08:00", "每 3 天 08:00",
                    "每 2 周的周一、四 08:00", "每年 3月2日 08:00", "自定义周期 08:00（FREQ=MONTHLY;BYDAY=1MO）"]
    assert sd.when_text(NEXT_YEAR, TZ, "zh") == "2027年3月2日 周二 08:05"


def test_dates_follow_each_languages_abbreviated_cldr_pattern_and_the_model_keeps_its_own():
    # Intl.DateTimeFormat(code, {weekday: "short", day: "numeric", month: "short", hour: "2-digit",
    # minute: "2-digit", hourCycle: "h23"}) in Node 24 (ICU 78.2, CLDR 48) gives these.
    shown = {"en": "Mon, Dec 7, 20:00", "de": "Mo., 7. Dez., 20:00", "fr": "lun. 7 déc., 20:00",
             "es": "lun, 7 dic, 20:00", "pt-BR": "seg., 7 de dez., 20:00", "ru": "пн, 7 дек., 20:00",
             "ja": "12月7日(月) 20:00", "ko": "12월 7일 (월) 20:00", "zh-TW": "12月7日週一 20:00"}
    assert {code: sd.when_text(EIGHT_PM, TZ, code) for code in shown} == shown
    assert sd.when_text(NEXT_YEAR, TZ, "de") == "Di., 2. März 2027, 08:05"
    assert sd.when_text(NEXT_YEAR, TZ, "ru") == "вт, 2 мар. 2027 г., 08:05"
    assert (sd.when_en(EIGHT_PM, TZ), sd.when_en(NEXT_YEAR, TZ)) == ("Mon 7 Dec 20:00", "Tue 2 Mar 2027 08:05")


def test_counts_take_each_languages_plural_form():
    every = [sd.describe({"repeat": "every", "minutes": n}, TZ, "ru") for n in (1, 3, 5)]
    assert every == ["Каждую 1 минуту", "Каждые 3 минуты", "Каждые 5 минут"]
    assert sd.describe({"repeat": "every", "minutes": 1}, TZ, "en") == "Every minute"


def test_a_lookups_report_says_what_it_read_and_why_places_were_not_read_in_the_interfaces_language():
    brought = {"w": "银杏", "read": 3, "kept": 2, "missed": []}
    missed = {"w": "银杏", "read": 1, "kept": 0, "missed": [
        [WEB, "none"], ["a.com", "sign_in"], ["b.com", "sign_in"], ["c.com", "unread"], ["d.com", ""]]}
    assert compose.report(brought, "zh") == "已浏览“银杏”：阅读 3 个网页，找到 2 条内容。"
    assert compose.report(missed, "zh") == ("已浏览“银杏”：阅读 1 个网页，未找到相关内容（网页搜索无相关结果；"
                                            "a.com、b.com需要登录；c.com、d.com无法打开）。可更换关键词后重试。")
    assert compose.report(missed, "en") == (
        "Browsed “银杏”: read 1 page, no relevant content found (the web search returned no relevant results; a.com, "
        "b.com asks to sign in; c.com, d.com could not be opened). Try other keywords.")
    assert compose.report({**brought, "kept": 1}, "ru").endswith("прочитаны 3 страницы, найден 1 материал.")
    for code in CODES:
        said = compose.report(missed, code) + compose.report({**missed, "read": 0}, code) + compose.report(brought, code)
        assert "panels." not in said and "{" not in said, code


@pytest.mark.skipif(sys.platform != "win32", reason="the screenshot is taken on Windows only")
@pytest.mark.parametrize(("sent", "settings", "hint"), [("zh-TW", {"UI_LANG": "en"}, "zh-TW"), ("pt_br", {}, "pt-BR"),
                                                        ("", {"UI_LANG": "ko"}, "ko")])
def test_the_screenshots_hint_is_in_the_pages_language_else_the_interfaces(monkeypatch, sent, settings, hint):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    asked = []
    monkeypatch.setattr(compose, "snip", lambda lang: asked.append(lang))
    monkeypatch.setattr(compose.today, "report_to", lambda tell: None)
    app = FastAPI()
    app.state.window = SimpleNamespace()

    async def body(request):
        return await request.json()
    compose.mount(app, SimpleNamespace(home="", config=lambda: settings), body)
    assert TestClient(app).post("/api/compose/capture", json={"lang": sent}).json() == {"picture": ""}
    assert asked == [hint]


def test_the_question_to_turn_an_ability_on_is_in_every_language_and_its_chinese_and_english_as_before(monkeypatch):
    monkeypatch.setenv("PERSONA_NAME", "Mibo")
    card = turnon.card_of("programs")
    assert set(card) == {"type", "feature", *CODES}
    assert card["zh"]["title"] == "开启“其他程序”？" and card["en"]["title"] == "Turn on Other programs?"
    assert card["zh"]["lines"] == ["开启后，仅当你在对话中提出要求时，Mibo才会查看或操作本机上的其他程序。发送、发布等操作经自动审查"
                                   "对照你的消息核对后执行；删除、付款和更改账号每次均需你确认，可随时按 Esc 停止。密码管理器、终端、"
                                   "系统设置和付款程序始终不会被操作。"]
    assert all("Mibo" in card[code]["lines"][0] and card[code]["title"].endswith(("?", "？")) for code in CODES)


@pytest.mark.parametrize(("ui", "status", "what", "told"), [
    ("de", "on", "„Andere Programme“ eingeschaltet", "Turned on Other programs"),
    ("zh", "declined", "未开启“其他程序”", "Other programs not turned on"),
    ("en", "on", "Turned on Other programs", None),
])
def test_turning_on_shows_its_step_in_the_interfaces_language_and_tells_the_model_in_english(
        monkeypatch, ui, status, what, told):
    monkeypatch.setenv("UI_LANG", ui)
    monkeypatch.setattr(browsed, "_ask", lambda *args, **kwargs: {"status": status})
    lookups = loop.ChatLookups(None, "c")
    asyncio.run(turnon.use(SimpleNamespace(), "programs", "", lookups))
    (step,) = lookups.trace
    assert (step["what"], step.get("told")) == (what, told)


def test_a_cut_without_a_summary_tells_the_model_in_english_whatever_the_chats_language():
    agent = SimpleNamespace(chat_lang="zh", _prompt_tz=lambda: TZ)
    day = datetime(2026, 12, 1, 9, tzinfo=TZ).timestamp()
    span = [{"role": "user", "content": "你好", "t": day}, {"role": "assistant", "content": "你好", "t": day + 86400}]
    line = DirectMessages._cut_without_summary(agent, span)
    assert line == f"(The conversation of 2026-12-01 to 2026-12-02 is not in this checkpoint; {pastchats.NAME} finds it.)"
    assert DirectMessages._cut_without_summary(agent, span[:1]).startswith("(The conversation of 2026-12-01 is not")
    assert "before" in DirectMessages._cut_without_summary(agent, [{"role": "user", "content": "x"}])
