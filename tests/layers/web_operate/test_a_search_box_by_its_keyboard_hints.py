"""A box whose markup asks for a search keyboard is a search box (web/pagejs.py FACTS_JS `searchy`): enterkeyhint and
inputmode "search" (WHATWG HTML, matched without regard to case), on an input or an editable region, besides the
search state, the searchbox role and the search landmark. Its Enter passes the gate as a search's does, a lone such
field sent by GET makes a search form, and beside a message box it is not taken for one. Another hint, an unknown
value or the attributes' words elsewhere count for nothing. Fixed pages in the headless browser."""
from __future__ import annotations

import asyncio
from urllib.parse import quote

import pytest
from harness.pane import Pane

from mibo import installed_browser
from mibo.web import gate
from mibo.web.pageops import Page
from mibo.web.tabs import PaneTab

SVG = '<svg width="16" height="16"><path d="M0 0h16v16H0z"/></svg>'
PAGE = f"""<!doctype html><meta charset="utf-8"><title>Hints</title>
<input enterkeyhint="search" aria-label="Hinted">
<input inputmode="search" aria-label="Moded">
<input enterkeyhint="SEARCH" aria-label="Upper case">
<div contenteditable="true" enterkeyhint="search" aria-label="Editable">x</div>
<input enterkeyhint="send" aria-label="Sends">
<input inputmode="text" aria-label="Typed">
<input enterkeyhint="searching" aria-label="Unknown">
<input data-enterkeyhint="search" aria-label="Lookalike">
<form method="get" action="/places"><input name="city" enterkeyhint="search" aria-label="Where"></form>
<form method="get" action="/places"><input name="city" aria-label="Which"></form>
<section><div><input enterkeyhint="search" aria-label="Filter" value="cats"><input aria-label="Reply" value="hello">
  <button>{SVG}</button></div></section>"""


@pytest.fixture
def page():
    try:
        import playwright  # noqa: F401
    except ImportError as missing:
        pytest.skip(f"no Playwright: {missing}")
    pane = Pane.start(installed_browser.find_browser())
    if pane is None:
        pytest.skip("no headless browser")
    tab = pane.open_tab("data:text/html;charset=utf-8," + quote(PAGE))
    looked = Page(PaneTab(pane, tab))
    asyncio.run(looked.state(6000))
    refs = {name or role: ident for ident, (role, name) in looked.last.items()}
    yield lambda name: asyncio.run(looked.facts(refs[name]))
    pane.stop()


@pytest.mark.browser
def test_a_box_that_asks_for_a_search_keyboard_is_a_search_box_and_its_enter_passes(page) -> None:
    searching = {name: page(name)["search"] for name in
                 ("Hinted", "Moded", "Upper case", "Editable", "Sends", "Typed", "Unknown", "Lookalike")}
    assert searching == {"Hinted": True, "Moded": True, "Upper case": True, "Editable": True, "Sends": False,
                         "Typed": False, "Unknown": False, "Lookalike": False}
    assert gate.classify("enter", "Hinted", "textbox", page("Hinted"))[0] == ""
    assert gate.classify("enter", "Sends", "textbox", page("Sends"))[0] == "outward"


@pytest.mark.browser
def test_a_lone_hinted_field_sent_by_get_is_a_search_and_beside_a_message_box_it_is_none(page) -> None:
    assert page("Where")["form"]["search"] is True and page("Which")["form"]["search"] is False
    # The nameless button beside the two boxes stands by the one message box, whose words it sends.
    beside = page("button")
    assert (beside["composer"], beside["said"]) == (True, "hello")
    assert gate.classify("click", "", "button", beside)[0] == "outward"
