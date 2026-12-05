"""The sources under a reply (activity.js): one quiet button that names how many pages the reply drew on, with the
icons of at most three of their sites stacked on it and no link of its own under the reply. A press, or Enter on the
focused button, lists the pages in the panel beside the chat (replypanel.js), each a link of its own to its page,
opened as every link in the chat is, showing its site and title, with a name a screen reader says; Esc closes the
panel and gives the button back the focus."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured
from playwright.sync_api import Error

pytestmark = pytest.mark.browser

NASA, JPL = "science.nasa.gov", "www.jpl.nasa.gov"
PAGES = [{"title": "Voyager 1 mission status", "url": f"https://{NASA}/mission/voyager/status", "site": NASA},
         {"title": "Voyager 1 questions", "url": f"https://{NASA}/mission/voyager/faq", "site": NASA},
         {"title": "Voyager 1 sends data again", "url": f"https://{JPL}/news/voyager-1-data", "site": JPL}]
# Pages on more sites than the button stacks icons for.
SITES = [{"title": f"Voyager 1 on site {n}", "url": f"https://news{n}.example.org/voyager", "site": f"news{n}.example.org"}
         for n in range(5)]


def _replied(browser, app, model, pages: list, **opened) -> object:
    """The page with one reply in the main chat, its sources `pages` as a turn keeps them."""
    app.post("/api/look/toured")
    measured(app)
    model.script(say("Voyager 1 is still sending data."))
    assert app.post("/api/chat", {"text": "How is Voyager 1 doing?"}).status_code == 200
    page = browser.open(app, **opened)

    def with_sources(route) -> None:
        try:
            answer = route.fetch().json()
        except Error:
            # Asked by the page the reload below replaced: its answer is gone with it.
            return
        for message in answer["messages"]:
            if message["role"] == "assistant":
                message["sources"] = pages
        route.fulfill(json=answer)

    page.page.route("**/api/chat/history*", with_sources)
    page.reload()
    page.page.get_by_text("Voyager 1 is still sending data.").wait_for()
    return page


def test_one_button_lists_each_page_with_its_site_and_title_in_the_panel(app, model, browser):
    page = _replied(browser, app, model, PAGES)
    sources = page.page.locator(".act-src")
    every = sources.get_by_role("button", name="3 sources")
    # Under the reply only the button: one icon a site, and no link to compete with the answer.
    assert sources.locator(".act-src-marks .act-fav").count() == 2 and sources.locator("a").count() == 0
    assert every.get_attribute("aria-expanded") == "false"
    assert page.page.evaluate("paI18n.t('activity.sources', { count: 1 })") == "1 source"
    # A button focused in the page's first 400 ms lets the focus go (app.js); a person's keys come later.
    page.page.wait_for_timeout(400)
    every.focus()
    page.page.keyboard.press("Enter")
    panel = page.page.get_by_role("complementary", name="3 sources")
    links = panel.locator("a.act-src-page")
    links.first.wait_for()
    assert every.get_attribute("aria-expanded") == "true"
    assert every.get_attribute("aria-controls") == panel.get_attribute("id")
    assert links.evaluate_all("(nodes) => nodes.map((n) => [n.href, n.target, n.getAttribute('aria-label')])") == [
        [PAGES[0]["url"], "_blank", f"Open {NASA}: Voyager 1 mission status"],
        [PAGES[1]["url"], "_blank", f"Open {NASA}: Voyager 1 questions"],
        [PAGES[2]["url"], "_blank", "Open jpl.nasa.gov: Voyager 1 sends data again"]]
    shown = "(nodes) => nodes.map((n) => [n.querySelector('.act-src-host').textContent, " \
            "n.querySelector('.act-src-title').textContent])"
    assert links.evaluate_all(shown) == [[NASA, "Voyager 1 mission status"], [NASA, "Voyager 1 questions"],
                                         ["jpl.nasa.gov", "Voyager 1 sends data again"]]
    page.page.keyboard.press("Escape")
    assert panel.is_hidden() and every.get_attribute("aria-expanded") == "false"
    assert page.page.evaluate("document.activeElement.classList.contains('act-src-open')")
    assert page.errors == []


def test_the_button_stacks_three_sites_at_most_and_says_its_count_in_the_language(app, model, browser):
    page = _replied(browser, app, model, SITES, lang="zh")
    every = page.page.get_by_role("button", name="5 个来源")
    assert page.page.locator(".act-src-marks .act-fav").count() == 3
    every.click()
    panel = page.page.get_by_role("complementary", name="5 个来源")
    assert panel.locator("a.act-src-page").count() == len(SITES)
    assert panel.locator(".act-src-page").first.get_attribute("aria-label") == (
        "打开news0.example.org的网页：Voyager 1 on site 0")
    panel.get_by_role("button", name="关闭").click()
    assert panel.is_hidden()
    assert page.missing_words("zh") == [] and page.errors == []
