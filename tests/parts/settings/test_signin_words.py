"""The sign-in words a person sees (panels/signins.py, web/signin.py, web/connect.py): the column beside the page,
Settings' suggested request and the chat's remark come from the `signin` locale namespace in the interface's
language, any of the ten; the lines for the model stay English."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.feed import reactions as feed
from mibo.panels import signin as callback
from mibo.panels import signins
from mibo.text import i18n
from mibo.text.chatlangs import CODES
from mibo.web import connect, pagejudge, platforms, signin
from mibo.window import signwatch

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
PAGE = "https://www.zhihu.com/question/1"
# Han, kana and hangul: what a line for the model or a module's own text never holds.
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


class Pane:
    """The pane as the column's wait sees it: a page on PAGE with no sign-in link, and the run's steps."""

    def __init__(self) -> None:
        self.op = {"steps": [{"state": "doing", "text": ""}]}
        self.said: list[str] = []
        self.ended: list[tuple[str, str]] = []

    def address(self) -> str:
        return PAGE

    def cdp(self, method: str, params: dict, timeout: float = 0) -> dict:
        return {"result": {"value": {"chars": 40, "password": False}}}

    def op_said(self, text: str) -> None:
        self.said.append(text)

    def op_end(self, how: str, text: str) -> None:
        self.ended.append((how, text))

    def _tell_op(self) -> None:
        pass


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    value = welcome.Workspace(tmp_path / "home")
    yield value
    value.close()


@pytest.fixture
def client(workspace, monkeypatch):
    held = {"bilibili.com": {"SESSDATA", "DedeUserID"}, "news.example": {"sid"}}
    monkeypatch.setattr(signwatch, "Profile", lambda pane: SimpleNamespace(names=lambda: held))
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(pane=SimpleNamespace(), is_own_page=lambda key: True)
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.parametrize("code", CODES)
def test_the_column_waits_in_the_interface_language(code: str, tmp_path: Path) -> None:
    pane = Pane()
    signins.Waiting(tmp_path).begin(pane, "sign_in", code)
    host = "www.zhihu.com"
    wait = pane.op["wait"]
    assert wait["say"] == i18n.t("signin.col.sayAccount", code, host=host)
    assert (wait["go"], wait["pass"]) == (i18n.t("signin.col.go", code), i18n.t("signin.col.pass", code))
    assert pane.said == [i18n.t("signin.col.wait", code, host=host)]
    check = Pane()
    signins.Waiting(tmp_path).begin(check, "verification", code)
    assert check.op["wait"]["say"] == i18n.t("signin.col.sayCheck", code, host=host)
    assert check.said == [i18n.t("signin.col.check", code, host=host)]


def test_a_judgment_s_own_sentence_stands_over_the_plain_one(tmp_path: Path) -> None:
    pane = Pane()
    signins.Waiting(tmp_path).begin(pane, "sign_in", "de", say="Zhihu zeigt ein Anmeldefenster.")
    assert pane.op["wait"]["say"] == "Zhihu zeigt ein Anmeldefenster."


@pytest.mark.parametrize("code", ["zh", "ja", "ru"])
def test_a_skipped_site_tells_the_model_in_english_and_the_column_in_the_interface_language(code: str,
                                                                                          tmp_path: Path) -> None:
    pane, waiting = Pane(), signins.Waiting(tmp_path)
    waiting.begin(pane, "sign_in", code, own="read")
    assert waiting.skip(pane)
    answer = waiting.poll(pane, 1.0)
    assert answer == {"status": "skipped", "said": signins.SKIPPED.format(host="www.zhihu.com")}
    assert not CJK.search(answer["said"])
    assert pane.op["steps"][-1] == {"state": "done", "text": i18n.t("signin.col.passed", code, host="www.zhihu.com")}
    assert pane.ended == [("stopped", "")]


@pytest.mark.parametrize("code", ["en", "zh", "fr"])
def test_settings_suggests_one_request_for_every_site_in_the_interface_language(code: str, client, workspace,
                                                                                monkeypatch) -> None:
    monkeypatch.setenv("UI_LANG", code)
    desktop = workspace.home / "runtime" / "desktop"
    signin.became(desktop, "https://www.bilibili.com/", "signin")
    signin.became(desktop, "https://news.example/", "signin")
    listing = client.get("/api/signins", headers=HEADERS).json()
    rows = {row["site"]: row for row in listing["sites"]}
    bili = signin.named(signin.hint("bilibili.com"), code)
    assert bili == ("哔哩哔哩" if code == "zh" else "Bilibili")
    assert rows["bilibili.com"]["example"] == i18n.t("signin.exampleAsk", code, site=rows["bilibili.com"]["name"])
    assert rows["news.example"]["example"] == i18n.t("signin.exampleAsk", code, site="news.example")
    assert next(p["name"] for p in listing["picks"] if p["id"] == "bilibili") == bili


def test_the_interface_language_follows_settings_over_the_character_s(workspace, monkeypatch) -> None:
    monkeypatch.setenv("AGENT_LANG", "zh")
    monkeypatch.setenv("UI_LANG", "ko")
    assert signins.ui_lang(workspace.home) == "ko"
    monkeypatch.delenv("UI_LANG")
    assert signins.ui_lang(workspace.home) == "zh"


@pytest.mark.parametrize(("asks", "key"), [("account", "walledAccount"), ("check", "walledCheck")])
def test_a_walled_find_is_remarked_in_the_interface_language(asks: str, key: str, client, workspace,
                                                            monkeypatch) -> None:
    monkeypatch.setenv("UI_LANG", "es")
    told: list[str] = []

    async def judge(page, hints, ask, lang):
        return pagejudge.Verdict(asks, "", "model")

    async def remark(text: str) -> bool:
        told.append(text)
        return True

    monkeypatch.setattr(signin, "page", lambda cdp: {"chars": 40, "password": False})
    monkeypatch.setattr(pagejudge, "judge", judge)
    monkeypatch.setattr(feed, "walled", lambda runtime, item: True)
    monkeypatch.setattr(workspace, "library", lambda: {"find": object()})
    monkeypatch.setattr(workspace, "remark", remark)
    signwatch.heard(SimpleNamespace(_reading={"id": "find"}, op=None, cdp=None), PAGE, {})
    assert told == [i18n.t(f"signin.col.{key}", "es", host="www.zhihu.com")]


def test_the_model_gets_the_site_s_own_request_in_english(tmp_path: Path, monkeypatch) -> None:
    asked: list[tuple] = []

    def ask(op, timeout, **fields):
        asked.append((op, fields))
        return {"status": "in", "site": signin.key(fields["home"])}

    monkeypatch.setattr(signin, "asker", lambda home: ask)
    line = asyncio.run(connect.use(tmp_path, {"site": "bilibili"}, "zh"))
    assert line.startswith("[already signed in]") and f'such as "{signin.example("bilibili.com")}"' in line
    assert signin.example("bilibili.com") == "What have the channels I follow posted lately?"
    # A site the hints do not know gets no example rather than one made up for it.
    line = asyncio.run(connect.use(tmp_path, {"site": "news.example"}, "zh"))
    assert "such as" not in line and not CJK.search(line)


def test_the_hints_keep_one_english_request_and_the_brands_own_names() -> None:
    for row in signin.hints():
        assert list(row["example"]) == ["en"] and row["example"]["en"], row["id"]
    x = signin.hint("x.com")
    assert x["name"] == {"zh": "X", "en": "X"} and "推特" in x["also"]
    assert {platforms.PLATFORMS["apple.com"].name(code) for code in ("zh", "zh-TW", "en")} == {
        "Apple Music · Apple Podcasts"}


def test_the_sign_in_modules_hold_no_interface_words_of_their_own() -> None:
    for module in (signins, callback, connect):
        assert not CJK.search(Path(module.__file__).read_text(encoding="utf-8")), module.__name__
    assert not CJK.search(str(connect.TOOL))
    # web/signin.py: only the page scripts read pages' own words.
    rest = Path(signin.__file__).read_text(encoding="utf-8").replace(signin.CHECK_JS, "").replace(signin.PAGE_JS, "")
    assert not CJK.search(rest)
