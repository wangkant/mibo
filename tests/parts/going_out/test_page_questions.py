"""A page's question in the chat (asked.question): its sentence and the page as the person sees it, with in sight
under it the words that leave with the press or the page's own question, and why the review asked. The address and the item
a like acts on are not shown with it."""
from __future__ import annotations

import pytest

from mibo.safety import asked
from mibo.text import i18n
from mibo.text.chatlangs import CODES

LIKE = {"kind": "outward", "site": "bilibili.com", "url": "https://www.bilibili.com/video/BV1hPsJ6BEL9/?trackid=web",
        "button": "15.7万 点赞（Q）", "to": "", "text": "15.7万 4.7万 2.6万 4620", "sends": False, "picture": "a.jpg",
        "review": "审查要求确认"}  # copy: voice
SEND = {**LIKE, "kind": "submit", "button": "发送", "to": "小林", "text": "明天下午三点见", "sends": True}  # copy: voice


def test_a_like_is_asked_with_its_sentence_the_page_and_why_the_review_asks():
    question = asked.question(LIKE, "outward", "zh")
    assert question["tier"] == "plain" and question["detail"] == {"picture": "a.jpg", "review": LIKE["review"]}


def test_what_a_press_sends_stays_in_sight_under_the_question():
    question = asked.question(SEND, "outward", "zh")
    assert question["detail"] == {"picture": "a.jpg", "quote": "明天下午三点见", "review": SEND["review"]}


@pytest.mark.parametrize("lang", CODES)
def test_what_a_card_costs_stands_first_in_its_text_and_apart_from_it(lang):
    """The page draws the two apart (activity.js saidOf); `text`, which a typed answer is read against, has both."""
    question = asked.question({**SEND, "kind": "order", "amount": "$12"}, "order", lang)
    assert question["risk"] == "order" and question["cost"] == i18n.t("ask.costly.order", lang)
    assert question["text"].startswith(question["cost"]) and "$12" in question["text"][len(question["cost"]):]
    assert not {"risk", "cost"} & set(asked.question(SEND, "outward", lang))
