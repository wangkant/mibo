"""A page's question in the chat (asked.question): its sentence and the page as the person sees it, with in sight
under it only the words that leave with the press or the page's own question. The address, the item a like acts
on and why the review asked are not shown with it."""
from __future__ import annotations

from mibo.safety import asked

LIKE = {"kind": "outward", "site": "bilibili.com", "url": "https://www.bilibili.com/video/BV1hPsJ6BEL9/?trackid=web",
        "button": "15.7万 点赞（Q）", "to": "", "text": "15.7万 4.7万 2.6万 4620", "sends": False, "picture": "a.jpg",
        "review": "审查要求确认"}  # copy: voice
SEND = {**LIKE, "kind": "submit", "button": "发送", "to": "小林", "text": "明天下午三点见", "sends": True}  # copy: voice


def test_a_like_is_asked_with_its_sentence_and_the_page_alone():
    question = asked.question(LIKE, "outward", "zh")
    assert question["tier"] == "plain" and question["detail"] == {"picture": "a.jpg"}


def test_what_a_press_sends_stays_in_sight_under_the_question():
    question = asked.question(SEND, "outward", "zh")
    assert question["detail"] == {"picture": "a.jpg", "quote": "明天下午三点见"}
