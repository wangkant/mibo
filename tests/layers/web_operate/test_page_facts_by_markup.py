"""What the gate and the card read of a target (web/pagejs.py FACTS_JS) comes from the page's markup, never from its
words: a search box is one by HTML's search state and element or ARIA's searchbox role and search landmark, so a
box that only says "Search" goes to the gate on Enter, and a nameless button by a message box is asked whatever
other boxes stand beside it; a money amount is a currency sign before or after a number, or an ISO 4217 code whose
word ends after it; the fields a press sends leave out the typed ones Chromium's labels make secret, in any
language, show a choice by its visible label, and join their values with ", ". Fixed pages in the headless
browser."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from harness.pane import Pane

from mibo import installed_browser
from mibo.safety import asked
from mibo.web import gate
from mibo.web.pageops import Page
from mibo.web.tabs import PaneTab

PAGE = """<!doctype html><meta charset="utf-8"><title>Facts</title>
<input aria-label="Search" placeholder="Search">
<input type="search" aria-label="Find">
<input role="searchbox" aria-label="Look up">
<div role="search"><input aria-label="Terms"></div>
<search><input aria-label="Keywords"></search>
<input role="combobox" aria-label="City">
<form method="get" action="/search"><input name="city" aria-label="City name"></form>
<form method="get" action="/results"><input name="q" aria-label="Query"></form>
<form method="post" action="/order">
  <label for="size">Size</label><select id="size" multiple><option selected>S</option><option selected>M</option>
  <option>L</option></select>
  <label for="f2">Mot de passe</label><input id="f2" value="hunter2">
  <label for="who">Name</label><input id="who" value="Lin">
  <fieldset><legend>Updates</legend><label><input type="checkbox" checked> Receive SMS offers</label></fieldset>
  <input type="radio" name="cardnumber" value="4111111111111111" checked>
  <button>Place order</button>
</form>
<div><span>2 PCS for 30 USD</span><button>Buy</button></div>
<div><span>Total ₽ 300</span><button>Pay</button></div>
<div><span>合计 128元</span><button>Settle</button></div>
<div><span>12 ABC</span><button>Add</button></div>
<div><span>Buy 2 TOPS for $30</span><button>Get tops</button></div>
<div><span>2 CUPS FOR $5</span><button>Get cups</button></div>
<div><span>Add 3 PENS - total 12 EUR</span><button>Add pens</button></div>
<div><span>2 ALL-IN-ONE packs $30</span><button>Get packs</button></div>
<div><span>Gesamt 12,50&nbsp;€</span><button>Bezahlen</button></div>
<div><span>Итого 300,00&nbsp;₽</span><button>Оплатить</button></div>
<div><span>Total 1&#8239;234,56&nbsp;€</span><button>Payer</button></div>
<div><span>Ticket 1 000 ₽</span><button>Book</button></div>"""

# Message boxes with other boxes beside them in the same pane, each with a send button that has no name.
SVG = '<svg width="16" height="16"><path d="M0 0h16v16H0z"/></svg>'
PANES = f"""<!doctype html><meta charset="utf-8"><title>Panes</title>
<section><div><input placeholder="Search GIFs"><div contenteditable="true" aria-label="Message">hi</div>
  <button>{SVG}</button></div></section>
<section><div><input role="combobox" aria-label="To"><textarea aria-label="Note">see you</textarea>
  <button>{SVG}</button></div></section>
<section><div><input placeholder="Search messages"><input aria-label="Reply" value="hello">
  <button>{SVG}</button></div></section>
<section><div><input placeholder="Search" value="cats"><input aria-label="Line" value="hello">
  <button>{SVG}</button></div></section>"""


def opened(html: str):
    try:
        import playwright  # noqa: F401
    except ImportError as missing:
        pytest.skip(f"no Playwright: {missing}")
    pane = Pane.start(installed_browser.find_browser())
    if pane is None:
        pytest.skip("no headless browser")
    tab = pane.open_tab("data:text/html;charset=utf-8," + quote(html))
    looked = Page(PaneTab(pane, tab))
    asyncio.run(looked.state(6000))
    return pane, looked


@pytest.fixture
def page():
    pane, looked = opened(PAGE)
    refs = {name: ident for ident, (role, name) in looked.last.items() if name}
    yield SimpleNamespace(page=looked, refs=refs, facts=lambda name: asyncio.run(looked.facts(refs[name])))
    pane.stop()


@pytest.fixture
def panes():
    pane, looked = opened(PANES)
    buttons = [ident for ident, (role, name) in looked.last.items() if role == "button" and not name]
    yield [asyncio.run(looked.facts(ident)) for ident in buttons]
    pane.stop()


@pytest.mark.browser
def test_a_search_box_is_known_by_its_markup_and_a_box_that_says_search_goes_to_the_gate(page) -> None:
    searching = {name: page.facts(name)["search"] for name in
                 ("Search", "Find", "Look up", "Terms", "Keywords", "City")}
    assert searching == {"Search": False, "Find": True, "Look up": True, "Terms": True, "Keywords": True,
                         "City": False}
    said = page.facts("Search")
    assert gate.classify("enter", "Search", "textbox", said)[0] == "outward"
    # One field sent by GET: a search by its query parameter's usual name, not by the words of its address.
    assert page.facts("City name")["form"]["search"] is False and page.facts("Query")["form"]["search"] is True


@pytest.mark.browser
def test_a_nameless_send_button_is_asked_whatever_boxes_stand_beside_its_message_box(panes) -> None:
    assert len(panes) == 4
    assert [gate.classify("click", "", "button", facts)[0] for facts in panes] == ["outward"] * 4
    # The words that leave: the one multi-line box's, then the one box holding words; none named when two do.
    assert [facts["said"] for facts in panes] == ["hi", "see you", "hello", ""]


@pytest.mark.browser
def test_a_money_amount_is_a_currency_sign_or_code_by_a_number(page) -> None:
    assert [page.facts(name)["money"] for name in ("Buy", "Pay", "Settle", "Add")] == ["30 USD", "₽ 300", "128元", ""]


@pytest.mark.browser
def test_an_upper_case_word_is_no_currency_code_and_a_sign_may_follow_the_number(page) -> None:
    names = ("Get tops", "Get cups", "Add pens", "Get packs", "Bezahlen", "Оплатить", "Payer", "Book")
    assert [page.facts(name)["money"] for name in names] == [
        "$30", "$5", "12 EUR", "$30", "12,50\xa0€", "300,00\xa0₽", "1\u202f234,56\xa0€", ""]
    # The yes button of a payment names the amount the page shows (CLDR's own forms, as Intl.NumberFormat writes).
    assert [asked.amount_of({"amount": page.facts(name)["money"]}) for name in ("Get tops", "Оплатить")] == [
        "$30", "300,00 ₽"]


@pytest.mark.browser
def test_a_press_sends_its_fields_without_the_secret_one_and_joins_several_values(page) -> None:
    facts = page.facts("Place order")
    # A choice shows by its visible label even where its words read as a secret's; one with no label, never its value.
    assert facts["fields"] == [["Size", "S, M"], ["Name", "Lin"], ["Updates", "Receive SMS offers"]]
    assert asyncio.run(page.page.secret(page.refs["Mot de passe"])) is True
