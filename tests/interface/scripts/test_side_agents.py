"""The agents in the sidebar (sideagents.js, panels/agents.py): under the character's card a row for each agent of
theirs, its avatar, whose eyes say what it is at, and a button that opens a new chat, where the first message says what the
agent is for; pressing a row opens the agent's own chat, whose turns carry its instructions; its menu gives it another avatar, renames it in place,
edits its instructions in a dialog, which refuses empty ones in the app's own words, and deletes it after one question, its
chat with it. A helper the model kept on their yes is listed the same way."""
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

from mibo.engine import agentchats, agentlooks, kepthelpers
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


def _look_of(mark) -> str:
    return mark.get_attribute("data-look")


def _refused(page, code: str, lang: str = "en") -> None:
    """The form says the app's refusal `code`, on one line alone."""
    error = page.page.locator("#agent-form .agent-error:not(:empty)")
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
        label = page.page.locator(f'.side-agent[data-run="{state}"] .side-when')
        label.wait_for()
        assert label.inner_text() == i18n.t(f"agents.{state}", "de")
        assert row.locator(".side-chat-title").text_content() == name
        assert label.evaluate("""node => {
          const menu = node.closest("li").querySelector(".side-chat-more");
          return node.clientWidth && node.scrollWidth <= node.clientWidth &&
            node.getBoundingClientRect().right <= menu.getBoundingClientRect().left;
        }""")
    # A step longer than the row is cut short on its one line.
    assert label.evaluate("""(node) => { const high = node.offsetHeight; node.textContent = "Reading ".repeat(60);
      return node.scrollWidth > node.clientWidth && node.offsetHeight === high; }""")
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
    assert row.locator(".side-when").inner_text() == i18n.t("chat.stopped", "zh")
    row.hover()
    row.locator(".side-chat-more").click()
    assert button.is_hidden() and page.errors == []


@pytest.mark.parametrize("narrow", [False, True])
def test_a_new_agent_begins_with_one_sentence_in_a_chat_of_its_own(app, model, browser, narrow):
    page = _page(browser, app, lang="zh")
    p = page.page
    if narrow:
        p.set_viewport_size({"width": 420, "height": 700})
        p.locator("#side-toggle").click()
    p.locator("#side-agent-new").focus()
    p.keyboard.press("Enter")
    # At once, the box in focus, and nothing else to fill in: the question where the greeting stands.
    box = p.locator(".chat-agent:visible .chat-empty .chat-input:focus")
    box.wait_for()
    assert p.locator(".chat-agent:visible .chat-hello h1").inner_text() == i18n.t("agents.ask", "zh")
    assert box.get_attribute("placeholder") == i18n.t("agents.example", "zh")
    assert box.get_attribute("aria-label") == i18n.t("agents.ask", "zh")
    assert p.locator(".chat-agent:visible .chat-idea").count() == 0 and p.locator("#page-title").inner_text() == ""
    # Left without a word, it is nowhere in the sidebar, and the next press gives it again.
    assert p.locator("#side-chats .side-chat").count() == 0 and _kept(app) == []
    model.script(say(f'<agent_setup name="机票查询" kind="travel">{FLIGHTS}</agent_setup>\n每次列出最便宜的三班。请问哪天出发？'))
    page.type("帮我查机票，列出最便宜的三班")  # copy: voice
    p.get_by_text("每次列出最便宜的三班。请问哪天出发？").wait_for()
    p.evaluate("window.paChats()")
    p.locator(".side-agent.active .side-chat-title", has_text="机票查询").wait_for(state="attached")
    p.locator(".chat-agent:visible .ai-name", has_text="机票查询").wait_for()
    # Beside its words where there is room.
    p.locator(".chat-agent:visible .ai .agent-mark[data-look='travel blue painted ']").wait_for(state="attached" if narrow else "visible")
    assert "agent_setup" not in p.content() and FLIGHTS not in p.locator(".chat-messages:visible").inner_text()
    assert [(h["name"], h["task"]) for h in _kept(app)] == [("机票查询", FLIGHTS)]
    assert len(model.asked()) == 1, "no request but the reply's"
    assert "机票查询" in p.locator(".chat-input:visible").get_attribute("placeholder")
    assert page.missing_words("zh") == [] and page.errors == [] and page.refused == []


def test_what_they_say_of_its_work_is_kept_with_a_way_back_under_the_reply(app, model, browser):
    _make(app, "Flight finder")
    page = _page(browser, app)
    p = page.page
    p.locator(".side-agent .side-chat-open").click()
    p.locator(".chat-agent:visible .chat-empty .chat-input").wait_for()
    model.script(say(f"<agent_setup>{FLIGHTS} In a table.</agent_setup>From now on in a table."))
    page.type("Always in a table")
    row = p.locator(".line .out-row", has_text=i18n.t("agents.retold", "en"))
    row.wait_for()
    assert _kept(app)[0]["task"] == f"{FLIGHTS} In a table."
    row.get_by_role("button", name=i18n.t("agents.undo", "en")).click()
    p.locator(".out-about", has_text=i18n.t("agents.undone", "en")).wait_for()
    assert _kept(app)[0]["task"] == FLIGHTS and row.get_by_role("button").count() == 0
    # Read again, the chat holds no way back that was taken.
    page = _page(browser, app)
    page.page.locator(".side-agent .side-chat-open").click()
    page.page.get_by_text("From now on in a table.").wait_for()
    assert page.page.locator(".line .out-row").count() == 0 and page.errors == []


def test_one_more_agent_than_there_may_be_is_refused_under_the_button(app, browser, monkeypatch):
    monkeypatch.setattr(kepthelpers, "MOST", 0)
    page = _page(browser, app, lang="de")
    page.page.locator("#side-agent-new").click()
    said = page.page.locator(".side-agents-refused:not(:empty)")
    said.wait_for()
    assert said.inner_text() == i18n.t("agents.errors.agent_too_many", "de") and said.get_attribute("role") == "alert"
    assert page.page.locator("#side-main[aria-current='page']").count() == 1 and page.errors == []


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
    assert _look_of(p.locator(".chat-agent:visible .ai .agent-mark")) == _look_of(p.locator("#page-title .agent-mark"))
    assert p.locator("#page-title .titlebar-title").inner_text() == "Flight finder"
    p.locator("#side-main").click()
    p.locator("#side-main[aria-current='page']").wait_for()
    assert p.locator(".chat-main .chat-messages").get_by_text("Beijing to Shanghai on Friday").count() == 0
    assert page.errors == []


def _chosen(page, row, entry: str) -> None:
    """An entry of the row's menu pressed."""
    row.hover()
    row.locator(".side-chat-more").click()
    page.page.locator(entry).click()


def test_its_menu_renames_it_in_its_row_where_a_refusal_stays_until_it_is_mended_or_left(app, browser):
    _make(app, "Flight finder")
    _make(app, "Weekly report", "Draft the weekly report.")
    page = _page(browser, app)
    page.in_front()
    p = page.page
    first = p.locator(".side-agent").first
    look = _look_of(first.locator(".agent-mark").first)
    place = "(row) => row.querySelector('.rename .agent-mark, .side-chat-open .agent-mark').getBoundingClientRect().top"
    stood = first.evaluate(place)

    _chosen(page, first, "#agent-rename")
    field = first.locator(".rename-input")
    assert field.input_value() == "Flight finder" and _look_of(first.locator(".rename .agent-mark")) == look
    field.fill("weekly REPORT")
    field.press("Enter")
    said = first.locator(".rename-error:not(:empty)")
    said.wait_for()
    assert said.inner_text() == i18n.t("agents.errors.agent_name_taken", "en")
    assert field.get_attribute("aria-invalid") == "true" and field.evaluate("(node) => node === document.activeElement")
    assert first.evaluate(place) == stood, "the mark stays where it was"
    # Left as refused, the old name is back; Escape puts it back too.
    p.locator("#side-main").click()
    field.wait_for(state="detached")
    _chosen(page, first, "#agent-rename")
    field.fill("Nothing")
    field.press("Escape")
    assert field.count() == 0 and first.locator(".side-chat-title").inner_text() == "Flight finder"
    assert first.locator(".side-chat-open").evaluate("(node) => node === document.activeElement")
    assert [h["name"] for h in _kept(app)] == ["Flight finder", "Weekly report"]

    _chosen(page, first, "#agent-rename")
    field.fill("Cheap flights")
    p.locator("#side-main").click()
    p.locator(".side-agent .side-chat-title", has_text="Cheap flights").wait_for()
    assert _look_of(first.locator(".agent-mark")) == look, "a new name keeps the avatar"
    # The sidebar folded meanwhile has no room for the field: the name is kept as written.
    _chosen(page, first, "#agent-rename")
    field.fill("Flights")
    p.set_viewport_size({"width": 900, "height": 700})
    field.wait_for(state="detached")
    until(lambda: _kept(app)[0]["name"] == "Flights", 30, 0.02, "the name kept")
    assert page.errors == []


def test_the_name_in_the_title_bar_renames_the_agent_there(app, browser):
    chat = app.post("/api/agents/chat", {"id": _make(app, "Flight finder")}).json()["chat"]["id"]
    _make(app, "Weekly report")
    app.model.script(say("Three flights."))
    app.post("/api/chat", {"text": "Friday", "chat": chat, "attachments": []})
    page = _page(browser, app)
    p = page.page
    p.locator(".side-agent .side-chat-open").first.click()
    p.locator(".titlebar-title:visible").click()
    field = p.locator("#page-title .rename-input")
    field.fill("Weekly report")
    field.press("Enter")
    said = p.locator("#page-title .rename-error:not(:empty)")
    said.wait_for()
    # Whole under the field, in the smallest window too.
    whole = """(node) => { const at = node.getBoundingClientRect();
      return at.top >= document.querySelector("#page-title .rename-input").getBoundingClientRect().bottom && at.right <= innerWidth &&
        [[at.left + 4, at.top + 4], [at.right - 4, at.bottom - 4]].every(([x, y]) => node.contains(document.elementFromPoint(x, y))); }"""
    for width, height in ((1200, 820), (400, 560), (1200, 820)):
        p.set_viewport_size({"width": width, "height": height})
        # The sidebar folds a moment after the window has its new size.
        p.wait_for_function("([wide, side]) => innerWidth === wide && document.querySelector('.stage').getBoundingClientRect().left === side",
                            arg=[width, 264 if width > 1000 else 0])
        assert said.evaluate(whole), width
        assert field.bounding_box()["width"] >= 120, width
    field.fill("Cheap flights")
    field.press("Enter")
    p.locator(".titlebar-title .titlebar-name", has_text="Cheap flights").wait_for()
    # Said again where the chat names it.
    p.locator(".ai-name", has_text="Cheap flights").wait_for()
    # A window as small as it gets still says whose chat it is, between the sidebar's button and the window's.
    p.set_viewport_size({"width": 400, "height": 560})
    p.wait_for_function("() => document.querySelector('.stage').getBoundingClientRect().left === 0")
    at, words = p.locator(".titlebar-title").bounding_box(), p.locator(".titlebar-name").bounding_box()
    assert at["x"] >= 52 and at["x"] + at["width"] <= 400 - 138 and words["width"] > 60
    assert page.errors == []


def test_its_menu_edits_its_instructions_in_the_dialog(app, browser):
    _make(app, "Flight finder")
    page = _page(browser, app)
    page.in_front()
    p = page.page
    row = p.locator(".side-agent")
    _chosen(page, row, "#agent-edit")
    form = p.locator("#agent-form")
    form.wait_for()
    # Its instructions, its model blank for the chat's, and no connector or skill to keep to yet.
    assert p.locator("#agent-task").input_value() == FLIGHTS and p.locator("#agent-model").input_value() == ""
    assert form.locator("input[type=checkbox]").count() == 0
    assert form.locator(".agent-choices-none").all_inner_texts() == [i18n.t("agents.noneInstalled", "en")] * 2
    assert form.locator(".agent-who").inner_text() == "Flight finder"
    assert _look_of(form.locator(".agent-mark")) == _look_of(row.locator(".agent-mark"))
    # Put away with nothing changed: the keyboard is back where it was opened from.
    p.keyboard.press("Escape")
    form.wait_for(state="hidden")
    assert row.locator(".side-chat-more").evaluate("(node) => node === document.activeElement")
    _chosen(page, row, "#agent-edit")
    p.locator("#agent-task").fill("Look up flights and list the cheapest one.")
    # A press on the page behind loses nothing that was written.
    p.mouse.click(4, 400)
    assert form.is_visible()
    p.locator("#agent-task").fill("  ")
    form.locator("button[type=submit]").click()
    _refused(page, "agent_task_required")
    assert p.locator("#agent-task").get_attribute("aria-invalid") == "true"
    p.locator("#agent-task").fill("Look up flights and list the cheapest one.")
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    (edited,) = _kept(app)
    assert (edited["name"], edited["task"], edited["reads_only"]) == (
        "Flight finder", "Look up flights and list the cheapest one.", False)
    _chosen(page, row, "#agent-edit")
    p.mouse.click(4, 400)
    form.wait_for(state="hidden")
    assert page.errors == []


def test_an_agent_that_only_reads_says_so_in_its_instructions_and_is_let_do_more_by_taking_that_line_out(app, browser):
    app.post("/api/agents", {"name": "Flight finder", "task": FLIGHTS, "readsOnly": True}, own_page=True)
    page = _page(browser, app)
    p = page.page
    row, form, field = p.locator(".side-agent"), p.locator("#agent-form"), p.locator("#agent-task")
    rule = i18n.t("agents.readsOnlyRule", "en")
    row.locator(".side-chat-open").click()
    p.locator(".chat-agent:visible .chat-hello p", has_text=rule).wait_for()
    _chosen(page, row, "#agent-edit")
    assert field.input_value() == f"{FLIGHTS}\n{rule}"
    field.fill(f"List the cheapest one.\n{rule}")
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    assert [(h["task"], h["reads_only"]) for h in _kept(app)] == [("List the cheapest one.", True)]
    _chosen(page, row, "#agent-edit")
    field.fill("List the cheapest one.")
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    assert [(h["task"], h["reads_only"]) for h in _kept(app)] == [("List the cheapest one.", False)]
    assert page.errors == []


def _menu(page, row) -> None:
    row.hover()
    row.locator(".side-chat-more").click()
    page.page.locator(".agent-pick-few.ready").wait_for()


def test_an_avatar_is_changed_by_one_press_in_the_menu_or_behind_its_arrow(app, browser):
    ident = _make(app, "Travel")
    _make(app, "Travel by train")
    page = _page(browser, app)
    page.in_front()
    p = page.page
    row = p.locator(".side-agent").first
    marks = p.locator(".side-agent .side-chat-open .agent-mark")
    assert [_look_of(mark) for mark in marks.all()] == ["travel blue painted ", "travel blue white "]
    row.locator(".side-chat-open").click()
    p.locator(".chat-hello .agent-mark:visible").wait_for()
    _menu(page, row)
    # The keys begin at what the menu does, so a second Enter changes no avatar; the five stand above it.
    assert p.evaluate("document.activeElement.id") == "agent-rename"
    few = p.locator(".agent-pick-few .agent-pick-one")
    assert [name.split(" · ")[0] for name in few.evaluate_all("(all) => all.map((one) => one.ariaLabel)")] == [
        i18n.t(f"agents.looks.kinds.{kind}", "en") for kind in ("travel", "travel", "calendar", "languages", "mail")]
    chosen = few.nth(2).locator(".agent-mark").get_attribute("data-look")
    few.nth(2).click()
    p.locator("#agent-menu").wait_for(state="hidden")
    for place in (".side-agent.active .side-chat-open", ".chat-hello"):
        p.locator(f"{place} .agent-mark[data-look='{chosen}']").wait_for()
    assert row.locator(".side-chat-more").evaluate("(node) => node === document.activeElement")

    _menu(page, row)
    p.locator(".agent-pick-more").click()
    kinds = p.locator(".agent-pick-kinds .agent-pick-one")
    assert kinds.count() == 25 and p.locator("#agent-rename").is_hidden()
    assert p.evaluate("document.activeElement.ariaChecked") == "true"
    # Whole in the window, and nothing in it wider than it.
    assert p.locator("#agent-menu").evaluate("""(node) => { const at = node.getBoundingClientRect();
      return at.top >= 0 && at.bottom <= innerHeight && node.scrollWidth <= node.clientWidth; }""")
    p.get_by_role("menuitemradio", name=i18n.t("agents.looks.colours.pink", "en"), exact=True).click()
    p.locator(".agent-pick-kinds .agent-mark[data-look='cooking pink painted ']").wait_for()
    assert p.locator("#agent-menu").is_visible(), "one colour may be tried after another"
    p.keyboard.press("End")
    p.keyboard.press("ArrowLeft")
    p.keyboard.press("Enter")
    p.locator("#agent-menu").wait_for(state="hidden")
    row.locator(".agent-mark[data-look='children pink painted ']").wait_for()
    assert kepthelpers.by_id(app.workspace.helpers_folder(), ident)["look"] == {
        "kind": "children", "colour": "pink", "finish": "painted"}
    # Escape leaves it as it is, and the next opening shows the menu whole again.
    _menu(page, row)
    p.locator(".agent-pick-more").click()
    p.keyboard.press("Escape")
    _menu(page, row)
    assert p.locator("#agent-rename").is_visible() and kinds.first.is_hidden()
    assert page.errors == [] and page.missing_words("en") == []


def test_its_eyes_follow_what_it_is_at_in_the_sidebar_and_nothing_of_it_moves(app, browser):
    ident = _make(app, "Reviewer")
    page = _page(browser, app)
    p = page.page
    face = p.locator(".side-agent .agent-mark")
    eyes = {}
    for state in ("queued", "running", "finished", "failed"):
        app.workspace.agent_runs[ident] = state
        p.evaluate("window.paChats()")
        p.locator(f".side-agent[data-run='{state}'] .agent-mark[data-look$=' {state}']").wait_for()
        eyes[state] = face.locator(".agent-eye").evaluate_all("(all) => all.map((one) => one.outerHTML).join()")
    assert len(set(eyes.values())) == 4 and "undefined" not in face.inner_html() and "%" not in face.inner_html()
    assert face.evaluate("(node) => node.getAnimations({ subtree: true }).length") == 0
    # A picture beside the name: the name is what is read out.
    assert face.get_attribute("aria-hidden") == "true"
    assert page.errors == []


def test_its_task_names_it_and_its_avatar_stands_beside_what_a_search_finds_in_its_chat(app, model, browser):
    ident = _make(app, "Flight finder")
    chat = app.post("/api/agents/chat", {"id": ident}).json()["chat"]["id"]
    model.script(say("Three flights."))
    app.post("/api/chat", {"text": "Friday", "chat": chat, "attachments": []})
    for title in ("Fares", "Pill"):
        app.post("/api/schedule", {"action": "create", "fields": {
            "title": title, "kind": "remind", "request": title, "rule": {"repeat": "daily", "time": "08:00"}}})
    (fares,) = [task["id"] for task in app.get("/api/chats").json()["tasks"] if task["title"] == "Fares"]
    app.workspace.schedule.change(fares, "update", {"agent": "Flight finder"}, time.time())
    page = _page(browser, app)
    p = page.page
    look = _look_of(p.locator(".side-agent .agent-mark"))
    for title, said in (("Fares", "Fares\nFlight finder"), ("Pill", "Pill")):
        assert p.locator(".side-task", has_text=title).locator(".side-chat-open").get_attribute("title") == said
    p.locator("#side-search").click()
    p.locator(".chat-search-field").fill("flights")
    found = p.locator(".chat-search-row", has_text="Three")
    found.wait_for()
    assert _look_of(found.locator(".agent-mark")) == look
    assert page.errors == []


def test_every_avatar_is_drawn_within_its_square(app, browser):
    page = _page(browser, app)
    past = page.page.evaluate("""([kinds, finishes]) => kinds.flatMap((kind) => finishes.map((finish) => {
      const node = paAgentLooks.draw({ kind, colour: "teal", finish });
      node.style.width = node.style.height = "64px";
      document.body.append(node);
      const seen = [...node.querySelectorAll("path, rect, circle")].map((one) => one.getBBox());
      const eyes = node.querySelectorAll(".agent-eye").length;
      node.remove();
      return eyes === 2 && seen.every((at) => at.width < 64.5 && at.height < 64.5) ? "" : kind; }))""",
                              [list(agentlooks.KINDS), list(agentlooks.FINISHES)])
    assert set(past) == {""} and page.errors == []


def test_until_there_is_one_the_list_holds_only_the_row_that_begins_one(app, browser):
    page = _page(browser, app, lang="de")
    p = page.page
    section = p.locator(".side-agents")
    assert section.inner_text().split() == " ".join(i18n.t(f"agents.{key}", "de") for key in ("title", "new", "import")).split()
    _make(app, "Flugsuche")
    p.evaluate("window.paChats()")
    p.locator(".side-agent").wait_for()
    assert section.locator("h2").inner_text() == i18n.t("agents.title", "de") and page.errors == []


def test_a_result_is_marked_until_its_chat_is_opened_and_again_when_the_agent_runs_again(app, browser):
    ident = _make(app, "Reviewer")
    app.post("/api/agents/chat", {"id": ident})
    app.workspace.agent_runs[ident] = "finished"
    page = _page(browser, app)
    p = page.page
    # In the folded sidebar, which has no room for the words.
    p.locator("#side-toggle").click()
    row = p.locator(".side-agent")
    badge = row.locator(".run-badge")
    # A shape for each state, not a colour alone; the row is as high at rest.
    high = row.evaluate("(node) => node.offsetHeight")
    shapes = {}
    for state in ("finished", "failed", "stopped", "queued", "running"):
        app.workspace.agent_runs[ident] = state
        p.evaluate("window.paChats()")
        p.locator(f".side-agent[data-run='{state}'] .run-badge[data-run='{state}'] svg").wait_for()
        shapes[state] = badge.inner_html()
        assert row.evaluate("(node) => node.offsetHeight") == high
    assert len(set(shapes.values())) == 5
    app.workspace.agent_runs[ident] = "finished"
    p.evaluate("window.paChats()")
    p.locator(".side-agent[data-run='finished']").wait_for()
    row.locator(".side-chat-open").click()
    p.locator(".side-agent.active:not([data-run])").wait_for()
    assert badge.is_hidden() and row.locator(".side-when").text_content() == ""
    p.locator("#side-main").click()
    p.evaluate("window.paChats()")
    page.settle()
    assert row.get_attribute("data-run") is None, "seen, it stays at rest"
    for state in ("running", "failed"):
        app.workspace.agent_runs[ident] = state
        p.evaluate("window.paChats()")
        p.locator(f".side-agent[data-run='{state}']").wait_for()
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

    page.in_front()
    ask()
    p.locator(".confirm-btn:not(.confirm-ok)").click()
    p.locator("dialog.confirm").wait_for(state="detached")
    assert len(_kept(app)) == 1
    assert row.locator(".side-chat-more").evaluate("(node) => node === document.activeElement"), "a no gives the keyboard back"
    ask()
    p.locator(".confirm-ok").click()
    row.wait_for(state="detached")
    assert _kept(app) == [] and app.get("/api/chats").json()["agents"] == []
    assert app.get(f"/api/chat/history?chat={chat}").json() == {"error": "invalid_chat"}
    p.locator("#side-main[aria-current='page']").wait_for()
    assert page.errors == []


def test_after_a_delete_the_keyboard_is_on_the_row_beside(app, browser):
    names = ["Flight finder", "Reviewer", "Weekly report"]
    for name in names:
        _make(app, name)
    page = _page(browser, app)
    page.in_front()
    p = page.page
    for name, beside in (("Reviewer", "Weekly report"), ("Weekly report", "Flight finder"), ("Flight finder", "Mibo")):
        row = p.locator(".side-agent", has_text=name)
        _chosen(page, row, "#agent-delete")
        ask = p.locator("dialog.confirm")
        ask.wait_for()
        # Its own margin is not the page behind it.
        at = ask.bounding_box()
        p.mouse.click(at["x"] + 6, at["y"] + at["height"] / 2)
        assert ask.is_visible()
        p.locator(".confirm-ok").click()
        row.wait_for(state="detached")
        p.wait_for_function("(name) => document.activeElement.matches('.side-chat-open, #side-main') && document.activeElement.innerText.includes(name)",
                            arg=beside)
    assert _kept(app) == [] and page.errors == []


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
    state = row.locator(".side-when")
    assert state.inner_text() == i18n.t("petline.asked", "en") and state.get_attribute("aria-live") == "polite"
    row.locator(".side-chat-open").click()
    p.locator(".asking:visible .asklead h2").wait_for()
    (question,) = [m for m in app.get(f"/api/chat/history?chat={chat}").json()["messages"] if m.get("ask")]
    model.script(reading(True), purpose="answer")
    assert app.post("/api/confirm", {"id": question["ask"]["id"], "text": "OK"}, own_page=True).json()["yes"]
    p.evaluate("window.paChats()")
    row.wait_for(state="detached")
    p.get_by_text("Two files.").wait_for()
    assert page.errors == [] and page.missing_words("en") == []


@pytest.mark.parametrize("own", [True, False], ids=["agent", "temporary"])
def test_a_reply_is_said_in_its_own_chats_row_and_not_the_characters(app, model, browser, own):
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
        row = p.locator(".side-chat[data-run='running'] .side-when")
        step = p.locator(".chat:visible .line.typing .act-live-head")
        step.wait_for()
        assert row.inner_text() == i18n.t("agents.running", "en")
        # The step itself for the pointer.
        assert p.locator(".side-chat[data-run='running'] .side-chat-open").get_attribute("title").endswith(step.inner_text())
        assert p.locator("#side-main-sub").inner_text() == before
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
        with page.page.expect_response("**/api/home"):
            page.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.settle()
        assert page.page.locator("#side-main-sub").text_content() == ""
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
        assert row.locator(".side-when").inner_text() == i18n.t("agents.failed", "en")
        row.locator(".side-chat-open").click()
        assert p.locator(".chat:visible .me .bubble").inner_text() == "Review item A."
        assert p.locator(".chat:visible .notice .why").inner_text() == i18n.t("chat.interrupted", "en")
        again.model.script(say("The evidence holds."))
        p.get_by_role("button", name=i18n.t("chat.retry", "en"), exact=True).click()
        p.get_by_text("The evidence holds.").wait_for()
        row.wait_for(state="detached")
        assert page.errors == []
    finally:
        again.close()


@pytest.mark.parametrize("lang", ["en", "de", "ru"])
def test_the_example_in_the_box_of_a_new_agent_is_whole_in_a_narrow_window(app, browser, lang):
    app.post("/api/look/ui", {"lang": lang})
    page = _page(browser, app)
    p = page.page
    p.locator("#side-agent-new").click()
    box = p.locator(".chat-input:visible")
    p.wait_for_function("(words) => [...document.querySelectorAll('.chat-input')].some((i) => i.getClientRects().length && i.placeholder === words)",
                        arg=i18n.t("agents.example", lang))
    for wide in (1100, 440, 400):
        p.set_viewport_size({"width": wide, "height": 700})
        p.wait_for_timeout(300)
        assert box.evaluate("(i) => i.scrollHeight - i.clientHeight") <= 1, wide


def test_its_dialog_gives_it_a_model_of_its_own_and_keeps_it_to_the_connectors_ticked(app, browser):
    app.post("/api/agents", {"name": "Mail sorter", "task": FLIGHTS, "connectors": ["notes"]}, own_page=True)
    page = _page(browser, app)
    p = page.page
    row, form = p.locator(".side-agent"), p.locator("#agent-form")
    _chosen(page, row, "#agent-edit")
    boxes = p.locator("#agent-connectors input[type=checkbox]")
    # "All connectors", then the one it keeps to, which this app no longer has and which is not dropped unseen.
    until(lambda: boxes.count() == 2, 10, 0.05, "the connectors")
    assert p.locator("#agent-connectors .agent-choices-label").inner_text() == i18n.t("agents.connectors", "en")
    assert p.locator("#agent-connectors .agent-choice").all_inner_texts() == [i18n.t("agents.allConnectors", "en"), "notes"]
    assert [boxes.nth(n).is_checked() for n in range(2)] == [False, True]
    p.locator("#agent-model").fill("small-model")
    boxes.nth(1).uncheck()
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    (edited,) = _kept(app)
    assert (edited["model"], edited["connectors"], edited["skills"]) == ("small-model", [], None)
    # Every connector again: the names below are ticked and held.
    _chosen(page, row, "#agent-edit")
    assert p.locator("#agent-model").input_value() == "small-model"
    until(lambda: boxes.count() == 1, 10, 0.05, "all connectors alone")
    boxes.first.check()
    form.locator("button[type=submit]").click()
    form.wait_for(state="hidden")
    assert _kept(app)[0]["connectors"] is None and page.errors == []


def test_the_agents_claude_code_keeps_come_over_on_the_press(app, browser, monkeypatch, tmp_path):
    folder = tmp_path / "profile" / ".claude" / "agents"
    folder.mkdir(parents=True)
    (folder / "reviewer.md").write_text("---\nname: code-reviewer\ndescription: Reviews code\ntools: Read, Grep\n---\n"
                                        "Review the code they name.\n", encoding="utf-8")
    monkeypatch.setattr(kepthelpers, "profile", lambda: tmp_path / "profile")
    page = _page(browser, app)
    p = page.page
    p.locator("#side-agent-import").click()
    dialog = p.locator("#agent-import")
    dialog.wait_for()
    found = dialog.locator(".agent-import-row")
    found.wait_for()
    assert found.inner_text().split("\n") == ["code-reviewer", "Claude Code · Reviews code"]
    go = dialog.locator("button[type=submit]")
    assert go.is_disabled() and go.inner_text() == i18n.t("agents.importGo", "en", count=0)
    found.locator("input").check()
    assert go.inner_text() == i18n.t("agents.importGo", "en", count=1)
    go.click()
    dialog.wait_for(state="hidden")
    p.locator(".side-agent .side-chat-title", has_text="code-reviewer").wait_for()
    assert [(h["name"], h["task"], h["reads_only"]) for h in _kept(app)] == [
        ("code-reviewer", "Review the code they name.", True)]
    # Brought in already: listed as such, and not chosen again.
    p.locator("#side-agent-import").click()
    dialog.locator(".agent-import-row input:disabled").wait_for()
    assert i18n.t("agents.importHave", "en") in found.inner_text() and page.errors == []
