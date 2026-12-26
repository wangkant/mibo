"""What the page's scripts cannot draw is never left out in silence (kit.js `orPlain`): a question shows its sentence and its
answers and says that something is missing, a message its words, the rest of the chat stands, and the failure is in the app's
log. No answer is made of it: the step waits for the person's own."""
from __future__ import annotations

import pytest
from harness.folders import granted
from harness.model import call, reading, say, text
from harness.page import measured

from mibo.shell import checkpoint
from mibo.text import i18n

pytestmark = pytest.mark.browser

FAILS = "(name) => { window.paActivity[name] = () => { throw new TypeError(`no ${name} can be drawn`); }; }"


@pytest.fixture
def chat(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


@pytest.fixture
def notes(app, tmp_path, monkeypatch):
    """notes.txt in a granted folder where no checkpoint keeps a file: rewriting it is asked on a card."""
    place = tmp_path / "work"
    place.mkdir()
    (place / "notes.txt").write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(checkpoint, "KEEP_MAX", 1)
    return granted(app, place) / "notes.txt"


@pytest.mark.parametrize("yes", [True, False], ids=["yes", "no"])
def test_a_question_whose_facts_cannot_be_drawn_waits_with_its_sentence_and_its_answers(app, model, chat, notes, caplog, yes):
    where = str(notes.parent)
    model.script(call("read_file", path="notes.txt", folder=where),
                 call("write_file", path="notes.txt", content="new\n", folder=where), say("That was all."))
    p = chat.page
    p.evaluate(FAILS, "asked")
    chat.type("Rewrite notes.txt")
    title = p.locator(".asking .asklead h2")
    title.wait_for()
    assert title.inner_text().startswith(i18n.t("ask.costly.replace", "en")) and "notes.txt" in title.inner_text()
    assert p.locator(".askfacts").inner_text() == i18n.t("ask.notWhole", "en")
    decline, act = p.locator(".askbody .ask-buttons button").all()
    assert [act.inner_text(), decline.inner_text()] == [i18n.t("ask.acts.replace", "en"), i18n.t("ask.decline", "en")]
    # It waits for as long as they take: no look at the chat answers it.
    p.wait_for_timeout(200)
    assert notes.read_text(encoding="utf-8") == "old\n"
    (act if yes else decline).click()
    p.get_by_text("That was all.").wait_for()
    assert notes.read_text(encoding="utf-8") == ("new\n" if yes else "old\n")
    kept = p.locator(".chat-messages .line[data-ask]")
    assert title.count() == 0 and i18n.t("chat.notWhole", "en") in kept.inner_text() and "notes.txt" in kept.inner_text()
    assert "no asked can be drawn" in caplog.text and "putQuestion" in caplog.text and chat.errors == []


def test_a_plain_question_whose_facts_cannot_be_drawn_is_answered_by_words(app, model, chat, tmp_path):
    place = tmp_path / "theirs"
    place.mkdir()
    model.script(call("write_file", path="a.txt", content="a", folder=str(place)), say("I left it."), say("All right."))
    # A review with no answer leaves it to them.
    model.script(text("no decision"), text("no decision"), purpose="reviewer")
    model.script(reading(False), purpose="answer")
    p = chat.page
    p.evaluate(FAILS, "asked")
    chat.type(f"Write a.txt in {place}")
    p.locator(".askfacts").get_by_text(i18n.t("ask.notWhole", "en"), exact=True).wait_for()
    chat.type("no")
    p.get_by_text("All right.").wait_for()
    assert list(place.iterdir()) == [] and chat.errors == []


def test_a_message_that_cannot_be_drawn_shows_its_words_and_the_chat_goes_on(app, model, chat, caplog):
    p = chat.page
    p.evaluate("""() => { const real = window.paActivity.thought; window.paActivity.thought = (item) => {
      if (item.text === "Low tide at six.") throw new RangeError("one message"); return real(item); }; }""")
    model.script(say("Low tide at six."), say("High tide at noon."))
    chat.type("When is low tide?")
    p.get_by_text("Low tide at six.").wait_for()
    p.get_by_text(i18n.t("chat.notWhole", "en"), exact=True).wait_for()
    p.locator(".chat-send:not(.stopping)").wait_for()
    chat.type("And high tide?")
    p.get_by_text("High tide at noon.").wait_for()
    assert p.get_by_text(i18n.t("chat.notWhole", "en")).count() == 1 and p.locator(".chat-messages .me").count() == 2
    assert "RangeError: one message" in caplog.text and chat.errors == []
