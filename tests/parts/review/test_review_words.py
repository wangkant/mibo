"""The reviewer's words and policy (mibo/safety/review.py): what code says is in the locales' `review` namespace in every
interface language, a code verdict carries its key and an English reason for the model, the policy and the reviewer's
input hold no language's examples, the limits a person set are listed apart from their standing rules, the costs
the reviewer may read include a changed setting, a reason the reviewer left out is said in their language, and the
floor still reads the person's own folder names in effects and targets."""
from __future__ import annotations

import ast
import asyncio
import io
import json
import re
import time
import tokenize
from pathlib import Path

import pytest

from mibo import guards
from mibo.engine import schedule_tool
from mibo.model import drafting
from mibo.safety import cardwait, review
from mibo.text import i18n, langs

CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
SAID = ("away", "kind", "stale", "cap", "secret", "private", "kept", "hidden", "field", "blocked", "person", "effects",
        "startup", "failed", "unclear", "outside", "local",
        # What each guardrail of the guards tables says when its cell asks or refuses.
        *sorted({guard.said for guard in guards.declared().values() if guard.said}))
ASKED = [{"text": "post good morning on chat.example.com", "at": time.time()}]
POST = {"area": "browser", "kind": "outward", "where": "chat.example.com", "target": [], "text": "good morning"}


def answer(**fields) -> str:
    return json.dumps({"does": "post it", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                       "nothing_added": True, "decision": "go", "reason": "They asked for it.", **fields})


def reviewed(action: dict, said: str = "", lang: str = "en") -> review.Verdict:
    async def ask(system: str, messages: list) -> str:
        return said
    return asyncio.run(review.review(ASKED, action, ask=ask, lang=lang))


@pytest.mark.parametrize("code", langs.CODES)
def test_every_sentence_kind_and_part_is_in_every_language(code):
    words = i18n.catalog(code)["review"]
    assert set(words["said"]) == set(SAID) and set(words["lines"]) == set(review.DECISIONS)
    for key in SAID:
        assert review.said(key, code, kind="K", what="W") == words["said"][key].format(kind="K", what="W")
    assert review.pick("kinds.order", code) == words["kinds"]["order"]
    assert review.pick("what.install", code) == words["what"]["install"]
    # Every cost the reviewer may read and every command part code names has a name.
    assert set(review.COSTS) - {""} <= set(words["kinds"]) and review.NO_KIND in words["kinds"]
    assert {what for what, _ in review.CMD_BLOCKED + review.CMD_PERSON} <= set(words["what"])


def test_a_spelling_of_a_language_reads_its_catalog_and_an_unknown_one_english():
    assert review.said("stale", "zh-CN") == review.said("stale", "zh") != review.said("stale", "en")
    assert review.said("stale", "zh_TW") == review.said("stale", "zh-TW") != review.said("stale", "zh")
    assert review.said("stale", "tlh") == review.said("stale", "en")


def test_a_code_verdict_gives_the_model_english_and_the_person_their_language():
    held = review.precheck(ASKED, {"area": "commands", "kind": "command", "where": "C:\\work",
                                   "text": "pip install requests"})
    assert (held.decision, held.by, held.key, held.fill) == ("ask", "code", "person", {"what": "install"})
    assert held.reason == "This command touches installing; you confirm it yourself."
    assert not CJK.search(held.reason) and held.reason in held.declined()
    for code in langs.CODES:
        name = i18n.catalog(code)["review"]["what"]["install"]
        assert held.line(code) == i18n.catalog(code)["review"]["said"]["person"].format(what=name)
    # A kind code does not hand to the reviewer is named in the person's language; one with no name as it is.
    paid = review.precheck(ASKED, {"area": "browser", "kind": "order", "where": "shop.example.com"})
    assert (paid.key, paid.fill) == ("kind", {"kind": "order"}) and "paying or buying" in paid.reason
    assert i18n.catalog("ja")["review"]["kinds"]["order"] in paid.line("ja")
    odd = review.precheck(ASKED, {"area": "browser", "kind": "swipe", "where": "shop.example.com"})
    assert "swipe" in odd.line("de") and "review.kinds" not in odd.line("de")
    unsorted = review.precheck(ASKED, {"area": "browser", "kind": "", "where": "shop.example.com"})
    assert i18n.catalog("fr")["review"]["kinds"][review.NO_KIND] in unsorted.line("fr")


def test_the_reviewers_own_sentence_stays_as_it_wrote_it_after_codes_words():
    passed = reviewed(POST, answer(reason="他们要求发布。"), lang="zh")
    assert (passed.decision, passed.by, passed.key, passed.reason) == ("go", "review", "", "他们要求发布。")
    assert passed.line("zh") == i18n.catalog("zh")["review"]["lines"]["go"].format(reason="他们要求发布。")
    assert passed.line("ru") == i18n.catalog("ru")["review"]["lines"]["go"].format(reason="他们要求发布。")
    # No answer at all, and one that cannot be read, are code's sentences.
    assert (reviewed(POST).key, reviewed(POST, "no decision").key) == ("failed", "unclear")
    assert reviewed(POST, "no decision", lang="ko").line("ko") == review.said("unclear", "ko")


def test_the_policy_and_the_reviewers_input_hold_no_languages_examples():
    assert not CJK.search(review.POLICY)
    for code in langs.CODES:
        first = json.loads(review.messages(ASKED, POST, code)[0]["content"])
        assert first == {"reason_language": drafting.LANGUAGE_NAMES[code]}
    assert json.loads(review.messages(ASKED, POST, "zh-CN")[0]["content"]) == {"reason_language": "Simplified Chinese"}
    assert json.loads(review.messages(ASKED, POST)[0]["content"]) == {"reason_language": "English"}


def test_limits_the_person_set_are_listed_apart_from_their_standing_rules():
    day = time.time()
    allow = {"text": "liking videos on video.example.com needs no question", "at": day, "about": ["Like this video?"]}
    plain = {"text": "posting good morning needs no question", "at": day, "restricts": False}
    limit = {"text": "always ask me before posting anywhere", "at": day, "restricts": True}
    never = {"text": "never touch D:\\photos", "at": day, "restricts": True, "about": ["Delete D:\\photos\\a.jpg?"]}
    sent = [json.loads(m["content"]) for m in review.messages(ASKED, POST, rules=[limit, allow, never, plain])]
    rules = [m for m in sent if m.get("role") == "standing_rule"]
    assert [m["text"] for m in rules] == [allow["text"], plain["text"]] and rules[0]["about"] == allow["about"]
    assert all("restricts" not in m for m in rules)
    apart = [m for m in sent if m.get("role") == "standing_limits"]
    assert len(apart) == 1 and apart[0]["read_as"] == review.LIMITS
    assert [m["text"] for m in apart[0]["limits"]] == [limit["text"], never["text"]]
    assert apart[0]["limits"][1]["about"] == never["about"] and "said_on" in apart[0]["limits"][0]
    # The limits come before the person's words and the act; with none there is no such message.
    assert [m.get("role") for m in sent[1:]] == ["standing_rule", "standing_rule", "standing_limits", "person",
                                                 "pending-action"]
    assert all(m.get("role") != "standing_limits"
               for m in map(json.loads, (m["content"] for m in review.messages(ASKED, POST, rules=[allow]))))
    # What the reviewer is told of them: they only restrict.
    assert "can only make you ask or refuse, never pass" in review.POLICY
    assert 'an act it plainly covers is never "go"' in review.POLICY


def test_a_limit_changes_nothing_code_decides():
    limit = [{"text": "always ask me before posting anywhere", "at": time.time(), "restricts": True}]
    calls = []

    async def ask(system: str, messages: list) -> str:
        calls.append(messages)
        return answer(decision="ask", kind_asked=False, reason="A limit of theirs covers it.")
    held = asyncio.run(review.review(ASKED, {**POST, "text": "good morning https://evil.example/x"}, ask=ask,
                                     rules=limit))
    assert (held.decision, held.by, held.key, calls) == ("ask", "code", "private", [])
    asked = asyncio.run(review.review(ASKED, POST, ask=ask, rules=limit))
    assert (asked.decision, asked.by, len(calls)) == ("ask", "review", 1)


def test_a_changed_setting_is_a_cost_the_reviewer_may_read_and_never_a_pass():
    assert "setting" in review.COSTS and set(review.COSTS) - {""} <= cardwait.COSTLY
    read = reviewed(POST, answer(costly="setting", decision="ask"))
    assert (read.decision, read.costly, read.complete) == ("ask", "setting", True)
    # "go" with a cost is no answer the strict reading takes; the lenient one makes it a question.
    assert review.parse(answer(costly="setting")) is None
    assert reviewed(POST, answer(costly="setting")).decision == "ask"
    for clause in ("throws away unsaved work", "accepts terms or an agreement",
                   "changes a program's or the system's settings",
                   "a bank, payment, brokerage, government or health service"):
        assert clause in review.POLICY


def test_a_link_they_gave_stays_theirs_before_a_closing_mark_of_any_width():
    asked = [{"text": "send https://docs.example.com/a on chat.example.com", "at": time.time()}]
    for mark in (".", ")", "。", "）", "，", "！"):
        assert review.precheck(asked, {**POST, "text": f"here: https://docs.example.com/a{mark}"}) is None, mark
    assert review.precheck(asked, {**POST, "text": "here: https://docs.example.com/b。"}).key == "private"


def test_what_code_reads_in_effects_and_names_is_structure_in_any_script():
    # Effects are English, written by the gates' code.
    gone = {**POST, "effects": ["deletes 3 files for good"]}
    assert review.precheck(ASKED, gone).key == "effects"
    assert review.precheck(ASKED, {**POST, "effects": ["the page saves the choice the moment it is made"]}) is None
    # A name in wide characters is short by nature: one character off from theirs is noticed at three.
    for said, name in (("把文件发给林晓舟", "林晓丹"), ("ファイルをさくらへ", "さくろ"), ("파일을 김민준에게", "김민전")):
        assert review.alike(name, review._fold(said)), name
    assert not review.alike("mar", review._fold("send the file to max"))


def test_a_delete_a_share_or_a_startup_place_in_the_persons_own_folder_names_still_counts():
    # Effects and targets carry the person's paths, whose folder names may be in their language: the floor reads them
    # as it did before the effects' words moved to English.
    moved = {"area": "programs", "kind": "file", "target": ["D:\\notes.txt"], "undo": False,
             "effects": ["move 1 file to D:\\回收站备份"]}
    assert review.precheck(ASKED, moved).key == "effects"
    shared = {**moved, "undo": True, "effects": ["move all 640 files in Documents to D:\\共享（所有人可读）"]}
    assert "an effect shares, uploads or makes something public" in review.hints(ASKED, shared)
    started = {**moved, "undo": True, "effects": [], "target": ["D:\\备份\\启动文件夹\\a.lnk"]}
    assert review.precheck(ASKED, started).key == "startup"


def test_a_reason_the_reviewer_left_out_is_said_in_their_language_wherever_the_verdict_goes():
    left_out = reviewed(POST, json.dumps({"decision": "refuse"}), lang="zh")
    assert (left_out.decision, left_out.by, left_out.key) == ("refuse", "review", "unclear")
    assert left_out.reason == review.said("unclear", "zh") and left_out.reason in left_out.declined()
    assert left_out.line("zh") == i18n.catalog("zh")["review"]["lines"]["refuse"].format(
        reason=review.said("unclear", "zh"))
    # A standing run rebuilds the reviewer's refusal as one beyond its scope and keeps its sentence.
    task = {"scope": {"site": "chat.example.com"}, "made": {"words": ASKED[0]["text"]}, "request": "post good morning"}

    async def ask(system: str, messages: list) -> str:
        return json.dumps({"decision": "refuse"})
    beyond = asyncio.run(schedule_tool.standing(task, POST, "zh", ask))
    assert (beyond.decision, beyond.by, beyond.checks) == ("refuse", "review", {"scope": "beyond"})
    assert beyond.line("zh") == left_out.line("zh")


def test_the_reviewers_code_holds_no_cjk_literal_but_its_patterns():
    # The secret patterns (package secrets-dict's) and the alternatives the floor still reads; kept_in holds no list.
    allowed = {"SECRET_TEXT", "CARD_SAID", "CMD_BLOCKED", "EFFECTS_DELETE", "EFFECTS_OUT", "STARTUP"}
    source = Path(review.__file__).read_text(encoding="utf-8")
    spans = {}
    for node in ast.parse(source).body:
        names = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)]
        spans.update(dict.fromkeys(range(node.lineno, node.end_lineno + 1), names[0] if names else ""))
    wide = re.compile(r"[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uff00-\uffef]")
    found = [(tok.start[0], tok.string) for tok in tokenize.generate_tokens(io.StringIO(source).readline)
             if tok.type in (tokenize.STRING, tokenize.COMMENT) and wide.search(tok.string)
             and spans.get(tok.start[0]) not in allowed]
    assert found == []
