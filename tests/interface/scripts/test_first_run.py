"""The first run (onboard.js) walked as a person walks it, against the app: five steps in order, the screens
following the language picked at once, and each choice kept where the app reads it after."""
from __future__ import annotations

import re

import pytest
from harness.page import measured

from mibo.panels import feedpage
from mibo.store import settingsfile
from mibo.text import i18n

pytestmark = pytest.mark.browser


def test_the_first_run_walks_five_steps_and_keeps_each_choice(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    now = p.locator(".onboard-dot-now .onboard-dot-name")
    following = p.locator(".onboard-next")

    p.locator(".onboard-lang[lang='zh']").click()
    now.filter(has_text="语言").wait_for()
    following.click()

    now.filter(has_text="角色").wait_for()
    p.locator(".pac-card").nth(1).click()
    p.locator(".pac-card:nth-child(2)[aria-pressed='true']").wait_for()
    following.click()

    now.filter(has_text="模型").wait_for()
    p.locator(".onboard-connected").wait_for()
    following.click()

    now.filter(has_text="喜好").wait_for()
    p.locator(".onboard-add .onboard-field").fill("潮汐")
    p.locator(".onboard-add .onboard-field").press("Enter")
    p.locator(".onboard-chip[data-name='潮汐'][aria-pressed='true']").wait_for()
    # A platform read without signing in, and one read only after it, which brings the notice on reading the
    # person's own feed there, under the row; a no leaves the line, and the next such pick asks again.
    p.locator(".onboard-chip[data-key='bilibili.com']").click()
    assert p.locator(".onboard-platforms-note").count() == 0 and p.locator(".onboard-reading").count() == 0
    p.locator(".onboard-chip[data-key='douyin.com']").click()
    notice = p.locator(".onboard-platforms .onboard-reading")
    notice.locator(".onboard-reading-title", has_text="推荐流").wait_for()
    assert p.locator("dialog[open]").count() == 0
    notice.locator(".onboard-reading-no").click()
    p.locator(".onboard-platforms-note").wait_for()
    assert notice.count() == 0
    p.locator(".onboard-chip[data-key='weibo.com']").click()
    notice.locator(".onboard-reading-yes").click()
    p.locator(".onboard-platforms-note").wait_for()
    p.locator(".onboard-chip[data-key='kuaishou.com']").click()
    assert notice.count() == 0
    following.click()

    now.filter(has_text="关于你").wait_for()
    following.click()
    p.locator(".chat-input:visible").wait_for()

    assert p.locator("#onboard-view").is_hidden()
    assert app.get("/api/look").json()["toured"] is True
    settings = settingsfile.values(app.home)
    assert (settings["AGENT_LANG"], settings["UI_LANG"]) == ("zh", "zh")
    interests = app.get("/api/feed/interests?lang=zh").json()
    assert "潮汐" in interests["topics"]
    assert interests["platforms"] == ["bilibili.com", "douyin.com", "weibo.com", "kuaishou.com"]
    assert interests["agreed"] is True
    assert {"key": "douyin.com", "name": "抖音", "reach": "signin", "connected": False} in interests["platformsOffered"]
    assert app.get("/api/characters").json()["chosen"] != "mibo"
    assert page.errors == [] and page.refused == []


def test_a_platform_picked_in_the_tour_stays_through_a_language_change_and_is_dropped_by_skip(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    now = p.locator(".onboard-dot-now .onboard-dot-name")
    following = p.locator(".onboard-next")

    p.locator(".onboard-lang[lang='en']").click()
    now.filter(has_text="Language").wait_for()
    for _ in range(3):
        following.click()
    # YouTube is past the first few an English reader is offered: it comes with "More".
    assert p.locator(".onboard-chip[data-key='youtube.com']").count() == 0
    p.locator(".onboard-chip-quiet").click()
    youtube = p.locator(".onboard-chip[data-key='youtube.com']")
    youtube.click()
    assert youtube.get_attribute("aria-pressed") == "true"

    for _ in range(3):
        p.locator(".onboard-foot .onboard-back").click()
    p.locator(".onboard-lang[lang='zh']").click()
    now.filter(has_text="语言").wait_for()
    for _ in range(3):
        following.click()
    p.locator(".onboard-chip[data-key='youtube.com'][aria-pressed='true']").wait_for()
    p.locator(".onboard-chip[data-key='douyin.com'] span").filter(has_text="抖音").wait_for()

    p.locator(".onboard-skip").click()
    now.filter(has_text="关于你").wait_for()
    assert app.get("/api/feed/interests?lang=zh").json()["platforms"] == []
    assert page.errors == [] and page.refused == []


def test_a_no_on_the_notice_keeps_the_pick_a_preference_and_skip_drops_a_yes(app, browser, monkeypatch):
    # No finds are waited for: this is the notice's no, yes and Skip; the five steps' test keeps the wait.
    monkeypatch.setattr(feedpage, "FIRST_WAIT_S", 0)
    measured(app)
    page = browser.open(app)
    p = page.page
    now = p.locator(".onboard-dot-now .onboard-dot-name")
    following = p.locator(".onboard-next")
    p.locator(".onboard-lang[lang='zh']").click()
    now.filter(has_text="语言").wait_for()
    for _ in range(3):
        following.click()
    now.filter(has_text="喜好").wait_for()
    p.locator(".onboard-chip[data-key='douyin.com']").click()
    p.locator(".onboard-reading-no").click()
    following.click()
    now.filter(has_text="关于你").wait_for()
    interests = app.get("/api/feed/interests?lang=zh").json()
    assert interests["platforms"] == ["douyin.com"] and interests["agreed"] is False

    # Back at the platforms, a yes given and then the step skipped is not kept.
    p.locator(".onboard-foot .onboard-back").click()
    now.filter(has_text="喜好").wait_for()
    p.locator(".onboard-chip[data-key='weibo.com']").click()
    p.locator(".onboard-reading-yes").click()
    p.locator(".onboard-skip").click()
    now.filter(has_text="关于你").wait_for()
    assert app.get("/api/feed/interests?lang=zh").json()["agreed"] is False
    assert page.errors == [] and page.refused == []


def test_a_sample_find_with_no_picture_is_the_text_card(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    finds = [{"id": "a" * 16, "kind": "article", "title": "没有封面的文章", "site": "shore.example", "words": "", "text": "一段说明。",
              "picture": ""},
             {"id": "b" * 16, "kind": "article", "title": "封面取不到的文章", "site": "shore.example", "words": "", "text": "",
              "picture": "/api/library/picture/" + "b" * 16}]
    p.route("**/api/feed/first*", lambda route: route.fulfill(json={"items": finds}))
    now = p.locator(".onboard-dot-now .onboard-dot-name")
    p.locator(".onboard-lang[lang='zh']").click()
    now.filter(has_text="语言").wait_for()
    for _ in range(3):
        p.locator(".onboard-next").click()
    now.filter(has_text="喜好").wait_for()
    p.locator(".onboard-next").click()
    card = p.locator(".onboard-find")
    card.filter(has_text="没有封面的文章").wait_for()
    assert "onboard-find-plain" in card.get_attribute("class") and card.locator(".onboard-find-media").count() == 0
    p.locator(".onboard-find-no").click()
    card.filter(has_text="封面取不到的文章").wait_for()
    p.locator(".onboard-find-plain").wait_for()
    assert card.locator(".onboard-find-media").count() == 0
    assert page.errors == [] and page.refused == []


def _unconfigured(app) -> None:
    """A home with no model yet, as a fresh install's first run finds it."""
    settingsfile.write(app.home, {"LLM_API_KEY": "", "LLM_BASE_URL": "", "LLM_MODEL": ""})
    assert app.get("/api/state").json()["configured"] is False


def _to_model_step(p) -> None:
    now = p.locator(".onboard-dot-now .onboard-dot-name")
    p.locator(".onboard-lang[lang='zh']").click()
    now.filter(has_text="语言").wait_for()
    p.locator(".onboard-next").click()
    now.filter(has_text="角色").wait_for()
    p.locator(".onboard-next").click()
    now.filter(has_text="模型").wait_for()


def _to_last_step(p) -> None:
    _to_model_step(p)
    p.locator(".onboard-connected").wait_for()
    p.locator(".onboard-next").click()
    p.locator(".onboard-dot-now .onboard-dot-name").filter(has_text="喜好").wait_for()
    p.locator(".onboard-skip").click()
    p.locator(".onboard-dot-now .onboard-dot-name").filter(has_text="关于你").wait_for()


def test_the_model_steps_main_button_connects_the_key_typed(app, browser, key_accepted):
    _unconfigured(app)
    page = browser.open(app)
    p = page.page
    _to_model_step(p)
    following, skip = p.locator(".onboard-next"), p.locator(".onboard-skip")
    assert (following.inner_text(), skip.inner_text()) == ("连接并继续", "稍后连接")
    # One main button: the chooser's own is not drawn beside the card's.
    assert p.locator(".mp-foot .setup-button-primary:visible").count() == 0
    p.locator(".setup-secret-input").fill("sk-first-run-typed-key-0001")
    # Where the key stays and where the model's service is are in sight before it is sent.
    assert p.locator(".mp-chooser .setup-fine:visible").first.is_visible()
    following.click()
    p.locator(".onboard-dot-now .onboard-dot-name").filter(has_text="喜好").wait_for()
    assert app.get("/api/state").json()["configured"] is True
    assert page.errors == [] and page.refused == []


def test_connecting_later_leaves_the_model_unset_and_saves_nothing(app, browser):
    _unconfigured(app)
    page = browser.open(app)
    p = page.page
    posted = []
    p.on("request", lambda r: posted.append(r.url) if r.method == "POST" and r.url.split("?")[0].endswith("/api/config") else None)
    _to_model_step(p)
    # With nothing typed, the main button says why it cannot connect and stays on the step.
    p.locator(".onboard-next").click()
    p.locator(".mp-chooser .setup-error:visible").first.wait_for()
    assert p.locator(".onboard-dot-now .onboard-dot-name").inner_text() == "模型"
    p.locator(".onboard-skip").click()
    p.locator(".onboard-dot-now .onboard-dot-name").filter(has_text="喜好").wait_for()
    assert posted == [] and app.get("/api/state").json()["configured"] is False
    assert page.errors == []


def test_words_not_told_are_sent_only_on_save_and_kept_when_the_save_fails(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    told = []
    p.on("request", lambda r: told.append(r.post_data) if r.url.endswith("/api/profile/answer") else None)
    _to_last_step(p)
    following, skip = p.locator(".onboard-next"), p.locator(".onboard-skip")
    p.locator(".onboard-tell-field").fill("最近在学做饭")
    assert (following.inner_text(), skip.inner_text()) == ("保存并完成", "不保存")
    p.route("**/api/profile/answer", lambda r: r.fulfill(status=500, content_type="application/json",
                                                         body='{"error": "generic"}'))
    following.click()
    p.locator(".onboard-tell .onboard-error:visible").wait_for()
    # The words stay in the box, the first run stays, and nothing is kept as done.
    assert p.locator(".onboard-tell-field").input_value() == "最近在学做饭"
    assert p.locator("#onboard-view").is_visible() and app.get("/api/look").json()["toured"] is False
    p.unroute("**/api/profile/answer")
    p.route("**/api/profile/answer", lambda r: r.fulfill(status=200, content_type="application/json",
                                                         body='{"rewritten": false}'))
    following.click()
    p.locator(".chat-input:visible").wait_for()
    assert len(told) == 2 and app.get("/api/look").json()["toured"] is True
    assert page.errors == []


def test_dont_save_finishes_without_sending_the_words(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    told = []
    p.on("request", lambda r: told.append(r.url) if r.url.endswith("/api/profile/answer") else None)
    _to_last_step(p)
    p.locator(".onboard-tell-field").fill("还没想好要不要说")
    p.locator(".onboard-skip").click()
    p.locator(".chat-input:visible").wait_for()
    assert told == [] and app.get("/api/look").json()["toured"] is True
    assert page.errors == []


# The class, frame and strokes of the first icon under a node.
ICON = """(node) => {
  const icon = node.querySelector("svg");
  return [icon.getAttribute("class"), icon.getAttribute("viewBox"), icon.getAttribute("aria-hidden"),
    [...icon.children].map((path) => path.getAttribute("d"))];
}"""
TICK = "M5 12.5l4.2 4.2L19 7"


def test_words_told_show_under_a_tick_as_kept_and_edit_gives_them_back_to_the_box(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    _to_last_step(p)
    p.route("**/api/profile/answer", lambda r: r.fulfill(status=200, content_type="application/json",
                                                         body='{"rewritten": false}'))
    p.locator(".onboard-tell-field").fill("最近在学做饭")
    p.locator(".onboard-tell-button").click()
    box = p.locator(".onboard-told")
    box.wait_for()
    words = p.evaluate("paI18n.words('onboard')")
    mark = box.locator(".onboard-connected-mark")
    assert mark.inner_text() == words["told"]
    assert mark.evaluate(ICON) == ["onboard-icon", "0 0 24 24", "true", [TICK]]
    assert box.locator(".onboard-told-text").inner_text() == "最近在学做饭"
    # Not rewritten: kept for the next memory consolidation, which the box says.
    assert box.locator(".onboard-row-about").inner_text() == words["toldLater"]
    box.locator(".onboard-back").get_by_text(words["tellAgain"]).click()
    assert p.locator(".onboard-tell-field").input_value() == "最近在学做饭" and box.count() == 0
    assert page.errors == []


def test_a_first_run_that_could_not_be_kept_stays_says_so_and_tries_again(app, browser):
    measured(app)
    page = browser.open(app)
    p = page.page
    _to_last_step(p)
    p.route("**/api/look/toured", lambda r: r.fulfill(status=500, content_type="application/json",
                                                      body='{"error": "generic"}'))
    p.locator(".onboard-next").click()
    p.locator(".onboard-need-error:visible").wait_for()
    assert p.locator("#onboard-view").is_visible() and app.get("/api/look").json()["toured"] is False
    p.unroute("**/api/look/toured")
    p.locator(".onboard-next").click()
    p.locator(".chat-input:visible").wait_for()
    assert app.get("/api/look").json()["toured"] is True
    page.reload()
    assert p.locator("#onboard-view").is_hidden()
    assert page.errors == []


@pytest.mark.parametrize(("start", "picked", "step"), [("en", "zh", "角色"), ("zh", "en", "Character")])
def test_the_characters_lines_follow_the_language_picked_on_the_first_step(app, browser, start, picked, step):
    settingsfile.write(app.home, {"AGENT_LANG": start, "UI_LANG": start})
    measured(app)
    page = browser.open(app)
    p = page.page
    p.locator(f".onboard-lang[lang='{picked}']").click()
    p.locator(f".onboard-lang[lang='{picked}'][aria-pressed='true']").wait_for()
    p.locator(".onboard-next").click()
    p.locator(".onboard-dot-now .onboard-dot-name").filter(has_text=step).wait_for()
    line = re.split(r"[:：]", i18n.t("catalog.characters.mibo", picked), maxsplit=1)[-1].strip()
    p.locator(".pac-card").filter(has_text=line).wait_for()
    assert page.errors == []
