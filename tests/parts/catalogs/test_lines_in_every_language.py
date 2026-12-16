"""The small tables of interface words in the locales' `lines` namespace, read in each of the ten languages: the
subjects' names, the picture-mode sentences, the web steps, the page judge's sentences and the notification of a
question; what a model reads of them is English."""
from __future__ import annotations

import asyncio
import json
import re

import pytest

from mibo.config.settings import AgentSettings
from mibo.engine import schedule_tool
from mibo.feed import reactions as feed
from mibo.feed import roam as roam_mod
from mibo.feed import subjects
from mibo.model.drafting import LANGUAGE_NAMES
from mibo.safety import answered, cardwait
from mibo.see import words as see
from mibo.store import db
from mibo.text import i18n
from mibo.text.chatlangs import CODES
from mibo.web import opsaid, pagefacts, pagejudge

CJK = re.compile("[぀-ヿ㐀-鿿가-힯]")


def _own(key: str, code: str):
    """`key` in `code`'s own catalog, never English's in its place."""
    tree = i18n.catalog(code)
    for part in key.split("."):
        tree = tree.get(part) if isinstance(tree, dict) else None
    return tree


@pytest.mark.parametrize("code", CODES)
def test_every_language_writes_every_line_itself(code):
    english = i18n.catalog("en")["lines"]
    assert all(_own(f"lines.subjects.{key}", code) for key in subjects.SUBJECTS)
    for table in ("see", "webWhy", "web", "pagejudge"):
        assert set(_own(f"lines.{table}", code)) == set(english[table]), table
    assert _own("lines.notice", code)


def test_a_subject_is_found_by_its_name_in_any_language_and_each_name_stands_for_one():
    assert [subjects.catalogued(word) for word in ("science", "Science", "科学", "Wissenschaft", "Ciencia", "Наука")] \
        == ["science"] * 6
    named: dict[str, str] = {}
    for key in subjects.SUBJECTS:
        for word in (key, *subjects.names(key)):
            assert named.setdefault(word.casefold(), key) == key, word
    assert subjects.name("food", "ja") == "グルメ" and subjects.name("food", "zh") == "美食"


def test_the_first_run_offers_its_topics_named_in_the_pages_language():
    assert [row["name"] for row in feed.suggested("de")][:3] == ["Technik", "KI", "Spiele"]
    assert [row["key"] for row in feed.suggested("ko")] == list(subjects.OFFERED)
    assert feed.SUGGESTED["science"] == ("Science", "科学")


def test_a_forgotten_word_takes_the_subject_it_names_in_any_language_out_of_the_snapshots(tmp_path):
    runtime = tmp_path / "runtime"
    with db.at(runtime).write() as conn:
        feed._add(conn, [1.0, "a", "open", "x.example", "article", {"f": {"subj": ["science", "food"]}}])
    assert feed.forget_said(runtime, re.compile("wissenschaft")) == 1
    assert feed.events(runtime)[0][5]["f"]["subj"] == ["food"]


def test_what_a_model_reads_here_is_english():
    assert not CJK.search(subjects.listing())
    assert subjects.listing().splitlines()[0] == "- tech: Tech"
    assert not CJK.search(answered.SYSTEM) and "in any language" in answered.SYSTEM
    assert not CJK.search(json.dumps(schedule_tool.TOOLS, ensure_ascii=False))


@pytest.mark.parametrize("lang, start", [("ja", "Mibo は「W」で Enter を押そうとしています。"),
                                         ("zh-HK", " Mibo 将在“W”中按 Enter。"), ("xx", "Mibo is about to press Enter in W.")])
def test_a_picture_mode_sentence_is_said_in_the_language_else_its_base_else_english(lang, start):
    assert see.say(see.KEY, lang, who=see.spaced(lang, "Mibo"), window="W", key="Enter").startswith(start)


def test_the_web_steps_and_why_one_failed_are_there_in_every_language():
    assert set(opsaid.SAID) == set(opsaid.WHY_SAID) == set(CODES)
    assert all(set(opsaid.SAID[code]) == set(opsaid.SAID["en"]) for code in CODES)
    assert opsaid.SAID["fr"]["click"].format(name="Envoyer") == "Cliquer sur « Envoyer »"
    assert opsaid.reason("[changed] the page moved", "es") == opsaid.WHY_SAID["es"]["changed"]
    assert opsaid.reason("all went well", "ko") == ""


def test_the_page_judge_says_its_own_sentence_in_the_interface_language_and_names_it_to_the_model():
    url = "https://www.example.com/feed"
    assert pagejudge.from_code({"kind": "sign_in"}, url, "de").say == \
        "www.example.com erfordert eine Anmeldung, um diese Seite anzuzeigen."
    assert pagejudge.from_code({}, url, "ja") == pagejudge.Verdict("readable", "", "code")
    asked = []

    async def ask(system, messages):
        asked.append(system)
        return '{"asks": "check"}'
    page = {"url": url, "title": "T", "text": "Prove you are human"}
    verdict = asyncio.run(pagejudge.judge(page, {}, ask, "pt-BR"))
    assert (verdict.asks, verdict.say) == ("check", "www.example.com exige uma verificação humana antes do acesso.")
    assert f"in {LANGUAGE_NAMES['pt-BR']}," in asked[0] and "{lang}" not in asked[0]


class _Window:
    def __init__(self) -> None:
        self.told: list[str] = []

    def notify(self, text: str) -> None:
        self.told.append(text)


class _Loop:
    def run_in_executor(self, executor, fn, *args):
        fn(*args)


class _Workspace:
    def __init__(self, ui: str) -> None:
        self.ui = ui

    def config(self) -> dict:
        return {"UI_LANG": self.ui}


@pytest.mark.parametrize("ui, told", [
    ("ko", "채팅에서 승인 대기 중: 파일 삭제"),
    ("ja", "チャットで承認待ち：delete a file"),
    ("en", "Awaiting approval in the chat: delete a file")])
def test_the_notification_of_a_question_is_in_the_interface_language_with_its_words_else_english(ui, told):
    window = _Window()
    card = cardwait.Card(_Workspace(ui), window=lambda: window)
    card._tell(_Loop(), {"en": "delete a file", "ko": "파일 삭제"})
    assert window.told == [told]


@pytest.mark.parametrize("ui, douyin, bilibili", [("zh", "抖音", "哔哩哔哩"), ("zh-TW", "抖音", "嗶哩嗶哩"),
                                                  ("en", "Douyin", "Bilibili"), ("ja", "Douyin", "Bilibili")])
def test_a_video_site_is_named_as_its_brand_is_written_for_the_reader(monkeypatch, ui, douyin, bilibili):
    monkeypatch.setenv("UI_LANG", ui)
    assert pagefacts.site_name("https://www.iesdouyin.com/share/video/1") == douyin
    assert pagefacts.site_name("https://b23.tv/abc") == bilibili
    assert pagefacts.site_name("https://www.example.org/a") == "example.org"


class _Agent:
    def __init__(self, lang: str) -> None:
        self.settings = AgentSettings(api_key="k", roam_enabled=True)
        self.agent_lang = self.chat_lang = lang


@pytest.mark.parametrize("lang", ["ja", "ru"])
def test_a_walk_with_no_topic_searches_an_offered_subject_named_in_the_readers_language(tmp_path, lang):
    walker = roam_mod.Roam(_Agent(lang), home=tmp_path / "home", runtime=tmp_path / "runtime")
    plan = walker._plan()
    words = {words for _, _, intent, words in plan.sources if intent in ("web", "search")}
    offered = {subjects.name(k, lang) for key in subjects.OFFERED for k in subjects.under(key)}
    assert plan.topic == "" and len(words) == 1 and words <= offered
