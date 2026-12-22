"""Buttons that go once they are pressed, in the chat: the row leaves with its answer, no button is left that can no
longer be pressed, and the keys go on to the message box. A server's form (toolcard.js) says which field it still needs
and gives it the keys."""
from __future__ import annotations

import pytest
from harness.model import say
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser

ON_BOX = "() => document.activeElement.matches('.chat-input')"


@pytest.fixture
def chat(app, model, browser):
    """The app's page on a chat with a reply in it."""
    app.post("/api/look/toured")
    measured(app)
    model.script(say("Low tide at six."))
    app.post("/api/chat", {"text": "When is low tide?"})
    page = browser.open(app)
    page.in_front()
    page.page.get_by_text("Low tide at six.").wait_for()
    yield page
    assert page.errors == []


def _task(p, note: dict) -> None:
    """A reply's line about a task (schedulechat.js), at the thread's end."""
    p.evaluate("""(note) => {
        const node = document.createElement("div");
        document.querySelector(".chat-messages").append(node);
        window.paScheduleChat.decorate(node, { schedule: [note] }, () => {});
    }""", {"id": "t1", "title": "Tide walk", "kind": "remind", "rhythm": "Daily", **note})


@pytest.mark.parametrize("status", [200, 500])
def test_undo_under_a_task_goes_with_its_press(chat, status):
    p = chat.page
    p.route("**/api/schedule/undo", lambda route: route.fulfill(status=status, json={}))
    _task(p, {"state": "made"})
    p.locator(".task-note-undo").click()
    p.locator(".task-note-done").wait_for()
    assert p.locator(".task-note button").count() == 0 and p.evaluate(ON_BOX)


def test_a_task_s_offer_answered_leaves_no_button(chat):
    p = chat.page
    p.route("**/api/schedule", lambda route: route.fulfill(json={"tasks": [{"id": "t1", "offer": True}]}))
    p.route("**/api/schedule/offer", lambda route: route.fulfill(json={"active": True}))
    _task(p, {"state": "offer"})
    p.locator(".task-offer .pa-btn-primary").click()
    p.locator(".task-offer.answered .ask-card-told").wait_for()
    assert p.locator(".task-offer button").count() == 0 and p.evaluate(ON_BOX)


def test_undo_these_changes_goes_with_its_press(chat):
    p = chat.page
    changed = {"kept": True, "undone": False, "items": [{"op": "edited", "path": "/work/notes.txt"}]}
    p.route("**/api/shell/undo", lambda route: route.fulfill(json={**changed, "undone": True}))
    p.evaluate("""(changed) => {
        const node = window.paActivity.changes({ trace: [{ tool: "changes", what: "t1" }] }, { api: async () => changed });
        node.open = true;
        document.querySelector(".chat-messages").append(node);
    }""", changed)
    p.locator(".act-chg-foot button").click()
    p.locator(".act-chg-foot .act-chg-told").wait_for()
    assert p.locator(".act-chg-foot button").count() == 0 and p.evaluate(ON_BOX)


FORM = {"id": "f1", "server": "tides", "tool": "read_tides", "title": "Read tides", "message": "Which harbour?", "fields": [
    {"name": "note", "title": "Note", "description": "", "required": False, "kind": "text", "format": ""},
    {"name": "place", "title": "Harbour", "description": "", "required": True, "kind": "text", "format": ""},
    {"name": "pools", "title": "Pools", "description": "", "required": True, "kind": "choices",
     "options": [{"value": "n", "label": "North"}, {"value": "s", "label": "South"}]},
    {"name": "units", "title": "Units", "description": "", "required": True, "kind": "choice",
     "options": [{"value": "m", "label": "m"}, {"value": "ft", "label": "ft"}]}]}


def _form(p):
    """A server's form under a waiting row."""
    p.evaluate("""(card) => {
        const row = Object.assign(document.createElement("div"), { className: "line typing" });
        document.querySelector(".chat-messages").append(row);
        window.paToolCard.show(row, card);
    }""", FORM)
    return p.locator(".mcp-form")


def test_a_server_s_form_says_what_it_still_needs_and_gives_the_first_such_field_the_keys(chat):
    p = chat.page
    form = _form(p)
    place, north = form.locator("input.pa-input").nth(1), form.locator(".pa-check").first
    # The server's own words stand as a quotation, not as one more field.
    assert form.locator("blockquote.ask-quote").inner_text() == FORM["message"]
    said = form.get_by_role("alert")
    assert said.is_hidden() or said.inner_text() == ""
    form.locator(".pa-btn-primary").click()
    words = i18n.t("setup_tools.errors.tools_required", "en")
    assert form.locator(".ask-form-missing").inner_text() == words
    assert place.evaluate("(node) => node === document.activeElement")
    marked = """() => [...document.querySelectorAll(".mcp-form [aria-invalid=true]")].map((node) =>
      document.getElementById(node.getAttribute("aria-describedby")).textContent)"""
    # Harbour and the two ticks of Pools; what is not required, or has a value, is not marked.
    assert p.evaluate(marked) == [words] * 3
    place.fill("Brest")
    assert p.evaluate(marked) == [words] * 2
    north.check()
    assert p.evaluate(marked) == [] and form.locator(".ask-form-missing").is_hidden()


# The form's answer held until the test gives it with `answer(said)`.
HELD = """() => { const real = window.fetch;
  window.fetch = (url, how) => url !== "/api/mcp/card" || how.method !== "POST" ? real(url, how)
    : new Promise((done) => (window.answer = (said) => done(new Response(JSON.stringify(said))))); }"""


@pytest.mark.parametrize("refused", [True, False])
def test_a_form_sent_keeps_no_button_and_comes_back_when_the_server_wants_it_changed(chat, refused):
    p = chat.page
    p.evaluate(HELD)
    form = _form(p)
    form.locator("input.pa-input").nth(1).fill("Brest")
    form.locator(".pa-check").first.check()
    form.locator(".pa-btn-primary").click()
    # On its way: every control of it is held, its buttons are out of sight and the keys are in the message box.
    assert form.locator("input:enabled, select:enabled, button:enabled").count() == 0
    assert form.locator("button:visible").count() == 0 and p.evaluate(ON_BOX)
    p.evaluate("(said) => window.answer(said)", {"problem": "place: no such harbour"} if refused else {"ok": True})
    if refused:
        form.locator(".ask-card-told").get_by_text(i18n.t("toolcard.fix", "en")).wait_for()
        assert form.locator("button:enabled:visible").count() == 2
        assert p.evaluate("() => document.activeElement.closest('.mcp-form') !== null")
    else:
        chat.settle()
        assert form.locator("button:visible").count() == 0 and p.evaluate(ON_BOX)
