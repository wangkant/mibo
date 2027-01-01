"""Words selected in one of the character's replies (chatquote.js): a small bar over the selection's end offers Quote and
Copy, as dsh's message-quotes plugin offers Quote. Quote puts the selection into the message box as a Markdown quote,
written back as the Markdown it was drawn from, emphasis, links, list numbers, code and tables with it; Copy puts the words
on the clipboard as they read. A selection that leaves the reply, or a click elsewhere, takes the bar away. The replies are
set as dsh sets Chinese (text-spacing-trim, strict line breaks, a space's width between ideographs and Latin), and a list
numbered inside another counts by its level."""
from __future__ import annotations

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser
SAID_AT = 1_763_700_000
REPLY = ("今天的安排：\n\n1. **上午**跑步，见 [指南](https://example.com/run)\n   - 吃早餐\n2. 下午写报告\n\n"
         "```py\nprint(\"hi\")\n```\n\n| 方案 | 价格 |\n|---|---|\n| 基础版 | ¥99 |\n\n最后一段。")
# Selects from the first character of `from` to the last of `to`, both found in the reply's words, and lets go there as
# a mouse would.
SELECT = """([say, from, to]) => {
  const texts = [], walk = document.createTreeWalker(say, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) texts.push(walk.currentNode);
  const find = (words, end) => {
    const node = texts.find((text) => text.data.includes(words));
    return [node, node.data.indexOf(words) + (end ? words.length : 0)];
  };
  const range = document.createRange();
  range.setStart(...find(from, false));
  range.setEnd(...find(to, true));
  getSelection().removeAllRanges();
  getSelection().addRange(range);
  say.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
}"""


def _replies(browser, app, *texts: str):
    """The page with `texts` as the character's replies in the main chat's history; links unread."""
    app.post("/api/look/toured")
    measured(app)

    def with_replies(route) -> None:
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
        p.route("**/api/link/preview*", lambda route: route.fulfill(json={"ok": False}))
        p.route("**/api/link/icon*", lambda route: route.fulfill(json={}))
    page = browser.open(app, first=answers)
    says = page.page.locator(".chat-messages .line .say")
    says.nth(len(texts) - 1).wait_for()
    return page, [says.nth(n) for n in range(len(texts))]


def _select(page, say, start: str, end: str) -> None:
    page.page.evaluate(SELECT, [say.element_handle(), start, end])


def test_quote_puts_the_selection_into_the_box_as_the_markdown_it_was_drawn_from(app, browser):
    page, (drawn,) = _replies(browser, app, REPLY)
    p = page.page
    bar = p.locator(".say-pick")
    assert bar.is_hidden()
    _select(page, drawn, "上午", "¥99")
    bar.wait_for()
    assert bar.get_attribute("role") == "toolbar" and bar.get_attribute("aria-label") == "Selected text"
    assert bar.locator("button").all_inner_texts() == ["Quote", "Copy"]
    # Over the selection's last line, within the thread.
    end, box, thread = (p.evaluate("() => { const r = getSelection().getRangeAt(0).getClientRects(); "
                                   "const last = r[r.length - 1]; return { top: last.top, right: last.right }; }"),
                        bar.bounding_box(), p.locator(".chat-main .chat-scroll").bounding_box())
    assert box["y"] + box["height"] <= end["top"] and thread["x"] <= box["x"] <= box["x"] + box["width"] <= thread["x"] + thread["width"]
    bar.get_by_role("button", name="Quote").click()
    composer = p.locator(".chat-input:visible")
    assert composer.input_value() == (
        "> 1. **上午**跑步，见 [指南](https://example.com/run)\n>    - 吃早餐\n> 2. 下午写报告\n> \n"
        "> ```py\n> print(\"hi\")\n> ```\n> \n> | 方案 | 价格 |\n> | --- | --- |\n> | 基础版 | ¥99 |\n\n")
    assert p.evaluate("() => getSelection().isCollapsed && document.activeElement.matches('.chat-input')")
    assert bar.is_hidden() and page.errors == []


def test_part_of_a_paragraph_keeps_the_emphasis_it_was_in_and_a_bare_address_is_written_whole(app, browser):
    page, (drawn,) = _replies(browser, app, "先看 **重要的部分**，再读 https://example.com/a/b 的说明。")
    p = page.page
    _select(page, drawn, "部分", "说明")
    p.locator(".say-pick").get_by_role("button", name="Quote").click()
    assert p.locator(".chat-input:visible").input_value() == "> **部分**，再读 https://example.com/a/b 的说明\n\n"


def test_copy_puts_the_words_as_they_read_on_the_clipboard(app, browser):
    page, (drawn,) = _replies(browser, app, REPLY)
    p = page.page
    p.evaluate("() => { navigator.clipboard.writeText = async (text) => { window.copied = text; }; }")
    _select(page, drawn, "下午", "最后一段")
    p.locator(".say-pick").get_by_role("button", name="Copy").click()
    assert p.locator(".say-pick button").nth(1).inner_text() == "Copied"
    assert p.evaluate("() => window.copied") == p.evaluate("() => getSelection().toString()")
    assert "下午写报告" in p.evaluate("() => window.copied") and "**" not in p.evaluate("() => window.copied")
    # A code block's language and its own Copy are not its words, as dsh's code banner is not selected.
    assert "print(\"hi\")" in p.evaluate("() => window.copied") and "Copy" not in p.evaluate("() => window.copied")
    p.locator(".say-pick").wait_for(state="hidden")
    assert p.locator(".chat-input:visible").input_value() == ""


def test_a_selection_past_the_reply_or_a_click_elsewhere_brings_no_bar(app, browser):
    page, (first, second) = _replies(browser, app, "第一条回复。", "第二条回复。")
    p = page.page
    bar = p.locator(".say-pick")
    p.evaluate("""([a, b]) => {
      const range = document.createRange();
      range.setStart(a.querySelector("p").firstChild, 1);
      range.setEnd(b.querySelector("p").firstChild, 2);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      b.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
    }""", [first.element_handle(), second.element_handle()])
    p.wait_for_timeout(100)
    assert bar.is_hidden()
    # A word double-clicked brings it; a click elsewhere, which takes the selection away, takes it away too.
    first.locator("p").dblclick(position={"x": 8, "y": 10})
    bar.wait_for()
    p.locator(".chat-input:visible").click()
    bar.wait_for(state="hidden")
    first.locator("p").dblclick(position={"x": 8, "y": 10})
    bar.wait_for()
    p.keyboard.press("Escape")
    bar.wait_for(state="hidden")
    assert page.errors == []


def test_chinese_is_set_as_dsh_sets_it_and_nested_numbers_count_by_level(app, browser):
    page, (drawn,) = _replies(browser, app, "使用 API 和 Python 3（推荐）。\n\n1. 一\n   1. 甲\n      1. 子\n\n`code 中文`")
    looks = drawn.evaluate("""(say) => { const style = getComputedStyle(say);
        return [style.textSpacingTrim, style.lineBreak, style.textAutospace]; }""")
    assert looks == ["trim-start", "strict", "normal"]
    assert drawn.locator("code").evaluate("(node) => getComputedStyle(node).textAutospace") == "no-autospace"
    levels = drawn.locator("ol").evaluate_all("(lists) => lists.map((list) => getComputedStyle(list).listStyleType)")
    assert levels == ["decimal", "lower-alpha", "lower-roman"]
    assert page.errors == []
