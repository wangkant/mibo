"""Dates, times, numbers, sums, lists and addresses on the chat page and the pet by the browser's Intl (CLDR) rules,
in every language alike: the day line and the message time, the model menu's counts and sums, a task's line with
its title quoted the language's way, the pet's offer for dropped words and files, and its browser's start page.
Where an address ends is checked against the server's table (tests/parts/going_out/address_ends.json)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from harness.model import say
from harness.page import measured

pytestmark = pytest.mark.browser

TABLE = json.loads((Path(__file__).resolve().parents[2] / "parts" / "going_out" / "address_ends.json")
                   .read_text(encoding="utf-8"))


def _page(browser, app, lang: str):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    page.page.wait_for_function("() => window.paLinks && window.paKit && window.paScheduleChat")
    return page


def test_the_page_ends_an_address_where_the_server_does(app, browser):
    page = _page(browser, app, "en")
    found = page.page.evaluate("(texts) => texts.map((text) => window.paLinks.urls(text))",
                               [case["text"] for case in TABLE])
    assert found == [case["addresses"] for case in TABLE]
    assert page.errors == []


@pytest.mark.parametrize(("lang", "day", "time"), [
    ("en", "Fri, Nov 21, 2025", "8:05 AM"),
    ("zh", "2025年11月21日周五", "8:05"),
])
def test_the_day_line_and_a_replys_time_are_written_by_the_languages_own_pattern(app, browser, lang, day, time):
    page = _page(browser, app, lang)
    # 8:05 in the morning of Fri 21 Nov 2025 on the browser's clock, a year before the tests'.
    at = page.page.evaluate("() => new Date(2025, 10, 21, 8, 5).getTime() / 1000")

    def with_reply(route) -> None:
        if "after=" in route.request.url:
            route.continue_()
            return
        answer = route.fetch().json()
        answer["messages"] = [{"role": "assistant", "text": "Low tide at dawn.", "seq": 1, "at": at}]
        answer["last"] = 1
        route.fulfill(json=answer)

    page.page.route("**/api/chat/history*", with_reply)
    page.reload()
    page.page.locator(".chat-messages .line .say").first.wait_for()
    assert page.page.locator(".chat-messages .day").first.inner_text() == day
    assert page.page.locator(".chat-messages time").first.inner_text() == time
    assert page.errors == []


@pytest.mark.parametrize(("lang", "line"), [
    ("en", ["Created “Tide walk”", "Daily"]),
    ("zh", ["已创建“Tide walk”", "Daily"]),
    ("ja", ["「Tide walk」を作成しました", "Daily"]),
    ("de", ["„Tide walk“ erstellt", "Daily"]),
])
def test_a_tasks_line_quotes_its_title_the_languages_way(app, browser, lang, line):
    page = _page(browser, app, lang)
    shown = page.page.evaluate("""() => {
        const node = document.createElement("div");
        window.paScheduleChat.decorate(node, {schedule: [{id: "t1", state: "made", title: "Tide walk", rhythm: "Daily"}]},
            () => false);
        return [".out-name", ".out-about"].map((part) => node.querySelector(`.task-note ${part}`).textContent);
    }""")
    assert shown == line


@pytest.mark.parametrize(("lang", "more", "line"), [
    ("en", False, "; other missed runs: 4319"),
    ("en", True, "; other missed runs: more than 50"),
    ("zh", True, "，期间另有超过 50 次未运行"),
])
def test_a_late_runs_line_says_how_many_times_were_missed_or_that_more_were(app, browser, lang, more, line):
    page = _page(browser, app, lang)
    shown = page.page.evaluate("""(task) => {
        const node = document.createElement("div");
        window.paScheduleChat.decorate(node, {task}, () => false);
        return node.querySelector(".task-mark-late").textContent;
    }""", {"id": "t1", "title": "Water", "kind": "remind", "due": 1796000000, "late": True, "offset": 0,
           "missed": 50 if more else 4319, **({"missedMore": True} if more else {})})
    assert shown.endswith(line)


@pytest.mark.parametrize(("lang", "today", "shown"), [
    ("en", {"tokens": 12345, "cost": 0.0042}, "$0.0042"),
    ("en", {"tokens": 12345, "cost": None}, "12.3K"),
    ("zh", {"tokens": 12345, "cost": None}, "1.2万"),
])
def test_the_model_menu_writes_counts_and_sums_by_the_languages_rules(app, turn, browser, lang, today, shown):
    app.post("/api/look/toured")
    measured(app)
    assert turn("Hello", say("Hi.")).status == 200
    page = browser.open(app, lang=lang)

    def with_today(route) -> None:
        answer = route.fetch().json()
        answer["usage"]["today"] = today
        route.fulfill(json=answer)

    page.page.route("**/api/usage*", with_today)
    page.reload()
    page.page.locator(".chat-messages .me").first.wait_for()
    page.page.locator(".chat-dock .mb-pill:visible").click()
    menu = page.page.locator(".mb-menu:visible")
    menu.get_by_text(shown).wait_for()
    assert page.errors == []


def _pet(browser, app, lang: str):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, "/pet", lang=lang, bridge=True, width=560, height=420)
    page.page.wait_for_function("() => document.getElementById('figure').dataset.figure")
    return page


def _drop(page, script: str) -> None:
    page.page.evaluate(f"""() => {{
        const data = new DataTransfer();
        {script}
        document.dispatchEvent(new DragEvent("drop", {{dataTransfer: data, bubbles: true, cancelable: true}}));
    }}""")


def test_dropped_words_are_offered_a_translation_whatever_script_they_are_in(app, browser):
    page = _pet(browser, app, "en")
    _drop(page, 'data.setData("text/plain", "Bonjour à tous, voici la marée du jour.");')
    box = page.page.locator(".box")
    box.wait_for()
    assert box.locator(".box-act").count() == 3
    assert page.errors == []


def test_dropped_files_are_named_as_one_list_the_languages_way(app, browser):
    page = _pet(browser, app, "en")
    _drop(page, """data.items.add(new File(["a"], "tides.txt", {type: "text/plain"}));
        data.items.add(new File(["b"], "pools.txt", {type: "text/plain"}));""")
    page.page.locator(".box-what").wait_for()
    assert page.page.locator(".box-what").inner_text() == "tides.txt and pools.txt"
    assert page.errors == []


def test_the_pets_browser_with_no_page_read_opens_one_start_page_in_every_language(app, browser):
    page = _pet(browser, app, "zh")
    page.page.evaluate("() => document.querySelector('.quick-browser').click()")
    page.page.wait_for_function("() => window.__bridge.some((call) => call[0] === 'browse')")
    assert ["browse", "https://www.bing.com/"] in page.calls()
    assert page.errors == []
