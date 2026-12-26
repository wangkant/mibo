"""The main chat's examples of what to ask for (chat.js IDEAS): the first ones that can be done on the empty chat, and none once
something was asked. A press fills the box and sends nothing, and the box's undo brings back what was typed in it."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

from mibo.text import i18n, langs

pytestmark = pytest.mark.browser

IDEAS = ".chat-idea:visible"
BOX = ".chat-input:visible"


def words(key: str, lang: str = "en") -> list[str]:
    return i18n.words("chat", lang)[key]


def opened(app, browser, path: str = "/", **found):
    app.post("/api/look/toured")
    measured(app, **found)
    page = browser.open(app, path)
    page.page.locator(BOX).wait_for()
    page.settle()
    return page


def test_every_language_has_the_same_examples():
    for lang in langs.CODES:
        assert len(words("ideas", lang)) == len(words("ideas"))
        assert len(set(words("ideas", lang))) == len(words("ideas"))


def test_an_example_takes_the_place_of_what_was_typed_and_undo_brings_it_back(app, browser):
    page = opened(app, browser)
    p = page.page
    p.locator(BOX).press_sequentially("half a thought")
    p.locator(IDEAS).nth(1).click()
    assert p.locator(BOX).input_value() == words("ideas")[1]
    p.keyboard.press("ControlOrMeta+z")
    assert p.locator(BOX).input_value() == "half a thought"
    assert app.get("/api/chat/history").json()["messages"] == [] and page.errors == []


def test_the_examples_go_once_something_was_asked(app, model, browser):
    page = opened(app, browser)
    p = page.page
    model.script(say("Three files take up most of it."))
    p.locator(IDEAS).first.click()
    p.locator(BOX).press("Enter")
    p.locator(".say", has_text="Three files").wait_for()
    page.settle()
    assert p.locator(IDEAS).count() == 0
    # Not after a restart of the page either.
    page.reload()
    assert p.locator(IDEAS).count() == 0 and page.errors == []


@pytest.mark.parametrize("path", ["/", "/compact"])
def test_the_end_of_an_answer_stays_in_sight_as_it_grows(app, model, browser, path):
    page = opened(app, browser, path)
    p = page.page
    model.script(say("\n\n".join(f"{n}. A line of the answer." for n in range(1, 4))))
    page.type("Three lines, please")
    said = p.locator(".say")
    said.wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    # As what is folded in it opens; the page hears of it as it draws.
    said.evaluate("""(node) => { node.style.paddingBottom = "600px";
      return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))); }""")
    at, dock = said.bounding_box(), p.locator(".chat-dock").bounding_box()
    assert at["y"] + at["height"] <= dock["y"] and page.errors == []


def test_a_first_message_that_went_unanswered_offers_nothing_else(app, model, browser):
    page = opened(app, browser)
    p = page.page
    app.workspace._main.append([{"role": "user", "text": "Hello", "failed": "network"}])
    app.workspace._save_chat(app.workspace._main)
    page.reload()
    p.locator(".me.unanswered").wait_for()
    page.settle()
    assert p.locator(IDEAS).count() == 0 and page.errors == []


@pytest.mark.parametrize(("mode", "found", "able"), [
    ("auto", {}, [0, 1, 2]), ("off", {}, [1, 2, 3]), ("auto", {"tools": "no"}, [1, 3, 4])])
def test_the_empty_chat_has_those_the_model_and_the_permission_mode_can_do(app, model, browser, mode, found, able):
    assert app.post("/api/shell", {"mode": mode}).status_code == 200
    page = opened(app, browser, **found)
    p = page.page
    assert p.locator(IDEAS).all_inner_texts() == [words("ideas")[n] for n in able]
    p.locator(IDEAS).last.click()
    assert p.locator(BOX).input_value() == words("ideas")[able[-1]] and model.asked() == [] and page.errors == []
