"""A question a step waits on (safety/asked.py) is asked in the interface's language, any of the ten: a card the gate wrote
in every language is read in it, a card kept by an older version (Chinese and English alone) in English, or in
Chinese for a Chinese interface; a page's act in the interface's language. An amount names the pay button when it is
a number with a currency sign (Unicode's Sc category), an ISO 4217 code or CLDR's unit form of yuan, yen or won. A
question is asked once and says only what the step does."""
from __future__ import annotations

import unicodedata

import pytest

from mibo.safety import asked
from mibo.see import words as see
from mibo.text import i18n
from mibo.text.chatlangs import CODES

TEN = {"type": "command", "command": "Set-Content a.txt hi", "cwd": "D:\\work",
       "where": {code: f"work ({code})" for code in CODES},
       **{code: {"title": f"write a.txt ({code})", "lines": []} for code in CODES}}
KEPT = {"type": "command", "command": "Set-Content a.txt hi", "cwd": "D:\\work", "where": {"zh": "工作", "en": "work"},
        "zh": {"title": "写入「a.txt」", "lines": []}, "en": {"title": "Write “a.txt”", "lines": []}}
ORDER = {"type": "page", "kind": "order", "site": "shop.example.com", "button": "Place order"}


@pytest.mark.parametrize("ui", CODES)
def test_a_card_in_every_language_is_asked_in_the_interface_language(ui):
    question = asked.question(TEN, "outside", ui)
    assert f"Write a.txt ({ui})" in question["text"] and f"work ({ui})" in question["text"]
    # One question, with nothing after it.
    assert question["text"] == i18n.t("ask.asks", ui, what=i18n.t("ask.in", ui, what=f"Write a.txt ({ui})", where=f"work ({ui})"))
    assert unicodedata.normalize("NFKC", question["text"]).count("?") == 1 and question["text"][-1] in "?\uff1f"


@pytest.mark.parametrize(("ui", "read"), [("de", "Write “a.txt”"), ("ja", "Write “a.txt”"),
                                          ("zh", "写入「a.txt」"), ("zh-TW", "写入「a.txt」")])
def test_a_card_kept_by_an_older_version_still_reads(ui, read):
    assert read in asked.question(KEPT, "outside", ui)["text"]


@pytest.mark.parametrize("ui", CODES)
def test_a_pages_question_and_its_buttons_are_in_the_interface_language(ui):
    question = asked.question({**ORDER, "amount": "€ 12,50"}, "order", ui)
    assert question["act"] == i18n.t("ask.acts.orderAmount", ui, amount="€ 12,50")
    assert question["decline"] == i18n.t("ask.decline", ui)
    assert i18n.t("browser.acts.order", ui) in question["text"]


@pytest.mark.parametrize("amount", ["₺1.250,00", "₴ 300", "120.000 ₫", "฿99", "12 EUR", "CHF 8.50", "1,200円",
                                    "15,000원", "128 元", "$5", "9 euros", "1.2万元", "$ 9 90"])
def test_an_amount_reads_by_its_currency_sign_code_or_unit(amount):
    assert asked.amount_of({"amount": amount}) == amount


@pytest.mark.parametrize("amount", ["0 to cancel", "12 apples", "x12", "#12", "12%", "item 3"])
def test_a_number_without_a_currency_is_no_amount(amount):
    assert asked.amount_of({"amount": amount}) == ""


@pytest.mark.parametrize("ui", ("en", "ja"))
def test_a_question_already_asked_is_not_asked_twice(ui):
    for mark in ("?", "\uff1f"):
        card = {**TEN, ui: {"title": f"write a.txt{mark}", "lines": []}, "where": {ui: ""}}
        assert asked.question(card, "outside", ui)["text"] == f"Write a.txt{mark}"


@pytest.mark.parametrize("ui", CODES)
def test_what_a_page_saves_by_itself_is_asked_as_a_save_and_names_no_button(ui):
    card = {"type": "page", "kind": "press", "site": "shop.example.com", "itself": True,
            "button": i18n.t("lines.web.chose", ui)}
    question = asked.question(card, "outside", ui)
    assert i18n.t("browser.acts.saves", ui) in question["text"]
    assert i18n.t("browser.acts.press", ui, button=card["button"]) not in question["text"]
    # Asked on a card, nothing is said to be circled on the page.
    assert "button" not in asked.question({**card, "kind": "grant"}, "grant", ui)["detail"]
    pressed = asked.question({**card, "button": "Follow", "itself": False}, "outside", ui)
    assert i18n.t("browser.acts.press", ui, button="Follow") in pressed["text"]


@pytest.mark.parametrize("ui", CODES)
def test_a_windows_sentence_asks_once(ui):
    for table in (see.LEASE, see.ASK, see.LOOK, see.KEY):
        said = see.say(table, ui, who="Mibo", window="Paint", service="Example", key="Enter")
        kind = {see.LEASE: "see_lease", see.KEY: "see_key"}.get(table, "see_grant")
        text = asked.question({"type": kind, "said": said}, "outside", ui)["text"]
        assert text == said and unicodedata.normalize("NFKC", text).count("?") == 1


@pytest.mark.parametrize("ui", CODES)
def test_a_page_a_server_asks_to_open_names_the_pages_host_and_not_a_place_the_server_asks_at(ui):
    text = asked.question({"type": "mcp_ask", "server": "notes", "host": "sign.example.com"}, "act", ui)["text"]
    assert i18n.t("ask.mcpLink", ui, server="notes", host="sign.example.com") in text
    assert text.count("sign.example.com") == 1 and "{" not in text


def test_a_question_shows_its_steps_own_facts_and_no_other_key_of_the_card():
    # The gate keeps a press by its parts under a name a command's card marks itself with.
    shown = asked.question({**ORDER, "url": "https://shop.example.com/pay", "whole": ("outside", "order"), "command": "x"}, "order", "en")
    assert shown["detail"] == {"url": "https://shop.example.com/pay", "button": "Place order"}


def test_who_it_goes_to_and_the_button_are_named_whole_or_marked_as_cut():
    whom = "Anna Berg, Tom Reyes, Priya Raman and the whole planning group"
    assert asked.question({**ORDER, "kind": "grant", "to": whom}, "grant", "en")["text"].endswith(f"Grant {whom} access on shop.example.com?")
    button = "I agree to be bound by the terms of this contract for the next two years"
    text = asked.question({**ORDER, "kind": "outward", "button": button}, "act", "en")["text"]
    assert text == f"Press “{button[:60]}…” on shop.example.com?"


def test_what_a_page_saves_by_itself_names_nobody_it_goes_to():
    card = {"type": "page", "kind": "grant", "site": "shop.example.com", "itself": True, "to": "Date of birth, Passport number"}
    assert "Grant access or share personal data on shop.example.com" in asked.question(card, "grant", "en")["text"]


def test_the_words_typed_in_a_window_stand_in_sight_and_a_files_new_name_beside_it():
    card = {"type": "desk_action", "kind": "send", "program": "Chat", "window": "Anna - Chat", "text": "I am late"}
    assert asked.question(card, "act", "en")["detail"] == {"window": "Anna - Chat", "quote": "I am late"}
    renamed = asked.question({**card, "kind": "file", "text": "b.txt", "files": ["D:\\work\\a.txt"]}, "act", "en")["detail"]
    assert renamed == {"window": "Anna - Chat", "text": "b.txt", "files": ["D:\\work\\a.txt"]}
