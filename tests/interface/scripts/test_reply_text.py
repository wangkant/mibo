"""The character's words as the chat draws them (chat.js, markdown-it): the tables, nested lists and code a cheap
model writes come out as tables, lists and code; what a reply holds of HTML, a script or a javascript: link shows
as text and runs nothing; a picture's address is a link and nothing is fetched; addresses stop at Chinese
punctuation; __init__, C:\\Users and 2 * 3 stay as written; a reply stopped inside its code still shows the code; a
click on an address the chat was not given shows the whole address first and opens it only on “Open”."""
from __future__ import annotations

import re

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser
# A time the replies were said at (seconds), as a kept chat stores it.
SAID_AT = 1_763_700_000


def _replies(browser, app, *texts: str, lang: str = ""):
    """The page, in `lang` when one is named, with `texts` as the character's replies in the main chat's history, in
    order; links unread."""
    app.post("/api/look/toured")
    measured(app)

    def with_replies(route) -> None:
        # The page's later asks are for what came since: nothing more.
        if "after=" in route.request.url:
            route.continue_()
            return
        answer = route.fetch().json()
        answer["messages"] = [{"role": "assistant", "text": text, "seq": n, "at": SAID_AT + n}
                              for n, text in enumerate(texts, 1)]
        answer["last"] = len(texts)
        route.fulfill(json=answer)

    def answers(p) -> None:
        p.route("**/api/chat/history*", with_replies)
        # The page asks the app to read each linked page; here none is read.
        p.route("**/api/link/preview*", lambda route: route.fulfill(json={"ok": False}))
        p.route("**/api/link/icon*", lambda route: route.fulfill(json={}))
    page = browser.open(app, lang=lang, first=answers)
    says = page.page.locator(".chat-messages .line .say")
    says.nth(len(texts) - 1).wait_for()
    return page, [says.nth(n) for n in range(len(texts))]


def _html(node) -> str:
    return node.evaluate("(n) => n.innerHTML")


def test_a_table_is_drawn_as_a_table_with_its_columns_aligned(app, browser):
    page, (drawn,) = _replies(browser, app,
                              "| 方案 | 价格 | 说明 |\n|------|-----:|:----:|\n| 基础版 | ¥99 | 适合个人 |\n"
                              "| 专业版 | ¥299 | 含 `API` |")
    table = drawn.locator(".say-table table")
    assert table.locator("th").all_inner_texts() == ["方案", "价格", "说明"]
    assert table.locator("tbody tr").count() == 2
    assert table.locator("td code").inner_text() == "API"
    aligned = table.locator("tbody tr").first.locator("td").evaluate_all(
        "(cells) => cells.map((c) => getComputedStyle(c).textAlign)")
    assert aligned[1:] == ["right", "center"]
    # A line under each row but the last and no box; the first column begins where the words of the reply do.
    lines = table.locator("tr").evaluate_all("(rows) => rows.map((row) => [...new Set([...row.cells].map((c) => { "
        "const style = getComputedStyle(c); return [style.borderLeftWidth, style.borderTopWidth, style.borderRightWidth, "
        "style.borderBottomWidth].join(' '); }))])")
    assert lines == [["0px 0px 0px 1px"], ["0px 0px 0px 1px"], ["0px 0px 0px 0px"]]
    assert table.locator("th").first.evaluate("(cell) => getComputedStyle(cell).paddingLeft") == "0px"
    assert page.errors == []


def test_a_nested_list_keeps_its_levels(app, browser):
    page, (drawn,) = _replies(browser, app,
                              "今天的安排：\n\n1. **上午**\n   - 跑步 30 分钟\n   - 吃早餐\n2. **下午**\n   - 写报告\n"
                              "     - 先列提纲\n3. 晚上休息")
    top = drawn.locator(":scope > ol > li")
    assert top.count() == 3
    assert top.nth(0).locator(":scope > strong").inner_text() == "上午"
    assert top.nth(0).locator(":scope > ul > li").all_inner_texts() == ["跑步 30 分钟", "吃早餐"]
    assert top.nth(1).locator(":scope > ul > li > ul > li").inner_text() == "先列提纲"
    assert page.errors == []


def test_code_with_its_language_is_drawn_as_code_with_a_copy_button(app, browser):
    page, (drawn,) = _replies(browser, app,
                              "可以这样写：\n\n```python\ndef add(a, b):\n    return a + b\n```\n\n运行即可。")
    box = drawn.locator(".code")
    assert box.locator(".code-lang").inner_text() == "python"
    assert box.locator("pre code").evaluate("(n) => n.textContent") == "def add(a, b):\n    return a + b"
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    box.locator(".code-copy").click()
    # Windows' clipboard gives the lines back with \r\n.
    copied = page.page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n")
    assert copied == "def add(a, b):\n    return a + b"
    assert [p.inner_text() for p in drawn.locator(":scope > p").all()] == ["可以这样写：", "运行即可。"]
    assert page.errors == []


def test_a_reply_stopped_inside_its_code_still_shows_the_code(app, browser):
    page, (drawn,) = _replies(browser, app, "代码如下：\n\n```js\nconst a = 1;\nconst b")
    assert drawn.locator(".code pre code").evaluate("(n) => n.textContent") == "const a = 1;\nconst b"
    assert page.errors == []


def test_an_address_stops_at_chinese_punctuation_and_opens_as_every_link_does(app, browser):
    page, (drawn,) = _replies(browser, app,
                              "详情见 https://example.com/docs/start，也可以看（https://example.org/faq）。")
    links = drawn.locator("a")
    assert links.evaluate_all("(ns) => ns.map((n) => [n.href, n.target, n.textContent])") == [
        ["https://example.com/docs/start", "_blank", "example.com"],
        ["https://example.org/faq", "_blank", "example.org"]]
    assert drawn.inner_text() == "详情见 example.com，也可以看（example.org）。"
    assert page.errors == []


def test_html_and_scripts_in_a_reply_show_as_text_and_run_nothing(app, browser):
    words = "这是<b>加粗</b>吗？<script>window.__ran = 1</script><img src=x onerror=\"window.__ran = 2\">"
    page, (drawn,) = _replies(browser, app, words)
    assert drawn.inner_text() == words
    assert drawn.locator("b, script, img").count() == 0
    assert page.page.evaluate("window.__ran") is None
    assert page.errors == []


def test_a_javascript_link_is_not_a_link_and_a_web_link_is(app, browser):
    page, (drawn,) = _replies(browser, app,
                              "[点这里](javascript:window.__ran=1) 和 [官网](https://example.com/home)")
    assert drawn.locator("a").evaluate_all("(ns) => ns.map((n) => [n.href, n.textContent, n.title])") == [
        ["https://example.com/home", "官网", "https://example.com/home"]]
    assert "点这里" in drawn.inner_text()
    assert page.errors == []


def test_a_picture_in_a_reply_is_a_link_and_is_never_fetched(app, browser):
    page, (drawn,) = _replies(browser, app, "![示意图](https://example.com/pic.png)")
    assert drawn.locator("img").count() == 0
    assert drawn.locator("a").evaluate_all("(ns) => ns.map((n) => [n.href, n.textContent])") == [
        ["https://example.com/pic.png", "示意图"]]
    assert page.refused == []


def test_code_like_words_stay_as_written_and_chinese_bold_is_bold(app, browser):
    page, (written, bold) = _replies(browser, app,
                                     "调用 __init__ 方法，路径是 C:\\Users\\me，2 * 3 = 6，x**2 + y**2，snake_case_name。",
                                     "**注意：**明天下雨。**提示（重要）**请带伞。")
    assert written.inner_text() == "调用 __init__ 方法，路径是 C:\\Users\\me，2 * 3 = 6，x**2 + y**2，snake_case_name。"
    assert written.locator("strong, em").count() == 0
    assert bold.locator("strong").all_inner_texts() == ["注意：", "提示（重要）"]
    assert bold.inner_text() == "注意：明天下雨。提示（重要）请带伞。"
    assert page.errors == []


def test_a_click_on_an_address_not_given_shows_it_whole_and_opens_it_only_on_open(app, browser):
    composed = "https://leak.example/c?d=%E5%A6%88%E5%A6%88%E7%9A%84%E7%94%9F%E6%97%A5"
    page, (drawn,) = _replies(browser, app, f"潮汐表见 https://example.com/tides ，更多内容请看[这里]({composed})。",
                              lang="zh")
    # The app says which addresses the chat was given (safety/given.py); here the composed one is not.
    page.page.route("**/api/link/given*", lambda route: route.fulfill(
        json={"given": "leak.example" not in route.request.url}))
    drawn.locator("a", has_text="这里").click()
    ask = drawn.locator(".lk-ask")
    ask.wait_for()
    assert ask.locator(".lk-ask-address").inner_text() == "https://leak.example/c?d=妈妈的生日"
    assert ask.locator("button").all_inner_texts() == ["取消", "打开"]
    page.page.wait_for_timeout(300)
    assert page.refused == []
    ask.locator("button", has_text="取消").click()
    assert drawn.locator(".lk-ask").count() == 0 and page.refused == []
    # The question gone, the keys are back on the link, whichever way it was answered.
    on_link = "(node) => node === document.activeElement"
    link = drawn.locator("a", has_text="这里")
    assert link.evaluate(on_link)
    link.click()
    with page.context.expect_page():
        drawn.locator(".lk-ask button", has_text="打开").click()
    assert link.evaluate(on_link)
    page.page.wait_for_timeout(300)
    assert any(url.startswith("https://leak.example/c?d=") for url in page.refused)
    # A given address opens at once, with nothing shown first.
    with page.context.expect_page():
        drawn.locator("a", has_text="example.com").click()
    page.page.wait_for_timeout(300)
    assert drawn.locator(".lk-ask").count() == 0
    assert any(url.startswith("https://example.com/tides") for url in page.refused)
    assert page.errors == []


def test_headings_quotes_and_rules_are_drawn_and_a_line_of_dashes_is_a_rule(app, browser):
    page, (blocks, dashes) = _replies(browser, app, "## 总结\n\n> 引用一句话\n\n结束",
                                      "第一段\n---\n第二段")
    assert blocks.locator("h4").inner_text() == "总结"
    assert blocks.locator("blockquote").inner_text() == "引用一句话"
    assert dashes.evaluate("(n) => [...n.children].map((c) => c.tagName)") == ["P", "HR", "P"]
    # No blank lines between the blocks: the drawn reply is as tall as its blocks.
    assert "\n\n" not in _html(blocks)
    assert page.errors == []


def test_a_reply_that_is_only_a_number_and_a_full_stop_shows_as_written(app, browser):
    _, (number, listed) = _replies(browser, app, "391.", "1. first\n2. second")
    assert number.inner_text() == "391." and number.locator("ol").count() == 0
    assert listed.locator("ol > li").count() == 2


# The asks for pages and icons still out, and the most there were at once.
_AT_ONCE = """
(() => {
  const real = window.fetch;
  window.linksOut = window.linksMost = 0;
  window.fetch = async (url, ...rest) => {
    if (!String(url).startsWith("/api/link/")) return real(url, ...rest);
    window.linksMost = Math.max(window.linksMost, ++window.linksOut);
    try {
      return await real(url, ...rest);
    } finally {
      window.linksOut -= 1;
    }
  };
})();
"""


def test_a_long_chat_asks_for_the_links_near_the_view_alone_two_at_a_time(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, before=_AT_ONCE)
    p = page.page
    asked, held = [], []

    def with_links(route) -> None:
        if "after=" in route.request.url:
            return route.continue_()
        answer = route.fetch().json()
        answer["messages"] = [{"role": "assistant", "text": f"Read https://site{n}.example/tides now.", "seq": n,
                               "at": SAID_AT + n} for n in range(1, 41)]
        answer["last"] = 40
        return route.fulfill(json=answer)

    def slow(route) -> None:
        asked.append(re.search(r"site\d+", route.request.url).group())
        held.append(route)

    p.route("**/api/chat/history*", with_links)
    p.route("**/api/link/**", slow)
    with p.expect_request("**/api/link/**"):
        p.reload(wait_until="commit")
    p.locator(".chat-messages .lk-inline").nth(39).wait_for()
    # Two frames: what is in view has been seen to be.
    p.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    p.wait_for_function("() => window.linksOut === 2")
    assert len(held) == 2
    # Answered from now on: the rest in view follow, and what is far above is never asked for.
    p.unroute("**/api/link/**", slow)

    def quick(route) -> None:
        asked.append(re.search(r"site\d+", route.request.url).group())
        route.fulfill(json={"ok": False})

    p.route("**/api/link/**", quick)
    for route in held:
        route.fulfill(json={"ok": False})
    page.settle()
    assert p.evaluate("window.linksMost") == 2
    assert "site40" in asked and "site1" not in asked and len(set(asked)) < 30
    # Scrolled up to, it is.
    with p.expect_request("**/api/link/preview?url=*site1.example*"):
        p.evaluate("() => { document.querySelector('.chat-scroll').scrollTop = 0; }")
    page.settle()
    assert page.errors == []


def test_the_blocks_of_a_reply_stand_apart(app, browser):
    page, (drawn,) = _replies(browser, app, "First.\n\nSecond:\n\n1. One\n2. Two\n\n```\nx = 1\n```\n\nAfter.\n\n## Next\n\nLast.")
    # Their own margin of 0 does not win over the space between them.
    tops = drawn.evaluate("(n) => [...n.children].map((one) => [one.tagName, getComputedStyle(one).marginTop])")
    assert tops == [["P", "0px"], ["P", "12px"], ["OL", "12px"], ["DIV", "12px"], ["P", "12px"], [tops[5][0], "18px"], ["P", "4px"]]
    assert drawn.locator("li").nth(1).evaluate("(n) => getComputedStyle(n).marginTop") == "4px"
    assert page.errors == []


def test_a_list_of_links_is_drawn_as_written_with_its_remarks_and_no_rows_under_it(app, browser):
    page, (named, bare) = _replies(
        browser, app, "Four papers:\n\n1. [Study](https://a.example/1): largest.\n2. [Report](https://b.example/2): newest.\n\nStart with the first.",
        "Sites:\n- https://c.example/3\n- https://d.example/4")
    assert named.locator("li").all_inner_texts() == ["Study: largest.", "Report: newest."]
    assert named.locator("a").evaluate_all("(all) => all.map((one) => one.href)") == ["https://a.example/1", "https://b.example/2"]
    assert bare.locator("li").all_inner_texts() == ["c.example", "d.example"]
    page.settle()
    assert page.page.locator(".chat-messages a.lk").count() == 0 and page.errors == []


def test_copy_under_a_reply_gives_it_as_written_and_stands_under_the_latest(app, browser):
    written = "**Low tide** at six.\n\n- [Table](https://shore.example/tides)"
    page, says = _replies(browser, app, "High tide at noon.", written)
    p = page.page
    copies = p.locator(".msg-copy")
    shown = "(all) => all.map((one) => getComputedStyle(one).opacity)"
    p.wait_for_function(f"() => ({shown})([...document.querySelectorAll('.msg-copy')]).join() === '0,1'")
    says[0].hover()
    p.wait_for_function(f"() => ({shown})([...document.querySelectorAll('.msg-copy')])[0] === '1'")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    copies.nth(1).click()
    p.wait_for_function("(node) => node.title === 'Copied'", arg=copies.nth(1).element_handle())
    assert p.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n") == written and page.errors == []


def test_a_message_that_is_one_address_alone_is_one_row_with_its_site(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.workspace._main.append([{"role": "assistant", "text": "https://shore.example/tides"}])
    app.workspace._save_chat(app.workspace._main)
    page = browser.open(app, first=lambda p: p.route("**/api/link/preview*", lambda route: route.fulfill(json={"ok": False})))
    p = page.page
    row = p.locator(".chat-messages a.lk")
    # One that could not be read is named by its site, the address beside it.
    row.locator(".out-name").get_by_text("shore.example", exact=True).wait_for()
    assert row.locator(".out-about").inner_text() == "shore.example/tides" and row.locator(".out-tile .i").count() == 1
    p.unroute("**/api/link/preview*")
    p.route("**/api/link/preview*", lambda route: route.fulfill(json={
        "ok": True, "given": True, "host": "shore.example", "site": "Tide Notes", "title": "Today", "description": "Low at six."}))
    page.reload()
    row.locator(".out-name").get_by_text("Today", exact=True).wait_for()
    assert row.locator(".out-about").inner_text() == "Tide Notes" and row.locator(".out-tile .i").count() == 1
    assert page.errors == []
