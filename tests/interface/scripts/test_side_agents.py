"""The agents in the sidebar (sideagents.js, panels/agents.py): under the character's card a row for each agent of
theirs and a button that makes one in a small form on the page, which refuses an empty name, a name already taken
and empty instructions in the app's own words; pressing a row opens the agent's own chat, whose turns carry its
instructions; its menu renames it, edits its instructions and deletes it after one question, its chat with it. A
helper the model kept on their yes is listed the same way."""
from __future__ import annotations

import json
import threading
import time

import pytest
from harness.folders import Profile
from harness.home import restarted
from harness.model import call, held, reading, say
from harness.page import measured
from harness.wait import until

from mibo.engine import agentchats, kepthelpers
from mibo.safety.acting import Modes
from mibo.text import i18n

pytestmark = pytest.mark.browser

FLIGHTS = "Look up flights for the dates they give and list the three cheapest."


def _page(browser, app, **opened):
    """The app's page past its first run, on the main chat."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, **opened)
    page.page.locator("#side-agent-new").wait_for()
    return page


def _make(app, name: str, task: str = FLIGHTS) -> str:
    return app.post("/api/agents", {"name": name, "task": task}, own_page=True).json()["id"]


def _kept(app) -> list[dict]:
    return kepthelpers.load(app.workspace.helpers_folder())["kept"]


def _refused(page, code: str, lang: str = "en") -> None:
    """The form says the app's refusal `code`, on its own line."""
    error = page.page.locator("#agent-form .agent-error")
    error.wait_for()
    assert error.text_content() == i18n.t(f"agents.errors.{code}", lang)


def test_a_long_agent_name_leaves_its_state_visible_when_the_menu_appears(app, browser):
    name = "Evidence reviewer for the annual report"
    ident = _make(app, name)
    app.workspace.agent_runs[ident] = "queued"
    page = _page(browser, app, lang="de")
    row = page.page.locator(".side-agent")
    row.hover()
    for state in ("queued", "running", "finished", "failed"):
        app.workspace.agent_runs[ident] = state
        page.page.evaluate("window.paChats()")
        label = page.page.locator(f'.side-agent[data-run="{state}"] .side-agent-state')
        label.wait_for()
        assert label.inner_text() == i18n.t(f"agents.{state}", "de")
        assert row.locator(".side-chat-title").text_content() == name
        assert label.evaluate("""node => {
          const menu = node.closest("li").querySelector(".side-chat-more");
          return node.scrollWidth <= node.clientWidth &&
            node.getBoundingClientRect().right <= menu.getBoundingClientRect().left;
        }""")
    assert page.errors == []


def test_the_menu_stops_only_the_assignment_it_opened_on(app, browser, monkeypatch):
    ident = _make(app, "Reviewer")
    listed = app.workspace.list_agents
    active = {"runId": "first", "runState": "queued"}
    seen = []

    async def stop(agent, token):
        seen.append((agent, token))
        active.clear()
        active.update(runState="stopped")
        return True

    monkeypatch.setattr(app.workspace, "list_agents", lambda: [{**listed()[0], **active}])
    monkeypatch.setattr(app.workspace, "stop_assignment", stop)
    page = _page(browser, app, lang="zh")
    row = page.page.locator(".side-agent")
    row.hover()
    row.locator(".side-chat-more").click()
    button = page.page.locator("#agent-stop")
    assert button.inner_text() == i18n.t("chat.stop", "zh")
    active.update(runId="second", runState="running")
    page.page.evaluate("window.paChats()")
    page.page.locator('.side-agent[data-run="running"]').wait_for()
    button.click()
    page.page.locator('.side-agent[data-run="stopped"]').wait_for()
    assert seen == [(ident, "first")]
    assert row.locator(".side-agent-state").inner_text() == i18n.t("chat.stopped", "zh")
    row.hover()
    row.locator(".side-chat-more").click()
    assert button.is_hidden() and page.errors == []


def test_the_new_agent_button_opens_a_form_that_refuses_what_the_app_refuses_and_saves_the_rest(app, browser):
    _make(app, "查机票")
    page = _page(browser, app, lang="zh")
    p = page.page
    assert p.locator("#side-group-agents").text_content() == "智能体"
    assert p.locator("#side-agent-new").text_content() == "新建智能体"
    assert p.locator(".side-agent .side-chat-title").all_text_contents() == ["查机票"]

    p.locator("#side-agent-new").click()
    form = p.locator("#agent-form")
    form.wait_for()
    assert form.locator(".agent-form-title").text_content() == "新建智能体"
    form.locator("button[type=submit]").click()
    _refused(page, "agent_name_required", "zh")
    assert p.locator("#agent-name").get_attribute("aria-invalid") == "true"
    # The refusal is read out with the field it is about, and with no other.
    about = "(id) => document.getElementById(document.getElementById(id).getAttribute('aria-describedby'))?.textContent"
    assert p.evaluate(about, "agent-name") == i18n.t("agents.errors.agent_name_required", "zh")
    assert p.evaluate(about, "agent-task") is None
    assert form.get_by_role("switch").count() == 1
    # Taken, its case and spacing aside.
    p.locator("#agent-name").fill(" 查机票 ")
    p.locator("#agent-task").fill("Draft the weekly report.")
    form.locator("button[type=submit]").click()
    form.locator(".agent-error").filter(has_text="同名").wait_for()
    _refused(page, "agent_name_taken", "zh")
    p.locator("#agent-name").fill("周报助手")
    p.locator("#agent-task").fill("  ")
    form.locator("button[type=submit]").click()
    p.locator("#agent-task[aria-invalid='true']").wait_for()
    _refused(page, "agent_task_required", "zh")
    assert [h["name"] for h in _kept(app)] == ["查机票"]

    p.locator("#agent-task").fill("Draft the weekly report from my notes.\nKeep it under a page.")
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    # Saved as written, and its chat opens at once with its name and instructions.
    (made,) = [h for h in _kept(app) if h["name"] == "周报助手"]
    assert made["task"] == "Draft the weekly report from my notes.\nKeep it under a page." and not made["reads_only"]
    p.locator(".side-agent.active .side-chat-title").filter(has_text="周报助手").wait_for()
    assert p.locator(".side-agent .side-chat-title").all_text_contents() == ["查机票", "周报助手"]
    assert p.locator("#page-title .titlebar-title span").text_content() == "周报助手"
    assert p.locator(".chat-agent:visible .chat-hello h1").text_content() == "周报助手"
    assert p.locator(".chat-agent:visible .chat-hello p").text_content() == made["task"]
    assert page.missing_words("zh") == [] and page.errors == [] and page.refused == []


def test_a_row_opens_the_agents_own_chat_whose_message_reaches_the_model_with_its_instructions(app, model, browser):
    ident = _make(app, "Flight finder")
    page = _page(browser, app)
    p = page.page
    p.locator(".side-agent .side-chat-open").click()
    p.locator(".side-agent.active").wait_for()
    p.locator(".chat-agent:visible .chat-empty .chat-input").wait_for()
    model.script(say("Three flights: 7:05, 9:40 and 13:15."))
    box = p.locator(".chat-input:visible")
    box.fill("Beijing to Shanghai on Friday")
    box.press("Enter")
    p.get_by_text("Three flights: 7:05, 9:40 and 13:15.").wait_for()
    (asked,) = model.asked()
    agent = kepthelpers.by_id(app.workspace.helpers_folder(), ident)
    assert asked["body"]["messages"][0]["content"].endswith(agentchats.instructions(agent))
    assert "Beijing to Shanghai on Friday" in json.dumps(asked["body"]["messages"][-1], ensure_ascii=False)
    # Kept as its own chat, not among the chats by day, and the main chat holds none of it.
    listed = app.get("/api/chats").json()
    (opened,) = listed["agents"]
    assert opened["chat"] and listed["chats"] == []
    assert p.locator(".chat-agent:visible .ai-name").first.text_content() == "Flight finder"
    p.locator("#side-main").click()
    p.locator("#side-main[aria-current='page']").wait_for()
    assert p.locator(".chat-main .chat-messages").get_by_text("Beijing to Shanghai on Friday").count() == 0
    assert page.errors == []


def test_its_menu_renames_it_and_edits_its_instructions_in_the_form(app, browser):
    _make(app, "Flight finder")
    _make(app, "Weekly report", "Draft the weekly report.")
    page = _page(browser, app)
    p = page.page
    first = p.locator(".side-agent").first
    first.hover()
    first.locator(".side-chat-more").click()
    p.locator("#agent-rename").click()
    form = p.locator("#agent-form")
    form.wait_for()
    assert p.locator("#agent-task").is_hidden() and p.locator("#agent-name").input_value() == "Flight finder"
    p.locator("#agent-name").fill("weekly REPORT")
    form.locator("button[type=submit]").click()
    _refused(page, "agent_name_taken")
    p.locator("#agent-name").fill("Cheap flights")
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    p.locator(".side-agent .side-chat-title").filter(has_text="Cheap flights").wait_for()

    first.hover()
    first.locator(".side-chat-more").click()
    p.locator("#agent-edit").click()
    form.wait_for()
    assert p.locator("#agent-name").is_hidden() and p.locator("#agent-task").input_value() == FLIGHTS
    p.locator("#agent-task").fill("Look up flights and list the cheapest one.")
    p.locator(".agent-switch").click()
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    (edited,) = [h for h in _kept(app) if h["name"] == "Cheap flights"]
    assert (edited["task"], edited["reads_only"]) == ("Look up flights and list the cheapest one.", True)
    assert page.errors == []


def test_deleting_an_agent_asks_once_and_takes_its_chat_with_it(app, browser):
    _make(app, "Flight finder")
    page = _page(browser, app)
    p = page.page
    row = p.locator(".side-agent")
    row.locator(".side-chat-open").click()
    p.locator(".side-agent.active").wait_for()
    (chat,) = [a["chat"] for a in app.get("/api/chats").json()["agents"]]

    def ask() -> None:
        row.hover()
        row.locator(".side-chat-more").click()
        p.locator("#agent-delete").click()
        p.locator("dialog.confirm").wait_for()
        assert p.locator(".confirm-title").text_content() == i18n.t("agents.deleteAsk", "en")
        assert p.get_by_role("dialog", name=i18n.t("agents.deleteAsk", "en"), exact=True).count() == 1

    ask()
    p.locator(".confirm-btn:not(.confirm-ok)").click()
    p.locator("dialog.confirm").wait_for(state="detached")
    assert len(_kept(app)) == 1
    ask()
    p.locator(".confirm-ok").click()
    row.wait_for(state="detached")
    assert _kept(app) == [] and app.get("/api/chats").json()["agents"] == []
    assert app.get(f"/api/chat/history?chat={chat}").json() == {"error": "invalid_chat"}
    p.locator("#side-main[aria-current='page']").wait_for()
    assert page.errors == []


def test_a_helper_the_model_kept_before_helpers_had_ids_is_listed_and_opens_its_chat(app, browser):
    # As keep_subagent kept one on their yes in an earlier version: no id, its name and instructions.
    folder = app.workspace.helpers_folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / kepthelpers.FILE).write_text(json.dumps({"kept": [
        {"name": "查机票", "task": FLIGHTS, "reads_only": True, "asked": "帮我查机票", "at": time.time(),  # copy: voice
         "used": time.time()}], "declined": []}, ensure_ascii=False), encoding="utf-8")
    page = _page(browser, app)
    p = page.page
    p.locator(".side-agent .side-chat-open").click()
    p.locator(".side-agent.active").wait_for()
    (listed,) = app.get("/api/chats").json()["agents"]
    assert (listed["name"], listed["readsOnly"], bool(listed["chat"])) == ("查机票", True, True)
    assert listed["id"] == kepthelpers.load(folder)["kept"][0]["id"]
    assert page.errors == []


@pytest.mark.parametrize("own", [True, False], ids=["agent", "plain"])
def test_a_question_waiting_in_another_chat_is_said_on_its_row_which_opens_it(app, model, browser, tmp_path, monkeypatch,
                                                                              own):
    person = Profile(tmp_path / "profile", monkeypatch)
    Modes(app.workspace.desktop).set("off")
    if own:
        chat = app.post("/api/agents/chat", {"id": _make(app, "Sorter")}).json()["chat"]["id"]
        app.workspace.agent_runs[app.get("/api/agents").json()["agents"][0]["id"]] = "running"
    else:
        chat = app.post("/api/chats").json()["id"]
    page = _page(browser, app)
    p = page.page
    model.script(call("list_files", path=str(person.root / "Desktop")), say("Two files."))
    threading.Thread(target=lambda: app.post("/api/chat", {"text": "Look at my desktop", "chat": chat,
                                                           "attachments": []}), daemon=True).start()
    row = p.locator("#side-chats .side-chat[data-run='asking']")
    for _ in range(200):
        p.evaluate("window.paChats()")
        page.settle(quiet_ms=50)
        if row.count():
            break
    state = row.locator(".side-agent-state")
    assert state.inner_text() == i18n.t("petline.asked", "en") and state.get_attribute("aria-live") == "polite"
    row.locator(".side-chat-open").click()
    p.locator(".chat-messages:visible .line[data-ask]").wait_for()
    (question,) = [m for m in app.get(f"/api/chat/history?chat={chat}").json()["messages"] if m.get("ask")]
    model.script(reading(True), purpose="answer")
    assert app.post("/api/confirm", {"id": question["ask"]["id"], "text": "OK"}, own_page=True).json()["yes"]
    p.evaluate("window.paChats()")
    row.wait_for(state="detached")
    p.get_by_text("Two files.").wait_for()
    assert page.errors == [] and page.missing_words("en") == []


@pytest.mark.parametrize("own", [True, False], ids=["agent", "temporary"])
def test_a_step_of_a_reply_is_said_under_its_own_chats_name_and_not_the_characters(app, model, browser, own):
    gate = threading.Event()
    if own:
        _make(app, "Planner")
    page = _page(browser, app)
    p = page.page
    if own:
        p.locator(".side-agent .side-chat-open").click()
    else:
        p.locator(".chat-attach:visible").click()
        p.locator(".plus-menu:visible .plus-item").get_by_text(i18n.t("plus.private", "en"), exact=True).click()
    p.locator(".chat-plain:visible .chat-empty .chat-input").wait_for()
    before = p.locator("#side-main-sub").inner_text()
    model.script(call("update_plan", steps=[{"step": "Pick a beach", "status": "in_progress"}]), held(gate, say("Done.")))
    page.type("Plan the weekend")
    try:
        row = p.locator(".side-chat[data-run='running'] .side-agent-state")
        row.wait_for()
        assert row.inner_text() == p.locator(".chat:visible .line.typing .act-live-head").inner_text()
        # It changes with every step: seen, and not read out each time.
        assert row.get_attribute("aria-live") == "off" and p.locator("#side-main-sub").inner_text() == before
    finally:
        gate.set()
    p.locator(".chat-send:visible:not(.stopping)").wait_for()
    row.wait_for(state="detached")
    assert page.errors == [] and page.missing_words("en") == []


def test_a_reply_in_an_agents_chat_not_opened_here_is_not_said_to_be_the_characters(app, model, browser):
    gate = threading.Event()
    chat = app.post("/api/agents/chat", {"id": _make(app, "Reviewer")}).json()["chat"]["id"]
    model.script(held(gate, say("The evidence holds.")))
    worker = threading.Thread(target=lambda: app.post("/api/chat", {"text": "Review item A", "chat": chat,
                                                                    "attachments": []}), daemon=True)
    worker.start()
    try:
        until(model.asked, 30, 0.02, "the agent under way")
        now = app.get("/api/home").json()["now"]
        assert (now["state"], now["chat"]) == ("answering", chat)
        page = _page(browser, app)
        page.page.locator("#side-main-sub:not(:empty)").wait_for()
        assert page.page.locator("#side-main-sub").inner_text() == i18n.t("app.now.home", "en")
    finally:
        gate.set()
        worker.join(30)
    assert page.errors == []


def test_an_agent_that_never_had_its_turn_before_the_app_closed_is_told_on_its_row_and_started_from_its_chat(app, browser):
    chat = app.post("/api/agents/chat", {"id": _make(app, "Reviewer")}).json()["chat"]["id"]
    app.workspace.room(chat).launch("Review item A.")
    again = restarted(app)
    try:
        page = _page(browser, again)
        p = page.page
        row = p.locator(".side-agent[data-run='failed']")
        assert row.locator(".side-agent-state").inner_text() == i18n.t("agents.failed", "en")
        row.locator(".side-chat-open").click()
        assert p.locator(".chat:visible .me").inner_text().startswith("Review item A.")
        assert p.locator(".chat:visible .notice p").inner_text() == i18n.t("chat.interrupted", "en")
        again.model.script(say("The evidence holds."))
        p.get_by_role("button", name=i18n.t("chat.retry", "en"), exact=True).click()
        p.get_by_text("The evidence holds.").wait_for()
        row.wait_for(state="detached")
        assert page.errors == []
    finally:
        again.close()
