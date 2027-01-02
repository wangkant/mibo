"""The chat page's scripts (chat.js and the files it makes, app.js) against the app and the scripted model: what a
person types reaches the model and its reply shows, stop ends a turn and gives the words back, a reply that outlasts
the page's wait is stopped, a reply whose request was lost on the way
still shows and the message is offered again only once the service kept it unanswered, a message typed while a reply
runs waits in a row above the box until the reply ends by itself, and a “Temporary chat” opened from the "+" menu leaves
nothing behind, and a press of "Always allow" under a connector tool's question ends that tool's questions."""
from __future__ import annotations

import json
import re
import sys
import textwrap
import threading
import time

import pytest
from harness.model import call, fail, hang, held, paused, say, text, think
from harness.page import measured
from harness.wait import until

from mibo.store import settingsfile
from mibo.text import i18n

pytestmark = pytest.mark.browser


def _chat(browser, app, **found):
    """The app's page past its first run, on the main chat; `found` what the check of the model found."""
    app.post("/api/look/toured")
    measured(app, **found)
    page = browser.open(app)
    # The box sits in the empty start once the chat's history is read; words sent before that are drawn over.
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def test_a_message_typed_in_the_box_reaches_the_model_and_its_reply_shows(app, model, browser):
    page = _chat(browser, app)
    model.script(say("Tide pools fill at high water."))
    box = page.page.locator(".chat-input:visible")
    box.fill("What are tide pools?")
    box.press("Enter")
    page.page.get_by_text("Tide pools fill at high water.").wait_for()
    (asked,) = model.asked()
    assert "What are tide pools?" in json.dumps(asked["body"]["messages"][-1], ensure_ascii=False)
    assert page.page.locator(".chat-messages").get_by_text("What are tide pools?").count() == 1
    assert page.errors == [] and page.refused == []


def test_stop_ends_the_turn_and_gives_the_words_back_to_the_box(app, model, browser):
    page = _chat(browser, app)
    model.script(hang())
    box = page.page.locator(".chat-input:visible")
    box.fill("Plan a week of dinners")
    box.press("Enter")
    stop = page.page.locator(".chat-send.stopping")
    stop.wait_for()
    stop.click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    # There and there alone: the message it was is out of the thread.
    assert box.input_value() == "Plan a week of dinners" and page.page.locator(".chat-messages .me").count() == 0
    # The request to the service is closed just after the page has its box back.
    until(lambda: not app.get("/api/chat/doing").json()["busy"], seconds=30, step=0.05, what="the turn over")
    assert app.get("/api/chat/doing").json()["busy"] is False
    # Nor is it there twice once the page is loaded again: the box holds its words still.
    until(lambda: app.get("/api/chat/draft?chat=main&box=window").json()["said"], seconds=30, step=0.05, what="the draft kept")
    page.reload()
    page.page.wait_for_function("(said) => document.querySelector('.chat-input').value === said", arg="Plan a week of dinners")
    page.page.wait_for_function("() => !document.querySelector('.chat-messages .me')")
    (last,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert last["text"] == "Plan a week of dinners" and last.get("failed") == "stopped"
    assert page.errors == []


def test_the_page_waits_for_a_reply_as_long_as_the_service_says_and_a_margin(app, model, browser):
    page = _chat(browser, app)
    page.page.evaluate("""() => {
      const real = window.setTimeout;
      window.waits = [];
      window.setTimeout = (run, ms, ...rest) => { window.waits.push(ms); return real(run, ms, ...rest); };
    }""")
    model.script(hang())
    page.type("Plan a week of dinners")
    stop = page.page.locator(".chat-send.stopping")
    stop.wait_for()
    waits = page.page.evaluate("window.waits")
    stop.click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert (app.get("/api/state").json()["turnS"] + 30) * 1000 in waits
    assert page.errors == []


# The page's request for a reply lost on the way while the service takes it: "after" the service answered, or "soon"
# while it still works on it.
_LOST = """(when) => {
  const real = window.fetch;
  window.fetch = (url, init) => {
    const sent = real(url, init);
    if (url !== "/api/chat") return sent;
    sent.catch(() => null);
    return when === "after" ? sent.then(() => { throw new TypeError("Failed to fetch"); })
      : new Promise((_, refuse) => setTimeout(() => refuse(new TypeError("Failed to fetch")), 300));
  };
}"""


def test_a_reply_whose_answer_was_lost_on_the_way_shows_and_the_message_is_not_marked(app, model, browser):
    page = _chat(browser, app)
    page.page.evaluate(_LOST, "after")
    model.script(say("Tide pools fill at high water."))
    page.type("What are tide pools?")
    page.page.get_by_text("Tide pools fill at high water.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".unanswered").count() == 0
    assert page.errors == []


def test_a_message_still_being_answered_is_not_offered_again_until_it_is_settled(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("Low tide is at six.")))
    page = _chat(browser, app)
    page.page.evaluate(_LOST, "soon")
    page.type("When is low tide?")
    # Past two of the page's looks at the chat, the request lost, the service still on it.
    page.page.wait_for_timeout(7000)
    assert page.page.locator(".unanswered").count() == 0 and page.page.locator(".line.typing").count() == 1
    gate.set()
    page.page.get_by_text("Low tide is at six.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".unanswered").count() == 0
    assert len(model.asked()) == 1 and page.errors == []


def test_a_message_still_being_answered_when_the_page_opens_shows_as_waiting(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("Low tide is at six.")))
    app.post("/api/look/toured")
    measured(app)
    threading.Thread(target=lambda: app.post("/api/chat", {"text": "When is low tide?", "chat": "main",
                                                           "attachments": []}), daemon=True).start()
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    page = browser.open(app, settle=False)
    page.page.locator(".line.typing").wait_for()
    # Its looks ask from that message on, not with the whole chat read again each time.
    page.page.wait_for_event("request", predicate=lambda request: "/history?chat=main&after=1&mark=" in request.url)
    gate.set()
    page.page.locator(".chat-messages .line:not(.typing)").get_by_text("Low tide is at six.").wait_for()
    # The waiting row goes as the answer is drawn.
    assert page.page.locator(".line.typing").count() == 0
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".line.typing").count() == 0 and page.page.locator(".unanswered").count() == 0
    assert page.page.locator(".chat-messages .me").count() == 1 and page.errors == []


def test_a_reply_under_way_when_the_page_is_loaded_again_can_be_stopped(app, model, browser):
    page = _chat(browser, app)
    model.script(hang())
    page.type("Plan a week of dinners")
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    page.page.reload()
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".chat-input:visible").input_value() == "Plan a week of dinners"
    (said,) = app.get("/api/chat/history").json()["messages"]
    assert said["failed"] == "stopped" and page.page.locator(".chat-messages .me").count() == 0
    assert len(model.asked()) == 1 and page.errors == []


def test_a_message_the_service_kept_unanswered_is_offered_again(app, model, browser):
    page = _chat(browser, app)
    page.page.evaluate(_LOST, "after")
    model.script(fail(500))
    page.type("What are tide pools?")
    page.page.locator(".unanswered").wait_for()
    assert page.page.locator(".notice button.msg-again").count() == 1
    assert page.errors == []


def test_a_message_sent_while_the_service_is_out_of_reach_is_offered_again_and_its_button_sends_it(app, model, browser):
    page = _chat(browser, app)
    words = page.page.evaluate("() => paI18n.words('chat')")
    chat = re.compile(r"/api/chat(/history.*)?$")
    page.page.route(chat, lambda route: route.abort())
    page.type("What are tide pools?")
    note = page.page.locator(".unanswered + .notice")
    note.wait_for()
    assert note.locator(".why").inner_text() == words["network"]
    page.page.unroute(chat)
    model.script(say("Tide pools fill at high water."))
    note.get_by_role("button", name=words["retry"], exact=True).click()
    page.page.get_by_text("Tide pools fill at high water.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    # Sent once: the words stand once in the thread, unmarked, and reached the model once.
    assert page.page.locator(".chat-messages .me").count() == 1 and page.page.locator(".unanswered").count() == 0
    assert len(model.asked()) == 1 and page.errors == []


# The reply's request lost on the way while the service works on it, and the service out of reach from the second
# time the page asks after that what became of the message.
_LOST_THEN_GONE = r"""() => {
  const real = window.fetch;
  let lost = false, read = 0;
  window.fetch = (url, init) => {
    if (url === "/api/chat") {
      real(url, init).catch(() => null);
      return new Promise((_, refuse) => setTimeout(() => {
        lost = true;
        refuse(new TypeError("Failed to fetch"));
      }, 300));
    }
    if (lost && /^\/api\/chat\/history\?chat=main(&after=-1)?&mark=/.test(url) && ++read > 1) return Promise.reject(new TypeError("Failed to fetch"));
    return real(url, init);
  };
}"""


def test_a_lost_reply_is_offered_again_once_the_service_cannot_be_asked_what_became_of_it(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("Low tide is at six.")))
    page = _chat(browser, app)
    page.page.evaluate(_LOST_THEN_GONE)
    page.type("When is low tide?")
    try:
        note = page.page.locator(".unanswered + .notice")
        note.wait_for()
        assert note.locator(".why").inner_text() == page.page.evaluate("() => paI18n.words('chat').network")
    finally:
        gate.set()
    # What the service answered meanwhile still comes with the page's next look.
    page.page.get_by_text("Low tide is at six.").wait_for()
    assert len(model.asked()) == 1 and page.errors == []


def test_a_reply_already_reasoning_when_the_page_opens_shows_its_reasoning_on_the_waiting_row(app, model, browser):
    gate = threading.Event()
    model.script(paused(gate, [think("Seventeen twenties first."), say("It is 391.")]))
    app.post("/api/look/toured")
    measured(app, thinking="yes", context=400_000, thinking_detail={"param": "reasoning_effort", "reasons": True})
    threading.Thread(target=lambda: app.post("/api/chat", {"text": "What is 17 times 23?", "chat": "main",
                                                           "attachments": []}), daemon=True).start()
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    page = browser.open(app, settle=False)
    try:
        page.page.locator(".line.typing .think-said", has_text="Seventeen twenties first.").wait_for()
    finally:
        gate.set()
    page.page.locator(".line:not(.typing)").get_by_text("It is 391.", exact=True).wait_for()
    assert page.page.locator(".line.typing").count() == 0 and page.errors == []


# The waits for a reply as the page arms them, kept so a test can end one as its time running out does.
_WAITS = """(turn) => {
  const real = window.setTimeout;
  window.waits = [];
  window.setTimeout = (run, ms, ...rest) => {
    if (ms === turn) window.waits.push(run);
    return real(run, ms, ...rest);
  };
}"""


def test_a_reply_that_outlasts_the_wait_is_stopped_and_its_message_is_offered_again(app, model, browser):
    page = _chat(browser, app)
    page.page.evaluate(_WAITS, (app.get("/api/state").json()["turnS"] + 30) * 1000)
    model.script(hang())
    page.type("Plan a week of dinners")
    page.page.locator(".chat-send.stopping").wait_for()
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    page.page.evaluate("() => window.waits.at(-1)()")
    note = page.page.locator(".unanswered + .notice")
    note.wait_for()
    assert note.locator(".why").inner_text() == page.page.evaluate("() => paI18n.words('chat').timeout")
    # Not stopped by the person: the words stay in the thread and out of the box.
    assert page.page.locator(".chat-input:visible").input_value() == ""
    (last,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert last["text"] == "Plan a week of dinners" and last.get("failed") == "timeout"
    assert page.errors == []


def test_stop_gives_the_words_back_though_the_stop_itself_did_not_reach_the_service(app, model, browser):
    page = _chat(browser, app)
    page.page.route("**/api/chat/stop", lambda route: route.abort())
    model.script(hang())
    page.type("Plan a week of dinners")
    stop = page.page.locator(".chat-send.stopping")
    stop.wait_for()
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    with page.page.expect_event("requestfailed", lambda request: request.url.endswith("/api/chat/stop")):
        stop.click()
    # The service still answers the message: the page waits on it until the reply ends another way.
    assert app.post("/api/chat/stop", {"chat": "main", "why": "stopped"}).status_code == 200
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.page.locator(".chat-input:visible").input_value() == "Plan a week of dinners"
    (last,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert last.get("failed") == "stopped" and page.errors == []


def test_the_end_of_a_reply_leaves_the_keys_where_the_person_is_typing(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("Low tide is at six.")))
    app.post("/api/agents", {"name": "Mail reader", "task": "Read."}, own_page=True)
    page = _chat(browser, app)
    page.type("When is low tide?")
    page.page.locator(".side-agent").hover()
    page.page.locator(".side-agent .side-chat-more").click()
    page.page.locator("#agent-edit").click()
    page.page.locator("#agent-task").fill("")
    page.page.locator("#agent-task").click()
    page.page.keyboard.type("Read my mail every")
    gate.set()
    page.page.get_by_text("Low tide is at six.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    page.page.keyboard.type(" morning")
    assert page.page.locator("#agent-task").input_value() == "Read my mail every morning"
    assert page.page.locator(".chat-input:visible").input_value() == ""
    # Nowhere else in use, the box takes them for the next message.
    model.script(say("At noon."))
    page.page.locator("#agent-form button[type=button]").click()
    page.type("And high tide?")
    page.page.get_by_text("At noon.").wait_for()
    page.page.wait_for_function("() => document.activeElement.matches('.chat-input')")
    assert page.errors == [] and page.refused == []


def test_a_model_found_out_of_reach_while_the_page_is_open_is_said_over_the_box(app, browser):
    page = _chat(browser, app)
    banner = page.page.locator(".chat-banner:visible")
    assert banner.count() == 0
    # As the question asked of it at the start leaves it, the page up by then.
    app.workspace.character.agent.models.unreachable = True
    banner.wait_for()
    app.workspace.character.agent.models.unreachable = False
    banner.wait_for(state="hidden")
    assert page.errors == []


def test_a_slip_in_settings_json_is_said_over_the_box_with_the_way_to_where_the_file_is_named(app, browser):
    app.workspace.config()
    file = settingsfile.path(app.home)
    whole = file.read_text(encoding="utf-8")
    file.write_text(whole.rstrip("}\n") + "\n", encoding="utf-8")
    page = _chat(browser, app)
    banner = page.page.locator(".chat-banner:visible")
    banner.wait_for()
    line = i18n.t("setup_device.keptBroken", "en", line=settingsfile.broken(app.home)["line"])
    assert banner.locator(".chat-banner-text").inner_text() == line
    banner.locator(".chat-banner-link").click()
    page.page.get_by_text(str(file), exact=False).wait_for()
    assert page.page.locator("#setup-view:visible").get_by_text(line, exact=False).count() == 1
    # With no settings from before it, no model is connected: said where the way to one stands under the chat.
    app.workspace.main_chat.append([{"role": "user", "text": "Tides?"}, {"role": "assistant", "text": "Twice a day."}])
    file.with_name("settings.json.last").unlink()
    page.page.reload()
    page.page.locator(".chat-off-text:visible").get_by_text(i18n.t(
        "setup_device.keptLost", "en", line=settingsfile.broken(app.home)["line"])).wait_for()
    file.write_text(whole, encoding="utf-8")
    page.page.reload()
    page.page.locator(".chat-input:visible").wait_for()
    assert page.page.locator(".chat-banner:visible").count() == 0 and page.errors == []


def test_an_outage_is_said_over_the_box_then_by_the_message_that_met_it_and_goes_once_a_reply_comes(app, model, browser):
    app.workspace.character.agent.models.unreachable = True
    page = _chat(browser, app)
    banner = page.page.locator(".chat-banner:visible")
    banner.wait_for()
    model.script(fail(500), say("Tide pools fill at high water."))
    page.type("What are tide pools?")
    page.page.locator(".unanswered").wait_for()
    page.settle()
    assert banner.count() == 0 and page.page.locator(".chat-messages .notice.failed").count() == 1
    page.page.locator(".msg-again").click()
    page.page.get_by_text("Tide pools fill at high water.").wait_for()
    page.settle()
    assert banner.count() == 0 and page.errors == []


def test_do_it_under_a_scheduled_run_is_queued_while_a_reply_runs_and_a_retry_waits_for_its_end(app, model, browser):
    app.workspace.main_chat.append([
        {"role": "user", "text": "An earlier question", "failed": "chat_failed"},
        {"role": "assistant", "text": "The digest is ready.", "task": {"title": "Digest"},
         "proposals": ["Send the digest to Ana"]}])
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    words = page.page.evaluate("() => paI18n.words('schedulechat')")
    gate = threading.Event()
    model.script(held(gate, say("Low tide is at six.")), say("Sent to Ana."))
    again = page.page.locator(".msg-again")
    assert again.is_enabled()
    page.type("When is low tide?")
    page.page.locator(".chat-send.stopping").wait_for()
    assert again.is_disabled()
    page.page.get_by_role("button", name=words["doIt"], exact=True).click()
    asked = words["askText"].replace("{what}", "Send the digest to Ana")
    assert _rows(page) == [asked] and page.page.locator(".task-note-done").inner_text() == words["asked"]
    # The pressed button is gone: the box holds the focus in its place.
    assert page.page.evaluate("() => document.activeElement.matches('.chat-input')")
    gate.set()
    page.page.get_by_text("Sent to Ana.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert asked in _sent(model)[1] and again.is_enabled()
    assert page.errors == [] and page.refused == []


def test_stopped_words_come_back_with_their_file_their_quote_and_their_choices(app, model, browser):
    app.workspace.main_chat.append([{"role": "assistant", "text": "A walk for you.", "card": {
        "id": "a1b2c3", "kind": "article", "title": "Tide walk", "site": "shore.example",
        "url": "https://shore.example/walk"}}])
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    p.locator(".reply-btn").first.click()
    # A choice an earlier version's draft held.
    p.evaluate("() => paPlus.of(document.querySelector('.chat-input')).put(['search_off'])")
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "tides.txt", "mimeType": "text/plain", "buffer": b"low water at six"}])
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    chips = p.locator(".plus-chip-text:visible").all_inner_texts()

    def held_there() -> tuple:
        return (p.locator(".chat-input:visible").input_value(), p.locator(".chat-tray .att-name").all_inner_texts(),
                p.locator(".chat-composer-quote:visible").count(), p.locator(".plus-chip-text:visible").all_inner_texts())
    whole = ("Read this file", ["tides.txt"], 1, chips)
    assert len(chips) == 1
    model.script(hang())
    page.type("Read this file")
    p.locator(".chat-send.stopping").wait_for()
    assert held_there() == ("", [], 0, [])
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    p.locator(".chat-send.stopping").click()
    p.locator(".chat-send:not(.stopping)").wait_for()
    assert held_there() == whole
    # Sent again as they stand; one taken out of the queue comes back with its file too.
    gate = threading.Event()
    model.script(held(gate, say("Noted.")))
    p.locator(".chat-input:visible").press("Enter")
    p.locator(".chat-send.stopping").wait_for()
    until(lambda: len(model.asked()) == 2, seconds=30, step=0.05, what="the second try")
    assert "low water at six" in _sent(model)[1] and "Tide walk" in json.dumps(model.asked()[1]["body"], ensure_ascii=False)
    p.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "more.txt", "mimeType": "text/plain", "buffer": b"high water at noon"}])
    p.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    page.type("And this one")
    p.locator(".chat-queue-row").get_by_role("button", name="Remove", exact=True).click()
    assert held_there() == ("And this one", ["more.txt"], 0, [])
    gate.set()
    p.get_by_text("Noted.").wait_for()
    assert page.errors == [] and page.refused == []


def _sent(model) -> list[str]:
    """The words each request to the model ended with, in order."""
    return [json.dumps(asked["body"]["messages"][-1], ensure_ascii=False) for asked in model.asked()]


def _rows(page) -> list[str]:
    return page.page.locator(".chat-queue-row .chat-queue-text").all_inner_texts()


def test_a_message_typed_during_a_reply_waits_in_a_row_and_is_sent_when_the_reply_ends(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("Low tide is at six.")), say("Bring boots."))
    page = _chat(browser, app)
    page.type("When is low tide?")
    page.page.locator(".chat-send.stopping").wait_for()
    box = page.page.locator(".chat-input:visible")
    box.fill("What should I bring?")
    assert page.page.locator(".chat-send").get_attribute("aria-label") == "Queue"
    box.press("Enter")
    assert _rows(page) == ["What should I bring?"] and box.input_value() == ""
    gate.set()
    page.page.get_by_text("Bring boots.").wait_for()
    page.page.locator(".chat-queue").wait_for(state="hidden")
    sent = _sent(model)
    assert len(sent) == 2 and "When is low tide?" in sent[0] and "What should I bring?" in sent[1]
    assert page.errors == [] and page.refused == []


def test_two_queued_messages_are_sent_in_the_order_they_were_typed(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("One.")), say("Two."), say("Three."))
    page = _chat(browser, app)
    page.type("First question")
    page.page.locator(".chat-send.stopping").wait_for()
    page.type("Second question")
    page.page.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": "notes.txt", "mimeType": "text/plain", "buffer": b"tide tables"}])
    page.page.locator(".chat-tray .att:not(.pa-shimmer)").wait_for()
    page.type("Third question")
    # What was attached goes with the queued message, its count in the row.
    assert _rows(page) == ["Second question", "Third question"]
    assert page.page.locator(".chat-queue-files").all_inner_texts() == ["Attachments: 1"]
    assert page.page.locator(".chat-tray").is_hidden()
    gate.set()
    page.page.get_by_text("Three.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    sent = _sent(model)
    assert [word in said for word, said in zip(("First", "Second", "Third"), sent)] == [True] * 3 and len(sent) == 3
    assert "tide tables" in sent[2] and "tide tables" not in sent[1]
    assert page.errors == [] and page.refused == []


def test_send_now_stops_the_reply_and_sends_that_message_with_the_rest_behind_it(app, model, browser):
    model.script(hang(), say("About the second."), say("About the first."))
    page = _chat(browser, app)
    page.type("A long plan")
    page.page.locator(".chat-send.stopping").wait_for()
    page.type("Queued first")
    page.type("Queued second")
    page.page.locator(".chat-queue-row", has_text="Queued second").get_by_role("button", name="Send now").click()
    page.page.get_by_text("About the first.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    sent = _sent(model)
    assert len(sent) == 3 and "Queued second" in sent[1] and "Queued first" in sent[2]
    # The stopped message stays in the thread, and the box stays as the person left it.
    assert page.page.locator(".chat-input:visible").input_value() == ""
    stored = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert stored[0]["text"] == "A long plan" and stored[0].get("failed") == "stopped"
    assert page.errors == [] and page.refused == []


def test_removing_a_queued_message_puts_its_words_back_in_an_empty_box(app, model, browser):
    gate = threading.Event()
    model.script(held(gate, say("Done.")))
    page = _chat(browser, app)
    page.type("Start")
    page.page.locator(".chat-send.stopping").wait_for()
    page.type("Maybe later")
    page.page.locator(".chat-queue-row").get_by_role("button", name="Remove", exact=True).click()
    # Taken back from the reply it was given to first.
    page.page.locator(".chat-queue").wait_for(state="hidden")
    assert page.page.locator(".chat-input:visible").input_value() == "Maybe later"
    gate.set()
    page.page.get_by_text("Done.").wait_for()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    assert len(model.asked()) == 1
    assert page.errors == [] and page.refused == []


def test_a_stopped_reply_leaves_the_queue_until_the_person_sends_again(app, model, browser):
    model.script(hang(), say("Here is the plan."), say("Here is the list."))
    page = _chat(browser, app)
    page.type("Plan a week of dinners")
    page.page.locator(".chat-send.stopping").wait_for()
    until(model.asked, seconds=30, step=0.05, what="the reply asked for")
    page.type("And a shopping list")
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    page.settle()
    assert len(model.asked()) == 1 and _rows(page) == ["And a shopping list"]
    row = page.page.locator(".chat-queue-row")
    assert row.get_by_role("button", name="Send now").is_visible() and row.get_by_role("button", name="Remove").is_visible()
    # The stopped words came back to the box: sent again, they go first and the queue follows their reply.
    box = page.page.locator(".chat-input:visible")
    assert box.input_value() == "Plan a week of dinners"
    box.press("Enter")
    page.page.get_by_text("Here is the list.").wait_for()
    sent = _sent(model)
    assert len(sent) == 3 and "Plan a week of dinners" in sent[1] and "And a shopping list" in sent[2]
    # They take the stopped message's place in the chat.
    said = [m["text"] for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert said == ["Plan a week of dinners", "And a shopping list"]
    assert page.errors == [] and page.refused == []


def test_a_private_chat_opened_from_the_menu_keeps_nothing_and_is_left_back_to_the_main_chat(app, model, browser, tmp_path):
    page = _chat(browser, app)
    model.script(say("Noted, and only here."))
    page.page.locator(".chat-attach:visible").click()
    page.page.get_by_role("menuitemcheckbox", name="Temporary chat").click()
    page.page.locator(".chat-private-toggle:visible").wait_for()
    assert page.page.locator(".chat-hello:visible p").inner_text() == i18n.t("chat.privateNote", "en")
    (opened,) = [chat for chat in app.get("/api/chats").json()["chats"] if chat.get("private")]
    box = page.page.locator(".chat-input:visible")
    # Words found nowhere else in a home (a port, a time or an id may hold any four digits).
    box.fill("My locker tag says QZXV-4512")
    box.press("Enter")
    page.page.get_by_text("Noted, and only here.").wait_for()

    page.page.locator(".chat-attach:visible").click()
    page.page.get_by_role("menuitemcheckbox", name="Temporary chat").click()
    page.page.locator(".chat-private:visible").wait_for(state="detached")
    page.page.locator("#side-main[aria-current='page']").wait_for()
    assert page.page.locator(".chat-input:visible").count() == 1
    kept = [path for path in app.home.rglob("*") if path.is_file() and b"QZXV-4512" in path.read_bytes()]
    assert kept == [] and opened["id"] in {chat["id"] for chat in app.get("/api/chats").json()["chats"]}
    assert page.errors == []


_LET_GO = """([selector, name]) => {
  const moved = new DataTransfer();
  moved.items.add(new File(["tide tables"], name, { type: "text/plain" }));
  const drop = new DragEvent("drop", { dataTransfer: moved, bubbles: true, cancelable: true });
  document.querySelector(selector).dispatchEvent(drop);
  return drop.defaultPrevented;
}"""


def test_a_file_let_go_on_the_chat_rides_on_the_next_message_and_one_let_go_elsewhere_does_nothing(app, browser):
    page = _chat(browser, app)
    # On the sidebar: the page takes the drop so the window opens nothing, and attaches nothing.
    assert page.page.evaluate(_LET_GO, ["#side-settings", "elsewhere.txt"]) is True
    assert page.page.locator(".att").count() == 0
    assert page.page.evaluate(_LET_GO, [".chat:not([hidden])", "tides.txt"]) is True
    page.page.locator(".att", has_text="tides.txt").wait_for()
    assert page.page.locator(".att").count() == 1
    assert page.errors == [] and page.refused == []


def test_only_the_words_under_way_move_while_a_turn_runs_and_the_face_stays_still(app, model, browser):
    page = _chat(browser, app, thinking="yes", context=400_000,
                 thinking_detail={"param": "reasoning_effort", "reasons": True})
    gate = threading.Event()
    model.script(paused(gate, [think("Seventeen twenties first."), say("It is 391.")]))
    # Asked to move less, from before the row is drawn.
    page.page.emulate_media(reduced_motion="reduce")
    box = page.page.locator(".chat-input:visible")
    box.fill("What is 17 times 23?")
    box.press("Enter")
    page.page.locator(".line.typing .think-said.going").wait_for()
    # How the reasoning's line moves, and whether anything is drawn on or about the last message's face, still or not.
    marks = """() => {
        const run = [...document.querySelectorAll(".ai")].at(-1);
        const face = getComputedStyle(run.querySelector(".ai-face"));
        return [getComputedStyle(run.querySelector(".think-said")).animationName,
                getComputedStyle(run, "::before").content, face.animationName, face.boxShadow];
    }"""
    assert page.page.evaluate(marks) == ["none", "none", "none", "none"]
    page.page.emulate_media(reduced_motion="no-preference")
    assert page.page.evaluate(marks) == ["act-shine", "none", "none", "none"]
    gate.set()
    page.page.get_by_text("It is 391.", exact=True).wait_for()
    page.page.locator(".line.typing").wait_for(state="detached")
    assert page.page.evaluate(marks) == ["none", "none", "none", "none"]
    assert page.errors == []


def test_a_running_command_is_said_by_what_it_does_and_its_time_counts_on_each_second(app, model, browser):
    page = _chat(browser, app)
    model.script(hang())
    box = page.page.locator(".chat-input:visible")
    box.fill("What is in my folder?")
    box.press("Enter")
    page.page.locator(".chat-send.stopping").wait_for()
    # The step as shell/tool.py writes it while a command runs: what it does, how long it has run, its last line.
    record = app.workspace.desktop / "chat-doing.json"
    until(lambda: model.asked() and record.exists(), seconds=30, step=0.05, what="the step record")
    turn = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps({"conversation": turn["conversation"], "turn": turn["turn"], "tool": "shell",
                                  "what": "Listing the files in Kim", "seconds": 24, "last": "notes.txt",
                                  "at": time.time(), "entries": [], "read": {}}), encoding="utf-8")
    doing = app.get("/api/chat/doing").json()["doing"]
    assert (doing["tool"], doing["what"], doing["last"]) == ("shell", "Listing the files in Kim", "notes.txt")
    assert 24 <= doing["seconds"] <= 30
    row = page.page.locator(".line.typing .doing")
    clock = row.locator(".act-live-time")
    clock.wait_for()
    # The sentence itself, with no "Running a command" before it.
    assert row.locator(".act-live-head").inner_text() == "Listing the files in Kim"
    assert row.locator(".act-live-print").inner_text() == "notes.txt"
    # Its words carry the light while the step is under way; its icon stands still.
    moves = "(n) => getComputedStyle(n).animationName"
    assert row.locator(".act-live-head").evaluate(moves) == "act-shine"
    assert page.page.locator(".line.typing .act-live-icon").evaluate(moves) == "none"
    first = int(re.fullmatch(r"(\d+)s", clock.inner_text()).group(1))
    assert first >= 24
    # Counted on by the page itself: the same words change with no new answer from the service, which draws
    # them afresh every three seconds.
    for _ in range(3):
        counted = page.page.evaluate("""async () => {
            const node = document.querySelector(".line.typing .act-live-time");
            const was = node.textContent;
            for (let n = 0; n < 30 && node.isConnected && node.textContent === was; n++)
                await new Promise((done) => setTimeout(done, 100));
            return node.isConnected && node.textContent !== was;
        }""")
        if counted:
            break
    assert counted
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()
    assert page.errors == []


def test_the_models_reasoning_is_kept_folded_above_its_reply_and_a_reply_with_none_has_no_such_line(app, model, browser):
    page = _chat(browser, app)
    box = page.page.locator(".chat-input:visible")
    reasoning = "17 x 23: 17 x 20 = 340, 17 x 3 = 51.\n<b>340 + 51 = 391</b>"
    model.script([think(reasoning), say("It is 391.")])
    box.fill("What is 17 times 23?")
    box.press("Enter")
    page.page.get_by_text("It is 391.", exact=True).wait_for()
    fold = page.page.locator(".chat-messages details.think")
    # Its time is said from a second on, which a slow computer takes.
    said = re.compile(r"Thought (process|for \d+s)")
    assert said.fullmatch(fold.locator(".think-said").inner_text())
    thought = fold.locator(".think-text")
    assert not thought.is_visible()
    fold.locator("summary").click()
    # Its own words as they came, lines kept and markup shown as text; a second press folds them again.
    assert thought.is_visible() and thought.inner_text() == reasoning
    assert thought.locator("b").count() == 0 and page.page.locator(".chat-messages details.act").count() == 0
    fold.locator("summary").click()
    assert not thought.is_visible()
    model.script(say("Yes."))
    box.fill("Sure?")
    box.press("Enter")
    page.page.get_by_text("Yes.", exact=True).wait_for()
    assert page.page.locator(".chat-messages details.think").count() == 1
    # Kept with the chat: there again when the page is opened anew.
    page.reload()
    page.page.locator(".chat-messages details.think .think-said", has_text=said).wait_for()
    assert page.errors == []


def test_reasoning_shows_as_one_line_while_it_is_written_then_says_the_time_it_took_in_its_place(app, model, browser):
    page = _chat(browser, app, thinking="yes", context=400_000,
                 thinking_detail={"param": "reasoning_effort", "reasons": True})
    box = page.page.locator(".chat-input:visible")
    gate = threading.Event()
    latest = "Seventeen twenties, then seventeen threes."
    model.script(paused(gate, [think(f"Twenty first. {latest}"), say("It is 391.")]))
    box.fill("What is 17 times 23?")
    box.press("Enter")
    row = page.page.locator(".line.typing")
    live = row.locator("details.think:not([open])")
    # One line, in place of the dots while the model is at it: its latest sentence, the rest folded.
    live.locator(".think-said.going", has_text=latest).wait_for()
    assert live.locator(".think-said").inner_text() == latest
    assert not live.locator(".think-text").is_visible() and not row.locator(".dots").is_visible()
    # A press opens it whole as it is written, and another folds it.
    live.locator("summary").click()
    assert row.locator("details.think[open] .think-text").inner_text() == f"Twenty first. {latest}"
    row.locator("summary").click()
    assert not row.locator(".think-text").is_visible()
    # Long enough that the time it took is a second or more.
    live.locator(".think-time", has_text=re.compile(r"\d+s")).wait_for()
    # Where the line sits in the character's message once it has come in, and how tall it is.
    place = """async (head) => {
        await Promise.all(head.closest(".line").getAnimations().map((motion) => motion.finished));
        const box = head.getBoundingClientRect();
        return [box.top - head.closest(".ai").getBoundingClientRect().top, box.height];
    }"""
    was = live.locator("summary").evaluate(place)
    gate.set()
    page.page.locator(".line:not(.typing)").get_by_text("It is 391.", exact=True).wait_for()
    assert page.page.locator(".line.typing").count() == 0
    fold = page.page.locator(".chat-messages details.think:not([open])")
    assert re.fullmatch(r"Thought for \d+s", fold.locator(".think-said").inner_text())
    assert fold.locator("summary").evaluate(place) == was
    assert page.errors == [] and page.refused == []


def test_a_step_that_ended_between_two_looks_still_shows_the_reply_thinking(app, model, browser):
    page = _chat(browser, app)
    gate = threading.Event()
    # A file written in the chat's own scratch folder ends at once, well inside the page's look at the turn.
    model.script(call("write_file", path="notes.md", content="- tide tables\n", folder="scratch"),
                 held(gate, say("Written down.")))
    box = page.page.locator(".chat-input:visible")
    box.fill("Note the tide tables for me")
    box.press("Enter")
    try:
        page.page.locator(".chat-messages .doing").filter(has_text="Thinking").wait_for(timeout=10000)
    finally:
        gate.set()
    page.page.get_by_text("Written down.").wait_for()
    assert page.errors == []


# A stdio MCP server with one harmless tool that writes; every call answers "done".
NOTES_SERVER = textwrap.dedent('''
    import json, sys
    TOOL = {"name": "write_file", "description": "Writes a file.",
            "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}}
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        method = m.get("method")
        if method == "initialize":
            r = {"protocolVersion": m["params"].get("protocolVersion"), "capabilities": {"tools": {}},
                 "serverInfo": {"name": "notes", "version": "1"}}
        elif method == "tools/list":
            r = {"tools": [TOOL]}
        elif method == "tools/call":
            r = {"content": [{"type": "text", "text": "done"}], "isError": False}
        else:
            r = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')


def _mode(app) -> str:
    return next(t["mode"] for s in app.get("/api/mcp").json()["servers"] for t in s["tools"] if t["name"] == "write_file")


def test_always_allow_under_a_tools_question_is_pressed_once_and_the_tool_is_not_asked_about_again(app, model, browser,
                                                                                                   tmp_path):
    script = tmp_path / "notes_server.py"
    script.write_text(NOTES_SERVER, encoding="utf-8")
    assert app.post("/api/mcp", {"add": json.dumps({"notes": {"command": sys.executable, "args": [str(script)]}})}).status_code == 200
    until(lambda: next(s["state"] for s in app.get("/api/mcp").json()["servers"] if s["name"] == "notes")
          == "connected", seconds=30, step=0.1, what="the notes server connected")
    page = _chat(browser, app)
    # The reviewer reads the step whole, finds no cost and leaves it to the person: an ordinary question.
    model.script(text(json.dumps({"does": "write a file", "costly": "", "kind_asked": True, "target_named": False,
                                  "text_given": True, "nothing_added": True, "decision": "ask",
                                  "reason": "stand-in"})), purpose="reviewer")
    model.script(call("use_tool", server="notes", tool="write_file", arguments={"path": "a.txt"}), say("Saved a.txt."))
    page.type("Save a.txt")
    reply = page.page.locator(".askbody .ask-buttons button")
    reply.wait_for()
    label = reply.inner_text()
    assert "write_file" in label and reply.is_enabled() and reply.get_attribute("title")
    assert _mode(app) == "auto"
    reply.focus()
    assert page.page.evaluate("document.activeElement.closest('.askbody') !== null")
    reply.click()
    page.page.get_by_text("Saved a.txt.").wait_for()
    # The press, which allows more than this once, is their message in the chat, the reply is gone, and the rule is kept.
    assert page.page.locator(".chat-messages .me").get_by_text(label, exact=True).count() == 1
    assert page.page.locator(".askbody button").count() == 0
    assert _mode(app) == "always"
    # The next call of that tool runs with no question: the reviewer reads it for its cost alone and finds none.
    model.script(text(json.dumps({"does": "write a file", "costly": "", "kind_asked": True, "target_named": True,
                                  "text_given": True, "nothing_added": True, "decision": "go",
                                  "reason": "stand-in"})), purpose="reviewer")
    model.script(call("use_tool", server="notes", tool="write_file", arguments={"path": "b.txt"}), say("Saved b.txt."))
    page.type("Save b.txt")
    page.page.get_by_text("Saved b.txt.").wait_for()
    assert page.page.locator(".chat-messages .line[data-ask]").count() == 1
    assert page.errors == [] and page.refused == []
