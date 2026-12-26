"""Everything the app puts before the person in a chat (harness/drawn.py), in the page they have. Every kind of question,
asked by a step of a real turn: it is drawn in the whole window, in the smallest one and in the small chat, and after the page
is loaded again, with all the gate read of the step and its answers in reach; a yes and a no, given with the mouse or the
keys, reach the step and the reply goes on; and the thread keeps it, open to the same facts. Every part of a message and every
outcome of a step is drawn too. In German, whose words are the longest."""
from __future__ import annotations

import itertools
import os
import re
from pathlib import Path

import pytest
from harness import drawn
from harness.app import App, quiet_start
from harness.model import call, reading, say
from harness.page import measured

from mibo import guards
from mibo.app import workspace
from mibo.engine import appmap
from mibo.recall import consolidate
from mibo.safety import asked, cardwait
from mibo.text import i18n
from mibo.window import app as window
from mibo.window import petchat

pytestmark = pytest.mark.browser

LANG = "de"
ROWS = drawn.questions()
WIDE, NARROW = {"width": 1200, "height": 820}, dict(zip(("width", "height"), window.MIN_SIZE))
# The page looks for what came every few seconds (chatpoll.js POLL_MS); here at once.
AT_ONCE = """{ const later = window.setTimeout;
  window.setTimeout = (run, ms, ...rest) => later(run, ms === 3000 ? 50 : ms, ...rest); }"""
# Whether every one of the controls is in the window with nothing over it.
REACHED = """(controls) => controls.every((node) => {
  const { left, top, right, bottom } = node.getBoundingClientRect();
  return left >= 0 && top >= 0 && right <= innerWidth && bottom <= innerHeight
    && node.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2)); })"""
# The words of the nodes with their folds open, which are left as they were.
OPENED = """(nodes) => { const folds = nodes.flatMap((node) => [...node.querySelectorAll("details:not([open])")]);
  for (const fold of folds) fold.open = true;
  const said = nodes.map((node) => node.innerText).join("\\n");
  for (const fold of folds) fold.open = false;
  return said; }"""
# The sentence that stands for a detail with no words of its own.
SAID = {"changed": "ask.mcpChanged", "hard": "ask.mcpHard", "destructive": "ask.mcpDestructive"}
NO_WORDS = ("picture", "whole")


@pytest.fixture
def app(model, monkeypatch):
    """The app in LANG, past its first run; its settings tool asks the kept question a call names, and `app.answers` has what
    the step was told each time."""
    quiet_start(monkeypatch)
    # A chat this long is folded into memory by a model of its own.
    monkeypatch.setattr(consolidate.Consolidation, "_person_fold_due", staticmethod(lambda *_given: ""))
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", AGENT_LANG=LANG).open()
    served.answers = []

    async def use(agent, args, lookups) -> str:
        row = ROWS[int(args["item"])]
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(guards, "now", lambda workspace=None: row["set"])
            served.answers.append(await served.workspace.character.cards.ask(
                row["card"], lookups.conversation, {"en": "A question"}, yes="yes", no="no", risk=row["risk"], always="always"))
        return "Asked."
    monkeypatch.setattr(appmap, "use", use)
    served.post("/api/look/toured")
    measured(served)
    yield served
    served.close()


def _squeezed(text: str) -> str:
    return "".join(text.split())


def _apart(question: dict) -> tuple[str, str]:
    """A question's sentence, and what the step costs, which its text begins with."""
    cost = question.get("cost", "")
    return question["text"].removeprefix(cost), cost


def _facts(question: dict) -> list[str]:
    """What a person must find in a question: every fact of it, whole."""
    def leaves(value) -> list[str]:
        return [leaf for one in value for leaf in leaves(one)] if isinstance(value, list) else [str(value)]
    def words(name: str, value) -> list[str]:
        # A change is drawn as its text before and after, without the signs of a difference.
        return ([i18n.t(SAID[name], LANG)] if name in SAID
                else [line[1:] for line in value.splitlines() if not line.startswith("@@")] if name == "diff" else leaves(value))
    return [leaf for name, value in question["detail"].items() if name not in NO_WORDS for leaf in words(name, value)]


def _lacks(text: str, facts: list[str]) -> list[str]:
    return [fact for fact in facts if _squeezed(fact) not in _squeezed(text)]


def _stands(page, question: dict) -> None:
    """The question at the box, as it is read and answered there."""
    p = page.page
    lead, body, box = p.locator(".asking .asklead"), p.locator(".askbody"), p.locator(".chat-input:visible")
    lead.locator("h2").wait_for()
    assert _squeezed("".join(lead.locator("h2, p").all_inner_texts())) == _squeezed("".join(_apart(question)))
    presses = body.locator(".ask-buttons button")
    assert presses.all_inner_texts() == [question[key] for key in ("decline", "once", "act", "always") if key in question]
    controls = [one.element_handle() for one in (*presses.all(), box, p.locator(".chat-send:visible"))]
    p.wait_for_function(f"(controls) => ({REACHED})(controls)", arg=controls, timeout=10_000)
    assert _lacks(p.evaluate(OPENED, [lead.element_handle(), body.element_handle()]), _facts(question)) == []
    assert body.locator("img").count() == ("picture" in question["detail"])


def _answered(page, question: dict, yes: bool, by: str) -> str:
    """The person's yes or no, by "mouse" or by "keys"; what the step is told of it."""
    p, box = page.page, page.page.locator(".chat-input:visible")
    offered = next((key for key in cardwait.OTHERS if key in question), "") if yes else ""
    if question["tier"] == "plain" and not offered:
        page.app.model.script(reading(yes), purpose="answer")
        box.fill("ja" if yes else "nein")
        p.locator(".chat-send:visible").click() if by == "mouse" else box.press("Enter")
        return "yes" if yes else "no"
    words = question[offered or ("act" if yes else "decline")]
    button = p.locator(".askbody .ask-buttons").get_by_role("button", name=words, exact=True)
    if by == "mouse":
        button.click()
    else:
        box.focus()
        for _ in range(12):
            p.keyboard.press("Shift+Tab")
            if button.evaluate("(node) => node === document.activeElement"):
                break
        p.keyboard.press("Enter")
    return "always" if offered else "yes" if yes else "no"


def test_the_kept_questions_have_every_kind_and_detail_and_every_cost_of_either_set():
    put = [drawn.put(row, LANG) for row in ROWS]
    # The words that leave with a step stand in sight, as a quotation.
    have = {(one["kind"], "text" if name == "quote" else name) for one in put for name in one["detail"]}
    assert have == {(kind, name) for kind, names in asked.DETAIL.items() for name in names}
    assert {one["kind"] for one in put} == set(asked.DETAIL)
    assert {one["risk"] for one in put if one["tier"] == "card"} == set().union(*guards.table("mind").ALONE.values())
    assert {name for one in put for name in cardwait.OTHERS if name in one} == set(cardwait.OTHERS)


def test_every_question_is_drawn_everywhere_and_answered_and_kept_and_the_reply_goes_on(app, model, browser):
    # Pages that look all the while never come to rest.
    whole = browser.open(app, before=AT_ONCE, settle=False)
    small = browser.open(app, "/compact", bridge=True, before=AT_ONCE, settle=False, width=petchat.SIZE[0], height=petchat.SIZE[1])
    ways = itertools.cycle([(True, "mouse"), (False, "keys"), (True, "keys"), (False, "mouse")])
    for n, (row, (yes, by)) in enumerate(zip(ROWS, ways)):
        question = drawn.put(row, LANG)
        # Words that are no yes are answered as a message of their own.
        end = f"Dann nicht {n}." if question["tier"] == "plain" and not yes else f"Antwort {n}."
        model.script(call("settings", do="list", item=str(n)), say(f"Antwort {n}."), *([say(end)] if "nicht" in end else []))
        whole.type(f"Frage {n}")
        for size in (WIDE, NARROW):
            whole.page.set_viewport_size(size)
            _stands(whole, question)
        _stands(small, question)
        # One of the two is loaded again while it waits, and answers it.
        here = (whole, small)[n % 2]
        here.page.reload()
        _stands(here, question)
        told = _answered(here, question, yes, by)
        for page in (whole, small):
            page.page.get_by_text(end, exact=True).wait_for()
            page.page.locator(".asking").wait_for(state="detached")
            assert page.errors == [], question["text"]
        assert app.answers[n:] == [told]
        whole.page.locator(".chat-send:not(.stopping)").wait_for()
    whole.page.reload()
    kept = whole.page.locator(".chat-messages .line[data-ask]")
    kept.last.wait_for()
    # Up to the first of them, as a reader goes back.
    whole.page.wait_for_function("""(all) => { document.querySelector(".chat-scroll").scrollTop = 0;
      return document.querySelectorAll(".chat-messages .line[data-ask]").length === all; }""", arg=len(ROWS), polling=100)
    for line, row in zip(kept.all(), ROWS):
        question = drawn.put(row, LANG)
        # Its line keeps what it asked about, without the closing question and the marks of one.
        asked, cost = _apart(question)
        asked = re.sub(r"(?<=[.?]) [^.?]+\?$", "", asked.strip()).rstrip("?.")
        assert _lacks(whole.page.evaluate(OPENED, [line.element_handle()]), [asked, cost, *_facts(question)]) == []
    assert whole.missing_words(LANG) == [] and small.missing_words(LANG) == []
    # None of it was left to its bare words (kit.js `orPlain`).
    assert whole.errors == [] and whole.page.get_by_text(i18n.t("chat.notWhole", LANG)).count() == 0


@pytest.mark.parametrize("size", [WIDE, NARROW], ids=["whole", "narrow"])
def test_every_part_of_a_message_and_every_outcome_of_a_step_is_drawn(app, browser, size):
    codes = sorted({*workspace.PROBLEM_CODES.values(), "chat_failed", "app_failed"})
    said = [*drawn.messages(), *({"role": "assistant", "text": f"Schritt {code}.", "why": {"code": code}} for code in codes)]
    told = [{"at": "2026-12-22T10:00:00+00:00", "seq": n, **message} for n, message in enumerate(said, 1)]

    def history(p) -> None:
        p.route("**/api/chat/history*", lambda route: route.fulfill(json={"messages": [] if "after=" in route.request.url else told,
                                                                          "last": len(told), "chat": "c"}))
    page = browser.open(app, first=history, **size)
    p = page.page
    p.locator(f'[data-seq="{len(told)}"]').wait_for()
    assert p.locator(".chat-messages [data-seq]").count() == len(told)
    words = p.evaluate(OPENED, [p.locator(".chat-messages").element_handle()])
    assert _lacks(words, [step["what"] for message in said for step in message.get("trace") or [] if step["tool"] in ("skill", "helper", "shell")]) == []
    assert _lacks(words, [message["text"] for message in said if message.get("why")]) == []
    # Why a reply failed is said by its own sentence, never by the one for anything else.
    assert i18n.t("chat.generic", LANG) not in words and i18n.t("chat.notWhole", LANG) not in words
    # Each kind of step has words while it is under way too.
    live = p.evaluate("""(tools) => tools.map((tool) => { const row = document.createElement("div");
      row.innerHTML = '<span class="doing"></span>';
      return window.paActivity.live(row, { tool, what: "Gezeiten", after: true }) && row.textContent; })""", list(workspace.DOING_TOOLS))
    assert all(live) and len(live) == len(workspace.DOING_TOOLS)
    # An outcome with no word of its own is said by the one for any other (activity.js `status`).
    assert [key for key in page.missing_words(LANG) if not key.startswith("activity.status.")] == [] and page.errors == []
    assert p.evaluate("() => { const box = document.querySelector('.chat-scroll'); return box.scrollWidth <= box.clientWidth; }")
