"""Buttons that go once they are pressed, in the chat: no button is left that can no longer be pressed, and the keys go
on to the message box. A server's form (toolcard.js) stands at the message box, says which field it still needs and
gives it the keys, and once sent leaves a row in the thread."""
from __future__ import annotations

import pytest
from harness.model import hang, say
from harness.page import measured

from mibo.connectors import mcp_schema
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
    sent = []
    p.route("**/api/schedule/undo", lambda route: (sent.append(route.request.post_data_json), route.fulfill(status=status, json={})))
    _task(p, {"state": "made", "reply": "r1"})
    p.locator(".task-note button").click()
    words = i18n.t("schedulechat.undone" if status == 200 else "schedulechat.undoGone", "en")
    p.locator(".task-note .out-about").get_by_text(words, exact=True).wait_for()
    assert p.locator(".task-note button").count() == 0 and p.evaluate(ON_BOX)
    # What that reply did, and no other.
    assert sent == [{"id": "t1", "reply": "r1"}]


def test_a_task_s_offer_answered_leaves_no_button(chat):
    p = chat.page
    p.route("**/api/schedule", lambda route: route.fulfill(json={"tasks": [{"id": "t1", "offer": True}]}))
    p.route("**/api/schedule/offer", lambda route: route.fulfill(json={"active": True}))
    _task(p, {"state": "offer"})
    p.locator(".task-offer .pa-btn-primary").click()
    p.locator(".task-offer.answered").get_by_text(i18n.t("schedulechat.made", "en"), exact=True).wait_for()
    assert p.locator(".task-offer button").count() == 0 and p.evaluate(ON_BOX)


def test_undo_these_changes_goes_with_its_press(chat):
    p = chat.page
    changed = {"kept": True, "undone": False, "items": [{"op": "edited", "path": "/work/notes.txt"}]}
    p.route("**/api/shell/undo", lambda route: route.fulfill(json={**changed, "undone": True}))
    p.evaluate("""(changed) => {
        const line = Object.assign(document.createElement("div"), { className: "line" });
        const foot = Object.assign(document.createElement("div"), { className: "act-src" });
        line.append(window.paActivity.changes({ trace: [{ tool: "changes", what: "t1" }] }, { api: async () => changed }, foot), foot);
        document.querySelector(".chat-messages").append(line);
    }""", changed)
    head, undo = p.locator(".act-chg-head"), p.locator(".act-src > .act-undo")
    undo.wait_for()
    # Opened, the line under the reply gives its undo to the foot of the list; shut, it has it back.
    head.click()
    assert head.get_attribute("aria-expanded") == "true" and undo.is_hidden()
    assert p.locator(".act-chg-list").is_visible() and p.locator(".act-chg-foot button").is_visible()
    head.click()
    assert head.get_attribute("aria-expanded") == "false" and p.locator(".act-chg-list").is_hidden()
    undo.click()
    head.get_by_text(i18n.t("activity.undone", "en")).wait_for()
    assert p.locator(".act-chg button:not(.act-chg-head, .act-chg-name), .act-src > .act-undo").count() == 0 and p.evaluate(ON_BOX)


def test_undo_stands_under_the_latest_changes_alone(chat):
    """An earlier reply's changes are taken back from its opened list, never by one stray press."""
    p = chat.page
    p.evaluate("""() => {
        const items = [{ op: "edited", path: "/work/notes.txt" }];
        for (const turn of ["t1", "t2"]) {
            const run = Object.assign(document.createElement("section"), { className: "ai" });
            const line = Object.assign(document.createElement("div"), { className: "line" });
            const foot = Object.assign(document.createElement("div"), { className: "act-src" });
            line.append(window.paActivity.changes({ trace: [{ tool: "changes", what: turn }] },
                { api: async () => ({ kept: true, undone: false, items }) }, foot), foot);
            run.append(line);
            document.querySelector(".chat-messages").append(run);
        }
    }""")
    rows = p.locator(".act-src > .act-undo")
    rows.nth(1).wait_for()
    assert [rows.nth(n).is_visible() for n in (0, 1)] == [False, True]
    p.locator(".act-chg-head").first.click()
    assert p.locator(".act-chg-foot button").first.is_visible()


@pytest.mark.parametrize("width", [480, 1200])
def test_a_changed_file_is_named_in_full_and_its_folder_stands_under_it_where_there_is_no_room_beside(chat, width):
    p = chat.page
    p.set_viewport_size({"width": width, "height": 820})
    name = "the_quarterly_report_of_the_harbour_office_" * 4 + ".py"
    p.evaluate("""(items) => document.querySelector(".chat-messages").append(
        window.paActivity.changes({ trace: [{ tool: "changes", what: "t1" }] }, { api: async () => ({ kept: true, items }) }, document.createElement("div")))""",
               [{"op": "edited", "path": f"/work/{name}"}, {"op": "deleted", "path": "/old/a.tmp"}])
    p.locator(".act-chg-head").click()
    long = p.locator("button.act-chg-name")
    assert long.inner_text() == name and long.evaluate("(node) => node.scrollWidth <= node.clientWidth")
    # Also beside the longest word for what was done, which takes two lines there.
    p.evaluate("() => { document.querySelectorAll('.act-chg-op')[1].textContent = 'Moved to the Recycle Bin of this computer'; }")
    under = """() => { const row = document.querySelectorAll(".act-chg-row")[1];
      const at = (one) => row.querySelector(one).getBoundingClientRect();
      return Math.round(at(".act-chg-where").top - at(".act-chg-name").bottom); }"""
    assert p.evaluate(under) == (0 if width == 480 else -20)


def test_what_could_not_be_undone_is_said_under_the_row(chat):
    p = chat.page
    changed = {"kept": True, "undone": False, "items": [{"op": "edited", "path": "/work/notes.txt"}]}
    p.route("**/api/shell/undo", lambda route: route.fulfill(json={**changed, "undone": True, "left": ["/work/notes.txt"]}))
    p.evaluate("""(changed) => {
        const foot = Object.assign(document.createElement("div"), { className: "act-src" });
        document.querySelector(".chat-messages").append(
          window.paActivity.changes({ trace: [{ tool: "changes", what: "t1" }] }, { api: async () => changed }, foot), foot);
    }""", changed)
    p.locator(".act-src > .act-undo").click()
    p.locator(".act-chg-told").get_by_text(i18n.t("activity.undoLeft", "en", count=1), exact=True).wait_for()


FORM = {"id": "f1", "server": "tides", "tool": "read_tides", "title": "Read tides", "message": "Which harbour?", "fields": [
    {"name": "note", "title": "Note", "description": "", "required": False, "kind": "text", "format": ""},
    {"name": "place", "title": "Harbour", "description": "", "required": True, "kind": "text", "format": ""},
    {"name": "pools", "title": "Pools", "description": "", "required": True, "kind": "choices",
     "options": [{"value": "n", "label": "North"}, {"value": "s", "label": "South"}]},
    {"name": "units", "title": "Units", "description": "", "required": True, "kind": "choice",
     "options": [{"value": "m", "label": "m"}, {"value": "ft", "label": "ft"}]}]}


@pytest.fixture
def asking(chat, model, app):
    """The chat with a reply on its way whose step is a server's tool, and the form it waits on (`hub`: the card the
    service lists)."""
    p = chat.page
    chat.hub = {"card": {**FORM, "typed": False}}
    p.route("**/api/mcp/card", lambda route: route.fulfill(json=chat.hub) if route.request.method == "GET"
            else route.fallback())
    p.route("**/api/chat/history*", lambda route: route.fulfill(json={
        **route.fetch().json(), "messages": [], "doing": {"tool": "mcp", "what": "tides"}}))
    model.script(hang())
    chat.type("Read the tides")
    p.locator(".asking .ask-form").wait_for()
    yield chat
    p.unroute_all(behavior="ignoreErrors")
    app.post("/api/chat/stop", {"chat": "main", "why": "stopped"})


def test_a_server_s_form_stands_at_the_box_while_the_thread_says_it_waits(asking):
    p = asking.page
    assert p.locator(".asklead h2").inner_text() == i18n.t("toolcard.askTitle", "en", server="tides")
    assert p.locator(".asklead p").inner_text() == i18n.t("toolcard.askMeta", "en", tool="read_tides")
    assert p.locator(".line.typing .asks").inner_text().strip() == i18n.t("toolcard.waiting", "en")
    assert p.locator("#side-main-sub").inner_text() == i18n.t("activity.status.asked", "en")
    assert p.locator(".askbody .ask-buttons button").all_inner_texts() == ["Decline", "Submit"]
    # Words typed do not answer it: the box keeps its own words.
    assert p.locator(".chat-input").get_attribute("placeholder") != i18n.t("chat.confirmAsk", "en")


def test_a_form_the_server_no_longer_waits_on_leaves_the_box(asking):
    p = asking.page
    asking.hub = {"card": None}
    p.locator(".asking").wait_for(state="detached")
    assert p.locator(".askbody").is_hidden() and p.locator(".asklead > *").count() == 0


def test_a_form_whose_server_begins_its_ticks_with_a_number_is_drawn_with_none(asking):
    p = asking.page
    fields = mcp_schema.ask_fields({"properties": {"pools": {
        "title": "Pools", "type": "array", "items": {"enum": ["north", "south"]}, "default": 3}}})
    asking.hub = {"card": {**FORM, "id": "f2", "typed": False, "fields": fields}}
    ticks = p.locator(".askbody .ask-field-choice")
    ticks.first.wait_for()
    assert ticks.all_inner_texts() == ["North", "South"] and p.locator(".askbody .pa-check:checked").count() == 0
    assert p.locator(".askbody .ask-buttons button").count() == 2


def test_a_form_that_cannot_be_drawn_says_so_and_can_be_declined(asking, caplog):
    p, sent = asking.page, []
    p.route("**/api/mcp/card", lambda route: (sent.append(route.request.post_data_json), route.fulfill(json={"ok": True}))
            if route.request.method == "POST" else route.fulfill(json=asking.hub))
    asking.hub = {"card": {**FORM, "id": "f2", "typed": False, "fields": [{"name": "size", "title": "Size", "kind": "choice"}]}}
    p.locator(".askfacts").get_by_text(i18n.t("ask.notWhole", "en"), exact=True).wait_for()
    assert p.locator(".asklead h2").inner_text() == i18n.t("toolcard.askTitle", "en", server="tides")
    (decline,) = p.locator(".askbody .ask-buttons button").all()
    assert decline.inner_text() == i18n.t("toolcard.decline", "en")
    decline.click()
    p.locator(".chat-messages .act-status").get_by_text(i18n.t("toolcard.askNo", "en"), exact=True).wait_for()
    assert sent == [{"id": "f2", "answer": "no"}] and "at form" in caplog.text


def test_a_server_s_form_says_what_it_still_needs_and_gives_the_first_such_field_the_keys(asking):
    p = asking.page
    form = p.locator(".askbody")
    place, north = form.locator("input.pa-input").nth(1), form.locator(".pa-check").first
    # The server's own words stand as a quotation, not as one more field.
    assert form.locator("blockquote.ask-quote").inner_text() == FORM["message"]
    assert form.locator(".ask-form-missing").is_hidden() and form.locator(".ask-form-told").is_hidden()
    form.locator(".pa-btn-primary").click()
    words = i18n.t("setup_tools.errors.tools_required", "en")
    assert form.locator(".ask-form-missing").inner_text() == words
    # Said over the buttons, not at the end of what scrolls.
    assert p.locator(".askfacts .ask-form-missing, .askfacts .ask-form-note").count() == 0
    assert place.evaluate("(node) => node === document.activeElement")
    marked = """() => [...document.querySelectorAll(".askbody [aria-invalid=true]")].map((node) =>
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


@pytest.mark.parametrize("answered", ["refused", "taken", "gone", "declined"])
def test_a_form_sent_is_held_then_goes_and_comes_back_when_the_server_wants_it_changed(asking, answered):
    p = asking.page
    p.evaluate(HELD)
    form = p.locator(".askbody")
    form.locator("input.pa-input").nth(1).fill("Brest")
    form.locator(".pa-check").first.check()
    form.locator(".ask-buttons button").nth(0 if answered == "declined" else 1).click()
    # On its way: every control of it is held and the keys are in the message box.
    assert form.locator("input:enabled, select:enabled, button:enabled").count() == 0 and p.evaluate(ON_BOX)
    p.evaluate("(said) => window.answer(said)", {"refused": {"problem": "place: no such harbour"}, "taken": {"ok": True},
                                                 "gone": {"ok": False}, "declined": {"ok": True}}[answered])
    if answered == "refused":
        form.locator(".ask-form-told").get_by_text(i18n.t("toolcard.fix", "en")).wait_for()
        assert form.locator("button:enabled").count() == 2
        assert p.evaluate("() => document.activeElement.closest('.askbody') !== null")
    else:
        # A line in the thread says what became of it; the same form, still listed by the service, does not come back.
        words = {"taken": "askOnce", "gone": "gone", "declined": "askNo"}[answered]
        p.locator(".chat-messages .act-status").get_by_text(i18n.t(f"toolcard.{words}", "en"), exact=True).wait_for()
        # The line that it waits goes with it, not a look later.
        assert p.locator(".line.typing .asks").count() == 0
        with p.expect_response(lambda one: one.url.endswith("/api/mcp/card") and one.request.method == "GET"):
            pass
        assert form.is_hidden() and p.locator(".asking").count() == 0 and p.evaluate(ON_BOX)
