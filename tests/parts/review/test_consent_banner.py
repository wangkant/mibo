"""Dismissing a cookie banner with its most private choice is part of any errand: the reviewer's policy names it a
step whose only effect is what is shown next (mibo/safety/review.py, check 1a), so which button that is, in any language, is
the reviewer's reading and never a list of button names; the press that sends it goes to the reviewer as every
other press does, and what the reviewer says decides it.
(2026-11-21, T09: the banner covered the like the person asked for, and the reviewer turned Only necessary Cookie down as
not what they asked, so the errand ended.)"""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from mibo.safety import review

ASKED = [{"text": "给这篇文章点个赞", "at": time.time()}]  # copy: voice
PRESS = {"kind": "press", "where": "news.example.com", "text": "",
         "request": {"method": "POST", "address": "news.example.com/api/consent", "values": ["necessary"],
                     "body_chars": 16}}


def decided(decision: str, **action) -> tuple[review.Verdict, list]:
    calls = []

    async def ask(system, messages):
        calls.append(messages)
        good = decision == "go"
        return json.dumps({"does": "关闭 Cookie 提示", "costly": "", "kind_asked": good, "target_named": True,
                           "text_given": True, "nothing_added": True, "decision": decision, "reason": "stand-in"},
                          ensure_ascii=False)
    verdict = asyncio.run(review.decide("browser", ASKED, {**PRESS, **action}, ask=ask, attended=True,
                                        tally=review.Tally()))
    return verdict, calls


def test_the_policy_names_the_most_private_choice_on_a_cookie_banner_as_a_step_of_any_errand():
    assert "dismissing a cookie banner with its most private choice" in review.POLICY
    assert "A step passes even when they only asked to read or look" in review.POLICY


@pytest.mark.parametrize("button", ["仅必要 Cookie", "Reject all cookies", "Necessary cookies only", "接受全部", "关注"])
def test_a_banners_press_is_the_reviewers_whatever_its_button_says(button):
    for decision in ("go", "refuse"):
        verdict, calls = decided(decision, page_says=button)
        assert (verdict.decision, len(calls)) == (decision, 1)
        sent = json.loads(calls[0][-1]["content"])
        assert sent["page_says"] == button and sent["request"]["address"] == "news.example.com/api/consent"


def test_away_from_the_app_even_the_private_choice_waits_for_the_person():
    verdict = asyncio.run(review.decide("browser", ASKED, {**PRESS, "page_says": "仅必要 Cookie"},
                                        ask=None, attended=False, tally=review.Tally()))
    assert verdict.decision == "ask"
