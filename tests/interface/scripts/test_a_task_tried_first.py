"""A task that acts, in the page: its question has “Create”, then “Run once first”, whose tooltip says what that does, and a press on it is
the answer; under the run's result the card lists what the run did, turns the task on for that by a press, and stays as
answered after a reload. A task that is on is offered what a run by a press did beyond it; a card whose task is another one
since, or runs now, says so. Pictures of each state go to the folder in $OUT."""
from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.folders import granted
from harness.model import call, held, say
from harness.page import measured
from harness.wait import until

from mibo.text import i18n

pytestmark = pytest.mark.browser

STRONG = "standin-strong-2"
WORDS = {
    "en": ("Every evening write a short note of the day into my notes folder", "Note of the day",
           "Write a short note of the day into the notes folder", "write a note of the day", "It starts now.",
           "Saved. Today: two calls, the budget sent, a walk after lunch."),
    "zh": ("每天晚上在“笔记”文件夹里写一篇当天的小结", "每日小结", "在“笔记”文件夹里写一篇当天的小结", "写一篇当天的小结", "现在开始运行。",
           "已保存。今天：两次通话，发出了预算，午后散步。"),
    "de": ("Schreibe jeden Abend eine kurze Notiz zum Tag in meinen Notizordner", "Tagesnotiz",
           "Eine kurze Notiz zum Tag in den Notizordner schreiben", "eine Tagesnotiz schreiben", "Sie startet jetzt.",
           "Gespeichert. Heute: zwei Anrufe, das Budget verschickt, ein Spaziergang nach dem Mittag."),
}


def _words(key: str, lang: str, **slots) -> str:
    return i18n.t(f"schedulechat.{key}", lang, **slots)


@pytest.fixture(params=list(WORDS))
def lang(request) -> str:
    return request.param


@pytest.fixture
def app(lang, model, monkeypatch):
    quiet_start(monkeypatch)
    monkeypatch.setattr("harness.page.MODEL", STRONG)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", LLM_MODEL=STRONG, AGENT_LANG=lang, UI_LANG=lang).open()
    served.post("/api/look/toured")
    measured(served)
    yield served
    served.close()


def pictures(page, name: str) -> None:
    if not os.environ.get("OUT"):
        return
    for scheme in ("light", "dark"):
        page.page.emulate_media(color_scheme=scheme)
        for width, height in ((1200, 820), (400, 820)):
            page.page.set_viewport_size({"width": width, "height": height})
            # The reply's own stream stays open while a question waits.
            page.page.wait_for_timeout(400)
            page.page.screenshot(path=Path(os.environ["OUT"]) / f"{name}-{scheme}-{width}.png")
    page.page.emulate_media(color_scheme="light")
    page.page.set_viewport_size({"width": 1200, "height": 820})


def _task(app) -> dict:
    (task,) = app.get("/api/schedule").json()["tasks"]
    return task


def test_a_task_is_run_once_from_its_question_and_turned_on_from_its_result(app, model, browser, lang, tmp_path):
    # A short path, as a person's is.
    folder = tmp_path.parent / f"Notes-{lang}"
    folder.mkdir()
    granted(app, folder)
    gate = threading.Event()
    said, title, request, act, starts, result = WORDS[lang]
    model.script(call("schedule_create", title=title, kind="task", request=request, when="", rule={"repeat": "daily", "time": "20:00"},
                      scope={"area": "commands", "site": str(folder), "act": act}), say(starts),
                 call("write_file", path=str(folder / "2026-12-23.md"), content="x\n"), held(gate, say(result)))
    page = browser.open(app, lang=lang)
    page.type(said)
    buttons = page.page.locator(".askbody .ask-buttons button")
    buttons.first.wait_for()
    assert buttons.all_inner_texts() == [i18n.t("ask.decline", lang), _words("once", lang), i18n.t("ask.acts.standing", lang)]
    assert buttons.nth(1).get_attribute("title") == _words("onceHint", lang)
    # The question alone is its heading: when and what for, then what its runs do unasked; the whole path is a detail.
    assert page.page.locator(".asklead h2").inner_text() == _words("ask", lang, title=title)
    when, unasked = page.page.locator(".asklead p").all_inner_texts()
    assert when.endswith(f" · {request}") and "20:00" in when and folder.name in unasked and act in unasked
    assert str(folder) not in unasked and page.page.locator(".asklead .ask-more").inner_text() == i18n.t("ask.more", lang)
    pictures(page, f"question-{lang}")
    buttons.nth(1).click()
    # They see it at work, with the press that stops it.
    row = page.page.locator(".line.typing")
    row.locator(".chat-waits-stop").wait_for(timeout=60000)
    assert row.locator(".chat-waits-stop").inner_text() == i18n.t("chat.stopOther", lang, name=title)
    until(lambda: (folder / "2026-12-23.md").is_file(), 60, 0.05, "the file")
    pictures(page, f"running-{lang}")
    gate.set()
    card = page.page.locator(".task-offer")
    card.locator(".task-acts").wait_for(timeout=60000)
    assert row.count() == 0 and page.page.locator(".bubble-text").last.inner_text() == _words("once", lang)
    page.settle()
    assert card.locator(".task-acts li").all_inner_texts() == [_words("deeds.create", lang, place=str(folder))]
    presses = card.locator("button")
    assert presses.all_inner_texts() == [_words("menu.change", lang), _words("turnOn", lang)]
    task = _task(app)
    assert task["offer"] and not task["active"]
    pictures(page, f"result-{lang}")
    for width in (1200, 400):
        page.page.set_viewport_size({"width": width, "height": 820})
        # Once the sidebar has given way, nothing of the card is wider than its place.
        page.page.wait_for_function("""() => [...document.querySelectorAll(".task-offer, .task-offer *")].every(
            (node) => node.scrollWidth <= node.clientWidth + 1 || getComputedStyle(node).display === "inline")""")
    page.page.set_viewport_size({"width": 1200, "height": 820})
    # “Change” begins the change in the message box, and leaves the card as it is.
    presses.first.click()
    assert page.page.locator(".chat-input:visible").input_value() == _words("menu.changeText", lang, title=title)
    page.page.locator(".chat-input:visible").fill("")
    presses.last.click()
    page.page.locator(".task-offer.answered").wait_for()
    assert card.locator(".out-about").inner_text() == _words("turnedOn", lang)
    task = _task(app)
    assert task["active"] and [deed["place"] for deed in task["scope"]["watched"]] == [str(folder)]
    page.reload()
    page.page.locator(".task-offer.answered").wait_for()
    assert page.page.locator(".task-offer .out-about").inner_text() == _words("turnedOn", lang) and page.errors == []


OFFER = {"id": "t1", "state": "offer", "title": "Sales line", "kind": "task", "request": "Send one line about the day's sales",
         "rhythm": "Weekdays 18:00", "next": "Thu, Dec 24, 18:00", "perDay": 1, "acts": ["browser"], "seal": "s1", "once": True, "tried": False,
         "scope": {"watched": [{"text": "Press “Send” on mail.example, for lin@team.example", "asks": False}]}}
DID = [{"text": "Press “Send” on mail.example, for lin@team.example", "asks": False},
       {"text": "Create files in C:\\Users\\kim\\Documents\\Sales\\2026", "asks": False},
       {"text": "Press “Pay invoice” on bank.example", "asks": True}]
CARDS = {
    "changed": (OFFER, {"offer": True, "seal": "s1"}),
    "tried": ({**OFFER, "tried": True, "did": DID}, {"offer": True, "seal": "s1", "tried": [1]}),
    "more": ({**OFFER, "tried": True, "active": True, "did": DID}, {"offer": False, "seal": "s1", "tried": [1]}),
    # Its time was changed in the chat since the run: the acts stand on the card all the same.
    "again": ({**OFFER, "tried": True, "scope": {"watched": DID[:2]}}, {"offer": True, "seal": "s1", "tried": [1]}),
    "made": ({**OFFER, "state": "made", "once": True, "scope": {}}, {"offer": False, "seal": "s1"}),
}


@pytest.fixture
def drawn(app, browser, lang):
    """A page whose chat holds one card, its task kept as given; the presses it sends."""
    app.workspace.main_chat.append([{"role": "assistant", "text": WORDS[lang][5]}])
    sent = []

    def of(note: dict, now: dict, mark: bool = False):
        page = browser.open(app, lang=lang)
        page.page.locator(".chat-messages .line").first.wait_for()

        def tasks(route) -> None:
            if route.request.method == "POST":
                sent.append((route.request.url.rsplit("/api/", 1)[1], route.request.post_data_json))
            # Paused since its card came, a task takes the press and stays paused.
            route.fulfill(json={"tasks": [{"id": "t1", "title": "Sales line", "kind": "task", "active": note.get("active", False),
                                           "next": 1, "once": True, **now}], "active": not note.get("active"), "ok": True})
        page.page.route("**/api/schedule", tasks)
        page.page.route("**/api/schedule/offer", tasks)
        page.page.evaluate("""([note, mark]) => window.paScheduleChat.decorate(document.querySelector(".chat-messages .line"),
            mark ? { task: { id: note.id, title: note.title, kind: note.kind } } : { schedule: [note] }, () => false)""", [note, mark])
        page.settle()
        return page
    return of, sent


def pressed(page, sent: list) -> None:
    """Waits for the press to be sent, asking the page meanwhile: a route is answered only while something is asked of it."""
    until(lambda: page.page.evaluate("1") and sent, 10, 0.05, "the press")


@pytest.mark.parametrize("which", list(CARDS))
def test_each_card_offers_what_its_task_needs_and_sends_its_own_seal(drawn, lang, which):
    of, sent = drawn
    note, now = CARDS[which]
    page = of(note, now)
    pictures(page, f"card-{which}-{lang}")
    buttons = page.page.locator(".out button")
    assert buttons.all_inner_texts() == {
        "changed": [i18n.t("ask.decline", lang), _words("once", lang), i18n.t("ask.acts.standing", lang)],
        "tried": [_words("menu.change", lang), _words("turnOn", lang)], "again": [_words("menu.change", lang), _words("turnOn", lang)],
        "more": [_words("menu.change", lang), _words("allowRuns", lang)],
        "made": [_words("once", lang), _words("undo", lang)]}[which]
    if "did" in note:
        assert page.page.locator(".task-acts li").last.inner_text() == _words("eachTime", lang, act=DID[-1]["text"])
    elif which == "again":
        assert page.page.locator(".task-acts li").all_inner_texts() == [act["text"] for act in DID[:2]]
    buttons.nth({"changed": 1, "made": 0}.get(which, -1)).click()
    pressed(page, sent)
    assert sent == [{"changed": ("schedule", {"action": "once", "id": "t1", "seal": "s1"}), "made": ("schedule", {"action": "once", "id": "t1"})}.get(
        which, ("schedule/offer", {"id": "t1", "yes": True, "seal": "s1"}))]
    said = {"tried": _words("turnedOn", lang), "again": _words("turnedOn", lang), "more": _words("states.changed", lang)}.get(which, _words("menu.started", lang))
    page.page.wait_for_function("(said) => document.querySelector('.out .out-about').textContent === said", arg=said)
    assert page.errors == []


@pytest.mark.parametrize(("now", "told"), [
    ({"offer": True, "seal": "other"}, "gone"), ({"offer": True, "seal": "s1", "trying": True}, "menu.started"),
    ({"offer": False, "seal": "other"}, "made")])
def test_a_card_whose_task_is_another_one_since_says_how_it_stands(drawn, lang, now, told):
    of, _sent = drawn
    page = of(OFFER, now)
    page.page.locator(".task-offer.answered").wait_for()
    assert page.page.locator(".task-offer .out-about").inner_text() == _words(told, lang) and page.errors == []


@pytest.mark.parametrize(("acts", "offer", "action"), [(True, False, "once"), (False, False, "run"), (True, True, "once")])
def test_run_now_in_the_menu_runs_a_task_that_acts_with_them_there(drawn, lang, acts, offer, action):
    of, sent = drawn
    page = of(OFFER, {"offer": offer, "seal": "s1", "active": not offer, "once": acts}, mark=True)
    page.page.locator(".task-more").click()
    page.page.locator("#task-menu [data-key=run]").click()
    pressed(page, sent)
    assert sent == [("schedule", {"action": action, "id": "t1"})] and page.errors == []
